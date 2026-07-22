import json
import shutil
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

import cv2
import numpy as np

from chromatv.geometry import default_vertices
from chromatv.models import MasterEditSettings, RenderRequest
from chromatv.renderer import RenderCancelled, Renderer


@unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required")
class RendererTests(unittest.TestCase):
    def _fixture(self, directory):
        root = Path(directory)
        background_path = root / "background.png"
        video_path = root / "input.mp4"
        cv2.imwrite(str(background_path), np.full((96, 128, 3), 25, dtype=np.uint8))
        writer = cv2.VideoWriter(
            str(video_path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (64, 48)
        )
        self.assertTrue(writer.isOpened())
        for index in range(12):
            frame = np.zeros((48, 64, 3), dtype=np.uint8)
            frame[:] = ((index * 17) % 255, 80, 220)
            writer.write(frame)
        writer.release()
        return background_path, video_path

    def test_render_creates_only_master(self):
        with tempfile.TemporaryDirectory() as directory:
            background, video = self._fixture(directory)
            output = Path(directory) / "out"
            request = RenderRequest(
                str(background),
                str(video),
                str(output),
                default_vertices((128, 96)),
                MasterEditSettings(
                    mode="sequential",
                    interval_seconds=0.2,
                    custom_sequence=(1, 2, 3, 4),
                    seed=1,
                    transition="crossfade",
                    transition_seconds=0.1,
                    zoom_enabled=True,
                    zoom_percent=8,
                    output_size=(64, 48),
                ),
            )
            events = []
            outputs = Renderer().run(request, threading.Event(), events.append)
            self.assertEqual(len(outputs), 1)
            self.assertEqual({Path(path).name for path in outputs}, {"input.mp4"})
            for path in outputs:
                capture = cv2.VideoCapture(path)
                self.assertTrue(capture.isOpened())
                self.assertEqual(int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), 64)
                self.assertEqual(int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)), 48)
                self.assertEqual(int(capture.get(cv2.CAP_PROP_FRAME_COUNT)), 12)
                capture.release()
            self.assertEqual(events[-1].kind, "completed")

    def test_default_output_size_is_fixed_independent_of_background(self):
        with tempfile.TemporaryDirectory() as directory:
            background, video = self._fixture(directory)
            output = Path(directory) / "out"
            request = RenderRequest(
                str(background), str(video), str(output), default_vertices((128, 96)),
                MasterEditSettings(),
            )
            outputs = Renderer().run(request, threading.Event(), lambda _event: None)
            capture = cv2.VideoCapture(str(outputs[0]))
            self.assertTrue(capture.isOpened())
            self.assertEqual(int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), 1920)
            self.assertEqual(int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)), 1080)
            capture.release()

    def test_master_only_and_pre_cancel_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            background, video = self._fixture(directory)
            output = Path(directory) / "out"
            request = RenderRequest(
                str(background), str(video), str(output), default_vertices((128, 96)),
                MasterEditSettings(),
            )
            Renderer().run(request, threading.Event(), lambda _event: None)
            self.assertTrue((output / "input.mp4").exists())
            self.assertFalse((output / "cam1.mp4").exists())
            cancel = threading.Event()
            cancel.set()
            with self.assertRaises(RenderCancelled):
                Renderer().run(request, cancel, lambda _event: None)
            self.assertEqual(list(output.glob(".chromatv-*")), [])

    @unittest.skipUnless(shutil.which("ffprobe"), "ffprobe is required")
    def test_source_audio_is_preserved_as_aac(self):
        with tempfile.TemporaryDirectory() as directory:
            background, silent_video = self._fixture(directory)
            source = Path(directory) / "with-audio.mp4"
            subprocess.run(
                [
                    shutil.which("ffmpeg"), "-y", "-loglevel", "error",
                    "-i", str(silent_video),
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                    "-shortest", "-c:v", "copy", "-c:a", "aac", str(source),
                ],
                check=True,
            )
            output = Path(directory) / "out"
            request = RenderRequest(
                str(background), str(source), str(output), default_vertices((128, 96)),
                MasterEditSettings(),
            )
            Renderer().run(request, threading.Event(), lambda _event: None)
            probe = subprocess.run(
                [
                    shutil.which("ffprobe"), "-v", "error", "-show_entries",
                    "stream=codec_type,codec_name", "-of", "json", str(output / "with-audio.mp4"),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            streams = json.loads(probe.stdout)["streams"]
            self.assertIn({"codec_name": "aac", "codec_type": "audio"}, streams)


if __name__ == "__main__":
    unittest.main()
