import unittest
from unittest.mock import Mock

import numpy as np

from chromatv.geometry import default_vertices, validate_framing_rects
from chromatv.gui import ChromaTVApp


class GuiBehaviorTests(unittest.TestCase):
    def test_master_effect_change_restarts_running_preview(self):
        app = object.__new__(ChromaTVApp)
        app.master_preview_running = True
        app._start_master_preview = Mock()
        app._refresh_preview = Mock()

        app._master_effect_changed()

        app._start_master_preview.assert_called_once_with()
        app._refresh_preview.assert_not_called()

    def test_master_effect_change_refreshes_idle_canvas(self):
        app = object.__new__(ChromaTVApp)
        app.master_preview_running = False
        app._start_master_preview = Mock()
        app._refresh_preview = Mock()

        app._master_effect_changed()

        app._refresh_preview.assert_called_once_with()
        app._start_master_preview.assert_not_called()

    def test_normalize_framing_repairs_background_aspect_rect(self):
        app = object.__new__(ChromaTVApp)
        app.background = np.zeros((1536, 2816, 3), dtype=np.uint8)
        app.vertices = default_vertices((2816, 1536), 1)
        app._output_size = Mock(return_value=(1920, 1080))
        background_aspect_rect = ((100.0, 100.0, 1200.0, 700.0),)

        result = app._normalize_framing_rects(background_aspect_rect)

        validate_framing_rects(result, (2816, 1536), 16.0 / 9.0, 1)


if __name__ == "__main__":
    unittest.main()
