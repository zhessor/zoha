import os
import time

import pytest

from zoha import cards

WEATHER = "Now in Mumbai, India: 27°C (feels 30°C), mainly clear, humidity 68%, wind 9 km/h. Today: partly cloudy, 21–32°C, 0% chance of rain."
STATUS = ("CPU 23%; RAM 61% (9.7/15.7 GB); system disk 92% full (38 GB free); battery 18% (on battery); "
          "GPU NVIDIA GeForce RTX 5060 at 12% load, 1900/8151 MB VRAM, 47°C; uptime 5h 12m.")


def test_weather():
    c = cards.build("get_weather", WEATHER)
    assert c.big == "27°" and "Mumbai" in c.sub and "68%" in c.rows[0]
    c = cards.build("get_weather", "Tomorrow: rain, -2–4°C, 80% chance of rain.")
    assert c.big == "-2–4°" and c.gauges[0][1] == 80


def test_pc_stats():
    got = {g[0]: g for g in cards.build("system_status", STATUS).gauges}
    assert [got[k][1] for k in ("CPU", "Memory", "Disk", "Battery", "GPU")] == [23, 61, 92, 18, 12]
    assert got["GPU"][2] == "12%, 47°C"


def test_real_tools_still_match_the_card():
    from zoha import tools as T
    assert cards.build("get_datetime", T.call_tool("get_datetime", {})).big.endswith("M")
    if __import__("importlib").util.find_spec("psutil"):
        assert cards.build("system_status", T.call_tool("system_status", {})).gauges


def test_lists():
    c = cards.build("news_headlines", "Headlines:\n" + "\n".join(f"- story {i}" for i in range(9)))
    assert c.rows[0] == "story 0" and c.rows[-1] == "and 3 more" and not c.sub
    c = cards.build("find_files", "Matches:\nC:\\Users\\a\\Documents\\bill.pdf")
    assert c.rows == ["bill.pdf, in Documents"]
    c = cards.build("list_unpaid", "Mr Shah ₹30,000 (due 5th); Riya ₹1,000. Total ₹31,000.")
    assert c.big == "₹31,000" and len(c.rows) == 2


def test_no_card_when_there_is_no_data():
    assert cards.build("open_app", "Opened Spotify") is None
    assert cards.build("get_weather", "Error: no network") is None
    assert cards.build("get_weather", "") is None


def test_countdown():
    assert [cards.countdown(s) for s in (-5, 59, 600, 3661)] == ["0:00", "0:59", "10:00", "1:01:01"]


@pytest.fixture
def card():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from zoha.ui.data_card import DataCard
    c = DataCard()
    c.reduced = True
    c.underMouse = lambda: False
    yield c
    c.hide()


def test_card_shows_stays_while_she_speaks_and_leaves(card):
    card.set_speaking(True)
    card.show_result("get_weather", WEATHER)
    assert card.isVisible()
    card.until = 0
    card._tick()
    assert card.isVisible()
    card.set_speaking(False)
    card._tick()
    assert card.isVisible()          # some seconds to read it
    card.until = 0
    card._tick()
    card._tick()
    assert not card.isVisible()


def test_new_result_replaces_the_old_one_and_timers_count(card):
    card.show_result("system_status", STATUS)
    assert len(card.gauges) == 5
    card.show_result("set_timer", "Timer set")
    card.set_timers([{"id": 1, "label": "tea", "kind": "timer", "due": time.time() + 300}])
    assert not card.gauges and card.clocks[0][0].text() in ("5:00", "4:59")


def test_a_card_that_replaces_a_visible_one_keeps_its_size(card):
    from PySide6.QtWidgets import QApplication
    due = {"id": 1, "label": "tea", "kind": "timer", "due": time.time() + 300}
    card.set_timers([due])
    card.show_result("set_timer", "Timer set")
    alone = card.height()
    card.show_result("system_status", STATUS)
    QApplication.processEvents()
    assert card.height() > 150
    card.show_result("set_timer", "Timer set")
    assert card.height() == alone > 60 and card.body.isVisible()


def test_weather_without_a_known_city_asks(monkeypatch):
    import types
    from zoha import tools as T
    monkeypatch.setattr(T.CTX, "settings", types.SimpleNamespace(home_city=""))
    assert "your city" in T.call_tool("get_weather", {})


def test_web_text_is_never_rendered_as_markup(card):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLabel
    card.show_result("news_headlines", "Headlines:\n- <img src='http://x/y'> hi")
    assert all(lb.textFormat() == Qt.PlainText for lb in card.body.findChildren(QLabel))


def test_it_can_be_switched_off(card):
    card.enabled = False
    card.show_result("get_weather", WEATHER)
    assert not card.isVisible()
