from collections import OrderedDict

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from ..detection import Event, Kind
from ..media import Video
from ..report import COLORS, LABELS, format_time, normal_time
from .widgets import ACCENT, SECONDARY, WHITE, button, decimal, divider, glyph, icon, label, row


class EventDelegate(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.thumbs = OrderedDict()
        self.active = None

    def sizeHint(self, option, index):
        return QSize(250, self.parent().row_height)

    def paint(self, painter: QPainter, option, index):
        event = index.data(Qt.ItemDataRole.UserRole)
        color = QColor(COLORS[event.kind])
        painter.save()
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        rect = QRectF(option.rect).adjusted(1, 3, -1, -3)
        hover = option.state & QStyle.StateFlag.State_MouseOver
        selected = self.active == event
        pen = QColor(color if selected else "#303944")
        background = QColor(color if selected else ("#242e39" if hover else "#1b222c"))
        if selected:
            background.setAlpha(24)
            pen.setAlpha(165)
        painter.setPen(QPen(pen, 1))
        painter.setBrush(background)
        painter.drawRoundedRect(rect, 10, 10)
        mid = rect.center().y()
        height = min(54, rect.height() - 16)
        thumb = QRectF(rect.left() + 10, mid - height / 2, round(height * 16 / 9), height)
        shape = QPainterPath()
        shape.addRoundedRect(thumb, 6, 6)
        painter.save()
        painter.setClipPath(shape)
        painter.fillRect(thumb, QColor("#0c1016"))
        image = self.thumbs.get(event.middle)
        if image:
            size = image.size().scaled(thumb.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            target = QRectF(0, 0, size.width(), size.height())
            target.moveCenter(thumb.center())
            painter.drawImage(target, image)
        painter.restore()
        painter.setPen(QColor(255, 255, 255, 28))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(shape)

        left = thumb.right() + 13
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(left, mid - 15, 8, 8))
        font = QFont("Segoe UI")
        font.setPixelSize(15)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(WHITE))
        painter.drawText(
            QRectF(left + 15, mid - 23, 126, 23), Qt.AlignmentFlag.AlignVCenter, LABELS[event.kind]
        )
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Normal)
        painter.setFont(font)
        painter.setPen(QColor(SECONDARY))
        painter.drawText(
            QRectF(left, mid + 1, 200, 21),
            Qt.AlignmentFlag.AlignVCenter,
            f"{format_time(event.start)}   ·   {decimal(event.duration)} с",
        )
        icon("right", ACCENT if selected else SECONDARY).paint(
            painter, int(rect.right()) - 30, int(mid) - 8, 16, 16
        )
        painter.restore()


class EventList(QListWidget):
    visible_times = pyqtSignal(list)

    def __init__(self):
        super().__init__()
        self.row_height = 80
        self.delegate = EventDelegate(self)
        self.setItemDelegate(self.delegate)
        self.setUniformItemSizes(True)
        self.setMinimumHeight(70)
        self.setMouseTracking(True)
        self.setAcceptDrops(False)
        self.setAccessibleName("Список событий")
        self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.refresh = QTimer(singleShot=True, interval=40)
        self.refresh.timeout.connect(self.request_thumbs)
        self.verticalScrollBar().valueChanged.connect(lambda: self.refresh.start())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        height = min(88, max(65, self.viewport().height() // 4))
        if height != self.row_height:
            self.row_height = height
            self.scheduleDelayedItemsLayout()
        self.refresh.start()

    def request_thumbs(self):
        first = max(0, self.indexAt(self.viewport().rect().topLeft()).row())
        last = min(self.count(), first + self.viewport().height() // self.row_height + 2)
        times = [self.item(i).data(Qt.ItemDataRole.UserRole).middle for i in range(first, last)]
        self.visible_times.emit([t for t in times if t not in self.delegate.thumbs])

    def receive(self, time: float, image: QImage):
        thumbs = self.delegate.thumbs
        thumbs[time] = image
        if len(thumbs) > 96:
            thumbs.popitem(last=False)
        self.viewport().update()


class Summary(QWidget):
    def __init__(self):
        super().__init__()
        base = QVBoxLayout(self)
        base.setContentsMargins(18, 8, 18, 12)
        base.setSpacing(6)
        top = row(7)
        top.addWidget(glyph("check", ACCENT, 17))
        top.addWidget(label("Без замечаний", "summaryTitle"))
        top.addStretch()
        self.score = label("", "score")
        top.addWidget(self.score)
        base.addLayout(top)
        self.track = QFrame()
        self.track.setObjectName("track")
        self.track.setFixedHeight(7)
        self.fill = QFrame(self.track)
        self.fill.setObjectName("fill")
        self.ratio = 0
        base.addWidget(self.track)
        bottom = row()
        self.normal = label("", "secondary")
        self.flagged = label("", "secondary")
        bottom.addWidget(self.normal)
        bottom.addStretch()
        bottom.addWidget(self.flagged)
        base.addLayout(bottom)

    def set_data(self, video: Video, events: list[Event]):
        seconds = normal_time(video, events)
        self.ratio = seconds / video.duration
        self.score.setText(f"{decimal(self.ratio * 100, 1)}%")
        self.normal.setText(f"{decimal(seconds)} из {decimal(video.duration)} с")
        self.flagged.setText(f"События: {decimal(video.duration - seconds)} с")
        self._fill()

    def _fill(self):
        self.fill.setGeometry(0, 0, int(self.ratio * self.track.width()), 7)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fill()


class EventPanel(QFrame):
    chosen = pyqtSignal(object)
    compare = pyqtSignal()
    loop = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        self.events = []
        self.video = None
        self.filter = None
        self.rows = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = row(9)
        header.setContentsMargins(17, 13, 13, 9)
        header.addWidget(label("События", "panelTitle"))
        self.count = label("0", "count")
        header.addWidget(self.count)
        header.addStretch()
        self.filter_button = button("filter", "Все", style="select", tip="Фильтр событий")
        menu = QMenu(self.filter_button)
        menu.addAction("Все события", lambda: self.filter_by(None))
        for kind in Kind:
            menu.addAction(
                icon(kind.value, COLORS[kind]),
                LABELS[kind],
                lambda checked=False, k=kind: self.filter_by(k),
            )
        self.filter_button.setMenu(menu)
        header.addWidget(self.filter_button)
        layout.addLayout(header)
        block = row(0)
        block.setContentsMargins(12, 0, 12, 8)
        self.listing = EventList()
        self.listing.itemClicked.connect(self._select)
        self.listing.itemActivated.connect(self._select)
        block.addWidget(self.listing)
        self.empty = label("Событий нет", "secondary")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.hide()
        block.addWidget(self.empty)
        layout.addLayout(block, 1)
        layout.addWidget(divider())
        self.summary = Summary()
        self.bottom = QStackedWidget()
        self.bottom.addWidget(self.summary)
        self.bottom.addWidget(self._details())
        self.bottom.setFixedHeight(109)
        layout.addWidget(self.bottom)

    def _details(self) -> QWidget:
        block = QWidget()
        layout = QVBoxLayout(block)
        layout.setContentsMargins(17, 9, 17, 12)
        layout.setSpacing(6)
        self.reason = label("", "reason")
        self.reason.setWordWrap(True)
        layout.addWidget(self.reason, 1)
        actions = row()
        self.compare_button = button(
            "compare",
            "Сравнить",
            self.compare.emit,
            style="small",
            tip="Сравнить с кадром за полсекунды до события (C)",
        )
        self.loop_button = button(
            "loop",
            "Повтор",
            self.loop.emit,
            style="small",
            tip="Повторять фрагмент с контекстом (L)",
        )
        actions.addWidget(self.compare_button, 1)
        actions.addWidget(self.loop_button, 1)
        layout.addLayout(actions)
        return block

    def _select(self, item):
        self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def set_data(self, video: Video, events: list[Event], new_file=False):
        self.events, self.video = events, video
        if new_file:
            self.listing.delegate.thumbs.clear()
        self.summary.set_data(video, events)
        self.filter_by(None)
        self.listing.delegate.active = None
        self.bottom.setCurrentIndex(0)

    def filter_by(self, kind: Kind | None):
        self.filter = kind
        self.filter_button.setText(LABELS[kind] if kind else "Все")
        self.listing.clear()
        self.rows.clear()
        for event in self.events:
            if kind and event.kind != kind:
                continue
            item = QListWidgetItem(self.listing)
            item.setData(Qt.ItemDataRole.UserRole, event)
            description = (
                f"{LABELS[event.kind]}: {format_time(event.start)} / {format_time(event.end)}"
            )
            item.setToolTip(description)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, description)
            self.rows[event] = item
        self.count.setText(str(len(self.rows)))
        self.listing.setVisible(bool(self.rows))
        self.empty.setVisible(not self.rows)
        self.empty.setText("Нет событий этого типа" if kind else "Событий не найдено")
        self.listing.refresh.start()

    def highlight(self, event: Event | None):
        if self.listing.delegate.active == event:
            return
        self.listing.delegate.active = event
        self.listing.viewport().update()
        self.bottom.setCurrentIndex(int(event is not None))
        if event is None:
            return
        if event in self.rows:
            self.listing.scrollToItem(self.rows[event])
        sample = self.video.reading(event.middle)
        self.compare_button.setEnabled(event.start > 0)
        if event.kind is Kind.FREEZE:
            text = f"Кадры почти не меняются {decimal(event.duration)} с. Проверьте, есть ли движение в сцене."
        elif event.kind is Kind.BLUR:
            text = f"Резкость: {decimal(sample.sharpness, 1)}. Мало чётких границ. Сравните с предыдущим кадром."
        else:
            text = f"Яркость в середине фрагмента: {decimal(sample.light, 1)} из 255. Проверьте освещение."
        self.reason.setText(text)
