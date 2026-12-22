"""
What the data card shows. Turns a tool's plain-text result into a small card description; zoha/ui/data_card.py draws it.

Only tools that answer with data get a card. "Opened Spotify" doesn't need a window.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

TITLES = {"get_weather": "Weather", "system_status": "This PC", "get_datetime": "Time", "news_headlines": "News",
          "web_lookup": "From the web", "find_files": "Files", "read_notes": "Your notes", "list_timers": "Timers",
          "set_timer": "Timers", "set_reminder": "Timers", "list_unpaid": "Unpaid", "routine_list": "Routines"}
MAX_ROWS = 6


@dataclass
class Card:
    title: str
    big: str = ""                                     # the one thing to see from across the room
    sub: str = ""
    gauges: List[Tuple[str, float, str]] = field(default_factory=list)     # name, 0-100, detail
    rows: List[str] = field(default_factory=list)
    timers: bool = False                              # rows are live countdowns


def _short(text: str, n: int = 110) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _weather(r: str) -> Optional[Card]:
    now = re.match(r"Now in (.+?): (-?\d+)°C \(feels (-?\d+)°C\), (.+?), humidity (\d+)%, wind (\d+) km/h\.\s*(.*)", r, re.S)
    if now:
        place, t, feels, sky, hum, wind, rest = now.groups()
        return Card("Weather", f"{t}°", f"{sky.capitalize()} in {place}",
                    rows=[f"Feels like {feels}°, humidity {hum}%, wind {wind} km/h", *([_short(rest)] if rest else [])])
    day = re.match(r"(Tomorrow|Today): (.*?), (-?\d+)–(-?\d+)°C, (\d+)% chance of rain", r)
    if day:
        when, sky, lo, hi, rain = day.groups()
        return Card("Weather", f"{lo}–{hi}°", f"{sky.capitalize()} {when.lower()}", gauges=[("Rain", float(rain), f"{rain}%")])
    return None


def _status(r: str) -> Optional[Card]:
    found = []
    for name, rx in (("CPU", r"CPU (\d+)%"), ("Memory", r"RAM (\d+)% \(([^)]+)\)"), ("Disk", r"system disk (\d+)% full \(([^)]+)\)"),
                     ("GPU", r"GPU .+? at (\d+)% load, .*?(\d+°C)"), ("Battery", r"battery (\d+)% \(([^)]+)\)")):
        m = re.search(rx, r)
        if m:
            extra = m.group(2) if m.lastindex > 1 else ""
            found.append((name, float(m.group(1)), f"{m.group(1)}%" + (f", {extra}" if extra else "")))
    up = re.search(r"uptime ([\dhm ]+)", r)
    return Card("This PC", gauges=found, rows=[f"On for {up.group(1).strip()}"] if up else []) if found else None


def _time(r: str) -> Optional[Card]:
    m = re.match(r"It's (\d+:\d+ [AP]M), (.+?)\.?$", r)
    return Card("Time", m.group(1), m.group(2)) if m else None


def _unpaid(r: str) -> Optional[Card]:
    m = re.match(r"(.+)\. Total (.+?)\.?$", r, re.S)
    return Card("Unpaid", m.group(2), rows=_cut([_short(x) for x in m.group(1).split("; ")])) if m else None


def _files(r: str) -> Optional[Card]:
    if not r.startswith("Matches:"):
        return None
    paths = [re.split(r"[\\/]", p.strip()) for p in r.splitlines()[1:] if p.strip()]
    return Card("Files", rows=_cut([p[-1] + (f", in {p[-2]}" if len(p) > 1 and p[-2] else "") for p in paths]))


def _cut(rows: List[str]) -> List[str]:
    return rows if len(rows) <= MAX_ROWS else rows[:MAX_ROWS] + [f"and {len(rows) - MAX_ROWS} more"]


def build(tool: str, result: str) -> Optional[Card]:
    """The card for this result, or None when there is nothing worth a window."""
    r = (result or "").strip()
    if tool not in TITLES or not r or r.startswith(("Error", "NOT DONE YET", "No files", "No notes", "Nobody")):
        return None
    if tool in ("set_timer", "set_reminder", "list_timers"):
        return Card("Timers", timers=True)
    special = {"get_weather": _weather, "system_status": _status, "get_datetime": _time, "list_unpaid": _unpaid, "find_files": _files}.get(tool)
    card = special(r) if special else None
    if card:
        return card
    lines = [ln.strip() for ln in r.splitlines() if ln.strip()]
    sub = lines.pop(0).rstrip(":") if len(lines) > 1 and lines[0].endswith(":") else ""
    lines = [re.sub(r"^(?:[-•*]\s+|\d+[.)]\s+)", "", ln) for ln in lines]
    rows = _cut([_short(ln) for ln in lines])
    return Card(TITLES[tool], sub=_short(sub, 60) if sub.lower() not in ("headlines", TITLES[tool].lower()) else "", rows=rows)


def countdown(seconds: float) -> str:
    s = max(0, int(round(seconds)))
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
