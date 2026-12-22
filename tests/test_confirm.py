"""The shared ask-first gate: only a clear yes runs an action; anything else cancels it and says no."""
import time

import pytest

from zoha import confirm as C


@pytest.fixture(autouse=True)
def clean():
    C.cancel()
    yield
    C.cancel()


def test_yes_runs_the_action_once_and_skips_on_cancel():
    ran, cancelled = [], []
    C.request("k", "Do it?", lambda: ran.append(1) or "done", on_cancel=lambda: cancelled.append(1))
    assert C.apply() == "done" and ran == [1] and cancelled == []
    assert "ran out of time" in C.apply()     # nothing left to run a second time


def test_cancel_calls_on_cancel_and_nothing_runs():
    ran, cancelled = [], []
    C.request("k", "Do it?", lambda: ran.append(1) or "done", on_cancel=lambda: cancelled.append(1))
    C.cancel()
    assert cancelled == [1] and C.pending() is None
    assert "ran out of time" in C.apply() and ran == []


def test_a_newer_request_cancels_the_older_one():
    cancelled = []
    C.request("a", "A?", lambda: "a", on_cancel=lambda: cancelled.append("a"))
    C.request("b", "B?", lambda: "b")
    assert cancelled == ["a"] and C.pending()["kind"] == "b"


def test_custom_window_expires(monkeypatch):
    t0 = time.time()
    C.request("k", "Do it?", lambda: "done", window=55)
    monkeypatch.setattr(C.time, "time", lambda: t0 + 56)
    assert C.pending() is None
    assert "ran out of time" in C.apply()


def test_default_window_is_five_minutes(monkeypatch):
    t0 = time.time()
    C.request("k", "Do it?", lambda: "done")
    monkeypatch.setattr(C.time, "time", lambda: t0 + 299)
    assert C.pending() is not None
    monkeypatch.setattr(C.time, "time", lambda: t0 + 301)
    assert C.pending() is None


def test_on_cancel_errors_never_break_cancel():
    C.request("k", "Do it?", lambda: "done", on_cancel=lambda: 1 / 0)
    C.cancel()
    assert C.pending() is None
