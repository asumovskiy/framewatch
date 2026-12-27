import sys
from pathlib import Path
from time import monotonic

from PyQt6.QtCore import QBuffer, QIODevice, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QKeySequence, QPalette, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QVBoxLayout,
    QWidget,
)

from .. import ASSETS, DEMO
from ..detection import DEFAULTS, Event
from ..media import FORMATS
from ..report import format_time
from .dialogs import Preferences, export_dialog, instructions
from .events import EventPanel
from .timeline import Timeline, event_at
from .viewer import Viewer
from .widgets import SECONDARY, button, decimal, divider, glyph, icon, label, row
from .workers import Decoder, Inspector


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FrameWatch")
        self.setWindowIcon(icon("logo"))
        self.setMinimumSize(1020, 668)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(screen.width() - 56, 1392), min(screen.height() - 85, 918))
        self.setAcceptDrops(True)
        self.settings = DEFAULTS
        self.video = self.path = None
        self.decoder = self.inspector = None
        self.events = []
        self.current = None
        self.position = 0.0
        self.serial = 0
        self.pending = False
        self.reference_serial = 0
        self.comparing = False
        self.repeating = None
        self.rate = 1.0
        self.timer = QTimer(self, interval=12)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self._tick)
        self._build()
        self._shortcuts()
        self._enable(False)

    def _build(self):
        body = QWidget()
        self.setCentralWidget(body)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.toolbar = self._toolbar()
        layout.addWidget(self.toolbar)
        self.rule = divider()
        layout.addWidget(self.rule)
        self.content = QVBoxLayout()
        self.content.setContentsMargins(5, 5, 5, 5)
        self.content.setSpacing(5)
        upper = row(5)
        player = QVBoxLayout()
        player.setContentsMargins(0, 0, 0, 0)
        player.setSpacing(0)
        self.viewer = Viewer()
        self.viewer.clicked.connect(self.toggle_play)
        self.viewer.fullscreen.connect(self.toggle_fullscreen)
        player.addWidget(self.viewer, 1)
        self.controls = self._controls()
        player.addWidget(self.controls)
        upper.addLayout(player, 1)
        self.panel = EventPanel()
        self.panel.chosen.connect(self.choose_event)
        self.panel.compare.connect(self.compare)
        self.panel.loop.connect(self.loop)
        self.panel.listing.visible_times.connect(self._request_thumbnails)
        upper.addWidget(self.panel)
        self.content.addLayout(upper, 1)
        self.timeline = Timeline()
        self.timeline.graph.seek.connect(self.seek)
        self.content.addWidget(self.timeline)
        layout.addLayout(self.content)
        self._adapt()

    def _toolbar(self):
        top = QFrame()
        top.setObjectName("toolbar")
        top.setFixedHeight(47)
        layout = row(11)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.addWidget(glyph("logo", size=24))
        layout.addWidget(label("FrameWatch", "brand"))
        layout.addSpacing(9)
        layout.addWidget(divider(True))
        layout.addSpacing(8)
        self.filename = label("Нет записи", "file")
        layout.addWidget(self.filename)
        self.demo_badge = label("(пример)", "secondary")
        self.demo_badge.hide()
        layout.addWidget(self.demo_badge)
        self.specs = label("", "duration")
        layout.addSpacing(9)
        layout.addWidget(self.specs)
        layout.addStretch()
        layout.addWidget(button("sliders", "", self.preferences, tip="Пороги обнаружения"))
        layout.addWidget(button("help", "", self.help, tip="Справка и демо (F1)"))
        layout.addSpacing(5)
        layout.addWidget(
            button("folder", "Открыть видео", self.open_dialog, tip="Открыть видео (Ctrl+O)")
        )
        self.export_button = button(
            "download",
            "Отчёт…",
            self.export,
            style="primary",
            tip="HTML, CSV, JSON (Ctrl+E)",
        )
        layout.addWidget(self.export_button)
        top.setLayout(layout)
        return top

    def _controls(self):
        panel = QFrame()
        panel.setObjectName("toolbar")
        panel.setFixedHeight(46)
        layout = row(4)
        layout.setContentsMargins(8, 0, 9, 0)
        layout.addWidget(button("back", "", lambda: self.step(-1), tip="Предыдущий кадр (←)"))
        self.play = button(
            "play",
            "",
            self.toggle_play,
            style="play",
            tip="Воспроизвести / пауза (Пробел)",
            size=19,
        )
        layout.addWidget(self.play)
        layout.addWidget(button("next", "", lambda: self.step(1), tip="Следующий кадр (→)"))
        layout.addSpacing(6)
        self.time = label("00:00.00", "elapsed")
        self.duration = label("/  00:00.00", "duration")
        layout.addWidget(self.time)
        layout.addWidget(self.duration)
        layout.addStretch()
        self.mode = button("", "", self.exit_mode, style="select")
        self.mode.setMinimumWidth(116)
        self.mode.setMaximumWidth(146)
        self.mode.setToolTip("Выйти из режима (Esc)")
        self.mode.setAccessibleName("Выйти из режима")
        self.mode.hide()
        layout.addWidget(self.mode)
        self.speed = button("", "1×", style="speed", tip="Скорость просмотра")
        self.speed.setFixedWidth(64)
        menu = QMenu(self.speed)
        for speed in (0.25, 0.5, 1.0, 1.5, 2.0, 4.0):
            menu.addAction(
                decimal(speed) + "×", lambda checked=False, value=speed: self.set_speed(value)
            )
        self.speed.setMenu(menu)
        layout.addWidget(self.speed)
        layout.addWidget(button("camera", "", self.snapshot, tip="Сохранить кадр PNG (Ctrl+S)"))
        self.full = button("fullscreen", "", self.toggle_fullscreen, tip="Во весь экран (F)")
        layout.addWidget(self.full)
        panel.setLayout(layout)
        return panel

    def _shortcuts(self):
        for key, action in {
            "Ctrl+O": self.open_dialog,
            "Ctrl+E": self.export,
            "Ctrl+S": self.snapshot,
            "Space": self.toggle_play,
            "Left": lambda: self.step(-1),
            "Right": lambda: self.step(1),
            "F": self.toggle_fullscreen,
            "F1": self.help,
            "C": self.compare,
            "L": self.loop,
            "Escape": self.escape,
        }.items():
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(action)

    def _adapt(self):
        self.panel.setFixedWidth(max(304, min(376, round(self.width() * 0.27))))
        self.timeline.setFixedHeight(max(150, min(202, round(self.height() * 0.212))))
        if self.path:
            self.filename.setText(
                self.filename.fontMetrics().elidedText(
                    self.path.name, Qt.TextElideMode.ElideMiddle, max(100, self.width() - 890)
                )
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "timeline"):
            self._adapt()

    def _enable(self, enabled):
        for widget in (self.controls, self.panel, self.timeline, self.export_button):
            widget.setEnabled(enabled)

    def open_dialog(self):
        if self.inspector:
            return
        self.pause()
        formats = " ".join(f"*{ext}" for ext in FORMATS)
        path, _ = QFileDialog.getOpenFileName(self, "Открыть запись", "", f"Видео ({formats})")
        if path:
            self.load(Path(path))

    def load(self, path: Path):
        if self.inspector:
            return
        self.exit_mode()
        self.pause()
        self.progress = QProgressDialog("Анализ видеозаписи…", "Отменить", 0, 100, self)
        self.progress.setWindowTitle("FrameWatch")
        self.progress.setMinimumSize(380, 124)
        self.progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress.setMinimumDuration(350)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.inspector = Inspector(path)
        self.progress.canceled.connect(self.inspector.requestInterruption)
        self.inspector.progress.connect(self.progress.setValue)
        self.inspector.finished.connect(self._analysed)
        self.progress.setValue(0)
        self.inspector.start()

    def _analysed(self):
        if not self.inspector:
            return
        job, self.inspector = self.inspector, None
        job.deleteLater()
        was_cancelled = self.progress.wasCanceled()
        self.progress.close()
        self.progress.deleteLater()
        if was_cancelled or job.result is None:
            if job.error:
                QMessageBox.warning(self, "Не удалось открыть запись", job.error)
            return
        if self.decoder:
            self.decoder.stop()
            self.decoder.deleteLater()
        self.path, self.video = job.path, job.result
        self.setWindowTitle(f"FrameWatch  ·  {self.path.name}")
        self.filename.setToolTip(self.path.name)
        self.demo_badge.setVisible(self.path == DEMO)
        self._adapt()
        v = self.video
        self.specs.setText(f"{v.width} × {v.height}   {decimal(v.fps)} кадр/с")
        self.viewer.image = QImage()
        self.duration.setText("/  " + format_time(v.duration))
        self.decoder = Decoder(self.path, self.video)
        self.decoder.ready.connect(self._frame)
        self.decoder.reference.connect(self._before)
        self.decoder.thumbnail.connect(self._thumbnail)
        self.decoder.failed.connect(self._error)
        self.decoder.start()
        self._enable(True)
        self._classify(new_file=True)
        self.seek(0)

    def _classify(self, new_file=False):
        self.events = self.video.events(self.settings)
        self.panel.set_data(self.video, self.events, new_file)
        self.timeline.graph.set_data(self.video, self.events, self.timeline.graph.metric)

    def _request_thumbnails(self, times):
        if self.decoder:
            self.decoder.thumbnails(times)

    def _thumbnail(self, time: float, image: QImage):
        if self.sender() == self.decoder:
            self.panel.listing.receive(time, image)

    def _error(self, error: str):
        if self.sender() != self.decoder:
            return
        self.pause()
        self.exit_mode()
        self.pending = False
        self.controls.setEnabled(False)
        QMessageBox.warning(self, "Ошибка воспроизведения", error)

    def _request(self, seconds: float):
        self.position = self.video.timestamps[self.video.index(seconds)]
        self.serial += 1
        self.pending = True
        self.decoder.request(self.serial, self.position)

    def _frame(self, serial: int, time: float, image: QImage):
        if serial != self.serial:
            return
        self.pending = False
        self.current = event_at(self.events, time)
        self.viewer.show_frame(image, self.current)
        self.time.setText(format_time(time))
        self.panel.highlight(self.repeating or self.current)
        self.timeline.update_position(time)

    def seek(self, time: float):
        if self.decoder:
            self.exit_mode()
            self.pause()
            self._request(time)

    def step(self, direction: int):
        if self.video:
            index = self.video.index(self.position) + direction
            self.seek(self.video.timestamps[max(0, min(self.video.frames - 1, index))])

    def choose_event(self, event: Event):
        self.seek(event.middle)

    def pause(self):
        self.timer.stop()
        self.play.setIcon(icon("play", "#f3f2eb"))

    def _start(self):
        self.anchor = self.position
        self.started = monotonic()
        self.play.setIcon(icon("pause", "#f3f2eb"))
        self.timer.start()

    def toggle_play(self):
        if not self.decoder or not self.decoder.isRunning():
            return
        if self.comparing:
            self.exit_mode()
        if self.timer.isActive():
            self.pause()
        else:
            if self.position >= self.video.timestamps[-1]:
                self._request(0)
            self._start()

    def set_speed(self, value: float):
        self.rate = value
        self.speed.setText(decimal(value) + "×")
        if self.timer.isActive():
            self._start()

    def _tick(self):
        if self.pending:
            return
        time = self.anchor + (monotonic() - self.started) * self.rate
        if self.repeating and time >= min(self.repeating.end + 0.65, self.video.duration):
            self._request(max(0, self.repeating.start - 0.65))
            self._start()
        elif time >= self.video.duration:
            self.pause()
            self._request(self.video.duration)
        elif self.video.index(time) != self.video.index(self.position):
            self._request(time)

    def compare(self):
        if self.comparing:
            self.exit_mode()
            return
        event = self.repeating or self.current
        if not event or not event.start:
            return
        self.seek(event.middle)
        self.comparing = True
        self.reference_serial += 1
        self.decoder.request(self.reference_serial, max(0, event.start - 0.5), reference=True)
        self.panel.compare_button.setText("Закрыть")
        self.mode.setText("Сравнение  ×")
        self.mode.show()

    def _before(self, serial: int, image: QImage):
        if self.comparing and serial == self.reference_serial:
            self.viewer.compare(image)

    def loop(self):
        if self.repeating:
            self.exit_mode()
            return
        event = self.current
        if not event:
            return
        self.seek(max(0, event.start - 0.65))
        self.repeating = event
        self.panel.loop_button.setText("Остановить")
        self.mode.setText("Повтор  ×")
        self.mode.show()
        self._start()

    def exit_mode(self):
        if self.repeating:
            self.pause()
        self.repeating = None
        self.comparing = False
        self.viewer.compare(QImage())
        self.mode.hide()
        self.panel.compare_button.setText("Сравнить")
        self.panel.loop_button.setText("Повтор")
        self.panel.highlight(self.current)

    def toggle_fullscreen(self):
        if not self.video:
            return
        full = not self.isFullScreen()
        for widget in (self.toolbar, self.rule, self.timeline, self.panel):
            widget.setVisible(not full)
        if full:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()
        elif self.was_maximized:
            self.showMaximized()
        else:
            self.showNormal()
        self.full.setIcon(icon("restore" if full else "fullscreen"))

    def escape(self):
        if self.isFullScreen():
            self.toggle_fullscreen()
        else:
            self.exit_mode()

    def preferences(self):
        self.pause()
        preferences = Preferences(self, self.settings)
        if preferences.exec():
            self.exit_mode()
            self.settings = preferences.settings
            if self.video:
                self._classify()
                self._request(self.position)

    def snapshot(self):
        if self.viewer.image.isNull() or self.pending:
            return
        self.pause()
        name = f"frame-{self.video.index(self.position) + 1:06}.png"
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Сохранить текущий кадр предпросмотра",
            name,
            "PNG (*.png)",
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".png":
            path = Path(filename + ".png")
        try:
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            if not self.viewer.image.save(buffer, "PNG"):
                raise OSError("Ошибка кодирования PNG")
            with path.open("xb") as file:
                file.write(bytes(buffer.data()))
        except FileExistsError:
            QMessageBox.warning(self, "Файл уже существует", "Укажите другое имя для кадра.")
        except OSError as exc:
            QMessageBox.warning(self, "Кадр не сохранён", str(exc))

    def export(self):
        if self.video:
            self.pause()
            export_dialog(self, self.video, self.settings)

    def help(self):
        self.pause()
        if instructions(self):
            self.load(DEMO)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if not self.inspector and len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.load(Path(event.mimeData().urls()[0].toLocalFile()))
        event.acceptProposedAction()

    def closeEvent(self, event):
        self.pause()
        if self.inspector:
            self.inspector.finished.disconnect(self._analysed)
            self.inspector.requestInterruption()
            self.inspector.wait()
            self.inspector = None
        if self.decoder:
            self.decoder.stop()
        super().closeEvent(event)


def configure(app: QApplication):
    app.setApplicationName("FrameWatch")
    app.setWindowIcon(icon("logo"))
    app.setStyle("Fusion")
    palette = app.palette()
    for role, value in {
        "Window": "#282828",
        "WindowText": "#edf3f9",
        "Text": "#edf3f9",
        "Base": "#202020",
        "Button": "#383838",
        "ButtonText": "#edf3f9",
        "Highlight": "#705731",
        "HighlightedText": "#ffffff",
        "PlaceholderText": SECONDARY,
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(value))
    app.setPalette(palette)
    app.setStyleSheet((ASSETS / "theme.qss").read_text(encoding="utf-8"))


def main():
    app = QApplication(sys.argv)
    configure(app)
    window = Window()
    window.show()
    window.load(Path(sys.argv[1]) if len(sys.argv) == 2 else DEMO)
    return app.exec()
