import json
import tempfile
import unittest
from pathlib import Path

from chromatv.geometry import default_vertices
from chromatv.models import (
    LogoOverlay,
    MarqueeOverlay,
    MasterEditSettings,
    OverlaySettings,
    TextOverlay,
)
from chromatv.persistence import CalibrationStore, SettingsStore


class PersistenceTests(unittest.TestCase):
    def test_profile_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            store = CalibrationStore(path)
            profile = store.new_profile(
                "Principal",
                "bg.png",
                (200, 120),
                default_vertices((200, 120), 2),
                background_path="/media/backgrounds/bg.png",
                overlays=OverlaySettings(
                    text_items=(TextOverlay(text="Suscríbete"),),
                    logo=LogoOverlay(path="/media/branding/logo.png"),
                    marquee=MarqueeOverlay(
                        path="/media/branding/marquee.png",
                        x=0.1,
                        y=0.15,
                        width=0.8,
                        height=0.7,
                    ),
                ),
            )
            store.save([profile], profile.id)
            profiles, active, migrated = store.load()
            self.assertFalse(migrated)
            self.assertEqual(active, profile.id)
            self.assertEqual(profiles[0], profile)
            self.assertEqual(len(profiles[0].vertices), 2)
            self.assertEqual(profiles[0].background_path, "/media/backgrounds/bg.png")
            self.assertEqual(profiles[0].overlays.text_items[0].text, "Suscríbete")
            self.assertEqual(profiles[0].overlays.logo.path, "/media/branding/logo.png")
            self.assertEqual(
                profiles[0].overlays.marquee.path, "/media/branding/marquee.png"
            )
            with path.open("r", encoding="utf-8") as handle:
                saved_profile = json.load(handle)["profiles"][0]
            self.assertNotIn("video_path", saved_profile)
            self.assertNotIn("output_dir", saved_profile)

    def test_duplicate_names_are_rejected_case_insensitively(self):
        with tempfile.TemporaryDirectory() as directory:
            store = CalibrationStore(Path(directory) / "profiles.json")
            first = store.new_profile("Principal", "bg.png", (200, 120), default_vertices((200, 120)))
            second = store.new_profile("principal", "bg.png", (200, 120), default_vertices((200, 120)))
            with self.assertRaises(ValueError):
                store.save([first, second], first.id)

    def test_legacy_array_is_migrated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            with path.open("w", encoding="utf-8") as handle:
                json.dump(default_vertices((200, 120)), handle)
            profiles, active, migrated = CalibrationStore(path).load((200, 120))
            self.assertTrue(migrated)
            self.assertEqual(profiles[0].name, "Predeterminada")
            self.assertEqual(active, profiles[0].id)
            with path.open("r", encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["version"], 3)

    def test_v1_profile_is_migrated_with_empty_path_and_overlays(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            profile = CalibrationStore.new_profile(
                "Anterior", "bg.png", (200, 120), default_vertices((200, 120))
            )
            payload = {
                "version": 1,
                "active_profile": profile.id,
                "profiles": [{
                    "id": profile.id,
                    "name": profile.name,
                    "background_name": profile.background_name,
                    "background_size": list(profile.background_size),
                    "vertices": profile.vertices,
                    "framing_rects": profile.framing_rects,
                }],
            }
            with path.open("w", encoding="utf-8") as handle:
                json.dump(payload, handle)

            profiles, _active, migrated = CalibrationStore(path).load()

            self.assertTrue(migrated)
            self.assertEqual(profiles[0].background_path, "")
            self.assertTrue(profiles[0].overlays.is_empty)
            with path.open("r", encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["version"], 3)

    def test_settings_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            expected = MasterEditSettings(
                mode="random",
                interval_seconds=2.5,
                custom_sequence=(1, 4),
                seed=91,
                transition="crossfade",
                transition_seconds=0.4,
                zoom_enabled=True,
                zoom_percent=12,
            )
            store.save(expected)
            self.assertEqual(store.load(), expected)

    def test_settings_round_trip_random_transitions(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            expected = MasterEditSettings(
                mode="sequential",
                interval_seconds=2,
                transition="cut",
                transition_seconds=0.5,
                random_transitions=True,
                random_transition_pool=("wipe", "slide", "cut"),
            )
            store.save(expected)
            self.assertEqual(store.load(), expected)

    def test_settings_v4_loads_with_random_defaults(self):
        import json as _json
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            legacy = {
                "version": 4,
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
            }
            with path.open("w", encoding="utf-8") as handle:
                _json.dump(legacy, handle)
            settings = SettingsStore(path).load()
            self.assertFalse(settings.random_transitions)
            self.assertEqual(
                settings.random_transition_pool,
                MasterEditSettings().random_transition_pool,
            )

    def test_settings_output_size_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            expected = MasterEditSettings(output_size=(1280, 720))
            store.save(expected)
            loaded = store.load()
            self.assertEqual(loaded.output_size, (1280, 720))

    def test_settings_ken_burns_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            expected = MasterEditSettings(
                ken_burns_enabled=True,
                ken_burns_zoom_start=1.0,
                ken_burns_zoom_end=1.08,
                ken_burns_seed=7,
            )
            store.save(expected)
            loaded = store.load()
            self.assertTrue(loaded.ken_burns_enabled)
            self.assertEqual(loaded.ken_burns_zoom_start, 1.0)
            self.assertEqual(loaded.ken_burns_zoom_end, 1.08)
            self.assertEqual(loaded.ken_burns_seed, 7)

    def test_settings_crt_effects_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            expected = MasterEditSettings(
                crt_scanlines_enabled=True,
                crt_scanlines_intensity=0.5,
                crt_glow_enabled=True,
                crt_glow_intensity=0.4,
                crt_curvature_enabled=True,
                crt_curvature_amount=0.08,
            )
            store.save(expected)
            loaded = store.load()
            self.assertTrue(loaded.crt_scanlines_enabled)
            self.assertEqual(loaded.crt_scanlines_intensity, 0.5)
            self.assertTrue(loaded.crt_glow_enabled)
            self.assertEqual(loaded.crt_glow_intensity, 0.4)
            self.assertTrue(loaded.crt_curvature_enabled)
            self.assertEqual(loaded.crt_curvature_amount, 0.08)

    def test_settings_fast_render_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            store = SettingsStore(Path(directory) / "settings.json")
            store.save(MasterEditSettings(fast_render_enabled=False))

            loaded = store.load()

            self.assertFalse(loaded.fast_render_enabled)

    def test_settings_legacy_without_output_size_defaults_to_hd(self):
        import json as _json
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            legacy = {
                "version": 7,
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
                "random_transition_pool": ["crossfade", "fade_black", "wipe", "slide", "zoom_cross", "blur_cross"],
                "overlays": {},
            }
            with path.open("w", encoding="utf-8") as handle:
                _json.dump(legacy, handle)
            settings = SettingsStore(path).load()
            self.assertEqual(settings.output_size, MasterEditSettings().output_size)


if __name__ == "__main__":
    unittest.main()
