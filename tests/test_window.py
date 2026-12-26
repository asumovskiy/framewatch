import json
import os
from time import monotonic

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

from framewatch import DEMO  # noqa: E402
from framewatch.detection import Kind  # noqa: E402
from framewatch.ui.window import Window, configure  # noqa: E402
from framewatch.ui.workers import _image  # noqa: E402


def until(condition, timeout=5):
    limit = monotonic() + timeout
    while monotonic() < limit:
        QTest.qWait(15)
        if condition():
            return
    pytest.fail("The expected UI state was not reached")


@pytest.fixture(scope="module")
def window():
    app = QApplication.instance() or QApplication([])
    configure(app)
    widget = Window()
    widget.show()
    widget.load(DEMO)
    try:
        until(lambda: widget.video and not widget.pending, timeout=30)
        yield widget
    finally:
        widget.close()


@pytest.fixture(autouse=True)
def reset(window, monkeypatch):
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: errors.append(args[2]))
    window.set_speed(1.0)
    window.panel.filter_by(None)
    window.seek(0)
    until(lambda: not window.pending)
    yield
    assert not errors


def test_image_copy_handles_decoder_padding():
    pixels = np.full((16, 256, 3), 22, dtype=np.uint8)
    image = _image(pixels[:, :216])
    pixels[:] = 0
    assert image.pixelColor(215, 15).red() == 22


def test_demo_has_clickable_thumbnails_and_comparison(window):
    items = window.panel.listing
    until(lambda: len(items.delegate.thumbs) >= 3)
    assert items.count() == 4
    QTest.mouseClick(
        items.viewport(),
        Qt.MouseButton.LeftButton,
        pos=items.visualItemRect(items.item(0)).center(),
    )
    until(lambda: not window.pending)
    assert window.current == window.events[0]
    assert window.panel.compare_button.isEnabled()
    window.panel.compare_button.click()
    until(lambda: not window.viewer.before.isNull())
    assert window.viewer.before != window.viewer.image
    viewer = window.viewer
    QTest.mouseClick(viewer, Qt.MouseButton.LeftButton, pos=QPoint(viewer.width() // 3, 70))
    assert 0.1 < viewer.split < 0.5
    window.escape()
    assert viewer.before.isNull()


def test_playback_and_frame_steps(window):
    window.step(1)
    until(lambda: not window.pending)
    assert window.position == pytest.approx(1 / 24)
    window.step(-1)
    until(lambda: not window.pending)
    assert window.position == 0
    window.play.click()
    until(lambda: window.position > 0.2)
    window.play.click()
    assert not window.timer.isActive()
    window.set_speed(4)
    window.seek(31.75)
    window.toggle_play()
    until(lambda: not window.timer.isActive() and not window.pending)
    assert window.position == window.video.timestamps[-1]


def test_scrubbing_uses_the_last_requested_frame(window):
    for t in [11.5, 15, 18, 29, 27, 9, 18.5]:
        window.seek(t)
    until(lambda: not window.pending)
    assert window.current.kind is Kind.DARK
    assert window.viewer.image.pixelColor(150, 150).lightness() < 20
    window.panel.filter_by(Kind.DARK)
    assert window.panel.listing.count() == 1 and len(window.events) == 4
    graph = window.timeline.graph
    QTest.mouseClick(graph, Qt.MouseButton.LeftButton, pos=QPoint(int(graph._x(25)), 15))
    until(lambda: not window.pending)
    assert window.current.kind is Kind.BRIGHT
    window.timeline.choose("light")
    assert "/ 255" in window.timeline.value.text()
    window.timeline.choose("change")


def test_loop_replays_and_stops(window):
    window.choose_event(window.events[1])
    until(lambda: not window.pending)
    window.panel.loop_button.click()
    assert window.repeating and window.timer.isActive()
    until(lambda: not window.pending)
    window.started -= 6
    until(lambda: window.started > monotonic() - 1 and not window.pending)
    assert 9.25 < window.position < 10
    window.loop()
    assert not window.timer.isActive() and window.repeating is None


def test_snapshot_and_export(window, tmp_path, monkeypatch):
    screenshot = tmp_path / "snapshot.png"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **kw: (str(screenshot), "PNG (*.png)")
    )
    window.snapshot()
    assert QImage(str(screenshot)).size() == window.viewer.image.size()
    window.panel.filter_by(Kind.BLUR)
    report = tmp_path / "info"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName", lambda *a, **kw: (str(report), "JSON (*.json)")
    )
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    window.export_button.click()
    assert len(json.loads(report.with_suffix(".json").read_bytes())["events"]) == 4


def test_export_interactive_review_from_qt(window, tmp_path, monkeypatch):
    name = tmp_path / "разбор"

    def interactive(*args, **kwargs):
        selected = next(f for f in args[3].split(";;") if f.startswith("Интерактивный"))
        return str(name), selected

    monkeypatch.setattr(QFileDialog, "getSaveFileName", interactive)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    window.export_button.click()
    result = name.with_suffix(".html").read_text(encoding="utf8")
    assert 'data-demo="false"' in result
    assert '"format":"framewatch-review/1"' in result
    assert DEMO.name not in result


def test_cancel_and_reject_file_keep_active_video(window, tmp_path, monkeypatch):
    old = window.video
    window.load(DEMO)
    window.inspector.requestInterruption()
    until(lambda: not window.inspector)
    assert window.video is old
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: warnings.append(a[2]))
    window.load(tmp_path / "absent.mp4")
    until(lambda: not window.inspector)
    assert window.video is old and len(warnings) == 1


def test_change_duration_and_reset_reuses_analysis(window):
    video = window.video

    def change_threshold():
        dialog = QApplication.activeModalWidget()
        dialog.fields["min_duration"].setValue(5)
        dialog.validate()

    def reset_threshold():
        dialog = QApplication.activeModalWidget()
        dialog.reset()
        dialog.validate()

    QTimer.singleShot(0, change_threshold)
    window.preferences()
    until(lambda: not window.pending)
    assert not window.events and window.panel.empty.isVisible()
    QTimer.singleShot(0, reset_threshold)
    window.preferences()
    until(lambda: not window.pending)
    assert window.video is video and len(window.events) == 4
