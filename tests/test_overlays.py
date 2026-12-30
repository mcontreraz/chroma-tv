import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

import cv2
import numpy as np

from chromatv.models import (
    LogoOverlay,
    MarqueeOverlay,
    MasterEditSettings,
    OverlaySettings,
    TextOverlay,
)
from chromatv.overlays import OverlayCompositor, compose_overlays
from chromatv.persistence import SettingsStore
from chromatv.renderer import MasterDirector, compose_master_output


class OverlayTests(unittest.TestCase):
    def test_empty_overlay_does_not_modify_frame(self):
        frame = np.full((100, 200, 3), 128, dtype=np.uint8)
        result = compose_overlays(frame, OverlaySettings(), frame_index=0, fps=30.0)
        np.testing.assert_array_equal(result, frame)

    def test_text_overlay_renders_pixels(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        overlay = TextOverlay(text="Hello", anchor="BL", font_scale=1.0)
        settings = OverlaySettings(text_items=(overlay,))
        result = compose_overlays(frame.copy(), settings, frame_index=0, fps=30.0)
        self.assertFalse(np.array_equal(result, frame))
        self.assertGreater(int(result.sum()), 0)

    def test_text_timing_skips_before_start(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        overlay = TextOverlay(text="Late", start_seconds=5.0, end_seconds=10.0)
        settings = OverlaySettings(text_items=(overlay,))
        before = compose_overlays(frame.copy(), settings, frame_index=0, fps=30.0)
        np.testing.assert_array_equal(before, frame)
        within = compose_overlays(frame.copy(), settings, frame_index=150, fps=30.0)
        self.assertFalse(np.array_equal(within, frame))

    def test_text_timing_skips_after_end(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        overlay = TextOverlay(text="Gone", start_seconds=0, end_seconds=3.0)
        settings = OverlaySettings(text_items=(overlay,))
        after = compose_overlays(frame.copy(), settings, frame_index=150, fps=30.0)
        np.testing.assert_array_equal(after, frame)

    def test_logo_overlay_with_alpha_png(self):
        with tempfile.TemporaryDirectory() as directory:
            logo_path = os.path.join(directory, "logo.png")
            logo_img = np.zeros((40, 40, 4), dtype=np.uint8)
            logo_img[:, :, 1] = 255
            logo_img[:, :, 3] = 200
            cv2.imwrite(logo_path, logo_img)
            overlay = LogoOverlay(path=logo_path, opacity=1.0, padding=0, scale_percent=100)
            settings = OverlaySettings(logo=overlay)
            frame = np.zeros((100, 100, 3), dtype=np.uint8)
            result = compose_overlays(frame.copy(), settings, frame_index=0, fps=30.0)
            self.assertFalse(np.array_equal(result, frame))
            self.assertGreater(int(result[:, :, 1].sum()), 0)

    def test_overlay_compositor_decodes_and_resizes_assets_once(self):
        with tempfile.TemporaryDirectory() as directory:
            logo_path = os.path.join(directory, "logo.png")
            marquee_path = os.path.join(directory, "marquee.png")
            asset = np.zeros((20, 30, 4), dtype=np.uint8)
            asset[:, :, 1] = 255
            asset[:, :, 3] = 180
            cv2.imwrite(logo_path, asset)
            cv2.imwrite(marquee_path, asset)
            settings = OverlaySettings(
                logo=LogoOverlay(path=logo_path, scale_percent=50),
                marquee=MarqueeOverlay(path=marquee_path),
            )
            real_imread = cv2.imread
            real_resize = cv2.resize

            with patch("chromatv.overlays.cv2.imread", wraps=real_imread) as imread:
                with patch("chromatv.overlays.cv2.resize", wraps=real_resize) as resize:
                    compositor = OverlayCompositor(settings)
                    first = compositor.compose(
                        np.zeros((100, 200, 3), dtype=np.uint8), 0, 30.0
                    )
                    second = compositor.compose(
                        np.zeros((100, 200, 3), dtype=np.uint8), 1, 30.0
                    )

            self.assertEqual(imread.call_count, 2)
            self.assertEqual(resize.call_count, 2)
            np.testing.assert_array_equal(first, second)

    def test_alpha_logo_larger_than_frame_is_clipped_on_all_sides(self):
        with tempfile.TemporaryDirectory() as directory:
            logo_path = os.path.join(directory, "large-logo.png")
            logo_img = np.zeros((849, 907, 4), dtype=np.uint8)
            logo_img[:, :, 2] = 255
            logo_img[:, :, 3] = 128
            cv2.imwrite(logo_path, logo_img)
            overlay = LogoOverlay(
                path=logo_path,
                anchor="BR",
                opacity=1.0,
                padding=0,
                scale_percent=100,
            )
            settings = OverlaySettings(logo=overlay)
            frame = np.zeros((81, 907, 3), dtype=np.uint8)

            result = compose_overlays(frame.copy(), settings, frame_index=0, fps=30.0)

            self.assertEqual(result.shape, frame.shape)
            self.assertTrue(np.all(result[:, :, 2] == 128))

    def test_transparent_png_marquee_is_freely_stretched_and_positioned(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "marquee.png")
            image = np.zeros((10, 20, 4), dtype=np.uint8)
            image[:, :, 1] = 255
            image[:, :, 3] = 255
            cv2.imwrite(path, image)
            settings = OverlaySettings(
                marquee=MarqueeOverlay(path=path, x=0.25, y=0.2, width=0.5, height=0.6)
            )
            frame = np.zeros((100, 200, 3), dtype=np.uint8)

            result = compose_overlays(frame, settings, frame_index=0, fps=30.0)

            self.assertTrue(np.all(result[20:80, 50:150, 1] == 255))
            self.assertEqual(int(result[:20].sum()), 0)
            self.assertEqual(int(result[:, :50].sum()), 0)

    def test_marquee_rejects_non_png_and_png_without_alpha(self):
        with self.assertRaises(ValueError):
            MarqueeOverlay(path="marquee.jpg").validate()
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "opaque.png")
            cv2.imwrite(path, np.zeros((10, 10, 3), dtype=np.uint8))
            settings = OverlaySettings(marquee=MarqueeOverlay(path=path))
            with self.assertRaisesRegex(ValueError, "alpha/transparency"):
                compose_overlays(
                    np.zeros((20, 20, 3), dtype=np.uint8), settings, frame_index=0, fps=30.0
                )

    def test_marquee_position_is_fixed_when_director_zoom_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "marquee.png")
            image = np.zeros((8, 8, 4), dtype=np.uint8)
            image[:, :, 2] = 255
            image[:, :, 3] = 255
            cv2.imwrite(path, image)
            overlay = OverlaySettings(
                marquee=MarqueeOverlay(path=path, x=0.1, y=0.2, width=0.3, height=0.25)
            )
            settings = MasterEditSettings(
                interval_seconds=10.0, zoom_enabled=True, zoom_percent=20.0
            )
            director = MasterDirector(settings, fps=30.0, screen_count=1)
            gradient = np.indices((100, 200))[1].astype(np.uint8)
            view = np.dstack((gradient, gradient, gradient))

            early = compose_overlays(director.render([view], 0), overlay, 0, 30.0)
            late = compose_overlays(director.render([view], 240), overlay, 240, 30.0)

            np.testing.assert_array_equal(early[20:45, 20:80], late[20:45, 20:80])
            self.assertTrue(np.all(early[20:45, 20:80, 2] == 255))
            self.assertFalse(np.array_equal(early[50:, 80:], late[50:, 80:]))

    def test_marquee_position_is_fixed_when_ken_burns_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "marquee.png")
            image = np.zeros((8, 8, 4), dtype=np.uint8)
            image[:, :, 2] = 255
            image[:, :, 3] = 255
            cv2.imwrite(path, image)
            settings = MasterEditSettings(
                ken_burns_enabled=True,
                ken_burns_zoom_start=1.0,
                ken_burns_zoom_end=1.2,
                overlays=OverlaySettings(
                    marquee=MarqueeOverlay(
                        path=path, x=0.1, y=0.2, width=0.3, height=0.25
                    )
                ),
            )
            gradient = np.indices((100, 200))[1].astype(np.uint8)
            frame = np.dstack((gradient, gradient, gradient))

            # Ken Burns is now applied per-view inside MasterDirector.render()
            # before compose_master_output, so simulate it here.
            from chromatv.ken_burns import apply_ken_burns
            early_frame = apply_ken_burns(frame, 0.0, True, 1.0, 1.2, 42)
            late_frame = apply_ken_burns(frame, 0.9, True, 1.0, 1.2, 42)

            early = compose_master_output(early_frame, settings, 0, 30.0)
            late = compose_master_output(late_frame, settings, 9, 30.0)

            np.testing.assert_array_equal(early[20:45, 20:80], late[20:45, 20:80])
            self.assertTrue(np.all(early[20:45, 20:80, 2] == 255))
            self.assertFalse(np.array_equal(early[50:, 80:], late[50:, 80:]))

    def test_text_validation_rejects_bad_anchor(self):
        with self.assertRaises(ValueError):
            TextOverlay(anchor="XX").validate()

    def test_logo_validation_rejects_negative_padding(self):
        with self.assertRaises(ValueError):
            LogoOverlay(path="/tmp/x.png", padding=-1).validate()

    def test_overlay_settings_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            from chromatv.models import MasterEditSettings
            store = SettingsStore(Path(directory) / "settings.json")
            settings = MasterEditSettings(
                overlays=OverlaySettings(
                    text_items=(TextOverlay(text="Hola", anchor="BR", font_scale=1.5),),
                    logo=LogoOverlay(path="/tmp/logo.png", scale_percent=75.0, opacity=0.8),
                    marquee=MarqueeOverlay(
                        path="/tmp/marquee.png", x=0.1, y=0.2, width=0.7, height=0.6
                    ),
                ),
            )
            store.save(settings)
            loaded = store.load()
            self.assertEqual(len(loaded.overlays.text_items), 1)
            self.assertEqual(loaded.overlays.text_items[0].text, "Hola")
            self.assertEqual(loaded.overlays.text_items[0].anchor, "BR")
            self.assertAlmostEqual(loaded.overlays.text_items[0].font_scale, 1.5)
            self.assertIsNotNone(loaded.overlays.logo)
            self.assertEqual(loaded.overlays.logo.path, "/tmp/logo.png")
            self.assertAlmostEqual(loaded.overlays.logo.opacity, 0.8)
            self.assertAlmostEqual(loaded.overlays.logo.scale_percent, 75.0)
            self.assertEqual(loaded.overlays.marquee.path, "/tmp/marquee.png")
            self.assertAlmostEqual(loaded.overlays.marquee.width, 0.7)

    def test_v5_settings_load_with_empty_overlays_default(self):
        import json as _json
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            legacy = {
                "version": 5,
                "mode": "sequential",
                "interval_seconds": 5.0,
                "custom_sequence": [1, 2, 3, 4],
                "seed": 42,
                "transition": "cut",
                "transition_seconds": 0.5,
                "zoom_enabled": False,
                "zoom_percent": 8.0,
                "video_behind_screen": True,
                "framing_padding_percent": 35.0,
                "random_transitions": False,
                "random_transition_pool": ["crossfade"],
            }
            with path.open("w", encoding="utf-8") as handle:
                _json.dump(legacy, handle)
            loaded = SettingsStore(path).load()
            self.assertEqual(loaded.overlays.text_items, ())
            self.assertIsNone(loaded.overlays.logo)


if __name__ == "__main__":
    unittest.main()
