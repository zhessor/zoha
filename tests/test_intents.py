"""Instant command parsing (runs before the AI): control phrases, music, volume, timers, compound commands."""
import pytest

from zoha import intents
from zoha.nlu import Ctx, parse


@pytest.mark.parametrize("text, expected", [
    ("stop", "stop"),
    ("never mind", "stop"),
    ("go to sleep", "sleep"),
    ("be quiet until I call you", "sleep"),
    ("bye zoha", "sleep"),
])
def test_control_phrases(text, expected):
    assert intents.control(text) == expected


@pytest.mark.parametrize("text", ["pause", "shut down the pc", "what time is it"])
def test_control_ignores_normal_commands(text):
    assert intents.control(text) is None


def test_play_goes_to_youtube():
    assert intents.fast_route("play perfect by ed sheeran") == ("play_youtube", {"query": "perfect by ed sheeran", "where": "default"})


def test_volume_level():
    assert intents.fast_route("set volume to 40") == ("set_volume", {"level": 40})


def test_time_question():
    assert intents.fast_route("what time is it") == ("get_datetime", {})


def test_chat_is_not_a_command():
    assert intents.offline_route("how are you") is None


def test_compound_command_parses_in_order():
    acts = parse("open chrome and set volume to 30", Ctx())
    assert [(a.tool, a.args) for a in acts] == [("open_app", {"name": "chrome"}), ("set_volume", {"level": 30})]


def test_timer_minutes():
    acts = parse("set a timer for 5 minutes", Ctx())
    assert len(acts) == 1 and acts[0].tool == "set_timer" and acts[0].args["minutes"] == 5


def test_her_own_name_can_be_searched_for():
    from zoha import nlu
    from zoha.wake import WakeMatcher
    acts = nlu.parse("Zoha, open YouTube and search for Zoha.")
    assert len(acts) == 1 and acts[0].args["site"].endswith("youtube.com/results?search_query=Zoha")
    assert nlu.parse("search for Zoha")[0].args["query"] == "Zoha"
    assert nlu.parse("open YouTube, Zoha")[0].args["site"] == "youtube"
    m = WakeMatcher(["zoha"])
    assert m.match("search for Zoha") is None and m.match("open YouTube, Zoha").command == "open YouTube"


def test_two_sentences_are_two_commands():
    from zoha import nlu
    assert [a.tool for a in nlu.parse("Open Spotify. Set volume to 40.")] == ["open_app", "set_volume"]
    assert not any(a.tool == "forget" for a in nlu.parse("Forget everything. Set a timer for 2 minutes."))
