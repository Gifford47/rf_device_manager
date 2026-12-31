"""Standalone unit tests for pure-Python protocol presets.

Run from the repository root with::

    python tests/test_presets.py
"""

from __future__ import annotations

import importlib.util
import pathlib
import sys
import types
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "rf_device_manager"

package = types.ModuleType("rfdm")
package.__path__ = [str(COMPONENT)]
sys.modules["rfdm"] = package

const = types.ModuleType("rfdm.const")
for name, value in {
    "BRIGHTNESS_MODE_LEVELS": "levels",
    "BRIGHTNESS_MODE_NONE": "none",
    "BRIGHTNESS_MODE_RELATIVE": "relative",
    "CONF_BRIGHTNESS_LEVELS": "brightness_levels",
    "CONF_BRIGHTNESS_MODE": "brightness_mode",
    "CONF_BRIGHTNESS_STEPS": "brightness_steps",
    "CONF_HAS_BRIGHTNESS": "has_brightness",
    "CONF_HAS_DIRECTION": "has_direction",
    "CONF_HAS_OFF": "has_off",
    "CONF_HAS_OSCILLATE": "has_oscillate",
    "CONF_HAS_STOP": "has_stop",
    "CONF_ICON": "icon",
    "CONF_OPTIONS": "options",
    "CONF_REMEMBER_SPEED": "remember_speed",
    "CONF_REPEAT": "repeat",
    "CONF_SPEED_COUNT": "speed_count",
    "CONF_VALUES": "values",
    "DEFAULT_FREQUENCY": 433_920_000,
    "DEFAULT_REPEAT": 7,
    "ENTITY_TYPE_BINARY_SENSOR": "binary_sensor",
    "ENTITY_TYPE_BUTTON": "button",
    "ENTITY_TYPE_COVER": "cover",
    "ENTITY_TYPE_FAN": "fan",
    "ENTITY_TYPE_LIGHT": "light",
    "ENTITY_TYPE_NUMBER": "number",
    "ENTITY_TYPE_SELECT": "select",
    "ENTITY_TYPE_SENSOR": "sensor",
    "ENTITY_TYPE_SWITCH": "switch",
    "IDLE_TRIM_US": 20_000,
    "MIN_SIGNAL_PULSES": 8,
    "PROTOCOL_B0": "b0",
    "PROTOCOL_BINARY": "binary",
    "PROTOCOL_PRONTO": "pronto",
    "PROTOCOL_RAW": "raw",
    "PROTOCOL_TRISTATE": "tristate",
}.items():
    setattr(const, name, value)
sys.modules["rfdm.const"] = const

for _name in ("decoders", "rf_analysis", "models", "presets"):
    _spec = importlib.util.spec_from_file_location(
        f"rfdm.{_name}", COMPONENT / f"{_name}.py"
    )
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[f"rfdm.{_name}"] = _module
    assert _spec.loader is not None
    _spec.loader.exec_module(_module)

presets = sys.modules["rfdm.presets"]


class HamulightPresetTests(unittest.TestCase):
    SAMPLE_KEY_BITS = "1,1,1,0,0,1,0,0,1,1,0,1,0,1,1,0,0,0,1,1,1,0,0,1"

    def test_parse_hamulight_key_bits_and_hex(self) -> None:
        bits = presets.parse_hamulight_key(self.SAMPLE_KEY_BITS)
        self.assertEqual(len(bits), 24)
        self.assertEqual(presets.format_hamulight_key(bits), self.SAMPLE_KEY_BITS)

        hex_bits = presets.parse_hamulight_key("276B9C")
        self.assertEqual(hex_bits, bits)
        self.assertEqual(presets.parse_hamulight_key("0x276b9c"), bits)

        for bad in ("", "1,0,1", "ZZZZZZ", "1,2,3"):
            with self.assertRaises(ValueError):
                presets.parse_hamulight_key(bad)

    def test_checksum(self) -> None:
        bits = presets.parse_hamulight_key("276B9C")
        self.assertEqual(
            presets.compute_hamulight_checksum(bits, 0x02, 0xFF),
            (0x27 + 0x6B + 0x9C + 0x02 + 0xFF) & 0xFF,
        )

    def test_build_hamulight_codes(self) -> None:
        codes = presets.build_hamulight_codes("dev1", "Terrace", self.SAMPLE_KEY_BITS)
        self.assertEqual(len(codes), 2)
        light_code, pair_code = codes

        self.assertEqual(light_code.entity_type, "light")
        self.assertEqual(light_code.settings["brightness_mode"], "levels")
        self.assertEqual(
            light_code.settings["brightness_levels"], list(presets.HAMULIGHT_STEPS)
        )
        self.assertIn("on", light_code.commands)
        self.assertIn("off", light_code.commands)

        fingerprints: set[str] = set()
        for slot in ("on", "off"):
            cmd = light_code.commands[slot][0]
            self.assertTrue(cmd.preserve_raw)
            self.assertEqual(cmd.extra.get("encoding"), "hamulight_l2446")
            self.assertEqual(cmd.data[-1], -79 * presets.HAMULIGHT_BASE_PULSE_US)
            self.assertEqual(len(cmd.steps), 1)
            self.assertEqual(cmd.steps[0].delay_after_ms, 50)
            self.assertIsNotNone(cmd.fingerprint)
            fingerprints.add(cmd.fingerprint)

        for step in presets.HAMULIGHT_STEPS:
            slot = f"brightness_level:{step}"
            self.assertIn(slot, light_code.commands)
            cmd = light_code.commands[slot][0]
            self.assertTrue(cmd.preserve_raw)
            self.assertEqual(cmd.extra.get("encoding"), "hamulight_l2446")
            self.assertEqual(len(cmd.steps), 2)
            self.assertEqual(cmd.steps[0].delay_after_ms, 63)
            self.assertEqual(cmd.steps[1].delay_after_ms, 50)
            self.assertTrue(cmd.steps[0].preserve_raw)
            self.assertTrue(cmd.steps[1].preserve_raw)
            self.assertIsNotNone(cmd.fingerprint)
            fingerprints.add(cmd.fingerprint)

        self.assertEqual(pair_code.entity_type, "button")
        pair_cmd = pair_code.commands["press"][0]
        self.assertTrue(pair_cmd.preserve_raw)
        self.assertEqual(pair_cmd.extra.get("encoding"), "hamulight_l2446")
        self.assertIsNotNone(pair_cmd.fingerprint)
        fingerprints.add(pair_cmd.fingerprint)

        # ON + OFF + 9 dim steps + Pairing = 12 unique 48-bit fingerprints.
        self.assertEqual(len(fingerprints), 12)


class HgPowerPresetTests(unittest.TestCase):
    PREFIX = "01010101010101010101"

    def test_parse_hgpower_prefix(self) -> None:
        self.assertEqual(presets.parse_hgpower_prefix(self.PREFIX), self.PREFIX)
        self.assertEqual(
            presets.parse_hgpower_prefix(f"{self.PREFIX}0010"), self.PREFIX
        )
        self.assertEqual(presets.parse_hgpower_prefix("0x555552"), self.PREFIX)
        self.assertEqual(presets.parse_hgpower_prefix("55555F"), self.PREFIX)

        for bad in ("", "1010", "ZZZZZZ", "01010101010101010102"):
            with self.assertRaises(ValueError):
                presets.parse_hgpower_prefix(bad)

    def test_build_hgpower_codes(self) -> None:
        codes = presets.build_hgpower_codes(
            "dev1", "Patio Fan", self.PREFIX, model="SX150M"
        )
        self.assertEqual(len(codes), 1)
        fan = codes[0]
        self.assertEqual(fan.entity_type, "fan")
        self.assertTrue(fan.settings["remember_speed"])
        self.assertEqual(fan.settings["speed_count"], 3)
        self.assertTrue(fan.settings["has_direction"])

        expected_slots = {
            "off",
            "speed_1",
            "speed_2",
            "speed_3",
            "direction_forward",
            "direction_reverse",
        }
        self.assertEqual(set(fan.commands), expected_slots)

        for slot in ("speed_1", "speed_2", "speed_3", "direction_forward", "direction_reverse"):
            cmd = fan.commands[slot][0]
            self.assertTrue(cmd.preserve_raw)
            self.assertEqual(cmd.extra.get("encoding"), "pwm")
            self.assertEqual(cmd.extra.get("bit_count"), 24)
            self.assertEqual(len(cmd.steps), 1)
            self.assertEqual(cmd.steps[0].delay_after_ms, 50)

        off_cmd = fan.commands["off"][0]
        self.assertTrue(off_cmd.preserve_raw)
        self.assertEqual(len(off_cmd.steps), 2)
        self.assertEqual(off_cmd.steps[0].data, fan.commands["speed_1"][0].data)
        self.assertEqual(off_cmd.steps[0].delay_after_ms, 600)
        self.assertEqual(off_cmd.steps[1].data, off_cmd.data)
        self.assertEqual(off_cmd.steps[1].delay_after_ms, 50)


if __name__ == "__main__":
    unittest.main()
