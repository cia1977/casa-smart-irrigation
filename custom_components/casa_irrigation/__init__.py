"""One Rain Bird controller. Only the server can authorize watering."""

import asyncio
import logging
from datetime import timedelta
from pathlib import Path

import voluptuous as vol
from homeassistant.components import frontend, panel_custom
from homeassistant.components import websocket_api as ws
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt

from .logic import (
    calendar, matches, segment,
    checked,
    clean_event,
    dashboard_names,
    decision,
    defaults,
    display_zone,
    due_slots,
    next_run,
    zone_minutes,
    zone_number,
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
                "/casa-irrigation-assets/loader.js",
                str(Path(__file__).with_name("loader.js")),
                False,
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
        module_url="/casa-irrigation-assets/loader.js?v=0.2.0",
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
        self.online = self.freezing = None
        self.session = None
        self.pause = 0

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
        if dt.now().date().isoformat() < self.c["hold"]:
            return 0, "Kézi halasztás"
        a = self.attrs(self.weather)
        state = self.state(self.weather)
        if state in ("unknown", "unavailable"):
            return (
                0,
                f"Az időjárás állapota {'ismeretlen' if state == 'unknown' else 'nem elérhető'}",
            )
        if state in {
            "rainy",
            "pouring",
            "lightning-rainy",
            "hail",
            "snowy",
            "snowy-rainy",
            "lightning",
        }:
            return 0, "Csapadék vagy zivatar van a környéken"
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

    def device_info(self):
        registry = er.async_get(self.h)
        zone = registry.async_get(self.ids[0])
        if not zone or zone.platform != "rainbird" or not zone.config_entry_id:
            return {}
        entry = self.h.config_entries.async_get_entry(zone.config_entry_id)
        device = dr.async_get(self.h).async_get(zone.device_id) if zone.device_id else None
        sync = next((e.entity_id for e in er.async_entries_for_config_entry(registry, zone.config_entry_id)
                     if e.platform == "rainbird" and e.domain == "button"
                     and e.translation_key in ("sync_time", "sync_clock") and not e.disabled
                     and e.device_id == zone.device_id), None)
        reports = [self.h.states.get(i) for i in self.ids]
        return dict(host=entry.data.get("host") if entry else None,
                    version=device.sw_version if device else None,
                    model=device.model if device else None, sync=sync,
                    report=min((dt.as_local(x.last_reported).isoformat() for x in reports if x), default=None))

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
            device=self.device_info(),
            plan=calendar(self.c, now, self.sun(), self.db["last"]),
            session=self.session,
            numbers={i: self.number(i) for i in self.ids},
            now=now.isoformat(),
            temp=a.get("temperature") if a.get("temperature_unit") == "°C" else None,
            humidity=a.get("humidity"),
            forecast=self.fc if self.fc_unit == self.rain_unit() else {},
            estimates={z["id"]: self.estimate(z) for z in self.c["zones"]},
            upcoming=self.queue[0]["id"] if self.queue else None,
            decision=self.decide(),
            active=self.active,
            busy=bool(self.queue or self.active),
            due=self.due.isoformat() if self.due else None,
            next=t.isoformat() if t else None,
            states={i: self.state(i) for i in self.ids},
            found=self.found,
            names={i: self.zone_name(i) for i in self.ids},
        )

    async def monitor(self):
        online = all(self.state(i) in ("on", "off") for i in self.ids)
        if online != self.online:
            changed = self.online is not None
            self.online = online
            if changed or not online:
                await self.record("Minden zóna elérhető" if online else "Elérhetetlen zóna", "up" if online else "down")
        attrs = self.attrs(self.weather)
        values = [attrs.get("temperature")]
        if self.updated and self.updated.date() == dt.now().date():
            values.append(self.fc.get("templow"))
        temps = [v for v in values if isinstance(v, (float, int))]
        if temps and attrs.get("temperature_unit") == "°C":
            freezing = min(temps) <= self.c["frost"]
            if freezing and not self.freezing:
                await self.record(f"Fagyveszély • {min(temps)} °C", "freeze")
            self.freezing = freezing

    async def record(self, text, kind="fault", **extra):
        history = self.db["history"]
        history.insert(0, dict(at=dt.now().isoformat(), text=text, kind=kind, **extra))
        del history[1000:]
        await self.store.async_save(self.db)
        n = self.c["notify"]
        if n and self.c.get("alert_" + kind) and self.h.services.has_service("notify", n):
            try:
                await self.h.services.async_call(
                    "notify", n, {"message": text, "title": "Rain Bird zónavezérlés"}
                )
            except Exception:
                LOG.warning("Notification failed", exc_info=True)

    async def stop(self, reason="Leállítás és téli zár", *, weather_hold=False):
        self.session = None
        previous_mode = self.c["mode"]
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
        if weather_hold and not self.closed:
            self.c["mode"] = previous_mode
        await self.record(reason, "delay" if weather_hold else "fault")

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
            if "hold" not in data["cfg"] or "week" not in data["cfg"]:
                raise ValueError("Frissítsd az oldalt a heti időzítés betöltéséhez.")
            c = checked(data["cfg"], self.ids)
            if c["sensor"] and not c["sensor"].startswith("binary_sensor."):
                raise ValueError("Hibás esőérzékelő")
            if c["notify"] and not c["notify"].startswith("mobile_app_"):
                raise ValueError("Hibás értesítő")
            if c["mode"] == "live" and data.get("confirm") != "LIVE":
                raise ValueError("Élesítés nincs jóváhagyva")
            changed = c["hold"] != self.c["hold"]
            self.db["rev"] += 1
            self.c = self.db["cfg"] = c
            if changed:
                return await self.record("Halasztás vége • " + c["hold"], "delay")
            await self.store.async_save(self.db)
            return
        if op == "run" and (self.c["mode"] != "live" or data.get("confirm") != "RUN"):
            raise ValueError("Éles indítás tiltva")
        await self.refresh()
        await self.begin(op == "preview", data.get("zone"))

    def estimate(self, z):
        factor, reason = self.decide()
        if not z["enabled"]:
            return 0, "Kikapcsolva"
        if not factor:
            return 0, reason
        mm = float(self.fc["precipitation"])
        minutes = zone_minutes(self.c, z, factor, mm)
        if not minutes:
            if not z["adjust"]:
                return 0, "Kézi korrekció után nulla perc"
            return 0, "Zóna esőhatára" if mm >= (
                z.get("rain_limit") or self.c["rain"]
            ) else "Túl rövid idő"
        return minutes, "Időjárás szerint" if z["adjust"] else f"Kézi {z['percent']:+d}%"

    async def begin(self, test, zone=None, slots=None):
        rows = [
            z for z in self.c["zones"] if z["enabled"] and (not zone or zone == z["id"])
            and (not slots or any(matches(z, dt.now().date(), slot) for slot in slots))
        ]
        prefix = "Próba • " if test else ""
        if not rows:
            return await self.record(prefix + "Nincs kijelölt zóna", "test" if test else "delay")
        factor, why = self.decide()
        if not factor:
            return await self.record(prefix + why, "test" if test else "delay")
        if test:
            parts = []
            for z in rows:
                m, reason = self.estimate(z)
                parts.append(
                    self.zone_name(z["id"])
                    + " · "
                    + (f"{m} perc" if m else "kihagyva – " + reason)
                )
            return await self.record(prefix + " / ".join(parts), "test")
        if self.c["mode"] != "live" or self.closed or self.stopping:
            return
        self.queue = rows
        self.due = dt.now()
        await self.advance(fresh=True)

    async def advance(self, fresh=False):
        now = dt.now()
        if self.closed or self.stopping or self.c["mode"] != "live":
            return
        if self.active:
            if (
                self.updated
                and now - self.updated > timedelta(minutes=5)
                and self.due > now + timedelta(seconds=15)
            ):
                await self.refresh()
            factor, why = self.decide()
            if not factor:
                return await self.stop(why, weather_hold=True)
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
            self.due = now + timedelta(seconds=self.pause) if self.queue else None
            done, self.session = self.session, None
            return await self.record(self.zone_name(done["zone"]) + (" • szünet" if self.queue else " • ciklus vége"),
                                     "end", **done)
        if not self.queue or now < self.due:
            return
        if not fresh:
            await self.refresh()
        if self.closed or self.stopping or self.c["mode"] != "live":
            return
        factor, why = self.decide()
        if not factor:
            self.queue = []
            self.due = None
            return await self.record("Hátralévő zónák kihagyva • " + why, "delay")
        while self.queue:
            z = self.queue.pop(0)
            m, reason = self.estimate(z)
            total = min(m, z.get("_limit", 60))
            m, follow = segment(z, m)
            if m:
                break
            await self.record(self.zone_name(z["id"]) + " • Kihagyva – " + reason, "delay")
        else:
            self.due = None
            return
        if any(not self.valid(i) or self.state(i) != "off" for i in self.ids):
            self.queue = []
            self.due = None
            return await self.record("Kihagyva • foglalt vagy nem elérhető zóna")
        i = z["id"]
        self.active = self.db["pending"] = i
        self.due = dt.now() + timedelta(minutes=m)
        await self.store.async_save(self.db)
        if self.stopping or self.closed:
            return
        if not self.decide()[0] or any(self.state(j) != "off" for j in self.ids):
            self.active = self.db["pending"] = self.due = None
            self.queue = []
            return await self.record("Megváltoztak a feltételek • indítás elmaradt")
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
        if follow:
            self.queue.insert(0, follow)
        self.pause = z["soak"] * 60 if follow else self.c["pause"]
        self.session = dict(zone=i, minutes=m, litres=m*z["flow"] or None,
                            saved=(z["minutes"]-total)*z["flow"] if z["flow"] and not follow else None,
                            final=not follow)
        await self.record(f"{self.zone_name(i)} • {m} perc", "start")
        if total != z["minutes"] and not z.get("_used"):
            await self.record(f"{self.zone_name(i)} • {z['minutes']} → {total} perc", "adjust")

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
            if not self.active:
                await self.monitor()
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
                await self.advance()
                if self.active or self.queue:
                    return
            if slots:
                await self.refresh()
                await self.begin(self.c["mode"] == "test", slots=slots)
            elif not self.updated or now - self.updated > timedelta(
                minutes=25 if self.fc else 5
            ):
                await self.refresh()
