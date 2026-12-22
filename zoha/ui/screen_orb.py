"""
The orb that shows where Zoha is working while she does a screen task.

A small, always-on-top, see-through window: a teal core with a hairline ring that glides to each spot, and a short label
("Opening notepad"). Clicks and keys go straight through it, and it never takes focus.

It is hidden from screen capture by default. Otherwise it would show up in the pictures the AI model gets and could cover the
very button it is looking for. Set SCREEN_ORB_IN_RECORDINGS=true to film it (OBS, demo videos), SCREEN_ORB=false to turn it off.
"""

from __future__ import annotations

import logging
import math
import os
import sys

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QGuiApplication, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from zoha.ui.theme import CORAL, LINE, MINT, MUTED, PANE, TEAL, TEXT, ui_font

log = logging.getLogger("zoha.orb")
W, H, PAD = 360, 96, 48                       # window size; the orb's centre sits PAD from the left (or right) edge
R = 15.0                                      # ring radius
LINGER = {"done": 1800, "stop": 1400, "error": 2600}      # ms before it fades out
WDA_EXCLUDEFROMCAPTURE = 0x11


def _on(name: str, default: bool) -> bool:
    v = os.getenv(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


class ScreenOrb(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.resize(W, H)
        self.enabled = _on("SCREEN_ORB", True)
        self.reduced = os.getenv("ZOHA_REDUCED_MOTION", "") == "1"
        self.font_ = ui_font(10)
        self.kind = ""
        self.label = ""
        self.pos_ = QPointF(0, 0)             # where the orb is, in global logical pixels
        self.target = QPointF(0, 0)
        self.speed = QPointF(0, 0)
        self.t = 0.0
        self.alpha = 0.0
        self.fading = False
        self.left = False                     # label on the left side (near the right edge of the screen)
        self._screen = None
        self._capture_set = False
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._linger = QTimer(self)
        self._linger.setSingleShot(True)
        self._linger.timeout.connect(self._fade)

    # ── events from the engine ───────────────────────────────────────
    def show_event(self, kind: str, label: str = "", x=None, y=None) -> None:
        if not self.enabled:
            return
        starting = not self.isVisible() or self.fading
        if starting:
            if kind in LINGER and not self.isVisible():
                return                        # nothing was showing, so there's nothing to finish
            # Freefall works on the display under the mouse pointer when it starts
            self._screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            if not self.isVisible():
                self.pos_ = QPointF(QCursor.pos()) + QPointF(34, 30)
                self.target = QPointF(self.pos_)
        self.fading = False
        self._linger.stop()
        self.kind, self.label = kind, label
        if x is not None and y is not None and self._screen is not None:
            g = self._screen.geometry()
            self.target = QPointF(g.x() + x * g.width(), g.y() + y * g.height())
        if kind in LINGER:
            self._linger.start(LINGER[kind])
        self._place()
        if not self.isVisible():
            self.show()
            self._hide_from_capture()
        self.raise_()
        if not self._timer.isActive():
            self._timer.start()

    def _hide_from_capture(self) -> None:
        if self._capture_set or sys.platform != "win32" or _on("SCREEN_ORB_IN_RECORDINGS", False):
            return
        self._capture_set = True
        try:
            import ctypes

            if not ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(self.winId())), WDA_EXCLUDEFROMCAPTURE):
                log.warning("Windows didn't hide the orb from screen capture; the AI model may see it in its pictures")
        except Exception:
            log.exception("could not hide the orb from screen capture")

    def _fade(self) -> None:
        self.fading = True

    # ── motion ───────────────────────────────────────────────────────
    def _tick(self) -> None:
        self.t += 0.016
        self.alpha += ((0.0 if self.fading else 1.0) - self.alpha) * 0.18
        if self.fading and self.alpha < 0.02:
            self._timer.stop()
            self.fading = False
            self.alpha = 0.0
            self.hide()
            return
        before = QPointF(self.pos_)
        self.pos_ += (self.target - self.pos_) * (1.0 if self.reduced else 0.24)
        self.speed = self.pos_ - before
        self._place()
        self.update()

    def _place(self) -> None:
        g = self._screen.geometry() if self._screen else QRectF(0, 0, 1e6, 1e6)
        self.left = self.pos_.x() + W - PAD > g.x() + g.width()
        cx = W - PAD if self.left else PAD
        self.move(round(self.pos_.x() - cx), round(self.pos_.y() - H / 2))

    # ── drawing ──────────────────────────────────────────────────────
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setOpacity(max(0.0, min(1.0, self.alpha)))
        c = QPointF(W - PAD if self.left else PAD, H / 2)
        colour = QColor({"ask": CORAL, "error": CORAL, "stop": MUTED}.get(self.kind, TEAL))

        v = math.hypot(self.speed.x(), self.speed.y())            # a short tail while it glides
        if v > 1.5 and not self.reduced:
            n = QPointF(self.speed.x() / v, self.speed.y() / v)
            for i in range(1, 6):
                dot = QColor(colour)
                dot.setAlpha(int(90 * (1 - i / 6)))
                p.setPen(Qt.NoPen)
                p.setBrush(dot)
                p.drawEllipse(c - n * (i * min(v * 0.5, 7.0)), 5.0 - i * 0.7, 5.0 - i * 0.7)

        halo = QRadialGradient(c, R * 2.3)
        for at, a in ((0.0, 120), (0.45, 60), (1.0, 0)):
            q = QColor(colour)
            q.setAlpha(a)
            halo.setColorAt(at, q)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(c, R * 2.3, R * 2.3)

        breathe = 0.0 if self.reduced else math.sin(self.t * (5.0 if self.kind == "ask" else 2.4))
        ring = QColor(colour)
        p.setBrush(Qt.NoBrush)
        dark = QColor(PANE)                                       # a dark edge keeps it visible on white windows
        dark.setAlpha(150)
        p.setPen(QPen(dark, 4.0))
        p.drawEllipse(c, R + breathe, R + breathe)
        p.setPen(QPen(ring, 2.0))
        if self.kind == "think":
            box = QRectF(c.x() - R, c.y() - R, 2 * R, 2 * R)
            p.drawArc(box, int(-self.t * 260 * 16) % 5760, 110 * 16)
            p.drawArc(box, int(-self.t * 260 * 16 + 2880) % 5760, 110 * 16)
        else:
            p.drawEllipse(c, R + breathe, R + breathe)

        if self.kind == "done":
            tick = QPainterPath(c + QPointF(-6, 0.5))
            tick.lineTo(c + QPointF(-1.5, 5))
            tick.lineTo(c + QPointF(6.5, -4.5))
            p.setPen(QPen(QColor(MINT), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(tick)
        elif self.kind != "act":                                  # while acting the middle stays open: the pointer is there
            core = QColor(colour)
            core.setAlpha(230)
            p.setPen(Qt.NoPen)
            p.setBrush(core)
            p.drawEllipse(c, 4.5, 4.5)

        if self.label:
            fm = QFontMetricsF(self.font_)
            room = W - 2 * PAD - 8
            text = fm.elidedText(self.label, Qt.ElideRight, room)
            w = fm.horizontalAdvance(text) + 24
            x = c.x() - R - 14 - w if self.left else c.x() + R + 14
            pill = QRectF(x, c.y() - 15, w, 30)
            bg = QColor(PANE)
            bg.setAlpha(238)
            p.setPen(QPen(QColor(CORAL if self.kind == "ask" else LINE), 1))
            p.setBrush(bg)
            p.drawRoundedRect(pill, 15, 15)
            p.setFont(self.font_)
            p.setPen(QColor(TEXT))
            p.drawText(pill, Qt.AlignCenter, text)
