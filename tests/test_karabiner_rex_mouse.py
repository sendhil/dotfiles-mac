"""Verify the Karabiner configuration for Rex mouse navigation."""

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "karabiner/.config/karabiner/karabiner.json"
MOUSE = {"vendor_id": 1133, "product_id": 50504, "is_pointing_device": True}
REX = {"type": "frontmost_application_if", "bundle_identifiers": [r"^com\.superlogical\.rex$"]}


class RexMouseNavigationTests(unittest.TestCase):
    def test_side_button_sends_back_shortcut_only_in_rex(self):
        self.assert_navigation_shortcut("button4", "open_bracket")

    def test_other_side_button_sends_forward_shortcut_only_in_rex(self):
        self.assert_navigation_shortcut("button5", "close_bracket")

    def assert_navigation_shortcut(self, button, key_code):
        config = json.loads(CONFIG.read_text())
        profiles = {profile["name"]: profile for profile in config["profiles"]}
        for name in ("ExternalKeyboard", "BuiltInKeyboard", "Unified"):
            with self.subTest(profile=name):
                profile = profiles[name]
                matching = [
                    manipulator
                    for rule in profile["complex_modifications"]["rules"]
                    for manipulator in rule["manipulators"]
                    if manipulator.get("from") == {"pointing_button": button}
                    and REX in manipulator.get("conditions", [])
                ]
                self.assertEqual(len(matching), 1, "Rex side-button mapping is missing")
                mapping = matching[0]
                self.assertEqual(mapping["type"], "basic")
                self.assertTrue(
                    any(condition.get("type") == "device_if"
                        and len(condition.get("identifiers", [])) == 1
                        and all(condition["identifiers"][0].get(key) == value
                                for key, value in MOUSE.items())
                        for condition in mapping["conditions"]),
                    "the mapping must target the intended mouse",
                )
                self.assertEqual(len(mapping["to"]), 1)
                self.assertEqual(mapping["to"][0]["key_code"], key_code)
                self.assertEqual(set(mapping["to"][0]["modifiers"]), {"left_command", "left_option"})
                self.assertTrue(
                    any(all(device.get("identifiers", {}).get(key) == value
                            for key, value in MOUSE.items())
                        and device.get("ignore") is False
                        for device in profile.get("devices", [])),
                    "the mouse must be enabled for Karabiner modifications",
                )


if __name__ == "__main__":
    unittest.main()
