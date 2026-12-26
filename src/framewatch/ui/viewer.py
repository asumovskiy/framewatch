from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from ..detection import Event
from ..report import COLORS, LABELS
from .widgets import ACCENT, WHITE, icon


class Viewer(QWidget):
    clicked = pyqtSignal()
    fullscreen = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(340, 190)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Просмотр видео")
        self.image = QImage()
        self.before = QImage()
        self.split = 0.5
        self.event = None
        self.metadata = ""

    def show_frame(self, image: QImage, event: Event | None):
        self.image = image
        self.event = event
        self.update()

    def compare(self, before: QImage):
        self.before = before
        self.split = 0.5
        self.setCursor(
            Qt.CursorShape.PointingHandCursor if before.isNull() else Qt.CursorShape.SplitHCursor
        )
        self.update()

    def _picture(self) -> QRectF:
        size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF(
            (self.width() - size.width()) / 2,
            (self.height() - size.height()) / 2,
            size.width(),
            size.height(),
        )

    def _drag(self, x):
        bounds = self._picture()
        if bounds.width():
            self.split = min(0.98, max(0.02, (x - bounds.left()) / bounds.width()))
            self.update()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self.before.isNull():
            self.clicked.emit()
        else:
            self._drag(event.position().x())

    def mouseMoveEvent(self, event):
        if not self.before.isNull() and event.buttons() & Qt.MouseButton.LeftButton:
            self._drag(event.position().x())

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.fullscreen.emit()

    def _badge(self, painter: QPainter, text: str, *, right=False, mark=None, color=ACCENT):
        size = painter.fontMetrics().horizontalAdvance(text) + (45 if mark else 24)
        rect = QRectF(self.width() - 16 - size if right else 16, 16, size, 32)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(8, 14, 21, 208))
        painter.drawRoundedRect(rect, 8, 8)
        if mark:
            icon(mark, color).paint(painter, int(rect.left() + 10), 23, 18, 18)
            rect.adjust(20, 0, 0, 0)
        painter.setPen(QColor(WHITE))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        mask = QPainterPath()
        mask.addRoundedRect(QRectF(self.rect()), 13, 13)
        painter.setClipPath(mask)
        painter.fillRect(self.rect(), QColor("#070a0e"))
        if self.image.isNull():
            painter.setPen(QColor("#a6b5c1"))
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                "Откройте видео или перетащите его в окно",
            )
            return
        picture = self._picture()
        painter.drawImage(picture, self.image)
        font = QFont("Segoe UI")
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        if self.before.isNull():
            if self.event:
                kind = self.event.kind
                self._badge(painter, LABELS[kind], mark=kind.value, color=COLORS[kind])
            else:
                self._badge(painter, "Без замечаний", mark="check")
            self._badge(painter, self.metadata, right=True)
            return

        x = picture.left() + self.split * picture.width()
        painter.save()
        painter.setClipRect(QRectF(0, 0, x, self.height()), Qt.ClipOperation.IntersectClip)
        painter.drawImage(picture, self.before)
        painter.restore()
        painter.setPen(QPen(QColor(WHITE), 2))
        painter.drawLine(QPointF(x, picture.top()), QPointF(x, picture.bottom()))
        center = QPointF(x, picture.center().y())
        painter.setBrush(QColor("#131b23"))
        painter.drawEllipse(center, 19, 19)
        icon("left").paint(painter, int(x) - 15, int(center.y()) - 8, 16, 16)
        icon("right").paint(painter, int(x) - 1, int(center.y()) - 8, 16, 16)
        self._badge(painter, "До события")
        self._badge(painter, "Во время", right=True)
