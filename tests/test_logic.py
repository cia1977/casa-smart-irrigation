import unittest
from datetime import datetime
import sys
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components" / "casa_irrigation"),
)
from logic import defaults, checked, decision, next_run, plan


class TestGarden(unittest.TestCase):
    def setUp(self):
        self.c = defaults(["a", "b"])
        self.fc = {"templow": 10, "temperature": 33, "precipitation": 1}

    def test_locked(self):
        self.assertEqual(self.c["mode"], "winter")
        self.assertFalse(self.c["days"])

    def test_weather(self):
        for temp, fc, wet in [
            (4, self.fc, "off"),
            (23, {}, "off"),
            (23, self.fc, "unknown"),
            (23, self.fc, "on"),
            (23, dict(self.fc, precipitation=4), "off"),
            (22, dict(self.fc, templow=1), "off"),
        ]:
            self.assertFalse(decision(self.c, temp, fc, wet)[0])
        self.assertEqual(decision(self.c, 22, self.fc, "off")[0], 120)

    def test_duration(self):
        self.c["zones"][0]["minutes"] = 60
        self.assertEqual([m for z, m in plan(self.c, 120)], [60, 12])
        self.c["zones"][0]["minutes"] = 61
        with self.assertRaises(ValueError):
            checked(self.c, ["a", "b"])

    def test_schedule(self):
        self.c["days"] = [0]
        self.assertEqual(
            next_run(self.c, datetime(2027, 1, 4, 4), None, "2027-01-04"),
            datetime(2027, 1, 11, 5),
        )


class Names(unittest.TestCase):
    def test_exact_and_ambiguous(self):
        from logic import dashboard_names

        doc = {
            "views": [
                {
                    "cards": [
                        {
                            "entities": [
                                {"entity": "switch.b", "name": "B"},
                                {"entity": "switch.a", "name": "Kert"},
                                {"entity": "switch.b", "name": "Másik"},
                                {"entity": "switch.c", "name": "{{ template }}"},
                            ]
                        }
                    ]
                }
            ]
        }
        self.assertEqual(
            dashboard_names([doc], ["switch.b", "switch.a", "switch.c"]),
            {"switch.a": "Kert"},
        )

    def test_legacy_and_override(self):
        c = defaults(["a"])
        self.assertEqual(checked(c, ["a"])["zones"][0]["label"], "")
        c["zones"][0]["label"] = " Kert "
        self.assertEqual(checked(c, ["a"])["zones"][0]["label"], "Kert")
