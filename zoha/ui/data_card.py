"""
The data card: a small window that slides in at the top right while Zoha answers, with the numbers she is talking about.

It never takes focus, so you can keep typing. Click it to close it; rest the mouse on it to keep it open.
DATA_CARD=false in .env turns it off.
"""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from zoha import cards
from zoha.ui.theme import CORAL, LINE, MUTED, PANE, SURFACE_2, TEAL, TEXT, ui_font

WIDTH, MARGIN = 340, 22
STAY = 9.0             # seconds after she has finished speaking
LONGEST = 60.0


class Gauge(QWidget):
    def __init__(self, value: float, warn: bool):
        super().__init__()
        self.value, self.shown, self.warn = max(0.0, min(100.0, value)), 0.0, warn
        self.setFixedHeight(5)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(SURFACE_2))
        p.drawRoundedRect(QRectF(self.rect()), 2.5, 2.5)
        p.setBrush(QColor(CORAL if self.warn else TEAL))
        p.drawRoundedRect(QRectF(0, 0, max(5.0, self.width() * self.shown / 100), self.height()), 2.5, 2.5)


def _label(text: str, size: float, colour: str, weight=QFont.Normal, wrap=True) -> QLabel:
    lb = QLabel(text)
    lb.setTextFormat(Qt.PlainText)          # results come from the web: never render them as markup
    lb.setFont(ui_font(size, weight))
    lb.setStyleSheet(f"color:{colour}; background:transparent;")
    lb.setWordWrap(wrap)
    return lb


class DataCard(QWidget):
    def __init__(self):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFixedWidth(WIDTH)
        self.enabled = os.getenv("DATA_CARD", "").strip().lower() not in ("0", "false", "no", "off")
        self.reduced = os.getenv("ZOHA_REDUCED_MOTION", "") == "1"
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(20, 16, 20, 18)
        self.box.setSpacing(0)
        self.body = None
        self.items, self.gauges, self.clocks = [], [], []
        self.live = self.speaking = self.leaving = False
        self.k = 0.0                   # 0 = off screen, 1 = in place
        self.until = self.opened = 0.0
        self.home = QPoint(0, 0)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    # ── content ──
    def show_result(self, tool: str, result: str) -> None:
        card = cards.build(tool, result) if self.enabled else None
        if card:
            self._fill(card)
            self._open()

    def set_timers(self, items) -> None:
        self.items = list(items)
        if self.live and self.isVisible():
            self._fill(cards.Card("Timers", timers=True))
            self._settle()

    def _fill(self, card: cards.Card) -> None:
        if self.body is not None:
            self.box.removeWidget(self.body)
            self.body.hide()
            self.body.deleteLater()
        self.gauges, self.clocks, self.live = [], [], card.timers
        self.body = QWidget()
        v = QVBoxLayout(self.body)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        v.addWidget(_label(card.title, 10, TEAL, QFont.Medium))
        if card.big:
            v.addSpacing(2)
            v.addWidget(_label(card.big, 34, TEXT, QFont.Light, wrap=False))
        if card.sub:
            v.addWidget(_label(card.sub, 11, TEXT if card.big else MUTED))
        for name, value, detail in card.gauges:
            v.addSpacing(12)
            line = QHBoxLayout()
            line.addWidget(_label(name, 10.5, TEXT, wrap=False))
            line.addStretch(1)
            line.addWidget(_label(detail, 10, MUTED, wrap=False))
            v.addLayout(line)
            v.addSpacing(5)
            g = Gauge(value, value <= 20 if name == "Battery" else value >= 90 and name != "Rain")
            self.gauges.append(g)
            v.addWidget(g)
        for row in card.rows:
            v.addSpacing(10)
            v.addWidget(_label(row, 10.5, MUTED if card.big or card.gauges else TEXT))
        if card.timers:
            for it in self.items[:cards.MAX_ROWS]:
                v.addSpacing(8)
                line = QHBoxLayout()
                line.setSpacing(16)
                name = str(it["label"])
                line.addWidget(_label(name[:1].upper() + name[1:], 11, TEXT), 1)
                clock = _label("", 18, TEXT, QFont.Light, wrap=False)
                self.clocks.append((clock, it["due"]))
                line.addWidget(clock)
                v.addLayout(line)
            if not self.items:
                v.addSpacing(8)
                v.addWidget(_label("Nothing is running", 11, MUTED))
        self._count()
        self.box.addWidget(self.body)
        self.body.show()          # Qt gives a hidden widget no room, so a card replacing a visible one collapsed

    def _count(self) -> None:
        for clock, due in self.clocks:
            text = cards.countdown(due - time.time())
            if clock.text() != text:
                clock.setText(text)

    # ── coming and going ──
    def _settle(self) -> None:
        self.box.activate()
        self.setFixedHeight(max(1, self.box.heightForWidth(WIDTH) if self.box.hasHeightForWidth() else self.sizeHint().height()))

    def _open(self) -> None:
        if not self.isVisible():
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            area = screen.availableGeometry()
            self.home = QPoint(area.right() - WIDTH - MARGIN, area.top() + MARGIN)
            self.k = 0.0
        self.leaving = False
        self.opened = time.monotonic()
        self.until = self.opened + STAY
        self._settle()
        self._place()
        self.show()
        self.raise_()
        self._timer.start()

    def set_speaking(self, speaking: bool) -> None:
        """She is still talking about it, so it stays."""
        if self.speaking and not speaking:
            self.until = time.monotonic() + STAY
        self.speaking = speaking

    def dismiss(self) -> None:
        self.leaving = True

    def _tick(self) -> None:
        now = time.monotonic()
        held = self.underMouse() or (self.speaking and now - self.opened < LONGEST)
        if now > self.until and not held:
            self.leaving = True
        goal = 0.0 if self.leaving else 1.0
        self.k = goal if self.reduced else self.k + (goal - self.k) * 0.2
        if self.leaving and self.k < 0.02:
            self._timer.stop()
            self.hide()
            return
        self._place()
        for g in self.gauges:
            if abs(g.value - g.shown) > 0.1:
                g.shown = g.value if self.reduced else g.shown + (g.value - g.shown) * 0.12
                g.update()
        self._count()

    def _place(self) -> None:
        self.setWindowOpacity(max(0.0, min(1.0, self.k)))
        self.move(self.home.x() + round((1 - self.k) * 36), self.home.y())

    def mousePressEvent(self, _):
        self.dismiss()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 14, 14)
        ground = QColor(PANE)
        ground.setAlpha(244)
        p.fillPath(shape, ground)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawPath(shape)
