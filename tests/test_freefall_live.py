"""Stage 2: live screen tasks. A live run starts only from an explicit yes, Freefall's own risky-step questions
become spoken yes/no questions, anything but a clear yes answers "no", and "stop" ends it at once."""
import pathlib
import sys
import time

import pytest

from zoha import confirm as C
from zoha import freefall_bridge as F
from zoha import tools as T

FAKE = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_freefall.py"


def wait_for(cond, secs=10.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def said(monkeypatch):
    spoken = []
    monkeypatch.setattr(T.CTX, "announce", spoken.append, raising=False)
    monkeypatch.setenv("FREEFALL_EXE", f'"{sys.executable}" "{FAKE}"')
    C.cancel()
    yield spoken
    F.stop_job()
    C.cancel()


def mode(monkeypatch, m):
    monkeypatch.setenv("FAKE_FREEFALL_MODE", m)


def finished():
    return not F.job_running()


# ── command line ─────────────────────────────────────────────────────────────
def test_live_argv_is_live_with_freefalls_confirmations_kept():
    argv = F.build_argv("close it", "gemini:gemini-3.5-flash-lite", live=True)
    assert "--live" in argv and "--yes-live" in argv
    assert "--dry-run" not in argv and "--no-confirm" not in argv
    assert argv[argv.index("--decider") + 1] == "local"


def test_dry_argv_is_never_live():
    argv = F.build_argv("close it", "gemini:gemini-3.5-flash-lite")
    assert "--dry-run" in argv and "--live" not in argv and "--yes-live" not in argv


# ── spoken plan ──────────────────────────────────────────────────────────────
def test_spoken_steps_drop_coordinates_and_noise():
    out = ('[0.1] cmd 1.1  say "hi"\n[0.1] cmd 1.2  move 640 360\n[0.1] cmd 1.3  click 640 360\n'
           '[0.1] cmd 1.4  click 700 100\n[0.1] cmd 1.5  type "hello 2 you"\n[0.1] cmd 1.6  press ctrl+s\n'
           '[0.1] cmd 1.7  press #12 (button "Send")\n[0.1] cmd 1.8  done "ok"\n')
    assert F.spoken_steps(out) == ["click", 'type "hello 2 you"', "press ctrl+s", 'press (button "Send")']


# ── live run, start to finish ────────────────────────────────────────────────
def test_start_returns_at_once_and_announces_the_result(said, monkeypatch):
    mode(monkeypatch, "ok")
    t0 = time.time()
    msg = F.start_live("open notepad", "fake:demo", 30)
    assert time.time() - t0 < 2 and "stop" in msg.lower()
    assert wait_for(finished)
    assert wait_for(lambda: said) and said[-1].startswith("Done on your screen")


def test_only_one_job_at_a_time(said, monkeypatch):
    mode(monkeypatch, "hang")
    F.start_live("open notepad", "fake:demo", 30)
    assert "already doing a screen task" in F.start_live("open paint", "fake:demo", 30)
    assert "already doing a screen task" in F.run_task("open paint", "fake:demo", 30)


def test_stop_kills_the_job_quietly(said, monkeypatch):
    mode(monkeypatch, "hang")
    F.start_live("open notepad", "fake:demo", 30)
    assert wait_for(F.job_running)
    t0 = time.time()
    msg = F.stop_job()
    assert msg and "stopped" in msg.lower() and time.time() - t0 < 6
    assert finished()
    time.sleep(0.3)
    assert not any(s.startswith("Done") for s in said)   # the caller says "stopped"; no second announcement
    assert F.stop_job() is None                          # nothing left to stop


def test_live_timeout_stops_it_and_says_so(said, monkeypatch):
    mode(monkeypatch, "hang")
    F.start_live("open notepad", "fake:demo", 1)
    assert wait_for(finished, 8)
    assert wait_for(lambda: said) and "taking too long" in said[-1]


# ── Freefall's risky-step questions, answered by voice ──────────────────────
def test_risky_step_becomes_a_spoken_question_and_yes_answers_y(said, monkeypatch):
    mode(monkeypatch, "confirm")
    F.start_live("close the window", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    assert C.pending()["kind"] == "screen_step"
    assert "press ctrl+w" in said[-1] and "Should I go ahead?" in said[-1]
    C.apply()                                            # the engine does this after the user's clear yes
    assert wait_for(finished)
    assert wait_for(lambda: said[-1].startswith("Done")) and "closed the window" in said[-1]


def test_anything_but_yes_answers_n(said, monkeypatch):
    mode(monkeypatch, "confirm")
    F.start_live("close the window", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    C.cancel()                                           # the engine does this for "no", or for any other sentence
    assert wait_for(finished)
    assert wait_for(lambda: "left the window open" in said[-1])


def test_each_question_needs_its_own_yes(said, monkeypatch):
    mode(monkeypatch, "confirm2")
    F.start_live("close two windows", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    first = C.pending()
    C.apply()
    assert wait_for(lambda: C.pending() is not None and C.pending()["t"] != first["t"])
    C.cancel()
    assert wait_for(finished)
    assert wait_for(lambda: "left the window open" in said[-1])


def test_a_late_yes_after_freefall_moved_on_does_nothing(said, monkeypatch):
    mode(monkeypatch, "moveon")
    F.start_live("close the window", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    held = C.pending()
    assert wait_for(lambda: C.pending() is None, 5)      # Freefall refused on its own, so the question is withdrawn
    assert "timed out" in held["action"]().lower()       # a yes now would answer nothing
    assert wait_for(finished)


def test_stop_while_a_question_is_open_withdraws_it(said, monkeypatch):
    mode(monkeypatch, "confirm")
    F.start_live("close the window", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    assert F.stop_job()
    assert C.pending() is None and finished()


def test_question_window_is_shorter_than_freefalls_own_timeout(said, monkeypatch):
    mode(monkeypatch, "confirm")
    F.start_live("close the window", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    assert C.pending()["window"] < 60


def test_failure_from_the_last_line_has_one_period():
    job = F.LiveJob("x", "fake:demo", 30)
    job.proc = type("P", (), {"returncode": 2})()
    job.output = "refusing --live: pick a real model for --live.\n"
    assert job.result() == "The screen task stopped: refusing --live: pick a real model for --live."


# ── the 22 Dec voice test ────────────────────────────────────────────────────
def test_question_survives_the_next_planned_steps(said, monkeypatch):
    """Freefall printed its next steps while the question was open. Zoha dropped the question, so the yes did nothing."""
    mode(monkeypatch, "stream")
    F.start_live("write hello somewhere", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    time.sleep(1.0)                                      # the extra lines have arrived by now
    assert C.pending() is not None and 'type "notepad" and press Enter' in said[-1]
    C.apply()
    assert wait_for(finished) and wait_for(lambda: said[-1].startswith("Done")), said


def test_no_answer_becomes_a_no_and_the_job_ends(said, monkeypatch):
    monkeypatch.setattr(F, "PROMPT_WINDOW", 1.5)
    mode(monkeypatch, "stream")
    F.start_live("write hello somewhere", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    assert wait_for(finished, 8), "it hung after the refusal"
    assert C.pending() is None and wait_for(lambda: "type denied" in said[-1])


def test_starting_an_app_from_the_agreed_plan_does_not_ask_twice(said, monkeypatch):
    mode(monkeypatch, "launch")
    F.start_live("open notepad", "fake:demo", 30, ("notepad",))
    assert wait_for(finished) and wait_for(lambda: said and said[-1].startswith("Done"))
    assert not any("Should I go ahead?" in s for s in said)


def test_an_app_that_was_not_in_the_plan_still_asks(said, monkeypatch):
    mode(monkeypatch, "launch")
    F.start_live("open paint", "fake:demo", 30, ("paint",))
    assert wait_for(lambda: C.pending() is not None)


def plan(*steps):
    return "".join(f"[  0.1] cmd 1.{i}  {s}\n" for i, s in enumerate(steps, 1))


def test_which_steps_count_as_starting_an_app():
    assert F.launches(plan("press win", 'type "notepad\\n"', "wait 500", 'type "hello"')) == ("notepad",)
    assert F.launches(plan("press win", 'type "notepad"', "press return", "press ctrl+n")) == ("notepad",)
    assert F.launches(plan("click 5 5", 'type "send this\\n"')) == ()            # Enter in some other window
    assert F.launches(plan("press win", 'type "hello"', 'type "x"', "press return")) == ()
    assert F.launches(plan("press win", 'type "powershell\\n"')) == ()           # shells always ask
    assert F.launches(plan("press win", 'type "https://a.b/c\\n"')) == ()


def test_typing_refuses_private_files():
    for title in (".env - Notepad", "*.env - Notepad", "server.pem - Notepad"):
        assert T.PRIVATE_FILE.search(title)
    assert not T.PRIVATE_FILE.search("Untitled - Notepad") and not T.PRIVATE_FILE.search("environment plan - Word")


def test_the_orb_follows_the_run(said, monkeypatch):
    shown = []
    monkeypatch.setattr(T.CTX, "screen", lambda kind, **d: shown.append((kind, d.get("label"))), raising=False)
    mode(monkeypatch, "stream")
    F.start_live("open it", "fake:demo", 30)
    assert wait_for(lambda: ("ask", "Waiting for your yes") in shown)
    C.apply()
    assert wait_for(finished) and wait_for(lambda: shown[-1] == ("done", "Done")), shown
    assert ("act", "Opening the Start menu") in shown


def test_a_broken_orb_never_breaks_the_task(said, monkeypatch):
    monkeypatch.setattr(T.CTX, "screen", lambda kind, **d: 1 / 0, raising=False)
    mode(monkeypatch, "stream")
    F.start_live("open it", "fake:demo", 30)
    assert wait_for(lambda: C.pending() is not None)
    C.apply()
    assert wait_for(finished) and wait_for(lambda: said[-1].startswith("Done"))


def test_an_app_the_user_named_does_not_ask_again(said, monkeypatch):
    mode(monkeypatch, "launch")
    F.start_live("Open Notepad and type hello", "fake:demo", 30)
    assert wait_for(finished) and wait_for(lambda: said and said[-1].startswith("Done"))
    assert not any("Should I go ahead?" in s for s in said)
