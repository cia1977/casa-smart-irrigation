import re
from datetime import datetime, timedelta
from math import isfinite


def defaults(ids):
    return dict(
        mode="winter",
        days=[],
        time="05:00",
        sun=False,
        pause=30,
        rain=4,
        frost=4,
        sensor="",
        notify="",
        zones=[dict(id=i, minutes=10, flow=0, adjust=True, enabled=True) for i in ids],
    )


def checked(c, ids):
    def number(x, lo, hi):
        if type(x) is not int or not lo <= x <= hi:
            raise ValueError("Érvénytelen érték")

    if c["mode"] not in ("winter", "test", "live") or sorted(
        z["id"] for z in c["zones"]
    ) != sorted(ids):
        raise ValueError("Hibás zónák vagy üzemmód")
    def date_field(obj, key):
        value = obj.setdefault(key, "2000-01-01")
        if datetime.strptime(value, "%Y-%m-%d").date().isoformat() != value:
            raise ValueError("Érvénytelen dátum")

    date_field(c, "hold")
    for kind in ALERTS:
        if type(c.setdefault("alert_"+kind, bool(c["notify"]))) is not bool:
            raise ValueError("Hibás értesítés")
    for d in c["days"]:
        number(d, 0, 6)
    if datetime.strptime(c["time"], "%H:%M").strftime("%H:%M") != c["time"]:
        raise ValueError("Hibás időpont")
    if "week" not in c:
        c["week"] = legacy_week(c)
    validate_week(c["week"])
    number(c["pause"], 10, 600)
    number(c["rain"], 1, 50)
    number(c["frost"], 2, 12)
    for z in c["zones"]:
        number(z.setdefault("percent", 0), -100, 100)
        number(z.setdefault("cycle", 0), 0, 60)
        number(z.setdefault("soak", 5), 1, 60)
        number(z.setdefault("interval", 1), 1, 31)
        date_field(z, "anchor")
        if z.setdefault("rule", "all") not in ("all", "odd", "even", "interval"):
            raise ValueError("Hibás gyakoriság")
        for key in ["morning", "evening", *(f"d{n}" for n in range(7))]:
            if type(z.setdefault(key, True)) is not bool:
                raise ValueError("Hibás nap")
        photo = z.setdefault("photo", "")
        if photo and not re.fullmatch(r"/local/[a-zA-Z0-9_/-]+[.](?:jpg|jpeg|png|webp)", photo, re.I):
            raise ValueError("Képútvonal pl. /local/kert/terasz.jpg")
        label = z.get("label", "")
        if (
            not isinstance(label, str)
            or len(label) > 80
            or (label and not label.isprintable())
        ):
            raise ValueError("Érvénytelen zónanév")
        z["label"] = label.strip()
        number(z.setdefault("rain_limit", 0), 0, 50)
        number(z["minutes"], 1, 60)
        number(z["flow"], 0, 500)
        if type(z["enabled"]) != bool or type(z["adjust"]) != bool:
            raise ValueError
    if type(c["sun"]) != bool:
        raise ValueError
    return c


def legacy_week(c):
    late = not c["sun"] and c["time"] >= "12:00"
    return [
        dict(
            morning=d in c["days"] and not late,
            evening=d in c["days"] and late,
            dawn=c["sun"],
            am="05:00" if late else c["time"],
            pm=c["time"] if late else "20:00",
        )
        for d in range(7)
    ]


def validate_week(week):
    if not isinstance(week, list) or len(week) != 7:
        raise ValueError("A heti programhoz hét nap szükséges")
    for row in week:
        if any(type(row[k]) is not bool for k in ("morning", "evening", "dawn")):
            raise ValueError("Hibás kapcsolóállás")
        for key in ("am", "pm"):
            if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", row[key]):
                raise ValueError("Adj meg érvényes időpontot minden naphoz.")
        if (
            row["morning"]
            and row["evening"]
            and not row["dawn"]
            and row["am"] >= row["pm"]
        ):
            raise ValueError("Az esti időpont legyen később a reggelinél.")


def scheduled(c, date, sun, last):
    row = (c.get("week") or legacy_week(c))[date.weekday()]
    day = date.date().isoformat()
    for slot, key in (("morning", "am"), ("evening", "pm")):
        if not row[slot] or (last.get(slot) if isinstance(last, dict) else last) == day:
            continue
        if day < c.get("hold", "") or not any(matches(z, date.date(), slot) for z in c["zones"]):
            continue
        if slot == "morning" and row["dawn"]:
            if sun and sun.date() == date.date():
                yield slot, sun
            continue
        hour, minute = map(int, row[key].split(":"))
        yield (
            slot,
            date.replace(hour=hour, minute=minute, second=0, microsecond=0, fold=0),
        )


def next_run(c, now, sun, last):
    for offset in range(32):
        times = [
            t
            for _, t in scheduled(c, now + timedelta(days=offset), sun, last)
            if t >= now
        ]
        if times:
            return min(times)
    return None


def due_slots(c, now, sun, last):
    return [
        slot
        for slot, t in scheduled(c, now, sun, last)
        if 0 <= (now - t).total_seconds() < 60
    ]


def decision(c, temp, forecast, wet):
    if wet != "off":
        return 0, "Esőérzékelő aktív vagy nem elérhető"
    try:
        current = float(temp)
        low = float(forecast["templow"])
        high = float(forecast["temperature"])
        mm = float(forecast["precipitation"])
        if not all(map(isfinite, [current, low, high, mm])) or mm < 0 or high < low:
            raise ValueError
    except (ValueError, TypeError, KeyError):
        return 0, "Hiányos időjárási adatok"
    if min(current, low) <= c["frost"]:
        return 0, "Fagyvédelem"
    if mm >= c["rain"]:
        return 0, "Várható eső"
    return (
        120 if high >= 32 else 100 if high >= 25 else 75 if high >= 20 else 50
    ), "Öntözés engedélyezhető"


def dashboard_names(documents, ids):
    """Match literal card names only by exact switch ID, never by position."""
    candidates = {i: set() for i in ids}

    def scan(value):
        if isinstance(value, list):
            for item in value:
                scan(item)
        elif isinstance(value, dict):
            entity = value.get("entity", value.get("entity_id"))
            name = value.get("name")
            if (
                isinstance(entity, str)
                and entity in candidates
                and isinstance(name, str)
            ):
                name = name.strip()
                if 0 < len(name) <= 80 and not any(
                    s in name for s in ("{{", "[[", "{%", "\n", "\r")
                ):
                    candidates[entity].add(name)
            for item in value.values():
                scan(item)

    for doc in documents:
        scan(doc)
    return {i: next(iter(names)) for i, names in candidates.items() if len(names) == 1}


def zone_number(entity, attrs, fallback):
    value = str(attrs.get("zone", ""))
    if value.isdecimal() and int(value) > 0:
        return int(value)
    for source in (entity, attrs.get("friendly_name") or ""):
        match = re.search(r"sprinkler[ _-]*(\d+)", source, re.I)
        if match:
            return int(match[1])
    return fallback


def display_zone(number, *names):
    for name in names:
        if not isinstance(name, str):
            continue
        name = name.strip()
        if (
            not name
            or name.startswith("switch.")
            or re.fullmatch(
                r"(?:rain[ _-]*bird[ _-]*)?(?:sprinkler|spinkler)[ _-]*\d*", name, re.I
            )
        ):
            continue
        return name
    return f"{number}. zóna"


def clean_event(text):
    return re.sub(
        r"\b(?:switch\.)?(?:rain[ _-]*bird[ _-]*)?(?:sprinkler|spinkler)[ _-]*(\d+)\b",
        r"\1. zóna",
        text,
        flags=re.I,
    )


def zone_minutes(config, zone, factor, rain):
    """The common rain/frost interlock always takes precedence."""
    if not factor or not zone["enabled"]:
        return 0
    if not zone["adjust"]:
        return min(60, (zone["minutes"] * (100 + zone.get("percent", 0)) + 50) // 100)
    limit = min(config["rain"], zone.get("rain_limit") or config["rain"])
    if rain >= limit:
        return 0
    # Linear reduction, rounded once to whole controller minutes.
    value = zone["minutes"] * factor / 100 * (1 - rain / limit)
    return min(60, int(value + 0.5))


ALERTS = ("down", "up", "freeze", "start", "end", "delay", "adjust", "fault", "test")


def matches(z, day, slot):
    if not z["enabled"] or not z.get(slot, True) or not z.get(f"d{day.weekday()}", True):
        return False
    rule = z.get("rule")
    if rule == "interval":
        delta = (day - datetime.fromisoformat(z["anchor"]).date()).days
        return delta >= 0 and delta % z["interval"] == 0
    if rule in ("odd", "even"):
        return day.day % 2 == (1 if rule == "odd" else 0)
    return True


def calendar(c, now, sun, last):
    result = []
    for offset in range(7):
        stamp = now + timedelta(days=offset)
        day = stamp.date()
        row = c["week"][day.weekday()]
        slots = []
        for slot, key in (("morning", "am"), ("evening", "pm")):
            if not row[slot]:
                continue
            dawn = slot == "morning" and row["dawn"]
            start = (sun.strftime("%H:%M") if sun and sun.date() == day else "Napkelte") if dawn else row[key]
            zones = [z["id"] for z in c["zones"] if matches(z, day, slot)]
            if zones:
                past = last.get(slot) == day.isoformat() or (
                    not offset and start != "Napkelte" and start < now.strftime("%H:%M"))
                slots.append(dict(start=start, zones=zones, past=past))
        result.append(dict(day=day.isoformat(), slots=slots, held=day.isoformat() < c["hold"]))
    return result


def segment(zone, estimate):
    """Never extend an already split run when the weather changes."""
    total = min(estimate, zone.get("_limit", estimate))
    used = zone.get("_used", 0)
    minutes = min(max(0, total - used), zone["cycle"] or 60)
    follow = None
    if used + minutes < total:
        follow = dict(zone, _limit=total, _used=used + minutes)
    return minutes, follow
