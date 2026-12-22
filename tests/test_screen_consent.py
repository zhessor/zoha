"""Stage 3: no picture of the screen leaves the PC before a spoken yes, and the yes can be taken back."""
import pytest

from zoha import confirm as C
from zoha import freefall_bridge as F
from zoha import intents, plugins
from zoha import screen_consent as S
from zoha import tools as T

plugins.load_all()
GEMINI = "gemini:gemini-3.5-flash-lite"


@pytest.fixture
def ran(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(S, "DATA_DIR", tmp_path)
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setenv("FREEFALL_PROVIDER", GEMINI)
    monkeypatch.setattr(F, "dry_run", lambda *a: seen.append("dry") or F.DryResult(True, "Dry run.", ["click"]))
    monkeypatch.setattr(F, "start_live", lambda *a: seen.append("live") or "Okay, doing it on your screen now.")
    C.cancel()
    yield seen
    C.cancel()


def ask():
    return T.call_tool("screen_task", {"task": "open notepad"})


def test_first_task_names_the_company_and_starts_nothing(ran):
    out = ask()
    assert "Google Gemini" in out and "Should I go ahead?" in out
    assert ran == [] and C.pending()["kind"] == "screen_consent"


def test_yes_to_consent_only_plans_and_the_plan_needs_its_own_yes(ran):
    ask()
    out = C.apply()
    assert ran == ["dry"] and "Should I go ahead?" in out and C.pending()["kind"] == "screen_task"
    C.apply()
    assert ran == ["dry", "live"]


def test_no_is_not_remembered_and_asks_again(ran):
    ask()
    C.cancel()
    assert ran == [] and "Google Gemini" in ask() and ran == []


def test_yes_is_remembered(ran):
    S.give(GEMINI)
    ask()
    assert ran == ["dry"]


def test_another_company_asks_again(ran, monkeypatch):
    S.give(GEMINI)
    monkeypatch.setenv("FREEFALL_PROVIDER", "openrouter:some/model")
    assert "OpenRouter" in ask() and ran == []


@pytest.mark.parametrize("content", ["not json", "[]", "{}"])
def test_damaged_file_means_no_consent(ran, tmp_path, content):
    (tmp_path / "screen_consent.json").write_text(content)
    assert not S.given(GEMINI)


def test_local_models_need_no_consent_but_ollama_cloud_does(ran):
    assert S.given("ollama:qwen3.5:4b") and S.given("fake:demo")
    assert not S.given("ollama:big-model:cloud") and not S.given("ollama:big-model:120b-cloud")


def test_withdraw_forgets_it_drops_the_question_and_stops_the_job(ran, monkeypatch):
    stopped = []
    monkeypatch.setattr(F, "stop_job", lambda: stopped.append(1) or "Okay, I stopped the screen task.")
    S.give(GEMINI)
    ask()
    out = T.call_tool("screen_sharing_off", {})
    assert "stopped" in out and stopped and C.pending() is None and not S.given(GEMINI)
    assert "Google Gemini" in ask()


def test_a_held_plan_does_not_start_after_consent_is_gone(ran, tmp_path):
    S.give(GEMINI)
    ask()
    (tmp_path / "screen_consent.json").unlink()
    assert "didn't start" in C.apply() and "live" not in ran


@pytest.mark.parametrize("text", ["stop sharing my screen", "Zoha, stop sharing my screen.", "don't look at my screen anymore",
                                  "turn off screen sharing", "stop looking at my screen"])
def test_withdraw_phrases_work_without_the_ai(text):
    assert intents.control(text) == "noscreen"


@pytest.mark.parametrize("text,control", [("stop", "stop"), ("lock my screen", None), ("don't stop", None), ("turn off the screen", None)])
def test_other_phrases_are_not_withdrawals(text, control):
    assert intents.control(text) == control


@pytest.mark.parametrize("text,task", [
    ("Over my screen, can you open Notepad and type hello?", "open Notepad and type hello"),     # heard in a real voice test
    ("Zoha, on my screen, open notepad and type hello", "open notepad and type hello"),
    ("close the popup on the screen", "close the popup"),
])
def test_explicit_screen_requests_give_the_task(text, task):
    assert intents.screen_request(text) == task


@pytest.mark.parametrize("text", ["open notepad", "what's on my screen", "what can I click on my screen", "take a screenshot of my screen",
                                  "lock the screen", "play lo-fi on youtube", "make a website and open it on my screen", "stop sharing my screen"])
def test_everything_else_takes_the_normal_route(text):
    assert intents.screen_request(text) is None
