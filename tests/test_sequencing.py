import unittest

import numpy as np

from chromatv.models import MasterEditSettings
from chromatv.renderer import (
    MasterDirector,
    MasterSequence,
    allocate_batch_destinations,
    output_filename,
    sanitize_stem,
)


class SequencingTests(unittest.TestCase):
    def test_sequential_and_custom_repeat(self):
        sequential = MasterSequence(MasterEditSettings(mode="sequential", interval_seconds=1))
        self.assertEqual([sequential.camera_for_shot(i) + 1 for i in range(6)], [1, 2, 3, 4, 1, 2])
        custom = MasterSequence(
            MasterEditSettings(mode="custom", interval_seconds=1, custom_sequence=(1, 3, 4))
        )
        self.assertEqual([custom.camera_for_shot(i) + 1 for i in range(5)], [1, 3, 4, 1, 3])

    def test_random_is_reproducible_without_adjacent_repeats(self):
        settings = MasterEditSettings(mode="random", interval_seconds=1, seed=77)
        first = [MasterSequence(settings).camera_for_shot(0)]
        a = MasterSequence(settings)
        b = MasterSequence(settings)
        values_a = [a.camera_for_shot(i) for i in range(100)]
        values_b = [b.camera_for_shot(i) for i in range(100)]
        self.assertEqual(values_a, values_b)
        self.assertTrue(all(left != right for left, right in zip(values_a, values_a[1:])))

    def test_interval_uses_source_fps(self):
        sequence = MasterSequence(MasterEditSettings(mode="sequential", interval_seconds=2.0))
        self.assertEqual(sequence.camera_for_frame(49, 25), 0)
        self.assertEqual(sequence.camera_for_frame(50, 25), 1)

    def test_sequence_supports_variable_screen_counts(self):
        two = MasterSequence(MasterEditSettings(mode="sequential"), screen_count=2)
        self.assertEqual([two.camera_for_shot(i) for i in range(5)], [0, 1, 0, 1, 0])
        one = MasterSequence(MasterEditSettings(mode="random"), screen_count=1)
        self.assertEqual([one.camera_for_shot(i) for i in range(4)], [0, 0, 0, 0])
        with self.assertRaises(ValueError):
            MasterSequence(
                MasterEditSettings(mode="custom", custom_sequence=(1, 3)), screen_count=2
            )

    def test_batch_destinations_are_sanitized_and_unique(self):
        paths = ["/one/My Video.mp4", "/two/My Video.mov", "/x/á?.mp4"]
        values = allocate_batch_destinations(paths, "/out")
        self.assertTrue(values[0].endswith("My_Video"))
        self.assertTrue(values[1].endswith("My_Video_2"))
        self.assertNotIn("?", sanitize_stem(paths[2]))
        self.assertEqual(output_filename(paths[0]), "My_Video.mp4")

    def test_crossfade_and_fade_black_use_shot_boundary(self):
        views = tuple(np.full((8, 8, 3), value, dtype=np.uint8) for value in (20, 100, 180, 240))
        crossfade = MasterDirector(
            MasterEditSettings(
                mode="sequential", interval_seconds=1, transition="crossfade", transition_seconds=0.5
            ),
            fps=10,
        )
        self.assertEqual(int(crossfade.render(views, 10).mean()), 20)
        self.assertEqual(int(crossfade.render(views, 14).mean()), 100)
        fade = MasterDirector(
            MasterEditSettings(
                mode="sequential", interval_seconds=1, transition="fade_black", transition_seconds=0.5
            ),
            fps=10,
        )
        self.assertEqual(int(fade.render(views, 12).max()), 0)

    def test_director_requests_only_views_needed_for_frame(self):
        cut = MasterDirector(
            MasterEditSettings(interval_seconds=1, transition="cut"), fps=10
        )
        self.assertEqual(cut.cameras_for_frame(10), (1,))

        crossfade = MasterDirector(
            MasterEditSettings(
                interval_seconds=1,
                transition="crossfade",
                transition_seconds=0.5,
            ),
            fps=10,
        )
        self.assertEqual(crossfade.cameras_for_frame(10), (0, 1))
        self.assertEqual(crossfade.cameras_for_frame(15), (1,))

    def test_progressive_zoom_changes_the_selected_frame(self):
        gradient = np.tile(np.arange(20, dtype=np.uint8), (20, 1))
        gradient = np.dstack((gradient, gradient, gradient))
        views = (gradient,) * 4
        director = MasterDirector(
            MasterEditSettings(interval_seconds=1, zoom_enabled=True, zoom_percent=20), fps=10
        )
        self.assertFalse(np.array_equal(director.render(views, 0), director.render(views, 9)))

    def test_additional_transitions_reach_the_incoming_camera(self):
        views = tuple(np.full((20, 30, 3), value, dtype=np.uint8) for value in (10, 90))
        for transition in ("wipe", "slide", "zoom_cross", "blur_cross"):
            director = MasterDirector(
                MasterEditSettings(
                    mode="sequential",
                    interval_seconds=1,
                    transition=transition,
                    transition_seconds=0.5,
                ),
                fps=10,
                screen_count=2,
            )
            self.assertEqual(int(director.render(views, 10).mean()), 10)
            self.assertLess(abs(int(director.render(views, 14).mean()) - 90), 2)

    def test_random_transitions_are_reproducible_and_from_pool(self):
        pool = ("crossfade", "wipe", "blur_cross")
        settings = MasterEditSettings(
            mode="sequential",
            interval_seconds=1,
            seed=31337,
            random_transitions=True,
            random_transition_pool=pool,
        )
        first = MasterDirector(settings, fps=10)
        again = MasterDirector(settings, fps=10)
        shots = 50
        seq_a = [first.transition_for_shot(i) for i in range(shots)]
        seq_b = [again.transition_for_shot(i) for i in range(shots)]
        self.assertEqual(seq_a, seq_b)
        self.assertTrue(set(seq_a).issubset(set(pool)))
        self.assertGreater(len(set(seq_a)), 1, "El sorteo nunca vario la transicion.")

    def test_random_transition_cut_only_pool_disables_transitions(self):
        settings = MasterEditSettings(
            mode="sequential",
            interval_seconds=1,
            seed=1,
            random_transitions=True,
            random_transition_pool=("cut",),
        )
        director = MasterDirector(settings, fps=10)
        self.assertEqual(director.transition_frames, 0)
        for shot in range(5):
            self.assertEqual(director.transition_for_shot(shot), "cut")

    def test_random_transitions_validates_pool(self):
        with self.assertRaises(ValueError):
            MasterEditSettings(
                random_transitions=True,
                random_transition_pool=(),
            ).validate()
        with self.assertRaises(ValueError):
            MasterEditSettings(
                random_transitions=True,
                random_transition_pool=("not_a_transition",),
            ).validate()
        with self.assertRaises(ValueError):
            MasterEditSettings(
                interval_seconds=1,
                transition_seconds=2,
                random_transitions=True,
                random_transition_pool=("crossfade",),
            ).validate()


if __name__ == "__main__":
    unittest.main()
