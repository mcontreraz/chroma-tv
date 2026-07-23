import unittest

import numpy as np

from chromatv.ken_burns import apply_ken_burns


class KenBurnsTests(unittest.TestCase):
    def test_disabled_returns_same_frame(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        result = apply_ken_burns(frame, 0.5, False, 1.0, 1.1, 42)
        self.assertTrue(np.array_equal(result, frame))

    def test_enabled_preserves_shape(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        result = apply_ken_burns(frame, 0.5, True, 1.0, 1.1, 42)
        self.assertEqual(result.shape, frame.shape)

    def test_zoom_one_returns_same_frame(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        result = apply_ken_burns(frame, 0.5, True, 1.0, 1.0, 42)
        self.assertTrue(np.array_equal(result, frame))

    def test_progress_zero_and_one_differ(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 80:120] = 255
        start = apply_ken_burns(frame, 0.0, True, 1.0, 1.1, 42)
        end = apply_ken_burns(frame, 1.0, True, 1.0, 1.1, 42)
        self.assertEqual(start.shape, end.shape)
        self.assertFalse(np.array_equal(start, end))

    def test_seed_is_reproducible(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        first = apply_ken_burns(frame, 0.5, True, 1.0, 1.1, 42)
        second = apply_ken_burns(frame, 0.5, True, 1.0, 1.1, 42)
        self.assertTrue(np.array_equal(first, second))

    def test_different_seed_produces_different_result(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[20:80, 50:150] = 255
        first = apply_ken_burns(frame, 0.5, True, 1.0, 1.1, 42)
        second = apply_ken_burns(frame, 0.5, True, 1.0, 1.1, 99)
        self.assertFalse(np.array_equal(first, second))

    def test_progress_clamps_outside_range(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        negative = apply_ken_burns(frame, -0.5, True, 1.0, 1.1, 42)
        over = apply_ken_burns(frame, 1.5, True, 1.0, 1.1, 42)
        self.assertEqual(negative.shape, frame.shape)
        self.assertEqual(over.shape, frame.shape)


if __name__ == "__main__":
    unittest.main()
