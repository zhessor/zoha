"""Which tools the AI is offered for a request. Building a site for a business is FILE work, never the CMS plugin."""
import pytest

from zoha import brain as B
from zoha import site_plugin  # noqa: F401  (registers the site_* tools)


def test_building_a_site_offers_file_tools_and_no_cms_tools():
    names = B.select_tools("make a website of a gym in andheri east", [], set())
    assert {"write_file", "improve_file"} <= names
    assert not any(n.startswith("site_") for n in names)


def test_improving_the_page_just_made_stays_file_work():
    names = B.select_tools("the design looks basic, improve it", [], set())
    assert "improve_file" in names
    assert not any(n.startswith("site_") for n in names)


def test_site_tools_appear_when_the_user_talks_about_their_site_admin():
    names = B.select_tools("show me the enquiries on the admin", [], set())
    assert {"site_enquiries", "site_read"} <= names


def test_plain_chat_offers_no_site_tools():
    names = B.select_tools("tell me a joke", [], set())
    assert not any(n.startswith("site_") for n in names)


# ── screen_task (Freefall screen agent) ──────────────────────────────────────
from zoha import plugins as _plugins  # noqa: E402

_plugins.load_all()   # registers screen_task; select_tools only offers registered tools


@pytest.mark.parametrize("text", ["in excel sort column b by date", "on my screen close the popup",
                                  "open notepad and type hello on the screen", "do a screen task: rename the file in file explorer"])
def test_screen_requests_offer_screen_task(text):
    assert "screen_task" in B.select_tools(text, [], set())


@pytest.mark.parametrize("text", ["tell me a joke", "what's the weather", "play lo-fi on youtube"])
def test_plain_requests_do_not_offer_screen_task(text):
    assert "screen_task" not in B.select_tools(text, [], set())


def test_site_building_stays_file_work_without_screen_task():
    names = B.select_tools("make a website of a gym in andheri east", [], set())
    assert {"write_file", "improve_file"} <= names and "screen_task" not in names


def test_system_prompt_separates_screen_task_from_the_browser():
    from zoha.config import Settings
    prompt = B.system_prompt(Settings(), None, "voice", dynamic=False)
    line = next(ln for ln in prompt.splitlines() if "screen_task" in ln)
    assert "browser_" in line
