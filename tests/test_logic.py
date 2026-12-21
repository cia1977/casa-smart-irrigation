import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "custom_components" / "casa_irrigation"),
)
from logic import checked, decision, defaults, next_run, zone_minutes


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

    def test_zone_rain(self):
        z = checked(self.c, ["a", "b"])["zones"][0]
        self.assertEqual(zone_minutes(self.c, z, 100, 2), 5)
        z["rain_limit"] = 2
        self.assertEqual(zone_minutes(self.c, z, 100, 2), 0)
        z["adjust"] = False
        self.assertEqual(zone_minutes(self.c, z, 50, 2), 10)
        self.assertEqual(zone_minutes(self.c, z, 0, 4), 0)
        z["rain_limit"] = 51
        with self.assertRaises(ValueError):
            checked(self.c, ["a", "b"])

    def test_duration(self):
        self.c["zones"][0]["minutes"] = 60
        self.assertEqual(
            [zone_minutes(self.c, z, 120, 0) for z in self.c["zones"]], [60, 12]
        )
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


class Labels(unittest.TestCase):
    def test_generic_and_custom(self):
        from logic import clean_event, display_zone, zone_number

        self.assertEqual(display_zone(4, "Rain Bird Sprinkler 4"), "4. zóna")
        self.assertEqual(display_zone(4, "Kert", "Rain Bird Sprinkler 4"), "Kert")
        self.assertEqual(display_zone(8, "switch.rain_bird_sprinkler_8"), "8. zóna")
        self.assertEqual(zone_number("switch.rain_bird_sprinkler_6", {}, 1), 6)
        self.assertEqual(zone_number("switch.custom", {"zone": 3}, 1), 3)
        self.assertEqual(
            clean_event("Próba • Rain Bird Sprinkler 2 / switch.rain_bird_sprinkler_3"),
            "Próba • 2. zóna / 3. zóna",
        )


class Weekly(unittest.TestCase):
    def test_legacy(self):
        for when, sunrise, slot in [
            ("07:10", False, "morning"),
            ("19:45", False, "evening"),
            ("19:45", True, "morning"),
        ]:
            c = checked(
                dict(defaults(["a"]), days=[0, 6], time=when, sun=sunrise), ["a"]
            )
            self.assertEqual([i for i, r in enumerate(c["week"]) if r[slot]], [0, 6])
            self.assertEqual(sum(r["morning"] + r["evening"] for r in c["week"]), 2)
            self.assertEqual(c["week"][0]["dawn"], sunrise)

    def test_seven_days(self):
        from logic import due_slots

        c = checked(defaults(["a"]), ["a"])
        last = {}
        for i, row in enumerate(c["week"]):
            row.update(morning=True, evening=True, am=f"05:0{i}", pm=f"20:0{i}")
        for i in range(7):
            for slot, h in [("morning", 5), ("evening", 20)]:
                now = datetime(2027, 1, 4 + i, h, i, 5)
                self.assertEqual(due_slots(c, now, None, last), [slot])
                last[slot] = now.date().isoformat()
                self.assertEqual(due_slots(c, now, None, last), [])
                if slot == "morning":
                    self.assertEqual(
                        next_run(c, now, None, last), now.replace(hour=20, second=0)
                    )

    def test_dawn_and_evening(self):
        from logic import due_slots

        c = checked(defaults(["a"]), ["a"])
        c["week"][0].update(morning=True, dawn=True, evening=True)
        rise = datetime(2027, 1, 4, 7, 10, 50)
        self.assertEqual(due_slots(c, rise, rise, {}), ["morning"])
        self.assertEqual(due_slots(c, datetime(2027, 1, 4, 20), None, {}), ["evening"])
        c["week"][0].update(dawn=False, pm="05:00")
        with self.assertRaises(ValueError):
            checked(c, ["a"])
