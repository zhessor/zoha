"""
One shared "ask first" gate for actions that leave the computer (publishing a site, and so on).

The AI can only REQUEST an action. It gets back a sentence to read out and the action is held for
5 minutes. The engine runs it only when the user's very next message is a clear yes; any other
message cancels it, so a later "yes" can never trigger something old.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Callable, Optional

WINDOW = 5 * 60
YES_RX = re.compile(r"^\W*(?:yes|yeah|yep|yup|sure|ok(?:ay)?|go ahead|do it|haan|ha|kar do|confirm(?:ed)?|please do|proceed)\W*(?:please|now|zoha)?\W*$", re.I)
NO_RX = re.compile(r"^\W*(?:no|nope|nah|nahi|cancel|don'?t|stop|wait|never ?mind|not now|rehne do)\b", re.I)

_lock = threading.Lock()
_pending: Optional[dict] = None


def request(kind: str, summary: str, action: Callable[[], str], on_cancel: Optional[Callable[[], None]] = None,
            window: float = WINDOW) -> str:
    """Hold `action` until the user says yes. Returns what the AI must ask, word for word.

    `on_cancel` runs when the request is cancelled or replaced by a newer one (never after a yes).
    `window` is how long a yes still counts, in seconds."""
    global _pending
    with _lock:
        old, _pending = _pending, {"kind": kind, "summary": summary, "action": action, "on_cancel": on_cancel,
                                   "t": time.time(), "window": window}
    _cancelled(old)
    return f"NOT DONE YET. Ask the user exactly: '{summary} Should I go ahead?' and then wait for their answer. Do nothing else."


def _alive(p: Optional[dict]) -> bool:
    return bool(p) and time.time() - p["t"] < p.get("window", WINDOW)


def _cancelled(p: Optional[dict]) -> None:
    if p and p.get("on_cancel"):
        try:
            p["on_cancel"]()
        except Exception:  # noqa: BLE001 - a cancel hook must never break the gate
            pass


def pending() -> Optional[dict]:
    with _lock:
        if _alive(_pending):
            return dict(_pending)
    return None


def is_yes(text: str) -> bool:
    return bool(YES_RX.match(text or ""))


def is_no(text: str) -> bool:
    return bool(NO_RX.match(text or "")) and len((text or "").split()) <= 3


def cancel() -> None:
    global _pending
    with _lock:
        p, _pending = _pending, None
    _cancelled(p)


def apply() -> str:
    """Run the held action once (only the engine calls this, after a yes)."""
    global _pending
    with _lock:
        p, _pending = _pending, None
    if not _alive(p):
        _cancelled(p)
        return "Error: that request ran out of time, so nothing was done. Ask me again."
    try:
        return p["action"]()
    except Exception as e:  # noqa: BLE001
        return f"Error: it didn't work ({type(e).__name__}). Nothing else was changed."
