"""Zoha's browser with the visible cursor, on real pages in a real (headless) browser. Skipped where none is installed."""
import http.server
import threading

import pytest

from zoha import tools as T

PAGE = """<!doctype html><html><head><title>Shop</title></head><body style="height:4000px">
<h1>Shop</h1><input id=q aria-label="Search products" placeholder="Search">
<button id=go onclick="document.title='found '+q.value;window.n=(window.n||0)+1">Search</button>
<button id=buy onclick="document.title='bought'">Buy now</button>
<div id=menu onmouseenter="this.dataset.h=1">Menu</div>
<dialog id=d><button onclick="document.title='dialog ok'">Okay then</button></dialog>
<button onclick="d.showModal()">Open dialog</button>
<a href="/two">Second page</a><h2 style="margin-top:2500px">Contact</h2></body></html>"""


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        # as strict as YouTube and Google: no innerHTML, no inline styles from strings of markup
        self.send_header("Content-Security-Policy", "require-trusted-types-for 'script'; trusted-types 'none'")
        self.end_headers()
        self.wfile.write((PAGE if self.path == "/" else "<title>Two</title><p>second</p>").encode())

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def web(tmp_path_factory):
    pytest.importorskip("playwright")
    import os
    from zoha import browser as B
    os.environ["ZOHA_BROWSER_HEADLESS"] = "1"
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    old, B.PROFILE = B.PROFILE, tmp_path_factory.mktemp("profile")
    b = B.Browser("chrome")
    url = f"http://127.0.0.1:{srv.server_port}/"
    try:
        b.open(url)
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"no browser here: {str(e)[:80]}")
    yield b, url
    b.call(b._close_all)
    b.shutdown()
    B.PROFILE = old
    os.environ.pop("ZOHA_BROWSER_HEADLESS", None)
    srv.shutdown()


def js(b, code):
    return b.call(lambda: b.page.evaluate(code))


def test_it_types_and_clicks_what_you_can_see(web):
    b, url = web
    assert b.open(url).startswith("Opened Shop.")
    b.type("red shoes", field="Search products")
    assert js(b, "() => q.value") == "red shoes"
    assert js(b, "() => !!document.getElementById('__zoha_cursor')")
    b.click(text="Search")
    assert js(b, "() => document.title") == "found red shoes"
    assert js(b, "() => window.n") == 1, "the show must not click twice"
    box = js(b, "() => { const r = go.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }")
    assert abs(b.cursor.x - box[0]) < 2 and abs(b.cursor.y - box[1]) < 2


def test_typing_replaces_what_was_there_and_long_text_is_whole(web):
    b, url = web
    b.open(url)
    for text in ("one", "two", "x" * 500):
        b.type(text, field="Search products")
        assert js(b, "() => q.value") == text


def test_risky_buttons_still_wait_for_a_yes(web):
    b, url = web
    b.open(url)
    assert b.click(text="Buy now").startswith("STOPPED")
    assert js(b, "() => document.title") == "Shop"


def test_it_never_takes_a_click_or_appears_as_page_text(web):
    b, url = web
    b.open(url)
    assert "__zoha" not in b.read() and "Clicking" not in b.read()
    b.click(text="Open dialog")
    b.click(text="Okay then")
    assert js(b, "() => document.title") == "dialog ok"


def test_it_follows_to_the_next_page_and_scrolling_settles(web):
    b, url = web
    b.open(url)
    b.scroll("bottom")
    assert js(b, "() => Math.round(scrollY + innerHeight) >= document.documentElement.scrollHeight - 2")
    b.click(text="Second page")
    assert js(b, "() => document.title") == "Two"
    assert js(b, "() => !!document.getElementById('__zoha_cursor')")


def test_it_can_be_switched_off(web):
    b, url = web
    b.cursor.enabled = False
    try:
        b.open(url)
        b.type("fast", field="Search products")
        b.click(text="Search")
        assert js(b, "() => document.title") == "found fast"
        assert not js(b, "() => !!document.getElementById('__zoha_cursor')")
    finally:
        b.cursor.enabled = True


class FakeBrowser:
    def __init__(self, fail=False):
        self.opened, self.fail = [], fail

    def open(self, url, new_tab=False):
        if self.fail:
            raise RuntimeError("no browser")
        self.opened.append(url)
        return "Opened Page.\nTab: x"


def test_websites_go_to_her_own_browser_when_you_choose_it(monkeypatch):
    mine, normal = FakeBrowser(), []
    monkeypatch.setattr(T, "_br", lambda: mine)
    monkeypatch.setattr(T.webbrowser, "open", normal.append)
    monkeypatch.setenv("USE_OWN_BROWSER", "true")
    assert T.open_website("youtube").startswith("Opened Page.")
    T.web_search("red shoes")
    T.open_app("Chrome")
    assert len(mine.opened) == 3 and not normal
    monkeypatch.setenv("USE_OWN_BROWSER", "false")
    T.open_website("youtube")
    assert len(mine.opened) == 3 and len(normal) == 1


def test_the_page_still_opens_if_her_browser_cannot(monkeypatch):
    normal = []
    monkeypatch.setattr(T, "_br", lambda: FakeBrowser(fail=True))
    monkeypatch.setattr(T.webbrowser, "open", normal.append)
    monkeypatch.setenv("USE_OWN_BROWSER", "true")
    assert T.open_website("youtube").startswith("Opened http") and len(normal) == 1
