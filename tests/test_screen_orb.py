"""The on-screen orb: which step it shows, and that tasks may only skip the plan when the user asked for them."""
import os

import pytest

from zoha import confirm as C
from zoha import freefall_bridge as F
from zoha import plugins
from zoha import screen_consent as S
from zoha import tools as T
from zoha.screen_view import StepTracker, label

plugins.load_all()
RUN = """[  0.264] turn 1: frame #1 age 246 ms, 1280x720, 98 KB -> gemini
[ 18.224] cmd 1.1  press win
[ 19.111] cmd 1.2  wait 500
[ 19.111] cmd 1.3  type "notepad\\n"
[ 19.112] cmd 1.4  click 640 180
[ 19.300]   gate: allow | 1 ms
[ 19.800]   gate: allow | 1 ms
[ 20.000]   gate: confirm | 1 ms
[ 20.100]   gate: allow | 1 ms
[ 20.200] result: done after 1 turn(s), 4 command(s): ok
"""


def seen(text, size):
    got = []
    t = StepTracker(lambda kind, **d: got.append((kind, d)))
    for i in range(0, len(text), size):
        t.feed(text[i:i + size])
    return got


@pytest.mark.parametrize("size", [1, 7, 10_000])
def test_it_shows_the_running_step_not_the_planned_ones(size):
    assert [(k, d["label"]) for k, d in seen(RUN, size)] == [
        ("think", "Looking at your screen"), ("act", "Opening the Start menu"), ("act", "Opening notepad"), ("act", "Clicking")]
    click = seen(RUN, size)[-1][1]
    assert click["x"] == 0.5 and click["y"] == 0.25


def test_windows_line_endings_and_a_step_printed_behind_a_question():
    text = ('[1.0] cmd 1.1  type "a"\n\n[confirm] type "a"  (why). Run it? [y/N] [1.5] cmd 1.2  press ctrl+s\n'
            '[2.0]   gate: confirm | 1 ms\n').replace("\n", "\r\n")
    assert [d["label"] for _, d in seen(text, 9999)] == ["Typing “a”", "Pressing Ctrl+S"]


def test_places_stay_on_the_screen_and_labels_stay_short():
    x = seen("[1.0] cmd 1.1  click 99999 -5\n", 99)[0][1]
    assert (x["x"], x["y"]) == (1.0, 0.0)
    assert len(label("type", '"' + "long " * 40 + '"')) < 45


# ── FREEFALL_PLAN_FIRST=false ────────────────────────────────────────────────
@pytest.fixture
def ran(monkeypatch, tmp_path):
    got = []
    monkeypatch.setattr(S, "DATA_DIR", tmp_path)
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setenv("FREEFALL_PROVIDER", "gemini:x")
    monkeypatch.setattr(F, "dry_run", lambda *a: got.append("dry") or F.DryResult(True, "Dry run.", ["click"]))
    monkeypatch.setattr(F, "start_live", lambda *a: got.append("live") or "Okay, starting.")
    monkeypatch.setattr(T.CTX, "screen_request", None)
    C.cancel()
    yield got
    C.cancel()


def ask(task="open notepad", by_user=True):
    T.CTX.screen_request = task if by_user else None
    return T.call_tool("screen_task", {"task": task})


def test_plan_is_read_out_by_default(ran, monkeypatch):
    monkeypatch.delenv("FREEFALL_PLAN_FIRST", raising=False)
    S.give("gemini:x")
    assert "Should I go ahead?" in ask() and ran == ["dry"]


def test_switched_off_the_users_own_request_starts_at_once(ran, monkeypatch):
    monkeypatch.setenv("FREEFALL_PLAN_FIRST", "false")
    S.give("gemini:x")
    assert ask() == "Okay, starting." and ran == ["live"]


def test_switched_off_the_ais_own_idea_is_still_read_out(ran, monkeypatch):
    monkeypatch.setenv("FREEFALL_PLAN_FIRST", "false")
    S.give("gemini:x")
    assert "Should I go ahead?" in ask(by_user=False) and ran == ["dry"]
    C.cancel()
    ask("open notepad")
    assert "Should I go ahead?" in T.call_tool("screen_task", {"task": "open notepad"})     # the permission is used up


def test_switched_off_consent_still_comes_first(ran, monkeypatch):
    monkeypatch.setenv("FREEFALL_PLAN_FIRST", "false")
    assert "send pictures" in ask() and ran == []
    assert C.apply() == "Okay, starting." and ran == ["live"]


# ── the window itself ────────────────────────────────────────────────────────
def test_the_window_lets_clicks_through_and_goes_away():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from zoha.ui.screen_orb import ScreenOrb
    app = QApplication.instance() or QApplication([])
    orb = ScreenOrb()
    orb.show_event("stop")
    assert not orb.isVisible()                                  # nothing was running: don't flash up
    orb.show_event("act", "Clicking", 0.5, 0.5)
    flags = orb.windowFlags()
    assert orb.isVisible() and flags & Qt.WindowTransparentForInput and flags & Qt.WindowDoesNotAcceptFocus
    QTest.qWait(700)
    g = app.primaryScreen().geometry()
    assert abs(orb.pos_.x() - g.center().x()) < 3 and abs(orb.pos_.y() - g.center().y()) < 3
    orb.show_event("act", "Clicking", 1.0, 0.5)
    QTest.qWait(700)
    assert orb.left and orb.geometry().right() <= g.right() + 49 # the label flips so it stays on the screen
    orb._linger.stop()
    orb._fade()
    QTest.qWait(900)
    assert not orb.isVisible() and not orb._timer.isActive()    # no work while idle
