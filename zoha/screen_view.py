"""
Turns Freefall's printed progress into simple events for the on-screen orb (zoha/ui/screen_orb.py).

Freefall prints a whole batch of planned steps ("cmd 2.1 click 640 360") before it runs them, then one "gate:" line as
each step finishes. The orb must show the step being done NOW, so the steps wait in a queue that the finished lines move on.

An event is a dict: kind = think | act | ask | done | stop | error, label = short text, and for steps with a place on the
screen x, y = 0..1 (fractions of the screen, so display scaling doesn't matter).
"""

from __future__ import annotations

import re
from collections import deque
from typing import Callable, Optional, Tuple

_TURN = re.compile(r"\]\s*turn \d+: .*?(\d+)x(\d+), ")
_CMD = re.compile(r"\]\s*cmd\s+\d+\.\d+\s+(\w+)[ \t]*(.*)$")
_FINISHED = re.compile(r"\]\s+(?:gate:|DENIED |SKIPPED |REFUSED )")
_SILENT = {"say", "done", "note", "task", "answer", "inspect", "circle", "arrow", "highlight", "clear", "box", "point"}
_WITH_PLACE = {"click", "double", "triple", "rightclick", "right_click", "right", "move", "drag", "hold", "scroll"}
_WIN = re.compile(r"(?:win|cmd|super)", re.I)
_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win", "cmd": "Win", "return": "Enter", "enter": "Enter",
          "esc": "Esc", "escape": "Esc", "tab": "Tab", "space": "Space", "backspace": "Backspace", "delete": "Delete"}


def _clip(s: str, n: int = 26) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _keys(combo: str) -> str:
    return "+".join(_NAMES.get(k.lower(), k.upper() if len(k) == 1 else k.capitalize()) for k in combo.split("+") if k)


def label(verb: str, args: str, after_win: bool = False) -> str:
    text = re.search(r'"(.*)"', args)
    words = re.sub(r"\\[nt]", " ", text.group(1)).replace('\\"', '"') if text else ""
    if verb == "type":
        return f"Opening {_clip(words)}" if after_win else f"Typing “{_clip(words)}”"
    if verb == "press":
        if _WIN.fullmatch(args.strip()):
            return "Opening the Start menu"
        return f"Pressing {_clip(words)}" if words else f"Pressing {_keys(args.strip().split(' ')[0])}"
    if verb == "open":
        return f"Opening {_clip(words)}"
    return {"click": "Clicking", "double": "Double-clicking", "drag": "Dragging", "scroll": "Scrolling", "move": "Moving there",
            "right": "Right-clicking", "rightclick": "Right-clicking", "right_click": "Right-clicking"}.get(verb, "Working")


def place(verb: str, args: str, shot: Tuple[int, int]) -> Optional[Tuple[float, float]]:
    if verb not in _WITH_PLACE:
        return None
    m = re.match(r"(-?\d+(?:\.\d+)?)[ ,]+(-?\d+(?:\.\d+)?)", args)
    if not m:
        return None
    return tuple(min(1.0, max(0.0, float(v) / size)) for v, size in zip(m.groups(), shot))  # type: ignore[return-value]


class StepTracker:
    """feed() raw output in any chunks; calls show(kind, **data) whenever what the orb should display changes."""

    def __init__(self, show: Callable[..., None]):
        self.show = show
        self._buf = ""
        self._shot = (1280, 720)
        self._steps: deque = deque()          # (verb, args) still to finish, the first one is running
        self._after_win = False

    def feed(self, text: str) -> None:
        self._buf += text
        *lines, self._buf = self._buf.split("\n")
        for line in lines:
            self._line(line.rstrip("\r"))

    def _line(self, line: str) -> None:
        m = _TURN.search(line)
        if m:
            self._shot = (max(1, int(m.group(1))), max(1, int(m.group(2))))
            self._steps.clear()
            self.show("think", label="Looking at your screen")
            return
        m = _CMD.search(line)
        if m:
            if m.group(1) not in _SILENT:
                self._steps.append((m.group(1), m.group(2).strip()))
                if len(self._steps) == 1:
                    self.current()
            return
        if _FINISHED.search(line) and self._steps:
            verb, args = self._steps.popleft()
            if verb != "wait":
                self._after_win = verb == "press" and bool(_WIN.fullmatch(args))
            self.current()

    def current(self) -> None:
        """(Re)show the running step; also used after a question was answered."""
        if not self._steps:
            return
        verb, args = self._steps[0]
        if verb == "wait":
            return
        data = {"label": label(verb, args, self._after_win)}
        at = place(verb, args, self._shot)
        if at:
            data["x"], data["y"] = at
        self.show("act", **data)
