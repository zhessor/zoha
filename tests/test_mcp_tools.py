import json
import pathlib
import sys
import time

import pytest

from zoha import confirm, mcp_tools as M, tools as T

SERVER = str(pathlib.Path(__file__).parent / "fixtures" / "mcp_server.py")


def wait_for(check, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def servers(tmp_path, monkeypatch):
    pytest.importorskip("mcp", minversion=None)
    monkeypatch.setattr(M, "RETRY_SEC", (0.1, 0.1))
    note = tmp_path / "notes.txt"

    def go(**extra):
        conf = {"command": sys.executable, "args": [SERVER, str(note)], **extra}
        f = tmp_path / "mcp_servers.json"
        f.write_text(json.dumps({"mcpServers": {"demo": conf}}), encoding="utf-8")
        assert M.start(f)
        return note
    yield go
    M.stop()
    confirm.cancel()


def test_read_only_tool_runs_and_a_change_waits_for_yes(servers):
    note = servers()
    assert wait_for(lambda: "demo_save_note" in T.REGISTRY), M._status()
    assert "hi!hi!" in T.call_tool("demo_look_up", {"word": "hi", "times": 2})
    ask = T.call_tool("demo_save_note", {"text": "it's milk"})
    assert ask.startswith("NOT DONE YET") and "milk" in ask and not note.exists()
    assert "saved" in confirm.apply()
    assert note.read_text(encoding="utf-8").strip() == "it's milk"      # the real text, not the spoken version


def test_a_no_changes_nothing(servers):
    note = servers()
    assert wait_for(lambda: "demo_save_note" in T.REGISTRY)
    T.call_tool("demo_save_note", {"text": "x"})
    confirm.cancel()
    assert not note.exists()


def test_the_question_is_spoken_whole(servers):
    from zoha.engine import _spoken
    servers()
    assert wait_for(lambda: "demo_save_note" in T.REGISTRY)
    said = _spoken(T.call_tool("demo_save_note", {"text": "don't 'stop'\nhere"}))
    assert said.endswith("Should I go ahead?") and "here" in said


def test_ask_always_and_allow(servers):
    note = servers(ask="always", allow=["save_note"], tools=["look_up", "save_note"])
    assert wait_for(lambda: "demo_save_note" in T.REGISTRY)
    assert "demo_env_names" not in T.REGISTRY
    assert T.call_tool("demo_look_up", {"word": "a"}).startswith("NOT DONE YET")
    assert "saved" in T.call_tool("demo_save_note", {"text": "ok"}) and note.exists()


def test_servers_do_not_get_zohas_keys(servers, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "secret")
    monkeypatch.setenv("MY_TOKEN", "t")
    servers(env={"TOKEN": "${MY_TOKEN}"})
    assert wait_for(lambda: "demo_env_names" in T.REGISTRY)
    seen = T.call_tool("demo_env_names", {}).split()
    assert "TOKEN" in seen and "GEMINI_API_KEY" not in seen and "MY_TOKEN" not in seen


def test_a_crashed_server_is_started_again(servers):
    servers()
    assert wait_for(lambda: "demo_crash" in T.REGISTRY)
    assert T.call_tool("demo_crash", {}).startswith("Error")
    assert wait_for(lambda: "hey!" in T.call_tool("demo_look_up", {"word": "hey"}))


def test_a_broken_entry_says_why_and_hurts_nobody(servers):
    servers(command="no-such-program-zoha")
    assert wait_for(lambda: M.SERVERS["demo"].problem != "still starting")
    assert "not connected" in T.call_tool("mcp_status", {})
    M.stop()
    assert "mcp_status" not in T.REGISTRY


def test_a_missing_key_is_named(servers):
    servers(env={"TOKEN": "${ZOHA_TEST_NOT_SET}"})
    assert wait_for(lambda: "ZOHA_TEST_NOT_SET" in M._status())


def test_no_file_means_nothing_happens(tmp_path):
    before = set(T.REGISTRY)
    assert M.start(tmp_path / "none.json") is False
    (tmp_path / "bad.json").write_text("{oops", encoding="utf-8")
    assert M.start(tmp_path / "bad.json") is False
    assert set(T.REGISTRY) == before


def test_schemas_are_made_safe_for_every_model():
    s = M.clean_schema({
        "$schema": "x", "type": "object", "additionalProperties": False, "required": ["a", "gone"],
        "$defs": {"Item": {"type": "object", "properties": {"n": {"type": ["integer", "null"], "exclusiveMinimum": 0}}},
                  "Loop": {"type": "object", "properties": {"next": {"$ref": "#/$defs/Loop"}}}},
        "properties": {"a": {"anyOf": [{"type": "null"}, {"$ref": "#/$defs/Item"}], "description": "d"},
                       "b": {"type": "array"}, "c": {"const": 1}, "loop": {"$ref": "#/$defs/Loop"}, "any": True}})
    text = json.dumps(s)
    assert not any(k in text for k in ("$ref", "anyOf", "additionalProperties", "exclusiveMinimum", "null"))
    assert s["required"] == ["a"]
    assert s["properties"]["a"]["properties"]["n"] == {"type": "integer"}
    assert s["properties"]["b"]["items"]["type"] == "string"


def test_example_file_is_valid():
    conf = json.loads((M.BASE / "mcp_servers.example.json").read_text(encoding="utf-8"))
    assert conf["mcpServers"]
