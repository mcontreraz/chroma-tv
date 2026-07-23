import unittest

import numpy as np

from chromatv.crt_effects import apply_crt_effects


class CrtEffectsTests(unittest.TestCase):
    def test_no_effects_returns_same_frame(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        result = apply_crt_effects(
            frame,
            scanlines_enabled=False,
            scanlines_intensity=0.3,
            glow_enabled=False,
            glow_intensity=0.3,
            curvature_enabled=False,
            curvature_amount=0.05,
        )
        self.assertTrue(np.array_equal(result, frame))

    def test_scanlines_changes_frame(self):
        frame = np.full((100, 200, 3), 128, dtype=np.uint8)
        result = apply_crt_effects(
            frame,
            scanlines_enabled=True,
            scanlines_intensity=0.5,
            glow_enabled=False,
            glow_intensity=0.0,
            curvature_enabled=False,
            curvature_amount=0.0,
        )
        self.assertEqual(result.shape, frame.shape)
        self.assertFalse(np.array_equal(result, frame))

    def test_glow_changes_frame(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        result = apply_crt_effects(
            frame,
            scanlines_enabled=False,
            scanlines_intensity=0.0,
            glow_enabled=True,
            glow_intensity=0.5,
            curvature_enabled=False,
            curvature_amount=0.0,
        )
        self.assertEqual(result.shape, frame.shape)
        self.assertFalse(np.array_equal(result, frame))

    def test_curvature_changes_frame(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        result = apply_crt_effects(
            frame,
            scanlines_enabled=False,
            scanlines_intensity=0.0,
            glow_enabled=False,
            glow_intensity=0.0,
            curvature_enabled=True,
            curvature_amount=0.05,
        )
        self.assertEqual(result.shape, frame.shape)
        self.assertFalse(np.array_equal(result, frame))

    def test_shape_is_preserved(self):
        frame = np.full((60, 80, 3), 100, dtype=np.uint8)
        result = apply_crt_effects(
            frame,
            scanlines_enabled=True,
            scanlines_intensity=0.5,
            glow_enabled=True,
            glow_intensity=0.5,
            curvature_enabled=True,
            curvature_amount=0.05,
        )
        self.assertEqual(result.shape, frame.shape)


if __name__ == "__main__":
    unittest.main()
