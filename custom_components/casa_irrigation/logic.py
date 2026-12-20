import re
from datetime import timedelta, datetime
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
    for d in c["days"]:
        number(d, 0, 6)
    if datetime.strptime(c["time"], "%H:%M").strftime("%H:%M") != c["time"]:
        raise ValueError("Hibás időpont")
    number(c["pause"], 10, 600)
    number(c["rain"], 1, 50)
    number(c["frost"], 2, 12)
    for z in c["zones"]:
        label = z.get("label", "")
        if (
            not isinstance(label, str)
            or len(label) > 80
            or (label and not label.isprintable())
        ):
            raise ValueError("Érvénytelen zónanév")
        z["label"] = label.strip()
        number(z["minutes"], 1, 60)
        number(z["flow"], 0, 500)
        if type(z["enabled"]) != bool or type(z["adjust"]) != bool:
            raise ValueError
    if type(c["sun"]) != bool:
        raise ValueError
    return c


def next_run(c, now, sun, last):
    if c["sun"]:
        if (
            not sun
            or sun <= now
            or sun.weekday() not in c["days"]
            or last == sun.date().isoformat()
        ):
            return None
        return sun
    h, m = map(int, c["time"].split(":"))
    for offset in range(8):
        t = (now + timedelta(days=offset)).replace(
            hour=h, minute=m, second=0, microsecond=0
        )
        if t >= now and t.weekday() in c["days"] and last != t.date().isoformat():
            return t
    return None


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


def plan(c, factor, zone=None):
    return [
        (
            z,
            min(
                60, max(1, round(z["minutes"] * (factor if z["adjust"] else 100) / 100))
            ),
        )
        for z in c["zones"]
        if factor and z["enabled"] and (not zone or zone == z["id"])
    ]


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
