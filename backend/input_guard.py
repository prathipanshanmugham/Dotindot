"""Looks at every request before the rest of the app does.

One odd entry used to be saved as it came: a day like 2026-13-45, a number that isn't one, a hidden zero character. Nothing went wrong
until a page had to work with it, and then that page failed for everyone. Now it is turned away with a plain message, whoever sends it:
a person, a connected app or an AI.
"""
import json
import re
from datetime import date
from typing import Optional
from urllib.parse import parse_qsl

from starlette.responses import JSONResponse

DAY = re.compile(r"\d{4}-\d{2}-\d{2}(?=$|[T ])")
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])$")
# What holds a day, by the field's name. runs_on is the name of a server.
DAY_FIELD = re.compile(r"(^|_)date$|^date_(from|to|of_birth)$|_on$|_expiry$|^(effective_from|valid_until|valid_till|week_start|last_working_day|probation_end|last_password_changed)$")
NOT_A_DAY = {"runs_on"}
MONTH_FIELD = {"month", "pay_month"}
DAY_PARAM = {"date", "date_from", "date_to", "week"}
MONTH_PARAM = {"month", "month_from", "month_to"}
SPAN_PARAM = {"start", "end"}                            # a day in most lists, a month in Growth
OWN_CHECKS = ("/api/intake/", "/api/payments/")          # other companies' systems send these in their own way
SKIP = ("/api/mcp", "/api/ai/mcp", "/api/oauth/", "/api/intake/meta")        # not our format; what an AI then asks for comes through here again (Meta's news is signed, and read in meta_api)
MAX_INT = 2 ** 63 - 1                                    # the largest whole number the database holds
MAX_DECIMAL = 1e15                                       # beyond any amount of money; two huge ones add up to "infinity", which no page can show

HIDDEN = "That text has a hidden character the app can't store. Type it again instead of pasting it."


class Refused(ValueError):
    pass


def _label(name: str) -> str:
    return name.replace("_", " ").strip().capitalize()


def day_problem(name: str, v: str, first_year: int = 1900) -> Optional[str]:
    """None when v is a real day (with or without a time after it), otherwise what to tell the person."""
    v = v.strip()
    try:
        if not DAY.match(v):
            raise ValueError
        d = date.fromisoformat(v[:10])
    except ValueError:
        return f"{_label(name)}: use a real date (YYYY-MM-DD), like 2026-11-30"
    return None if first_year <= d.year <= 2100 else f"{_label(name)}: pick a year from {first_year} to 2100"


def month_problem(name: str, v: str, first_year: int = 1900) -> Optional[str]:
    v = v.strip()
    if DAY.match(v):
        return day_problem(name, v, first_year)
    if not MONTH.match(v):
        return f"{_label(name)}: use a month (YYYY-MM), like 2026-11"
    return None if first_year <= int(v[:4]) <= 2100 else f"{_label(name)}: pick a year from {first_year} to 2100"


def address_problem(path: str, query: str) -> Optional[str]:
    if "\x00" in path:
        return "That address isn't valid"
    for k, v in parse_qsl(query, keep_blank_values=True):
        if "\x00" in v or "\x00" in k:
            return HIDDEN
        if not v.strip():
            continue
        # a report over two thousand years would keep the whole app busy, so the filters start at 2000
        by_month = k in MONTH_PARAM or (k in SPAN_PARAM and len(v.strip()) == 7)
        p = month_problem(k, v, 2000) if by_month else day_problem(k, v, 2000) if k in DAY_PARAM or k in SPAN_PARAM else None
        if p:
            return p
    return None


def _whole(s: str) -> int:
    if len(s) > 20 or abs(int(s)) > MAX_INT:
        raise Refused("One of the numbers is too large")
    return int(s)


def _decimal(s: str) -> float:
    x = float(s)
    if not abs(x) <= MAX_DECIMAL:                        # also true for infinity
        raise Refused("One of the numbers is too large")
    return x


def _no_number(s: str):
    raise Refused("One of the numbers isn't a number")


def body_problem(raw: bytes, days: bool = True) -> Optional[str]:
    try:
        data = json.loads(raw, parse_int=_whole, parse_float=_decimal, parse_constant=_no_number)
    except Refused as e:
        return str(e)
    except RecursionError:
        return "That has too many levels inside each other"
    except ValueError:
        return None                                      # not JSON at all: the app itself says so
    todo = [(None, data)]
    while todo:
        name, v = todo.pop()
        if isinstance(v, dict):
            for k, x in v.items():
                if "\x00" in k:
                    return HIDDEN
                if k == "rows" and isinstance(x, list):  # a pasted or uploaded table: each import reads several date styles itself
                    todo.extend((None, y) for r in x for y in (r.values() if isinstance(r, dict) else [r]))
                else:
                    todo.append((k, x))
        elif isinstance(v, list):
            todo.extend((name if not isinstance(x, (dict, list)) else None, x) for x in v)
        elif isinstance(v, str):
            if "\x00" in v:
                return HIDDEN
            if days and name and v.strip():
                p = month_problem(name, v) if name in MONTH_FIELD else day_problem(name, v) if DAY_FIELD.search(name) and name not in NOT_A_DAY else None
                if p:
                    return p
    return None


class InputGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")
        problem = address_problem(path, (scope.get("query_string") or b"").decode("latin-1"))
        if not problem and scope["method"] in ("POST", "PUT", "PATCH", "DELETE") and not path.startswith(SKIP):
            kind = dict(scope.get("headers") or []).get(b"content-type", b"").lower()
            if not kind.startswith((b"multipart/", b"application/x-www-form-urlencoded")):
                first, raw, more = None, bytearray(), True
                while more:
                    first = await receive()
                    if first["type"] != "http.request":  # the person closed the page meanwhile
                        break
                    raw += first.get("body", b"")
                    more = first.get("more_body", False)
                if first["type"] != "http.request":
                    return
                body, given, real = bytes(raw), [], receive

                async def receive():
                    if not given:
                        given.append(1)
                        return {"type": "http.request", "body": body, "more_body": False}
                    return await real()

                if body.lstrip()[:1] in (b"{", b"["):
                    problem = body_problem(body, days=not path.startswith(OWN_CHECKS))
        if problem:
            return await JSONResponse(status_code=400, content={"detail": problem})(scope, receive, send)
        await self.app(scope, receive, send)
