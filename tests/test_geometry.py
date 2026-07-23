import unittest
from unittest.mock import patch

import cv2
import numpy as np

from chromatv.geometry import (
    FrameCompositor,
    camera_views,
    centered_screen_views,
    compose_frame,
    default_framing_rects,
    default_vertices,
    detect_chroma_screens,
    fit_rect_to_aspect,
    normalize_rect,
    resize_rect_keep_aspect,
    rotate_polygon,
    scale_polygon,
    screen_view_rects,
    translate_polygon,
    translate_rect,
    validate_framing_rects,
    validate_vertices,
)


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.size = (200, 120)
        self.vertices = default_vertices(self.size)

    def test_default_vertices_are_valid(self):
        result = validate_vertices(self.vertices, self.size)
        self.assertEqual(result.shape, (4, 4, 2))

    def test_default_vertices_support_variable_screen_counts(self):
        for count in (1, 2, 3, 6, 12):
            result = validate_vertices(default_vertices(self.size, count), self.size)
            self.assertEqual(result.shape, (count, 4, 2))

    def test_transformations_keep_valid_shape(self):
        moved = translate_polygon(self.vertices, 0, 3, 2, self.size)
        scaled = scale_polygon(moved, 0, 0.9, self.size)
        rotated = rotate_polygon(scaled, 0, 5, self.size)
        validate_vertices(rotated, self.size)

    def test_rejects_out_of_bounds_and_concave_polygon(self):
        invalid = np.asarray(self.vertices).copy()
        invalid[0, 0, 0] = -1
        with self.assertRaises(ValueError):
            validate_vertices(invalid, self.size)
        invalid = np.asarray(self.vertices).copy()
        invalid[0, 2] = invalid[0].mean(axis=0)
        with self.assertRaises(ValueError):
            validate_vertices(invalid, self.size)

    def test_compose_normalizes_odd_background_dimensions(self):
        background = np.zeros((121, 201, 3), dtype=np.uint8)
        frame = np.full((24, 32, 3), 200, dtype=np.uint8)
        composed = compose_frame(background, frame, self.vertices)
        self.assertEqual(composed.shape, (120, 200, 3))
        self.assertTrue(np.any(composed))

    def test_chroma_detection_finds_and_orders_two_screens(self):
        image = np.zeros((120, 320, 3), dtype=np.uint8)
        cv2.fillPoly(image, [np.array([[20, 20], [130, 15], [135, 95], [25, 100]])], (0, 255, 0))
        cv2.fillPoly(image, [np.array([[190, 15], [300, 20], [295, 100], [185, 95]])], (0, 255, 0))
        detected = detect_chroma_screens(image)
        self.assertEqual(len(detected), 2)
        self.assertLess(np.asarray(detected[0])[:, 0].mean(), np.asarray(detected[1])[:, 0].mean())

    def test_centered_views_keep_each_screen_at_frame_center(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[48:53, 28:33] = 255
        frame[48:53, 168:173] = 255
        vertices = (
            ((20, 40), (40, 40), (40, 60), (20, 60)),
            ((160, 40), (180, 40), (180, 60), (160, 60)),
        )
        views = centered_screen_views(frame, vertices, (60, 40))
        self.assertEqual([view.shape for view in views], [(40, 60, 3), (40, 60, 3)])
        self.assertTrue(all(np.all(view[20, 30] == 255) for view in views))

    def test_tight_framing_excludes_a_neighboring_screen(self):
        frame = np.zeros((100, 240, 3), dtype=np.uint8)
        frame[35:65, 35:65] = (0, 255, 0)
        frame[35:65, 175:205] = (0, 0, 255)
        vertices = (
            ((35, 35), (64, 35), (64, 64), (35, 64)),
            ((175, 35), (204, 35), (204, 64), (175, 64)),
        )
        rectangles = screen_view_rects((240, 100), vertices, 2.0, 35)
        self.assertLess(rectangles[0][2], rectangles[1][0])
        views = centered_screen_views(frame, vertices, (120, 60), 35)
        self.assertTrue(np.any(views[0][:, :, 1] > 0))
        self.assertFalse(np.any(views[0][:, :, 2] > 0))

    def test_video_can_render_behind_chroma_reflections(self):
        background = np.zeros((100, 100, 3), dtype=np.uint8)
        background[20:80, 20:80] = (0, 255, 0)
        background[35:40, 35:40] = 255
        video = np.zeros((40, 40, 3), dtype=np.uint8)
        video[:] = (0, 0, 220)
        vertices = (((20, 20), (79, 20), (79, 79), (20, 79)),)
        over = compose_frame(background, video, vertices, preserve_screen_foreground=False)
        behind = compose_frame(background, video, vertices, preserve_screen_foreground=True)
        self.assertTrue(np.all(over[37, 37] == (0, 0, 220)))
        self.assertTrue(np.all(behind[37, 37] == 255))
        self.assertTrue(np.all(behind[60, 60] == (0, 0, 220)))

    def test_prepared_compositor_reuses_static_chroma_and_geometry(self):
        background = np.zeros((120, 200, 3), dtype=np.uint8)
        background[20:100, 20:180] = (0, 255, 0)
        vertices = default_vertices((200, 120))
        frame = np.full((24, 32, 3), (20, 40, 200), dtype=np.uint8)
        real_cvt_color = cv2.cvtColor
        real_transform = cv2.getPerspectiveTransform

        with patch("chromatv.geometry.cv2.cvtColor", wraps=real_cvt_color) as convert:
            compositor = FrameCompositor(
                background, vertices, preserve_screen_foreground=True
            )
            self.assertEqual(convert.call_count, 1)
            with patch(
                "chromatv.geometry.cv2.getPerspectiveTransform", wraps=real_transform
            ) as transform:
                first = compositor.compose(frame)
                second = compositor.compose(frame)
                self.assertEqual(transform.call_count, len(vertices))

        np.testing.assert_array_equal(first, second)
        self.assertEqual(convert.call_count, 1)


class FramingRectTests(unittest.TestCase):
    size = (400, 200)
    aspect = 2.0

    def test_validate_rejects_wrong_count_and_out_of_bounds(self):
        rects = default_framing_rects(self.size, default_vertices(self.size, 2), self.aspect, 35)
        with self.assertRaises(ValueError):
            validate_framing_rects(rects, self.size, self.aspect, 3)
        bad = list(rects)
        bad = [list(r) for r in bad]
        bad[0][2] = 99999
        with self.assertRaises(ValueError):
            validate_framing_rects(bad, self.size, self.aspect, 2)

    def test_validate_rejects_wrong_aspect(self):
        rects = ((10.0, 10.0, 110.0, 110.0), (120.0, 10.0, 220.0, 110.0))
        with self.assertRaises(ValueError):
            validate_framing_rects(rects, self.size, self.aspect, 2)

    def test_fit_rect_to_aspect_preserves_center_and_validates(self):
        rect = (20.0, 30.0, 240.0, 150.0)
        fitted = fit_rect_to_aspect(rect, self.size, 16.0 / 9.0)

        self.assertAlmostEqual((fitted[0] + fitted[2]) / 2.0, 130.0)
        self.assertAlmostEqual((fitted[1] + fitted[3]) / 2.0, 90.0)
        validate_framing_rects((fitted,), self.size, 16.0 / 9.0, 1)

    def test_fit_rect_to_aspect_clamps_near_image_edge(self):
        fitted = fit_rect_to_aspect((300.0, 150.0, 390.0, 195.0), self.size, 1.0)

        self.assertGreaterEqual(fitted[0], 0)
        self.assertGreaterEqual(fitted[1], 0)
        self.assertLessEqual(fitted[2], self.size[0])
        self.assertLessEqual(fitted[3], self.size[1])
        validate_framing_rects((fitted,), self.size, 1.0, 1)

    def test_default_rects_match_aspect_and_bounds(self):
        rects = default_framing_rects(self.size, default_vertices(self.size, 2), self.aspect, 35)
        validate_framing_rects(rects, self.size, self.aspect, 2)
        for x0, y0, x1, y1 in rects:
            self.assertAlmostEqual((x1 - x0) / (y1 - y0), self.aspect, delta=0.05)
            self.assertGreaterEqual(x0, 0)
            self.assertGreaterEqual(y0, 0)
            self.assertLessEqual(x1, self.size[0])
            self.assertLessEqual(y1, self.size[1])

    def test_resize_keeps_aspect_and_stays_in_bounds(self):
        rect = (10.0, 10.0, 110.0, 60.0)  # aspect 2.0
        # Drag BR corner outward; result keeps aspect 2.0 and stays in-bounds.
        result = resize_rect_keep_aspect(rect, 2, (500, 500), self.size, self.aspect)
        x0, y0, x1, y1 = normalize_rect(result)
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), self.aspect, places=2)
        self.assertLessEqual(x1, self.size[0])
        self.assertLessEqual(y1, self.size[1])
        # The opposite corner (TL) stays fixed.
        self.assertEqual((x0, y0), (10.0, 10.0))

    def test_resize_shrinks_to_min_side_when_collapsing(self):
        rect = (10.0, 10.0, 110.0, 60.0)
        result = resize_rect_keep_aspect(rect, 2, (11.0, 11.0), self.size, self.aspect)
        x0, y0, x1, y1 = normalize_rect(result)
        self.assertGreaterEqual(x1 - x0, 2.0)
        self.assertGreaterEqual(y1 - y0, 2.0)

    def test_translate_clamps_to_image_bounds(self):
        rect = (10.0, 10.0, 110.0, 60.0)
        moved = translate_rect(rect, 5000, 5000, self.size)
        x0, y0, x1, y1 = normalize_rect(moved)
        self.assertLessEqual(x1, self.size[0])
        self.assertLessEqual(y1, self.size[1])
        self.assertEqual((x1 - x0, y1 - y0), (100.0, 50.0))

    def test_camera_views_crop_and_resize(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 20:40] = (255, 0, 0)  # red marker inside left rect
        frame[40:60, 160:180] = (0, 0, 200)  # blue marker inside right rect
        rects = ((10.0, 35.0, 70.0, 65.0), (130.0, 35.0, 190.0, 65.0))
        views = camera_views(frame, rects, (60, 30))
        self.assertEqual([v.shape for v in views], [(30, 60, 3), (30, 60, 3)])
        self.assertTrue(np.any(views[0][:, :, 0] == 255))
        self.assertFalse(np.any(views[0][:, :, 2] == 200))
        self.assertTrue(np.any(views[1][:, :, 2] == 200))
        self.assertFalse(np.any(views[1][:, :, 0] == 255))

    def test_camera_views_allow_upscaling(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        frame[40:60, 20:40] = (255, 0, 0)
        rects = ((10.0, 35.0, 70.0, 65.0),)
        views = camera_views(frame, rects, (400, 200))
        self.assertEqual([v.shape for v in views], [(200, 400, 3)])

    def test_camera_views_only_resizes_requested_indices(self):
        frame = np.zeros((100, 200, 3), dtype=np.uint8)
        rects = ((0.0, 0.0, 100.0, 100.0), (100.0, 0.0, 200.0, 100.0))
        real_resize = cv2.resize
        with patch("chromatv.geometry.cv2.resize", wraps=real_resize) as resize:
            views = camera_views(frame, rects, (60, 30), indices=(1,))

        self.assertIsNone(views[0])
        self.assertEqual(views[1].shape, (30, 60, 3))
        self.assertEqual(resize.call_count, 1)

    def test_resize_by_bottom_edge_keeps_aspect_and_top(self):
        from chromatv.geometry import resize_rect_by_bottom_edge
        rect = (40.0, 40.0, 80.0, 80.0)
        result = resize_rect_by_bottom_edge(rect, (60.0, 120.0), (200, 200), 1.0)
        x0, y0, x1, y1 = normalize_rect(result)
        self.assertAlmostEqual(y0, 40.0, places=1)
        self.assertAlmostEqual((x1 - x0) / (y1 - y0), 1.0, places=1)
        self.assertGreater(y1 - y0, 40.0)
        self.assertLessEqual(x1, 200)
        self.assertLessEqual(y1, 200)

    def test_resize_by_bottom_edge_clamps_to_image_bottom(self):
        from chromatv.geometry import resize_rect_by_bottom_edge
        rect = (50.0, 180.0, 90.0, 190.0)
        result = resize_rect_by_bottom_edge(rect, (70.0, 500.0), (200, 200), 1.0)
        x0, y0, x1, y1 = normalize_rect(result)
        self.assertLessEqual(y1, 200)
        self.assertLessEqual(x1, 200)


if __name__ == "__main__":
    unittest.main()
