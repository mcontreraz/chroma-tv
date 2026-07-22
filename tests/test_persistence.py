import json
import tempfile
import unittest
from pathlib import Path

from chromatv.geometry import default_vertices
from chromatv.models import MasterEditSettings
from chromatv.persistence import CalibrationStore, SettingsStore


class PersistenceTests(unittest.TestCase):
    def test_profile_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            store = CalibrationStore(path)
            profile = store.new_profile(
                "Principal", "bg.png", (200, 120), default_vertices((200, 120), 2)
            )
            store.save([profile], profile.id)
            profiles, active, migrated = store.load()
            self.assertFalse(migrated)
            self.assertEqual(active, profile.id)
            self.assertEqual(profiles[0], profile)
            self.assertEqual(len(profiles[0].vertices), 2)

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
                self.assertEqual(json.load(handle)["version"], 1)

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


if __name__ == "__main__":
    unittest.main()
