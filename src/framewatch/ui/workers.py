from pathlib import Path
from threading import Condition

import numpy as np
from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtGui import QImage

from ..media import Cancelled, FrameReader, MediaError, Video, inspect_video


class Inspector(QThread):
    progress = pyqtSignal(int)

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = inspect_video(self.path, self.progress.emit, self.isInterruptionRequested)
        except Cancelled:
            pass
        except MediaError as exc:
            self.error = str(exc)
        except Exception:
            self.error = "Не удалось обработать запись. Проверьте файл и попробуйте ещё раз."


def _image(pixels) -> QImage:
    pixels = np.ascontiguousarray(pixels)
    height, width, _ = pixels.shape
    # The decoder reuses its buffers. Qt still needs the pixels after this call returns.
    return QImage(pixels.data, width, height, pixels.strides[0], QImage.Format.Format_RGB888).copy()


class Decoder(QThread):
    ready = pyqtSignal(int, float, QImage)
    reference = pyqtSignal(int, QImage)
    thumbnail = pyqtSignal(float, QImage)
    failed = pyqtSignal(str)

    def __init__(self, path: Path, video: Video):
        super().__init__()
        self.path = path
        self.video = video
        self._condition = Condition()
        self._request = None
        self._reference = None
        self._thumbnails = []
        self._stopping = False

    def request(self, serial: int, time: float, *, reference=False):
        with self._condition:
            # Scrubbing should replace an outstanding seek rather than queue every mouse move.
            if reference:
                self._reference = (serial, time)
            else:
                self._request = (serial, time)
            self._condition.notify()

    def thumbnails(self, times: list[float]):
        with self._condition:
            self._thumbnails = list(reversed(times))
            self._condition.notify()

    def stop(self):
        with self._condition:
            self._stopping = True
            self._condition.notify()
        self.wait()

    def _take(self):
        with self._condition:
            while not (self._stopping or self._request or self._reference or self._thumbnails):
                self._condition.wait()
            if self._stopping:
                return None
            if self._request:
                task, self._request = self._request, None
                return "frame", *task
            if self._reference:
                task, self._reference = self._reference, None
                return "reference", *task
            return "thumbnail", 0, self._thumbnails.pop()

    def run(self):
        try:
            with (
                FrameReader(self.path, self.video) as player,
                FrameReader(self.path, self.video) as stills,
            ):
                while task := self._take():
                    kind, serial, time = task
                    if kind == "frame":
                        actual, pixels = player.at(time)
                        self.ready.emit(serial, actual, _image(pixels))
                    elif kind == "reference":
                        self.reference.emit(serial, _image(stills.at(time)[1]))
                    else:
                        self.thumbnail.emit(time, _image(stills.at(time, max_width=216)[1]))
        except (MediaError, OSError, ValueError, RuntimeError) as exc:
            if not self._stopping:
                self.failed.emit(str(exc))
        except Exception:
            if not self._stopping:
                self.failed.emit("Не удалось отобразить кадр. Попробуйте другую запись.")
