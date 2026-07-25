"""Video compositor, multicamera director, audio muxer and batch helpers."""

import math
import os
import random
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2

from .crt_effects import apply_crt_effects
from .geometry import FrameCompositor, camera_views, default_framing_rects, validate_vertices
from .ken_burns import apply_ken_burns
from .models import MasterEditSettings, RenderEvent, RenderRequest
from .overlays import OverlayCompositor


EventCallback = Callable[[RenderEvent], None]


def compose_master_output(
    frame,
    settings: MasterEditSettings,
    frame_index: int,
    fps: float,
    overlay_compositor: Optional[OverlayCompositor] = None,
):
    """Apply fixed overlays to the already-rendered master frame.

    Ken Burns is applied per-view inside ``MasterDirector.render()`` so
    transitions smoothly blend between the outgoing zoom level and the
    incoming one.
    """
    compositor = overlay_compositor or OverlayCompositor(settings.overlays)
    return compositor.compose(frame, frame_index, fps)


class RenderCancelled(RuntimeError):
    pass


class HardwareEncodingError(RuntimeError):
    pass


class FFmpegHardwareWriter:
    """Stream BGR frames to FFmpeg for transactional VideoToolbox encoding."""

    def __init__(self, command: Sequence[str]):
        self.process = subprocess.Popen(
            list(command),
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            bufsize=0,
        )

    def write(self, frame) -> None:
        if self.process.stdin is None:
            raise HardwareEncodingError("El encoder VideoToolbox ya está cerrado.")
        try:
            if not frame.flags["C_CONTIGUOUS"]:
                frame = frame.copy()
            pending = memoryview(frame).cast("B")
            while pending:
                written = self.process.stdin.write(pending)
                if not written:
                    raise BrokenPipeError("FFmpeg cerró la entrada de video.")
                pending = pending[written:]
        except (BrokenPipeError, OSError, ValueError) as exc:
            detail = self._finish_after_failure()
            raise HardwareEncodingError(
                "VideoToolbox interrumpió la codificación: %s" % (detail or exc)
            )

    def close(self, cancel_event) -> None:
        if self.process.stdin is not None:
            self.process.stdin.close()
            self.process.stdin = None
        while self.process.poll() is None:
            if cancel_event.is_set():
                self.abort()
                raise RenderCancelled("Render cancelado por el usuario.")
            time.sleep(0.05)
        detail = self._stderr()
        if self.process.returncode:
            raise HardwareEncodingError(
                "VideoToolbox no pudo finalizar el video: %s" % detail
            )

    def abort(self) -> None:
        if self.process.stdin is not None:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            self.process.stdin = None
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def _finish_after_failure(self) -> str:
        if self.process.stdin is not None:
            try:
                self.process.stdin.close()
            except OSError:
                pass
            self.process.stdin = None
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.abort()
        return self._stderr()

    def _stderr(self) -> str:
        if self.process.stderr is None:
            return ""
        return self.process.stderr.read().decode("utf-8", errors="replace").strip()


class MasterSequence:
    """Deterministic camera selection for every shot boundary."""

    def __init__(self, settings: MasterEditSettings, screen_count: int = 4):
        settings.validate()
        if not 1 <= screen_count <= 12:
            raise ValueError("El número de pantallas debe estar entre 1 y 12.")
        if settings.mode == "custom" and any(camera > screen_count for camera in settings.custom_sequence):
            raise ValueError("La secuencia personalizada referencia una pantalla inexistente.")
        self.settings = settings
        self.screen_count = screen_count
        self._random = random.Random(settings.seed)
        self._random_cameras: List[int] = []

    def camera_for_shot(self, shot: int) -> int:
        if shot < 0:
            raise ValueError("El índice de toma no puede ser negativo.")
        if self.settings.mode == "sequential":
            return shot % self.screen_count
        if self.settings.mode == "custom":
            return self.settings.custom_sequence[shot % len(self.settings.custom_sequence)] - 1
        while len(self._random_cameras) <= shot:
            if self.screen_count == 1:
                self._random_cameras.append(0)
                continue
            previous = self._random_cameras[-1] if self._random_cameras else None
            choices = [camera for camera in range(self.screen_count) if camera != previous]
            self._random_cameras.append(self._random.choice(choices))
        return self._random_cameras[shot]

    def camera_for_frame(self, frame_index: int, fps: float) -> int:
        interval_frames = max(1, int(round(self.settings.interval_seconds * fps)))
        return self.camera_for_shot(frame_index // interval_frames)


class MasterDirector:
    """Apply camera selection, shot zoom and transitions to screen-centered views."""

    def __init__(self, settings: MasterEditSettings, fps: float, screen_count: int = 4):
        settings.validate()
        self.settings = settings
        self.fps = fps if fps > 0 else 30.0
        self.sequence = MasterSequence(settings, screen_count)
        self.interval_frames = max(1, int(round(settings.interval_seconds * self.fps)))
        self._random_transitions = settings.random_transitions
        self._random_pool = tuple(settings.random_transition_pool)
        self._random = random.Random(settings.seed)
        if self._random_transitions:
            self._transition_table: List[str] = []
            transition_frames = (
                0
                if "cut" in self._random_pool and len(self._random_pool) == 1
                else max(1, int(round(settings.transition_seconds * self.fps)))
            )
        else:
            self._transition_table = []
            transition_frames = (
                0
                if settings.transition == "cut"
                else max(1, int(round(settings.transition_seconds * self.fps)))
            )
        self.transition_frames = transition_frames

    def camera_for_frame(self, frame_index: int) -> int:
        return self.sequence.camera_for_shot(frame_index // self.interval_frames)

    def transition_for_shot(self, shot: int) -> str:
        if not self._random_transitions:
            return self.settings.transition
        while len(self._transition_table) <= shot:
            self._transition_table.append(self._random.choice(self._random_pool))
        return self._transition_table[shot]

    def cameras_for_frame(self, frame_index: int) -> Tuple[int, ...]:
        """Return only the camera views needed to render this frame."""
        shot = frame_index // self.interval_frames
        local_frame = frame_index % self.interval_frames
        current = self.sequence.camera_for_shot(shot)
        transition = self.transition_for_shot(shot)
        transition_frames = (
            0
            if self._random_transitions and transition == "cut"
            else self.transition_frames
        )
        if shot == 0 or transition == "cut" or local_frame >= transition_frames:
            return (current,)
        previous = self.sequence.camera_for_shot(shot - 1)
        return (current,) if previous == current else (previous, current)

    def render(self, views, frame_index: int):
        shot = frame_index // self.interval_frames
        local_frame = frame_index % self.interval_frames
        camera = self.sequence.camera_for_shot(shot)
        shot_progress = local_frame / max(1, self.interval_frames - 1)
        current = self._zoom(views[camera], shot_progress)
        current = self._apply_ken_burns(current, shot_progress)
        transition = self.transition_for_shot(shot)
        if shot == 0 or transition == "cut":
            return current
        transition_frames = (
            0
            if self._random_transitions and transition == "cut"
            else self.transition_frames
        )
        if not transition_frames or local_frame >= transition_frames:
            return current

        previous_camera = self.sequence.camera_for_shot(shot - 1)
        previous = self._zoom(views[previous_camera], 1.0)
        previous = self._apply_ken_burns(previous, 1.0)
        alpha = local_frame / max(1, transition_frames - 1)
        alpha = min(1.0, max(0.0, alpha))
        if transition == "crossfade":
            return cv2.addWeighted(previous, 1.0 - alpha, current, alpha, 0)
        if transition == "fade_black":
            if alpha < 0.5:
                return cv2.convertScaleAbs(previous, alpha=max(0.0, 1.0 - alpha * 2.0))
            return cv2.convertScaleAbs(current, alpha=max(0.0, (alpha - 0.5) * 2.0))
        if transition == "wipe":
            split = int(round(current.shape[1] * alpha))
            result = previous.copy()
            result[:, :split] = current[:, :split]
            return result
        if transition == "slide":
            width = current.shape[1]
            shift = int(round(width * alpha))
            result = previous.copy()
            if shift < width:
                result[:, : width - shift] = previous[:, shift:]
            if shift:
                result[:, width - shift :] = current[:, :shift]
            return result
        if transition == "zoom_cross":
            outgoing = self._scale_center(previous, 1.0 + 0.18 * alpha)
            incoming = self._scale_center(current, 1.18 - 0.18 * alpha)
            return cv2.addWeighted(outgoing, 1.0 - alpha, incoming, alpha, 0)
        if transition == "blur_cross":
            sigma = max(0.01, 12.0 * math.sin(math.pi * alpha))
            outgoing = cv2.GaussianBlur(previous, (0, 0), sigmaX=sigma)
            incoming = cv2.GaussianBlur(current, (0, 0), sigmaX=sigma)
            return cv2.addWeighted(outgoing, 1.0 - alpha, incoming, alpha, 0)
        return current

    def _apply_ken_burns(self, frame, progress: float):
        return apply_ken_burns(
            frame,
            progress,
            self.settings.ken_burns_enabled,
            self.settings.ken_burns_zoom_start,
            self.settings.ken_burns_zoom_end,
            self.settings.ken_burns_seed,
        )

    def _zoom(self, frame, progress: float):
        if not self.settings.zoom_enabled or self.settings.zoom_percent <= 0:
            return frame
        height, width = frame.shape[:2]
        factor = 1.0 + (self.settings.zoom_percent / 100.0) * min(1.0, max(0.0, progress))
        crop_width = max(2, int(round(width / factor)))
        crop_height = max(2, int(round(height / factor)))
        x0 = (width - crop_width) // 2
        y0 = (height - crop_height) // 2
        crop = frame[y0 : y0 + crop_height, x0 : x0 + crop_width]
        return cv2.resize(crop, (width, height), interpolation=cv2.INTER_LINEAR)

    @staticmethod
    def _scale_center(frame, factor: float):
        height, width = frame.shape[:2]
        crop_width = max(2, min(width, int(round(width / factor))))
        crop_height = max(2, min(height, int(round(height / factor))))
        x0 = (width - crop_width) // 2
        y0 = (height - crop_height) // 2
        return cv2.resize(
            frame[y0 : y0 + crop_height, x0 : x0 + crop_width],
            (width, height),
            interpolation=cv2.INTER_LINEAR,
        )


def sanitize_stem(path: str) -> str:
    stem = Path(path).stem.strip()
    stem = re.sub(r"[^\w.-]+", "_", stem, flags=re.UNICODE).strip(" ._")
    return stem or "video"


def output_filename(video_path: str, profile_name: str = "") -> str:
    """Return the single published MP4 name, optionally suffixed by profile."""
    stem = sanitize_stem(video_path)
    if profile_name:
        stem = "%s_%s" % (stem, sanitize_stem(profile_name))
    return stem + ".mp4"


def allocate_batch_destinations(paths: Sequence[str], output_root: str) -> List[str]:
    counts: Dict[str, int] = {}
    destinations = []
    for path in paths:
        base = sanitize_stem(path)
        key = base.casefold()
        counts[key] = counts.get(key, 0) + 1
        suffix = "" if counts[key] == 1 else "_%d" % counts[key]
        destinations.append(str(Path(output_root) / (base + suffix)))
    return destinations


def video_frame_count(path: str) -> int:
    capture = cv2.VideoCapture(path)
    try:
        if not capture.isOpened():
            return 0
        return max(0, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
    finally:
        capture.release()


class Renderer:
    VIDEO_PROGRESS_WEIGHT = 90.0
    _videotoolbox_support: Dict[str, bool] = {}

    def __init__(self, ffmpeg_path: Optional[str] = None):
        self.ffmpeg_path = ffmpeg_path or shutil.which("ffmpeg")

    def run(self, request: RenderRequest, cancel_event, emit: EventCallback) -> Tuple[str, ...]:
        request.master.validate()
        if not self.ffmpeg_path:
            raise RuntimeError("FFmpeg no está instalado o no está disponible en PATH.")
        use_hardware = (
            request.master.fast_render_enabled and self._video_toolbox_available()
        )
        if use_hardware:
            try:
                return self._run_pipeline(request, cancel_event, emit, use_hardware=True)
            except HardwareEncodingError as exc:
                self._check_cancel(cancel_event)
                emit(
                    RenderEvent(
                        "status",
                        message="VideoToolbox no disponible; reintentando por software: %s"
                        % exc,
                    )
                )
                emit(RenderEvent("progress", 0.0))
        return self._run_pipeline(request, cancel_event, emit, use_hardware=False)

    def _run_pipeline(
        self,
        request: RenderRequest,
        cancel_event,
        emit: EventCallback,
        use_hardware: bool,
    ) -> Tuple[str, ...]:
        output_dir = Path(request.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        temporary_dir = Path(tempfile.mkdtemp(prefix=".chromatv-", dir=str(output_dir)))
        capture = None
        writers: Dict[str, cv2.VideoWriter] = {}
        raw_paths: Dict[str, Path] = {}
        hardware_writer: Optional[FFmpegHardwareWriter] = None
        hardware_parts: Dict[str, Path] = {}
        try:
            self._check_cancel(cancel_event)
            background = cv2.imread(request.background_path, cv2.IMREAD_COLOR)
            if background is None:
                raise RuntimeError("No se pudo leer el fondo: %s" % request.background_path)
            even_height = background.shape[0] - background.shape[0] % 2
            even_width = background.shape[1] - background.shape[1] % 2
            background = background[:even_height, :even_width]
            validate_vertices(request.vertices, (even_width, even_height))
            output_size = (
                int(request.master.output_size[0]) - int(request.master.output_size[0]) % 2,
                int(request.master.output_size[1]) - int(request.master.output_size[1]) % 2,
            )
            if output_size[0] < 2 or output_size[1] < 2:
                raise ValueError("La resolución de salida es demasiado pequeña.")
            aspect = output_size[0] / float(output_size[1])
            if request.framing_rects and len(request.framing_rects) == len(request.vertices):
                framing_rects = request.framing_rects
            else:
                framing_rects = default_framing_rects(
                    (even_width, even_height),
                    request.vertices,
                    aspect,
                    request.master.framing_padding_percent,
                )

            capture = cv2.VideoCapture(request.video_path)
            if not capture.isOpened():
                raise RuntimeError("No se pudo abrir el video: %s" % request.video_path)
            fps = float(capture.get(cv2.CAP_PROP_FPS)) or 30.0
            if fps <= 0:
                fps = 30.0
            frame_count = max(0, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
            names = [sanitize_stem(request.video_path)]
            if use_hardware:
                name = names[0]
                part_path = temporary_dir / (name + ".part.mp4")
                command = self._hardware_encode_command(
                    request.video_path, part_path, output_size, fps
                )
                hardware_writer = FFmpegHardwareWriter(command)
                hardware_parts[name] = part_path
            else:
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                for name in names:
                    raw_path = temporary_dir / (name + ".video.mp4")
                    writer = cv2.VideoWriter(str(raw_path), fourcc, fps, output_size)
                    if not writer.isOpened():
                        raise RuntimeError("No se pudo crear el escritor para %s." % name)
                    raw_paths[name] = raw_path
                    writers[name] = writer

            director = MasterDirector(request.master, fps, len(request.vertices))
            frame_compositor = FrameCompositor(
                background,
                request.vertices,
                preserve_screen_foreground=request.master.video_behind_screen,
            )
            overlay_compositor = OverlayCompositor(request.master.overlays)
            frame_index = 0
            last_percent = -1
            status = (
                "Componiendo y codificando con VideoToolbox…"
                if use_hardware
                else "Componiendo video…"
            )
            emit(RenderEvent("status", message=status))
            while True:
                self._check_cancel(cancel_event)
                ok, frame = capture.read()
                if not ok:
                    break
                frame = apply_crt_effects(
                    frame,
                    request.master.crt_scanlines_enabled,
                    request.master.crt_scanlines_intensity,
                    request.master.crt_glow_enabled,
                    request.master.crt_glow_intensity,
                    request.master.crt_curvature_enabled,
                    request.master.crt_curvature_amount,
                )
                composed = frame_compositor.compose(frame)
                views = camera_views(
                    composed,
                    framing_rects,
                    output_size,
                    director.cameras_for_frame(frame_index),
                )
                rendered = compose_master_output(
                    director.render(views, frame_index),
                    request.master,
                    frame_index,
                    fps,
                    overlay_compositor,
                )
                if hardware_writer is not None:
                    hardware_writer.write(rendered)
                else:
                    writers[names[0]].write(rendered)
                frame_index += 1
                if frame_count:
                    percent = int(frame_index * self.VIDEO_PROGRESS_WEIGHT / frame_count)
                    if percent != last_percent:
                        last_percent = percent
                        emit(RenderEvent("progress", min(self.VIDEO_PROGRESS_WEIGHT, percent)))
            if frame_index == 0:
                raise RuntimeError("El video no contiene frames legibles.")

            capture.release()
            capture = None
            if hardware_writer is not None:
                emit(RenderEvent("status", message="Finalizando video acelerado…"))
                hardware_writer.close(cancel_event)
                hardware_writer = None
            for writer in writers.values():
                writer.release()
            writers.clear()

            final_parts: Dict[str, Path] = dict(hardware_parts)
            if not use_hardware:
                total = len(raw_paths)
                for index, (name, raw_path) in enumerate(raw_paths.items(), 1):
                    self._check_cancel(cancel_event)
                    emit(RenderEvent("status", message="Integrando audio en %s…" % name))
                    part_path = temporary_dir / (name + ".part.mp4")
                    self._mux_audio(raw_path, request.video_path, part_path, cancel_event)
                    final_parts[name] = part_path
                    progress = self.VIDEO_PROGRESS_WEIGHT + (index / total) * (100 - self.VIDEO_PROGRESS_WEIGHT)
                    emit(RenderEvent("progress", progress))

            published = self._publish_group(final_parts, output_dir)
            outputs = tuple(str(path) for path in published)
            emit(RenderEvent("completed", 100.0, "Render completado.", outputs))
            return outputs
        finally:
            if capture is not None:
                capture.release()
            if hardware_writer is not None:
                hardware_writer.abort()
            for writer in writers.values():
                writer.release()
            shutil.rmtree(temporary_dir, ignore_errors=True)

    def _video_toolbox_available(self) -> bool:
        key = str(self.ffmpeg_path)
        if key in self._videotoolbox_support:
            return self._videotoolbox_support[key]
        command = [
            str(self.ffmpeg_path),
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=size=64x64:rate=1",
            "-frames:v",
            "1",
            "-c:v",
            "h264_videotoolbox",
            "-f",
            "null",
            "-",
        ]
        try:
            result = subprocess.run(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
            available = result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            available = False
        if available:
            self._videotoolbox_support[key] = True
        else:
            self._videotoolbox_support.pop(key, None)
        return available

    def _hardware_encode_command(
        self,
        source: str,
        destination: Path,
        output_size: Tuple[int, int],
        fps: float,
    ) -> List[str]:
        width, height = output_size
        bitrate = max(4_000_000, min(40_000_000, int(width * height * fps * 0.20)))
        return [
            str(self.ffmpeg_path),
            "-y",
            "-loglevel",
            "error",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s:v",
            "%dx%d" % (width, height),
            "-r",
            "%.6f" % fps,
            "-i",
            "pipe:0",
            "-i",
            source,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0?",
            "-c:v",
            "h264_videotoolbox",
            "-profile:v",
            "high",
            "-b:v",
            str(bitrate),
            "-prio_speed",
            "0",
            "-allow_sw",
            "1",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            "-movflags",
            "+faststart",
            str(destination),
        ]

    def _mux_audio(self, raw_path: Path, source: str, destination: Path, cancel_event) -> None:
        command = [
            str(self.ffmpeg_path),
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(raw_path),
            "-i",
            source,
            "-map",
            "0:v:0",
            "-map",
            "1:a:0?",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(destination),
        ]
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        while process.poll() is None:
            if cancel_event.is_set():
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                raise RenderCancelled("Render cancelado por el usuario.")
            time.sleep(0.05)
        _, stderr = process.communicate()
        if process.returncode:
            detail = stderr.decode("utf-8", errors="replace").strip()
            raise RuntimeError("FFmpeg no pudo integrar el audio: %s" % detail)

    @staticmethod
    def _publish_group(parts: Dict[str, Path], output_dir: Path) -> List[Path]:
        backup_dir = parts[next(iter(parts))].parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        backups: Dict[Path, Path] = {}
        published: List[Path] = []
        try:
            for name in parts:
                destination = output_dir / (name + ".mp4")
                if destination.exists():
                    backup = backup_dir / destination.name
                    os.replace(destination, backup)
                    backups[destination] = backup
            for name, part in parts.items():
                destination = output_dir / (name + ".mp4")
                os.replace(part, destination)
                published.append(destination)
            return published
        except Exception:
            for destination in published:
                try:
                    destination.unlink()
                except FileNotFoundError:
                    pass
            for destination, backup in backups.items():
                if backup.exists():
                    os.replace(backup, destination)
            raise

    @staticmethod
    def _check_cancel(cancel_event) -> None:
        if cancel_event.is_set():
            raise RenderCancelled("Render cancelado por el usuario.")
