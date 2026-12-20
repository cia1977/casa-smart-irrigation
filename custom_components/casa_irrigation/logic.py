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
