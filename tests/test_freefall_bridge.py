"""The Freefall bridge: pinned helper, dry-run only, short spoken results, and it never hangs Zoha."""
import pathlib
import sys
import threading
import time

import pytest

from zoha import freefall_bridge as F

FAKE = pathlib.Path(__file__).resolve().parent / "fixtures" / "fake_freefall.py"


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setenv("FREEFALL_EXE", f'"{sys.executable}" "{FAKE}"')
    monkeypatch.setenv("FAKE_FREEFALL_MODE", "ok")
    return monkeypatch


def _argv_of(monkeypatch):
    seen = {}
    real = F._run_process

    def spy(argv, timeout):
        seen["argv"] = argv
        return real(argv, timeout)

    monkeypatch.setattr(F, "_run_process", spy)
    return seen


def test_dry_run_only_never_live(fake):
    seen = _argv_of(fake)
    F.run_task("open notepad", "fake:demo", 30)
    argv = seen["argv"]
    assert "--dry-run" in argv and "--live" not in argv and "--yes-live" not in argv and "--no-confirm" not in argv
    assert argv[argv.index("--text") + 1] == "open notepad"
    assert argv[argv.index("--provider") + 1] == "fake:demo"
    assert argv[argv.index("--decider") + 1] == "local"


def test_ok_output_becomes_short_sentence(fake):
    out = F.run_task("open notepad", "fake:demo", 30)
    assert len(out) <= 300
    assert "dry run" in out.lower() and "click, type" in out and "640" not in out   # no coordinates read aloud
    assert "nothing was sent to your apps" in out
    assert "ARGV" not in out and "jsonl" not in out


def test_missing_install_names_the_script(monkeypatch):
    monkeypatch.delenv("FREEFALL_EXE", raising=False)
    monkeypatch.setattr(F, "HELPER_DIR", pathlib.Path("Z:/definitely/not/here"))
    assert F.command() is None
    out = F.run_task("open notepad", "fake:demo", 30)
    assert out.startswith("Error:") and "install_freefall.ps1" in out


def test_timeout_kills_and_says_so(fake):
    fake.setenv("FAKE_FREEFALL_MODE", "hang")
    t0 = time.time()
    out = F.run_task("open notepad", "fake:demo", 1)
    assert time.time() - t0 < 5
    assert out.startswith("Error:") and "gave up" in out


def test_nonzero_exit_is_short_error(fake):
    fake.setenv("FAKE_FREEFALL_MODE", "fail")
    out = F.run_task("open notepad", "gemini:gemini-3.5-flash-lite", 30)
    assert out.startswith("Error:") and len(out) <= 300
    assert "no Gemini API key" in out


def test_cp1252_bytes_do_not_crash(fake):
    fake.setenv("FAKE_FREEFALL_MODE", "cp1252")
    out = F.run_task("open notepad", "fake:demo", 30)
    assert isinstance(out, str) and "click, type" in out


def test_second_concurrent_task_is_refused(fake):
    fake.setenv("FAKE_FREEFALL_MODE", "hang")
    first = threading.Thread(target=F.run_task, args=("open notepad", "fake:demo", 3))
    first.start()
    time.sleep(0.5)
    try:
        assert "already doing a screen task" in F.run_task("open paint", "fake:demo", 3)
    finally:
        first.join()


def test_runs_in_the_helper_folder(fake, tmp_path):
    fake.setattr(F, "HELPER_DIR", tmp_path)
    seen = {}
    real = F._run_process
    fake.setattr(F, "_run_process", lambda argv, timeout: seen.setdefault("r", real(argv, timeout)))
    F.run_task("open notepad", "fake:demo", 30)
    assert f"CWD: {tmp_path}" in seen["r"][1]


def test_openrouter_reads_zohas_key_variable(fake):
    seen = _argv_of(fake)
    fake.delenv("OPENROUTER_API_KEY", raising=False)
    fake.setenv("LLM_API_KEY", "dummy")
    F.run_task("hi", "openrouter:some/model", 30)
    assert "openrouter=LLM_API_KEY" in seen["argv"]
    assert "dummy" not in " ".join(seen["argv"])


@pytest.mark.parametrize("env, expected", [
    ({"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "gemini-3.5-flash-lite"}, "gemini:gemini-3.5-flash-lite"),
    ({"LLM_PROVIDER": "local", "LOCAL_LLM_MODEL": "qwen3.5:4b"}, "ollama:qwen3.5:4b"),
    ({"LLM_PROVIDER": "openai", "LLM_BASE_URL": "https://openrouter.ai/api/v1", "LLM_MODEL": "a/b"}, "openrouter:a/b"),
    ({"LLM_PROVIDER": "openai", "LLM_BASE_URL": "https://api.example.com/v1", "LLM_MODEL": "x"}, None),
    ({"LLM_PROVIDER": "gemini", "GEMINI_MODEL": "g", "FREEFALL_PROVIDER": "anthropic:claude-haiku-5-5"}, "anthropic:claude-haiku-5-5"),
    ({}, "gemini:gemini-3.5-flash-lite"),
])
def test_provider_mapping(env, expected):
    assert F.provider_for(env) == expected


def test_reason_ending_in_a_period_is_not_doubled():
    out = F.summarize(1, "[  0.2] result: error after 1 turn(s), 0 command(s) [pick a model.]\n")
    assert out == "Error: Freefall stopped: pick a model. Nothing was clicked."


def test_every_run_starts_with_an_empty_task_list(monkeypatch, tmp_path):
    """Freefall shows unfinished tasks to the model again; last week's request must never ride along with today's."""
    monkeypatch.setattr(F, "HELPER_DIR", tmp_path)
    data = tmp_path / "data"
    data.mkdir()
    for n in ("tasks.sqlite", "tasks.sqlite-wal"):
        (data / n).write_text("old")
    (data / "app-notes.json").write_text("{}")
    env = F._child_env()
    assert env["FREEFALL_DATA_DIR"] == str(data)
    assert [p.name for p in data.iterdir()] == ["app-notes.json"]
