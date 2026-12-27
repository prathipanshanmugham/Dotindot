"""What day it is in India. Servers run on UTC, which is still on yesterday until 5:30 in the morning here (and on last month on the 1st)."""
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

IST = timezone(timedelta(hours=5, minutes=30))


def ist_today() -> date:
    return datetime.now(IST).date()


def utc_today() -> date:
    """The day AI providers bill by. Only for what they report; everything of ours goes by the day in India."""
    return datetime.now(timezone.utc).date()


def ist_day(moment) -> str:
    """The day in India of a saved moment: "2026-11-30T20:30:00+00:00" → "2026-12-01". A plain day stays as it is."""
    s = str(moment or "")
    if len(s) <= 10:
        return s
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return s[:10]
    return (d.astimezone(IST) if d.tzinfo else d).date().isoformat()


def ist_minute(moment) -> str:
    """A saved moment on the clock in India, for downloads: "2026-12-24T10:08:31+00:00" → "2026-12-24 15:38"."""
    try:
        d = datetime.fromisoformat(str(moment or "").replace("Z", "+00:00"))
    except ValueError:
        return str(moment or "")[:16].replace("T", " ")
    return (d.astimezone(IST) if d.tzinfo else d).strftime("%Y-%m-%d %H:%M")


def ist_span(first: Optional[str], last: Optional[str]) -> dict:
    """A database filter for saved moments: from the start of the first of these days in India to the end of the last."""
    def start(day: str, plus: int = 0) -> str:
        d = datetime.combine(date.fromisoformat(day[:10]), datetime.min.time(), IST) + timedelta(days=plus)
        return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return {**({"$gte": start(first)} if first else {}), **({"$lt": start(last, 1)} if last else {})}


def read_day(text) -> Optional[str]:
    """A day the way sheets and exports write it, day first as in India: 24/12/2026, 24-12-26, 24 Dec 2026, 2026-12-24T10:15 → "2026-12-24".
    None when it isn't a date."""
    s = re.sub(r"\s+", " ", str(text or "").strip())
    tries = []
    m = re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", s)
    if m:
        tries = [(m[1], m[2], m[3])]
    else:
        m = re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)", s)
        if m:
            tries = [(m[3], m[2], m[1]), (m[3], m[1], m[2])]           # 12/24/2026 can only be month first
        else:
            m = re.match(r"(\d{1,2})(?:st|nd|rd|th)?[ -]([A-Za-z]{3,9})\.?,?[ -](\d{4}|\d{2})(?!\d)", s)
            n = re.match(r"([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})(?!\d)", s)
            day, month, year = (m[1], m[2], m[3]) if m else (n[2], n[1], n[3]) if n else (None, "", None)
            months = "jan feb mar apr may jun jul aug sep oct nov dec".split()
            if day and month[:3].lower() in months:
                tries = [(year, months.index(month[:3].lower()) + 1, day)]
    for y, mo, d in tries:
        try:
            return date(int(y) + (2000 if len(str(y)) == 2 else 0), int(mo), int(d)).isoformat()
        except ValueError:
            continue
    return None
