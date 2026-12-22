"""The screen_task plugin: off by default, explains what's missing, and hands the task to the Freefall bridge."""
import pytest

from zoha import confirm as C
from zoha import freefall_bridge as F
from zoha import plugins
from zoha import screen_consent as S
from zoha import tools as T

plugins.load_all()


@pytest.fixture
def calls(monkeypatch, tmp_path):
    """Stand-ins for the bridge: record dry runs and live starts instead of running Freefall."""
    seen = []
    monkeypatch.setattr(F, "dry_run", lambda task, provider, timeout: seen.append(("dry", task, provider, timeout))
                        or F.DryResult(True, "Dry run, nothing was clicked.", ["click", 'type "hello"']))
    monkeypatch.setattr(F, "start_live", lambda task, provider, timeout, launches=(): seen.append(("live", task, provider, timeout))
                        or "Okay, doing it on your screen now.")
    monkeypatch.setattr(F, "command", lambda: ["freefall"])
    monkeypatch.setattr(S, "DATA_DIR", tmp_path)          # never the user's real consent file
    S.give("gemini:x")
    C.cancel()
    yield seen
    C.cancel()


def test_registered_after_load_all():
    assert "screen_task" in T.REGISTRY
    assert "task" in T.REGISTRY["screen_task"].parameters["required"]


def test_disabled_by_default_starts_nothing(monkeypatch, calls):
    monkeypatch.delenv("FREEFALL_ENABLED", raising=False)
    out = T.call_tool("screen_task", {"task": "open notepad"})
    assert "FREEFALL_ENABLED" in out and calls == []


def test_no_provider_explains(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setattr(F, "provider_for", lambda env=None: None)
    out = T.call_tool("screen_task", {"task": "open notepad"})
    assert "FREEFALL_PROVIDER" in out and calls == []


def test_enabled_plans_first_and_asks_before_any_live_run(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setenv("FREEFALL_TIMEOUT", "42")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "gemini:gemini-3.5-flash-lite")
    out = T.call_tool("screen_task", {"task": "  open notepad and type hello "})
    assert calls == [("dry", "open notepad and type hello", "gemini:gemini-3.5-flash-lite", 42.0)]   # no live run yet
    assert out.startswith("NOT DONE YET") and 'type "hello"' in out and "Should I go ahead?" in out
    assert C.pending()["kind"] == "screen_task"


def test_yes_starts_the_live_run(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "gemini:gemini-3.5-flash-lite")
    T.call_tool("screen_task", {"task": "open notepad"})
    assert C.apply() == "Okay, doing it on your screen now."     # what the engine runs after a clear yes
    assert calls[-1] == ("live", "open notepad", "gemini:gemini-3.5-flash-lite", 180.0)


def test_no_or_anything_else_never_starts_it(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "gemini:gemini-3.5-flash-lite")
    T.call_tool("screen_task", {"task": "open notepad"})
    C.cancel()                                                  # engine: "no", or any other sentence
    assert "ran out of time" in C.apply()                       # a later yes finds nothing to run
    assert [c[0] for c in calls] == ["dry"]


def test_failed_plan_is_reported_and_nothing_is_held(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "gemini:gemini-3.5-flash-lite")
    monkeypatch.setattr(F, "dry_run", lambda *a: F.DryResult(False, "Error: Freefall stopped: bad key. Nothing was clicked."))
    out = T.call_tool("screen_task", {"task": "open notepad"})
    assert out.startswith("Error:") and C.pending() is None


def test_nothing_to_do_does_not_ask(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "gemini:gemini-3.5-flash-lite")
    monkeypatch.setattr(F, "dry_run", lambda *a: F.DryResult(True, "Dry run, nothing was clicked. Freefall planned 0 steps", []))
    out = T.call_tool("screen_task", {"task": "open notepad"})
    assert "nothing to do" in out and C.pending() is None


def test_bad_timeout_falls_back_to_default(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    monkeypatch.setenv("FREEFALL_TIMEOUT", "soon")
    monkeypatch.setattr(F, "provider_for", lambda env=None: "fake:demo")
    T.call_tool("screen_task", {"task": "open notepad"})
    assert calls[0][3] == 180.0


def test_empty_task_rejected(monkeypatch, calls):
    monkeypatch.setenv("FREEFALL_ENABLED", "true")
    out = T.call_tool("screen_task", {"task": "   "})
    assert "what" in out.lower() and calls == []


def test_plugin_loads_dotenv_so_freefall_sees_the_gemini_key():
    """Standalone runs (py -c ...) must still read .env, or Freefall gets no GEMINI_API_KEY."""
    import subprocess
    import sys
    code = ("import sys; sys.modules.pop('zoha.config', None); "
            "import importlib.util as u, pathlib; p = pathlib.Path('plugins/screen_task.py'); "
            "s = u.spec_from_file_location('st', p); m = u.module_from_spec(s); s.loader.exec_module(m); "
            "print('zoha.config' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=str(F.ROOT))
    assert out.stdout.strip() == "True", out.stderr
