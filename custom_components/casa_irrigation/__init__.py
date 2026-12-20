"""One Rain Bird controller. Only the server can authorize watering."""

import asyncio
from datetime import timedelta
from pathlib import Path
import logging
import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api as ws
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt
from .logic import (
    clean_event,
    display_zone,
    zone_number,
    dashboard_names,
    defaults,
    checked,
    decision,
    plan,
    next_run,
    due_slots,
)

DOMAIN = "casa_irrigation"
PATH = "casa-irrigation"
LOG = logging.getLogger(__name__)


async def async_setup(hass, config):
    ws.async_register_command(hass, command)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                "/casa-irrigation-assets/icon.png",
                str(Path(__file__).with_name("brand") / "icon.png"),
                True,
            ),
            StaticPathConfig(
                "/casa-irrigation-assets/panel.js",
                str(Path(__file__).with_name("panel.js")),
                False,
            ),
        ]
    )
    return True


async def async_setup_entry(hass, entry):
    ctl = Controller(hass, entry)
    await ctl.load()
    await panel_custom.async_register_panel(
        hass,
        PATH,
        "casa-irrigation-panel",
        sidebar_title="Rain Bird zónavezérlés",
        sidebar_icon="mdi:sprinkler-variant",
        module_url="/casa-irrigation-assets/panel.js?v=0.1.7",
        require_admin=True,
    )
    hass.data[DOMAIN] = ctl
    entry.async_on_unload(
        async_track_time_interval(hass, ctl.tick, timedelta(seconds=5))
    )
    return True


async def async_unload_entry(hass, entry):
    ctl = hass.data.pop(DOMAIN)
    ctl.closed = True
    async with ctl.lock:
        if ctl.active or ctl.queue:
            await ctl.stop()
    frontend.async_remove_panel(hass, PATH)
    return True


async def async_remove_entry(hass, entry):
    await Store(hass, 1, DOMAIN + "." + entry.entry_id).async_remove()


@ws.websocket_command(
    {
        vol.Required("type"): DOMAIN + "/panel",
        vol.Required("op"): vol.In(["get", "save", "run", "stop", "preview", "names"]),
        vol.Optional("data"): dict,
    }
)
@ws.require_admin
@ws.async_response
async def command(hass, connection, msg):
    try:
        ctl = hass.data[DOMAIN]
        if msg["op"] == "stop":
            ctl.stopping = True
        async with ctl.lock:
            if ctl.closed:
                raise ValueError("Leállítva")
            await ctl.action(msg["op"], msg.get("data", {}))
            connection.send_result(msg["id"], ctl.view())
    except Exception as exc:
        connection.send_error(msg["id"], "invalid", str(exc) or "Sikertelen művelet")


class Controller:
    def __init__(self, hass, entry):
        self.h = hass
        self.ids = entry.data["zones"]
        self.weather = entry.data["weather"]
        self.store = Store(hass, 1, DOMAIN + "." + entry.entry_id)
        self.lock = asyncio.Lock()
        self.closed = False
        self.stopping = False
        self.queue = []
        self.active = None
        self.due = None
        self.fc_unit = None
        self.fc = {}
        self.updated = None
        self.rise = None

    async def load(self):
        self.db = await self.store.async_load() or dict(
            cfg=defaults(self.ids), last="", history=[], pending=None, rev=0
        )
        self.c = checked(self.db["cfg"], self.ids)
        if isinstance(self.db["last"], str):
            # Preserve the old single-cycle marker for the original slot only.
            slot = (
                "evening"
                if not self.c["sun"] and self.c["time"] >= "12:00"
                else "morning"
            )
            self.db["last"] = {slot: self.db["last"]}
        if self.db["pending"]:
            self.c["mode"] = "winter"
            self.active = self.db["pending"]
            await self.stop("Megszakított ciklus újraindítás után")
        self.rise = self.sun()
        await self.read_names()

    async def read_names(self):
        documents = []
        try:
            from homeassistant.components.lovelace import LOVELACE_DATA

            boards = self.h.data[LOVELACE_DATA].dashboards
            for path, board in list(boards.items()):
                title = (board.config or {}).get("title", "")
                if (
                    path not in (None, "lovelace", "casa-smart", "dashboard-casa-smart")
                    and str(title).strip().casefold() != "casa smart"
                ):
                    continue
                try:
                    async with asyncio.timeout(3):
                        doc = await board.async_load(False)
                    if doc:
                        documents.append(doc)
                except Exception:
                    LOG.debug("Dashboard unavailable", exc_info=True)
            found = dashboard_names(documents, self.ids)
        except Exception:
            LOG.debug("Name lookup unavailable", exc_info=True)
            found = {}
        self.found = len(found)
        cache = self.db.setdefault("aliases", {})
        if any(cache.get(i) != v for i, v in found.items()):
            cache.update(found)
            await self.store.async_save(self.db)

    def number(self, i):
        return zone_number(i, self.attrs(i), self.ids.index(i) + 1)

    def zone_name(self, i):
        label = next((z.get("label") for z in self.c["zones"] if z["id"] == i), None)
        return display_zone(
            self.number(i),
            label,
            self.db.get("aliases", {}).get(i),
            self.attrs(i).get("friendly_name"),
        )

    def state(self, i):
        s = self.h.states.get(i)
        return s.state if s else "unknown"

    def attrs(self, i):
        s = self.h.states.get(i)
        return s.attributes if s else {}

    def sun(self):
        value = self.attrs("sun.sun").get("next_rising")
        date = dt.parse_datetime(value) if value else None
        return dt.as_local(date) if date else None

    def valid(self, i):
        e = er.async_get(self.h).async_get(i)
        return e and e.platform == "rainbird" and not e.disabled

    def rain_unit(self):
        unit = self.attrs(self.weather).get("precipitation_unit")
        if not unit:
            entry = er.async_get(self.h).async_get(self.weather)
            if entry and entry.capabilities:
                unit = entry.capabilities.get("precipitation_unit")
        return unit

    def decide(self):
        a = self.attrs(self.weather)
        state = self.state(self.weather)
        if state in ("unknown", "unavailable"):
            return (
                0,
                f"Az időjárás állapota {'ismeretlen' if state == 'unknown' else 'nem elérhető'} ({self.weather})",
            )
        if a.get("temperature_unit") != "°C":
            return (
                0,
                f"Hőmérséklet egysége: {a.get('temperature_unit') or 'hiányzik'}. °C szükséges.",
            )
        if self.rain_unit() not in ("mm", "in"):
            return (
                0,
                f"Csapadék egysége: {self.rain_unit() or 'hiányzik'}. Az öntözés tiltva.",
            )
        if self.fc and self.rain_unit() != self.fc_unit:
            return (
                0,
                "Megváltozott a csapadék egysége. Frissítsd az előrejelzést próbával.",
            )
        now = dt.now()
        if (
            not self.updated
            or self.updated.date() != now.date()
            or now - self.updated > timedelta(minutes=45)
        ):
            return 0, "Nincs friss napi előrejelzés"
        return decision(
            self.c,
            a.get("temperature"),
            self.fc,
            self.state(self.c["sensor"]) if self.c["sensor"] else "off",
        )

    async def refresh(self):
        now = dt.now()
        self.fc_unit = None
        self.fc = {}
        self.updated = now
        try:
            async with asyncio.timeout(8):
                r = await self.h.services.async_call(
                    "weather",
                    "get_forecasts",
                    {"entity_id": self.weather, "type": "daily"},
                    blocking=True,
                    return_response=True,
                )
            for item in r[self.weather]["forecast"]:
                if (
                    dt.as_local(dt.parse_datetime(item["datetime"])).date()
                    == now.date()
                ):
                    unit = self.rain_unit()
                    values = dict(item)
                    if unit not in ("mm", "in"):
                        values.pop("precipitation", None)
                    elif unit == "in" and values.get("precipitation") is not None:
                        values["precipitation"] = float(values["precipitation"]) * 25.4
                    self.fc_unit = unit
                    self.fc = values
                    break
        except Exception:
            LOG.debug("Forecast unavailable", exc_info=True)

        mm = self.fc.get("precipitation")
        if (
            isinstance(mm, (float, int))
            and 0 <= mm < 5000
            and self.fc_unit in ("mm", "in")
        ):
            archive = self.db.setdefault("rain_log", {})
            key = now.date().isoformat()
            if key not in archive:
                archive[key] = mm
                self.db["rain_log"] = {
                    day: archive[day] for day in sorted(archive)[-30:]
                }
                await self.store.async_save(self.db)

    def view(self):
        a = self.attrs(self.weather)
        now = dt.now()
        t = next_run(self.c, now, self.sun(), self.db["last"])
        return dict(
            **{
                **self.db,
                "history": [
                    {**event, "text": clean_event(event["text"])}
                    for event in self.db["history"]
                ],
            },
            numbers={i: self.number(i) for i in self.ids},
            now=now.isoformat(),
            temp=a.get("temperature") if a.get("temperature_unit") == "°C" else None,
            humidity=a.get("humidity"),
            forecast=self.fc if self.fc_unit == self.rain_unit() else {},
            weather_info=f"{self.weather} · {self.state(self.weather)} · {a.get('temperature_unit') or '–'} · {self.rain_unit() or '–'}",
            decision=self.decide(),
            active=self.active,
            busy=bool(self.queue or self.active),
            due=self.due.isoformat() if self.due else None,
            next=t.isoformat() if t else None,
            states={i: self.state(i) for i in self.ids},
            found=self.found,
            names={i: self.zone_name(i) for i in self.ids},
        )

    async def record(self, text, **extra):
        history = self.db["history"]
        history.insert(0, dict(at=dt.now().isoformat(), text=text, **extra))
        del history[1000:]
        await self.store.async_save(self.db)
        n = self.c["notify"]
        if n and self.h.services.has_service("notify", n):
            await self.h.services.async_call(
                "notify", n, {"message": text, "title": "Rain Bird zónavezérlés"}
            )

    async def stop(self, reason="Leállítás és téli zár"):
        self.queue = []
        self.stopping = False
        self.c["mode"] = "winter"
        self.db["rev"] += 1
        self.due = None
        target = self.active or next(
            (i for i in self.ids if self.state(i) == "on"), None
        )
        if target:
            try:
                if not self.valid(target):
                    raise ValueError
                async with asyncio.timeout(15):
                    await self.h.services.async_call(
                        "switch", "turn_off", {"entity_id": target}, blocking=True
                    )
                if any(self.state(i) != "off" for i in self.ids):
                    raise ValueError
            except Exception:
                self.active = target
                self.db["pending"] = target
                await self.record(
                    "Nincs leállítási visszajelzés! Ellenőrizd a Rain Birdöt."
                )
                return
        self.active = self.db["pending"] = None
        await self.record(reason)

    async def action(self, op, data):
        if op == "get":
            return
        if op == "stop":
            return await self.stop()
        if self.active or self.queue:
            raise ValueError("Futó vagy lezáratlan ciklus")
        if data.get("rev") != self.db["rev"]:
            raise ValueError("A beállítás megváltozott. Frissítsd az oldalt.")
        if op == "names":
            return await self.read_names()
        if op == "save":
            if "week" not in data["cfg"]:
                raise ValueError("Frissítsd az oldalt a heti időzítés betöltéséhez.")
            c = checked(data["cfg"], self.ids)
            if c["sensor"] and not c["sensor"].startswith("binary_sensor."):
                raise ValueError("Hibás esőérzékelő")
            if c["notify"] and not c["notify"].startswith("mobile_app_"):
                raise ValueError("Hibás értesítő")
            if c["mode"] == "live" and data.get("confirm") != "LIVE":
                raise ValueError("Élesítés nincs jóváhagyva")
            self.db["rev"] += 1
            self.c = self.db["cfg"] = c
            await self.store.async_save(self.db)
            return
        if op == "run" and (self.c["mode"] != "live" or data.get("confirm") != "RUN"):
            raise ValueError("Éles indítás tiltva")
        await self.refresh()
        await self.begin(op == "preview", data.get("zone"))

    async def begin(self, test, zone=None):
        factor, why = self.decide()
        rows = plan(self.c, factor, zone)
        prefix = "Próba • " if test else ""
        if not rows:
            return await self.record(
                prefix + (why if not factor else "Nincs kijelölt zóna")
            )
        if test:
            return await self.record(
                prefix
                + " / ".join(f"{self.zone_name(z['id'])} {m} perc" for z, m in rows)
            )
        if self.c["mode"] != "live" or self.closed:
            return
        self.queue = rows
        self.due = dt.now()
        await self.advance()

    async def advance(self):
        now = dt.now()
        if self.closed or self.stopping or self.c["mode"] != "live":
            return
        if (
            self.active
            and self.updated
            and now - self.updated > timedelta(minutes=30)
            and self.due > now + timedelta(seconds=15)
        ):
            await self.refresh()
        if not self.decide()[0]:
            return await self.stop(self.decide()[1])
        if self.active:
            if any(self.state(i) != "off" for i in self.ids if i != self.active):
                return await self.stop("Másik zóna állapota ütközik")
            state = self.state(self.active)
            if state == "on" and now < self.due:
                return
            if state == "on":
                try:
                    async with asyncio.timeout(12):
                        await self.h.services.async_call(
                            "homeassistant",
                            "update_entity",
                            {"entity_id": self.active},
                            blocking=True,
                        )
                    state = self.state(self.active)
                except Exception:
                    return await self.stop("A zóna állapota nem frissíthető")
                if state == "on" and now < self.due + timedelta(seconds=15):
                    return
            if state != "off" or now < self.due - timedelta(seconds=10):
                return await self.stop("Eltérő futásidő vagy hiányzó visszajelzés")
            self.active = self.db["pending"] = None
            self.due = now + timedelta(seconds=self.c["pause"]) if self.queue else None
            return await self.record("Zónaszünet" if self.queue else "Ciklus vége")
        if not self.queue or now < self.due:
            return
        if any(not self.valid(i) or self.state(i) != "off" for i in self.ids):
            self.queue = []
            self.due = None
            return await self.record("Kihagyva • foglalt vagy nem elérhető zóna")
        z, m = self.queue.pop(0)
        i = z["id"]
        self.active = self.db["pending"] = i
        self.due = now + timedelta(minutes=m)
        await self.store.async_save(self.db)
        if self.stopping or self.closed:
            return
        try:
            async with asyncio.timeout(15):
                await self.h.services.async_call(
                    "rainbird",
                    "start_irrigation",
                    {"entity_id": i, "duration": m},
                    blocking=True,
                )
            if self.state(i) != "on":
                raise ValueError
        except Exception:
            return await self.stop("Indítási hiba • ellenőrizd a vezérlőt")
        await self.record(
            f"{self.zone_name(i)} • {m} perc",
            zone=i,
            minutes=m,
            litres=m * z["flow"] or None,
        )

    async def tick(self, _):
        if self.closed or self.lock.locked():
            return
        async with self.lock:
            now = dt.now()
            if self.active and self.c["mode"] == "winter":
                if all(self.state(i) == "off" for i in self.ids):
                    self.active = self.db["pending"] = None
                    await self.record("A zóna kikapcsolt állapotot jelez")
                return
            if self.rise is None or now > self.rise + timedelta(minutes=1):
                self.rise = self.sun()
            slots = (
                due_slots(self.c, now, self.rise, self.db["last"])
                if self.c["mode"] != "winter"
                else []
            )
            if slots:
                for slot in slots:
                    self.db["last"][slot] = now.date().isoformat()
                await self.store.async_save(self.db)
                if self.active or self.queue:
                    await self.record("Időzítés kihagyva • már fut egy öntözési ciklus")
                    slots = []
            if self.active or self.queue:
                if (
                    not self.active
                    and self.updated
                    and now - self.updated > timedelta(minutes=20)
                ):
                    await self.refresh()
                await self.advance()
                if self.active or self.queue:
                    return
            if slots:
                await self.refresh()
                await self.begin(self.c["mode"] == "test")
            elif not self.updated or now - self.updated > timedelta(
                minutes=25 if self.fc else 5
            ):
                await self.refresh()
