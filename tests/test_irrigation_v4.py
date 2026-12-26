"""Offline regression tests. No HA or network required."""
import ast
import asyncio
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

root = Path(__file__).resolve().parents[1] / "custom_components" / "casa_irrigation"
sys.path.insert(0, str(root))
import logic


class Features(unittest.TestCase):
    def setUp(self):
        self.c = logic.checked(logic.defaults(["a", "b"]), ["a", "b"])
        self.a, self.b = self.c["zones"]
        self.now = datetime(2027, 1, 4, 5)
        for row in self.c["week"]:
            row.update(morning=True, evening=True)

    def test_calendar(self):
        self.a.update(rule="odd", evening=False)
        self.b.update(rule="interval", interval=3, anchor="2027-01-04", morning=False)
        plan = logic.calendar(self.c, self.now, None, {})
        self.assertEqual(len(plan), 7)
        self.assertEqual([len(d["slots"]) for d in plan], [1,1,0,2,0,1,1])
        self.assertEqual(plan[3]["slots"][1]["zones"], ["b"])
        self.b.update(d0=False)
        self.assertFalse(logic.due_slots(self.c, self.now.replace(hour=20), None, {}))

    def test_hold(self):
        self.c["hold"] = "2027-01-06"
        self.assertFalse(logic.due_slots(self.c, self.now, None, {}))
        self.assertEqual(logic.next_run(self.c, self.now, None, {}), self.now + timedelta(days=2))

    def test_manual(self):
        self.a.update(adjust=False, percent=50, minutes=20)
        self.assertEqual(logic.zone_minutes(self.c, self.a, 50, 0), 30)
        self.assertEqual(logic.zone_minutes(self.c, self.a, 0, 0), 0)
        self.a.update(minutes=60)
        self.assertEqual(logic.zone_minutes(self.c, self.a, 120, 0), 60)
        self.a.update(percent=-100)
        self.assertEqual(logic.zone_minutes(self.c, self.a, 120, 0), 0)

    def test_segment(self):
        self.a.update(cycle=4)
        first, rest = logic.segment(self.a, 10)
        second, last = logic.segment(rest, 15)
        self.assertEqual((first, second, logic.segment(last, 12)), (4,4,(2,None)))
        self.assertEqual(logic.segment(last, 7), (0,None))

    def test_validation(self):
        for k, v in [("cycle",-1),("percent",101),("anchor","bad"),("photo","https://example.com/p.jpg"),("photo","/local/../a.jpg")]:
            with self.assertRaises(ValueError):
                logic.checked(dict(self.c,zones=[dict(self.a, **{k:v}),self.b]),["a","b"])


class Flow(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Load the controller class without HA decorators and platform imports.
        tree = ast.parse((root / "__init__.py").read_text())
        tree.body = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Controller"]
        self.now = datetime(2027, 1, 4, 5)
        env = dict(vars(logic), dt=SimpleNamespace(now=lambda: self.now), asyncio=asyncio,
                   Store=lambda *args: None, DOMAIN="test")
        exec(compile(tree, "controller", "exec"), env)
        self.states = {"a":"off", "b":"off"}
        self.calls = []
        async def service(domain, action, data, **kwargs):
            self.calls.append((action,data))
            self.states[data["entity_id"]] = "on" if action=="start_irrigation" else "off"
        hass = SimpleNamespace(services=SimpleNamespace(async_call=service))
        ctl = self.ctl = env["Controller"](hass, SimpleNamespace(data=dict(zones=list(self.states), weather="w"),entry_id="1"))
        ctl.store = SimpleNamespace(async_save=AsyncMock())
        ctl.c = logic.checked(logic.defaults(ctl.ids), ctl.ids)
        ctl.db = dict(cfg=ctl.c, history=[], rev=1)
        ctl.c["zones"][0].update(cycle=4, soak=3, flow=10, minutes=10)
        ctl.c["zones"][1].update(morning=False)
        ctl.state = self.states.get
        ctl.valid = lambda i: True
        ctl.attrs = lambda i: {}
        ctl.refresh = AsyncMock()
        ctl.decide = lambda: (100, "ok")
        ctl.fc = dict(precipitation=0)

    async def test_winter_and_preview(self):
        await self.ctl.begin(False)
        await self.ctl.begin(True)
        self.assertFalse(self.calls)

    async def test_split_run(self):
        ctl = self.ctl
        ctl.c["mode"] = "live"
        await ctl.begin(False, slots=["morning"])
        for length in (4,4,2):
            self.assertEqual(self.calls[-1],("start_irrigation",dict(entity_id="a",duration=length)))
            self.now = ctl.due
            self.states["a"] = "off"
            await ctl.advance()
            if ctl.queue:
                self.assertEqual(ctl.due-self.now, timedelta(minutes=3))
                self.now = ctl.due
                await ctl.advance()
        self.assertFalse(ctl.active or ctl.queue)
        self.assertEqual(len(self.calls),3)
        self.assertEqual(sum(r.get("litres",0) for r in ctl.db["history"]),100)

    async def test_weather_interrupt(self):
        ctl = self.ctl
        ctl.c["mode"] = "live"
        await ctl.begin(False)
        ctl.decide = lambda: (0, "Fagyvédelem")
        await ctl.advance()
        self.assertEqual(self.calls[-1][0], "turn_off")
        self.assertFalse(ctl.queue or ctl.active)
        self.assertFalse(any("litres" in r for r in ctl.db["history"]))
