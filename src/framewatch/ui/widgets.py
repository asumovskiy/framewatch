from functools import lru_cache

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from .. import ASSETS

ACCENT = "#4be5c2"
SECONDARY = "#a5afbe"
WHITE = "#eef3f9"
INK = "#08211f"

_SHAPES = {
    "folder": "M3 18V6a2 2 0 0 1 2-2h5l2 3h7a2 2 0 0 1 2 2v1M3 20l3-9h16l-3 9Z",
    "download": "M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4",
    "movie": "M3 5h18v15H3zM4 10h16M6 5l3 5m3-5 3 5m3-5 3 5",
    "sliders": "M3 7h4m5 0h9M3 17h10m5 0h3M7 7a2.5 2.5 0 1 1 5 0 2.5 2.5 0 1 1-5 0Zm6 10a2.5 2.5 0 1 1 5 0 2.5 2.5 0 1 1-5 0Z",
    "filter": "M3 5h18M6 12h12M9 19h6",
    "help": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9 9a3 3 0 1 1 4 2.8q-1 .4-1 1.7m0 3v.2",
    "compare": "M12 2v20M8 5H4q-1 0-1 1v12q0 1 1 1h4M16 5h4q1 0 1 1v12q0 1-1 1h-4M16 15l5-5M16 10l4-4",
    "play": "M6 4q0-1.3 1.2-.6l13 7.9q1.2.7 0 1.4l-13 7.9Q6 21.3 6 20Z",
    "pause": "M6 4h4v16H6zM14 4h4v16h-4z",
    "next": "M5 5l11 7-11 7ZM18 5v14",
    "back": "M19 5 8 12l11 7ZM6 5v14",
    "left": "m15 6-6 6 6 6",
    "right": "m9 6 6 6-6 6",
    "down": "m6 9 6 6 6-6",
    "fullscreen": "M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5",
    "restore": "M3 8h5V3m8 0v5h5M3 16h5v5m8 0v-5h5",
    "camera": "M3 7h4l2-3h6l2 3h4q1 0 1 2v10q0 1-2 1H4q-2 0-2-1V9q0-2 1-2ZM16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z",
    "chart": "M2 12h5l3-9 4 18 3-9h5",
    "check": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM8 12l3 3 5-6",
    "reset": "M3 4v6h6M3 10a9 9 0 1 1 2 8",
    "list": "M3 6h.6M8 6h13M3 12h.6M8 12h13M3 18h.6M8 18h13",
    "blur": "M10 3a9 9 0 0 0 0 18Zm4 2h.1m0 4h.1m0 4h.1m0 4h.1m4-10h.1m0 4h.1m0 4h.1M21 9h.1m0 4h.1",
    "freeze": "M12 2v20M4 7l16 10M4 17 20 7M9 4l3 3 3-3m0 16-3-3-3 3M4 10l4-1-1-4m10 0-1 4 4 1M4 14l4 1-1 4m10 0-1-4 4-1",
    "dark": "M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z",
    "overexposure": "M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0ZM12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1",
    "loop": "M17 2l4 4-4 4M3 12v-2a4 4 0 0 1 4-4h14M7 22l-4-4 4-4m14-2v2a4 4 0 0 1-4 4H3",
}


@lru_cache(maxsize=100)
def icon(name: str, color: str = WHITE) -> QIcon:
    if name == "logo":
        return QIcon(str(ASSETS / "framewatch.svg"))
    solid = name in ("play", "pause", "back", "next")
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<path d="{_SHAPES[name]}" fill="{color if solid else "none"}" stroke="{color}" '
        'stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/></svg>'
    )
    pixels = QPixmap(64, 64)
    pixels.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixels)
    QSvgRenderer(svg.encode()).render(painter)
    painter.end()
    return QIcon(pixels)


def label(text: str, style: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(style)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def glyph(name: str, color: str = SECONDARY, size: int = 18) -> QLabel:
    widget = label("")
    widget.setPixmap(icon(name, color).pixmap(size, size))
    widget.setFixedSize(size, size)
    return widget


def row(spacing: int = 8) -> QHBoxLayout:
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    layout.setContentsMargins(0, 0, 0, 0)
    return layout


def divider(vertical: bool = False) -> QFrame:
    line = QFrame()
    line.setObjectName("divider")
    if vertical:
        line.setFixedSize(1, 25)
    else:
        line.setFixedHeight(1)
    return line


def button(name: str, text: str, action=None, *, style: str = "", tip: str = "", size: int = 18):
    btn = QPushButton(text)
    btn.setObjectName(style or ("outline" if text else "flat"))
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    if name:
        color = INK if style in ("primary", "play") else WHITE
        btn.setIcon(icon(name, color))
        btn.setIconSize(QSize(size, size))
    if not text:
        width = 42 if style == "play" else 34
        btn.setFixedSize(width, width)
    if tip:
        btn.setToolTip(tip)
    btn.setAccessibleName(text or tip)
    if action:
        btn.clicked.connect(action)
    btn.setAutoDefault(False)
    return btn


def decimal(number: float, places: int = 2) -> str:
    return f"{number:.{places}f}".rstrip("0").rstrip(".").replace(".", ",")
