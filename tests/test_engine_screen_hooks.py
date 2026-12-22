"""Engine glue for live screen tasks: "stop" ends a running task, and background questions are spoken
and then listened for without the wake word. (Skipped when the engine's audio packages aren't installed.)"""
import asyncio
import types

import pytest

engine = pytest.importorskip("zoha.engine")
from zoha import freefall_bridge as F  # noqa: E402


def test_stop_helper_returns_what_to_say(monkeypatch):
    monkeypatch.setattr(F, "stop_job", lambda: "Okay, I stopped the screen task.")
    assert engine._stop_screen_job() == "Okay, I stopped the screen task."


def test_stop_helper_is_quiet_when_nothing_runs_or_it_fails(monkeypatch):
    monkeypatch.setattr(F, "stop_job", lambda: None)
    assert engine._stop_screen_job() is None
    monkeypatch.setattr(F, "stop_job", lambda: 1 / 0)
    assert engine._stop_screen_job() is None


def test_announce_waits_for_quiet_speaks_then_listens():
    events, busy = [], [True, True, False]

    async def speak(text):
        events.append(("speak", text))

    fake = types.SimpleNamespace(
        _busy=lambda: busy.pop(0) if busy else False,
        emit=lambda name, **kw: events.append((name, kw.get("text"))),
        _set_state=lambda s: events.append(("state", s)),
        speaker=types.SimpleNamespace(speak=speak),
        _after_speaking=lambda voice: events.append(("listen", voice)),
    )
    asyncio.run(engine.ZohaEngine._announce(fake, "Before I press ctrl+w on your screen: closing a window. Should I go ahead?"))
    assert ("speak", "Before I press ctrl+w on your screen: closing a window. Should I go ahead?") in events
    assert events[-1] == ("listen", True)
    assert not busy                                    # it waited until Zoha wasn't busy


def test_announce_without_a_running_loop_is_a_no_op():
    fake = types.SimpleNamespace(loop=None)
    engine.ZohaEngine._announce_threadsafe(fake, "hello")   # must not raise


def test_screen_requests_skip_the_ai_only_when_switched_on(monkeypatch):
    from zoha import plugins
    plugins.load_all()
    said = "Over my screen, can you open Notepad and type hello?"
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    assert engine._screen_task_for(said) == "open Notepad and type hello"
    assert engine._screen_task_for("open notepad") is None
    monkeypatch.setenv("FREEFALL_ENABLED", "false")
    assert engine._screen_task_for(said) is None


def test_held_questions_are_spoken_whole():
    from zoha import confirm
    text = """On your screen I'd click, then type "hello". I'll ask again before anything risky."""
    out = confirm.request("x", text, lambda: "ok")
    confirm.cancel()
    assert engine._spoken(out) == text + " Should I go ahead?"
    assert engine._spoken("Note 'milk' saved, I'll remind you.") == "Note milk saved, I'll remind you."
