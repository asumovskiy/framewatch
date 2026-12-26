from bisect import bisect_right

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PyQt6.QtWidgets import QFrame, QMenu, QVBoxLayout, QWidget

from ..detection import Event, Reading
from ..media import Video
from ..report import COLORS, LABELS, format_time
from .widgets import ACCENT, SECONDARY, button, decimal, glyph, icon, label, row

METRICS = {"change": "Движение", "light": "Яркость", "sharpness": "Резкость"}


def value_text(sample: Reading, metric: str) -> str:
    value = getattr(sample, metric)
    if value is None:
        return "первый кадр"
    suffix = {"change": "%", "light": " / 255", "sharpness": ""}[metric]
    return decimal(value, 2 if metric == "change" else 1) + suffix


def event_at(events: list[Event], time: float) -> Event | None:
    i = bisect_right(events, time, key=lambda event: event.start) - 1
    if i >= 0 and time < events[i].end:
        return events[i]
    return None


class Graph(QWidget):
    seek = pyqtSignal(float)

    def __init__(self):
        super().__init__()
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(86)
        self.setAccessibleName("Переход по времени")
        self.video = None
        self.seconds = 0.0
        self.hover = None
        self.metric = "change"
        self.events = []
        self._cache = None

    def set_data(self, video: Video, events: list[Event], metric: str):
        self.video, self.events, self.metric = video, events, metric
        self._cache = None
        self.hover = None
        self.update()

    def _x(self, seconds):
        return 6 + (self.width() - 12) * seconds / self.video.duration

    def _time(self, event):
        fraction = (event.position().x() - 6) / (self.width() - 12)
        return max(0, min(fraction, 1)) * self.video.duration

    def mousePressEvent(self, event):
        if self.video and event.button() == Qt.MouseButton.LeftButton:
            self.seek.emit(self._time(event))

    def mouseMoveEvent(self, event):
        if self.video:
            self.hover = self._time(event)
            if event.buttons() & Qt.MouseButton.LeftButton:
                self.seek.emit(self.hover)
            self.update()

    def leaveEvent(self, event):
        self.hover = None
        self.update()

    def resizeEvent(self, event):
        self._cache = None

    def _draw_trace(self, painter, top, bottom):
        values = np.fromiter(
            (getattr(r, self.metric) or 0.0 for r in self.video.readings), dtype=float
        )
        times = np.fromiter((r.time for r in self.video.readings), dtype=float)
        # A hard cut can change every pixel; keep smaller motion visible between cuts.
        cap = 255 if self.metric == "light" else max(1, np.percentile(values, 97) * 1.2)
        columns = max(1, self.width() - 12)
        if len(values) > columns:
            bins = np.floor(times * columns / self.video.duration).astype(int)
            starts = np.r_[0, 1 + np.flatnonzero(np.diff(bins))]
            values = np.maximum.reduceat(values, starts)
            times = times[starts]
        curve = QPainterPath()
        for i, (time, value) in enumerate(zip(times, values, strict=True)):
            y = bottom - (bottom - top) * min(1, value / cap)
            if i:
                curve.lineTo(self._x(time), y)
            else:
                curve.moveTo(self._x(time), y)
        curve.lineTo(self.width() - 6, curve.currentPosition().y())
        fill = QPainterPath(curve)
        fill.lineTo(self.width() - 6, bottom)
        fill.lineTo(6, bottom)
        gradient = QLinearGradient(0, top, 0, bottom)
        gradient.setColorAt(0, QColor(58, 223, 193, 84))
        gradient.setColorAt(1, QColor(58, 223, 193, 9))
        painter.fillPath(fill, gradient)
        painter.strokePath(curve, QPen(QColor(ACCENT), 1.65))

    def _render(self):
        scale = self.devicePixelRatioF()
        image = QPixmap(self.size() * scale)
        image.setDevicePixelRatio(scale)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont("Cascadia Mono")
        font.setPixelSize(12)
        painter.setFont(font)
        top, bottom = 8, self.height() - 34
        duration = self.video.duration
        divisions = max(2, min(10, self.width() // 105))
        intervals = (0.25, 0.5, 1, 2, 4, 5, 10, 15, 20, 30, 60, 120, 300, 600, 900, 1800, 3600)
        step = next((n for n in intervals if n >= duration / divisions), duration / divisions)
        ticks = [
            i * step
            for i in range(1, int(duration / step) + 1)
            if i * step < duration - step * 0.55
        ]
        painter.setPen(QPen(QColor("#303741"), 1, Qt.PenStyle.DotLine))
        for y in (top, (top + bottom) / 2, bottom):
            painter.drawLine(6, int(y), self.width() - 6, int(y))
        for tick in [0, *ticks, duration]:
            x = self._x(tick)
            painter.setPen(QColor("#2d343e"))
            painter.drawLine(QPointF(x, top), QPointF(x, bottom + 11))
            text = format_time(tick)
            if step >= 1:
                text = text.split(".")[0]
            length = painter.fontMetrics().horizontalAdvance(text)
            left = max(0, min(self.width() - length, x - length / 2))
            painter.setPen(QColor(SECONDARY))
            painter.drawText(QPointF(left, self.height() - 2), text)
        for event in self.events:
            color = QColor(COLORS[event.kind])
            start = self._x(event.start)
            width = max(1, self._x(event.end) - start)
            color.setAlpha(34)
            painter.fillRect(QRectF(start, top, width, bottom - top + 3), color)
            color.setAlpha(255)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(start, bottom + 3, width, 6), 2.5, 2.5)
        self._draw_trace(painter, top, bottom)
        painter.end()
        return image

    def paintEvent(self, event):
        if not self.video:
            return
        if self._cache is None:
            self._cache = self._render()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawPixmap(0, 0, self._cache)
        x = self._x(self.seconds)
        painter.setPen(QPen(QColor("#f3fbff"), 2))
        painter.drawLine(QPointF(x, 3), QPointF(x, self.height() - 21))
        painter.setBrush(QColor("#f3fbff"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(x - 6, 0),
                    QPointF(x + 6, 0),
                    QPointF(x + 6, 6),
                    QPointF(x, 12),
                    QPointF(x - 6, 6),
                ]
            )
        )
        if self.hover is None:
            return
        x = self._x(self.hover)
        hit = event_at(self.events, self.hover)
        text = (
            format_time(self.hover)
            + "   "
            + value_text(self.video.reading(self.hover), self.metric)
        )
        if hit:
            text += "   ·   " + LABELS[hit.kind]
        painter.setPen(QPen(QColor("#a9b0bd"), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(x, 3), QPointF(x, self.height() - 22))
        width = painter.fontMetrics().horizontalAdvance(text) + 26
        rect = QRectF(max(1, min(x - width / 2, self.width() - width - 1)), 1, width, 30)
        painter.setPen(QColor("#475360"))
        painter.setBrush(QColor("#11171f"))
        painter.drawRoundedRect(rect, 7, 7)
        painter.setPen(QColor("white"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class Timeline(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.graph = Graph()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(19, 10, 19, 13)
        layout.setSpacing(7)
        controls = row(10)
        controls.addWidget(glyph("chart", ACCENT, 19))
        controls.addWidget(label("Временная шкала", "heading"))
        controls.addSpacing(8)
        self.metric = button("", "Движение", style="select", tip="Выбрать показатель")
        self.metric.setIcon(icon("down", SECONDARY))
        self.metric.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        menu = QMenu(self.metric)
        for key, text in METRICS.items():
            menu.addAction(text, lambda checked=False, k=key: self.choose(k))
        self.metric.setMenu(menu)
        controls.addWidget(self.metric)
        self.value = label("", "value")
        controls.addWidget(self.value)
        controls.addStretch()
        for kind, title in LABELS.items():
            dot = label("")
            dot.setFixedSize(9, 9)
            dot.setStyleSheet(f"background: {COLORS[kind]};border-radius:4px")
            controls.addSpacing(6)
            controls.addWidget(dot)
            controls.addWidget(label(title, "secondary"))
        layout.addLayout(controls)
        layout.addWidget(self.graph, 1)

    def choose(self, metric: str):
        self.metric.setText(METRICS[metric])
        self.graph.set_data(self.graph.video, self.graph.events, metric)
        self.update_position(self.graph.seconds)

    def update_position(self, seconds: float):
        self.graph.seconds = seconds
        self.graph.update()
        if self.graph.video:
            sample = self.graph.video.reading(seconds)
            self.value.setText(value_text(sample, self.graph.metric))
