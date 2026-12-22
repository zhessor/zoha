"""
The cursor you see in Zoha's browser: it glides to a button, clicks with a ripple and types letter by letter, so you can
follow what she does and stop her in time.

It is drawn inside the page, never takes a click, and sits in its own shadow root so pages can't restyle it and Zoha
doesn't read it as page text. BROWSER_CURSOR=false hides it and makes her act at full speed.
"""

from __future__ import annotations

import logging
import math
import os

log = logging.getLogger("zoha.browser.cursor")

# Built with DOM calls only: sites like YouTube forbid innerHTML (Trusted Types).
JS = r"""
(a) => {
  const NS = 'http://www.w3.org/2000/svg';
  let host = document.getElementById('__zoha_cursor');
  let ui = host && host.__zoha;
  if (!ui) {
    if (host) host.remove();
    host = document.createElement('div');
    host.id = '__zoha_cursor';
    host.setAttribute('aria-hidden', 'true');
    host.style.cssText = 'position:fixed;inset:0;width:auto;height:auto;margin:0;padding:0;border:0;background:none;' +
                         'overflow:visible;pointer-events:none;z-index:2147483647;color-scheme:normal';
    const root = host.attachShadow({mode: 'closed'});
    const el = (css, parent) => { const d = document.createElement('div'); d.style.cssText = css; parent.appendChild(d); return d; };
    const arrow = el('position:absolute;left:0;top:0;will-change:transform', root);
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('width', '30'); svg.setAttribute('height', '34'); svg.setAttribute('viewBox', '0 0 30 34');
    svg.style.cssText = 'display:block;transform-origin:3px 3px;filter:drop-shadow(0 2px 4px rgba(0,0,0,.45))';
    const p = document.createElementNS(NS, 'path');
    p.setAttribute('d', 'M3 3 L3 26 L9.5 20.4 L14 30 L18.6 27.9 L14.2 18.6 L22.8 18 Z');
    p.setAttribute('fill', '#5CD3C3'); p.setAttribute('stroke', '#04211d'); p.setAttribute('stroke-width', '1.8');
    p.setAttribute('stroke-linejoin', 'round');
    svg.appendChild(p); arrow.appendChild(svg);
    const label = el('position:absolute;left:22px;top:28px;white-space:nowrap;font:500 13px/1 system-ui,sans-serif;color:#ECEAE3;' +
                     'background:#0C1513;border:1px solid #1D2A27;border-radius:8px;padding:7px 10px;opacity:0;transition:opacity .15s', arrow);
    ui = host.__zoha = {root, arrow, svg, label, el, x: a.x0, y: a.y0};
  }
  if (!host.isConnected) document.documentElement.appendChild(host);
  try {                                       // the top layer, so open dialogs don't cover it
    host.popover = 'manual';
    if (host.matches(':popover-open')) host.hidePopover();
    host.showPopover();
  } catch (e) {}
  const put = (x, y) => { ui.x = x; ui.y = y; ui.arrow.style.transform = `translate(${x - 3}px,${y - 3}px)`; };
  const W = innerWidth, H = innerHeight;
  ui.label.textContent = a.label || '';
  ui.label.style.opacity = a.label ? '1' : '0';
  const side = (x, y) => {
    const w = ui.label.offsetWidth, h = ui.label.offsetHeight;
    ui.label.style.left = (x + 24 + w > W ? -w - 4 : 22) + 'px';
    ui.label.style.top = (y + 32 + h > H ? -h - 6 : 28) + 'px';
  };
  if (a.kind === 'click') {
    const ring = ui.el(`position:absolute;left:${ui.x - 22}px;top:${ui.y - 22}px;width:44px;height:44px;border-radius:50%;` +
                       'border:2.5px solid #5CD3C3;box-sizing:border-box', ui.root);
    ring.animate([{transform: 'scale(.2)', opacity: 1}, {transform: 'scale(1)', opacity: 0}], {duration: 450, easing: 'ease-out'})
        .onfinish = () => ring.remove();
    ui.svg.animate([{transform: 'scale(1)'}, {transform: 'scale(.8)'}, {transform: 'scale(1)'}], {duration: 220});
    return new Promise(r => setTimeout(r, 130));
  }
  const x0 = Math.min(Math.max(ui.x, 0), W), y0 = Math.min(Math.max(ui.y, 0), H);
  if (a.ms <= 0) { put(a.x, a.y); side(a.x, a.y); return true; }
  side(a.x, a.y);
  // a slight curve, like a hand
  const dx = a.x - x0, dy = a.y - y0, d = Math.hypot(dx, dy), bend = Math.min(60, d * .12);
  const cx = (x0 + a.x) / 2 - dy / (d || 1) * bend, cy = (y0 + a.y) / 2 + dx / (d || 1) * bend;
  return new Promise(done => {
    const t0 = performance.now();
    const finish = () => { put(a.x, a.y); done(true); };
    const guard = setTimeout(finish, a.ms + 400);          // background tabs don't draw frames
    const step = now => {
      const t = Math.min(1, (now - t0) / a.ms), e = t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
      put((1 - e) * (1 - e) * x0 + 2 * (1 - e) * e * cx + e * e * a.x, (1 - e) * (1 - e) * y0 + 2 * (1 - e) * e * cy + e * e * a.y);
      if (t < 1) requestAnimationFrame(step); else { clearTimeout(guard); finish(); }
    };
    requestAnimationFrame(step);
  });
}
"""
HIDE = "(on) => { const h = document.getElementById('__zoha_cursor'); if (h) h.style.visibility = on ? 'hidden' : 'visible'; }"
TYPE_LIMIT = 90        # longer text appears at once; nobody wants to watch a letter being typed


def _on(name: str, default: bool = True) -> bool:
    v = os.getenv(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


class Cursor:
    """Everything here is decoration: a failure is logged and never stops the real click."""

    def __init__(self):
        self.enabled = _on("BROWSER_CURSOR")
        self.x, self.y = 420.0, 320.0

    def _run(self, page, **kw) -> None:
        if not self.enabled:
            return
        try:
            page.evaluate(JS, {"x0": self.x, "y0": self.y, "x": self.x, "y": self.y, "ms": 0, "label": "", "kind": "move", **kw})
        except Exception as e:  # noqa: BLE001
            log.debug("cursor not drawn: %s", str(e)[:120])

    def show(self, page, label: str = "") -> None:
        """Put it back where it was (a new page starts without it)."""
        self._run(page, label=label)

    def go(self, page, loc, label: str = "") -> bool:
        """Glide to the middle of an element. False if it has no place on screen."""
        if not self.enabled:
            return False
        try:
            box = loc.bounding_box(timeout=1500)
            if not box:
                return False
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            ms = 0 if os.getenv("ZOHA_REDUCED_MOTION", "") == "1" else min(750, 260 + math.hypot(x - self.x, y - self.y) * 0.55)
            self._run(page, x=x, y=y, ms=ms, label=" ".join(label.split())[:44])
            self.x, self.y = x, y
            page.mouse.move(x, y)       # the real pointer goes along, so menus that open on hover do open
            return True
        except Exception as e:  # noqa: BLE001
            log.debug("cursor couldn't go there: %s", str(e)[:120])
            return False

    def click(self, page, label: str = "") -> None:
        self._run(page, kind="click", label=" ".join(label.split())[:44])

    def hide(self, page, hidden: bool) -> None:
        if self.enabled:
            try:
                page.evaluate(HIDE, hidden)
            except Exception:  # noqa: BLE001
                pass
