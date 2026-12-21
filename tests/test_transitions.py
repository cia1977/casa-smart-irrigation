"""Simulate Rain Bird and daily forecasts without contacting a device."""

import unittest
from importlib.util import find_spec
from unittest.mock import AsyncMock, Mock

if find_spec("homeassistant"):
    from homeassistant.util import dt

    from custom_components.casa_irrigation import Controller, checked, defaults


@unittest.skipUnless(find_spec("homeassistant"), "Home Assistant Core required")
class Transitions(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        x = self.x = Controller.__new__(Controller)
        x.ids = ["a", "b", "c"]
        x.c = checked(defaults(x.ids), x.ids)
        x.c["zones"][1]["rain_limit"] = 2
        x.c["mode"] = "live"
        x.closed = x.stopping = False
        x.active = x.due = None
        x.queue = []
        x.db = {"pending": None, "rev": 0}
        x.store = AsyncMock()
        x.h = Mock()
        x.record = AsyncMock()
        x.zone_name = str
        x.valid = lambda i: True
        x.weather = "weather.test"
        self.states = dict(a="off", b="off", c="off")
        self.states[x.weather] = "sunny"
        x.state = self.states.get
        x.attrs = lambda i: dict(
            temperature=25, temperature_unit="°C", precipitation_unit="mm"
        )
        self.starts = []
        self.mm = 0

        async def service(domain, action, data, **kwargs):
            i = data["entity_id"]
            if domain == "weather":
                return {
                    i: {
                        "forecast": [
                            dict(
                                datetime=dt.now().isoformat(),
                                temperature=28,
                                templow=15,
                                precipitation=self.mm,
                            )
                        ]
                    }
                }
            if action == "start_irrigation":
                self.states[i] = "on"
                self.starts.append((i, data["duration"]))
            elif action == "turn_off":
                self.states[i] = "off"

        x.h.services.async_call = service
        await x.refresh()
        await x.begin(False)
        self.assertEqual(self.starts, [("a", 10)])

    async def transition(self, mm):
        x = self.x
        self.states["a"] = "off"
        x.due = dt.now()
        await x.advance()
        await x.advance()
        self.assertEqual(len(self.starts), 1)
        self.mm = mm
        x.due = dt.now()
        await x.advance()

    async def test_skip_and_reduce(self):
        await self.transition(2)
        self.assertEqual(self.starts, [("a", 10), ("c", 5)])

    async def test_missing(self):
        await self.transition(None)
        self.assertFalse(self.x.queue)
        self.assertEqual(len(self.starts), 1)

    async def test_global(self):
        await self.transition(4)
        self.assertFalse(self.x.queue)
        self.assertEqual(len(self.starts), 1)

    async def test_rain_during_cycle(self):
        self.states[self.x.weather] = "rainy"
        await self.x.advance()
        self.assertEqual(self.states["a"], "off")
        self.assertFalse(self.x.queue)
        self.assertEqual(self.x.c["mode"], "live")

    async def test_winter_preview(self):
        await self.x.stop()
        await self.x.begin(True)
        await self.x.begin(False)
        self.assertEqual(len(self.starts), 1)
        self.assertEqual(self.x.c["mode"], "winter")
