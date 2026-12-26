from array import array
from bisect import bisect_right
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np

from .detection import DEFAULTS, Event, Reading, Settings, detect, measure

FORMATS = {
    ".mp4": "mov",
    ".mov": "mov",
    ".m4v": "mov",
    ".mkv": "matroska",
    ".webm": "matroska",
    ".avi": "avi",
}
SAMPLE_RATE = 8


class MediaError(Exception):
    pass


class Cancelled(Exception):
    pass


@dataclass(slots=True)
class Video:
    width: int
    height: int
    start: float
    duration: float
    timestamps: array
    readings: list[Reading]

    @property
    def frames(self) -> int:
        return len(self.timestamps)

    @property
    def fps(self) -> float:
        return self.frames / self.duration

    def index(self, time: float) -> int:
        return max(0, bisect_right(self.timestamps, time + 1e-6) - 1)

    def reading(self, time: float) -> Reading:
        return self.readings[max(0, bisect_right(self.readings, time, key=lambda r: r.time) - 1)]

    def events(self, settings: Settings = DEFAULTS) -> list[Event]:
        return detect(self.readings, self.duration, settings)


@contextmanager
def _open_video(path: Path):
    fmt = FORMATS.get(path.suffix.lower())
    if fmt is None or not path.is_file():
        raise MediaError("Выберите локальный файл MP4, MOV, M4V, MKV, WebM или AVI.")
    # Bind the demuxer to a file handle. A renamed playlist must never trigger network I/O.
    options = {"protocol_whitelist": "file", "enable_drefs": "0"}
    try:
        with path.open("rb") as file, av.open(file, format=fmt, options=options) as container:
            streams = [
                s
                for s in container.streams.video
                if not s.disposition & av.stream.Disposition.attached_pic
            ]
            if not streams:
                raise MediaError("В файле нет видеодорожки.")
            stream = streams[0]
            if stream.width * stream.height > 4096 * 2304:
                raise MediaError("Поддерживаются записи с разрешением до 4K.")
            stream.thread_type = "AUTO"
            stream.thread_count = 4
            yield container, stream
    except (OSError, av.FFmpegError, ValueError) as exc:
        raise MediaError(
            "Не удалось прочитать видео. Проверьте кодек и целостность файла."
        ) from exc


def inspect_video(
    path: Path,
    progress: Callable[[int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Video:
    times = array("d")
    readings = []
    previous = None
    next_sample = 0.0
    last_percent = -1
    with _open_video(path) as (container, stream):
        nominal = float(1 / stream.average_rate) if stream.average_rate else 1 / 25
        estimate = (
            float(stream.duration * stream.time_base)
            if stream.duration
            else ((container.duration or 0) / av.time_base)
        )
        for frame in container.decode(stream):
            if cancelled and cancelled():
                raise Cancelled
            if frame.time is None:
                raise MediaError("В записи отсутствуют метки времени кадров.")
            if not times:
                start = frame.time
                width, height = frame.width, frame.height
                if frame.rotation % 180 == 90:
                    width, height = height, width
            t = frame.time - start
            if times and t < times[-1]:
                raise MediaError("Нарушен порядок меток времени в записи.")
            times.append(t)
            if t + 1e-6 < next_sample:
                continue
            scale = min(1, 384 / max(frame.width, frame.height))
            grey = frame.reformat(
                width=max(1, round(frame.width * scale)),
                height=max(1, round(frame.height * scale)),
                format="gray",
            ).to_ndarray()
            readings.append(measure(t, grey, previous))
            previous = grey
            next_sample = (int(t * SAMPLE_RATE + 1e-6) + 1) / SAMPLE_RATE
            if progress and estimate > 0:
                percent = min(99, int(100 * t / estimate))
                if percent != last_percent:
                    progress(percent)
                    last_percent = percent
        if not times:
            raise MediaError("В записи нет доступных кадров.")
        last_duration = float(frame.duration * frame.time_base) if frame.duration else nominal
        duration = times[-1] + last_duration
        if progress:
            progress(100)
        return Video(width, height, start, duration, times, readings)


class FrameReader:
    """Reuse a decoder for nearby frames. Seek backward to a keyframe for larger jumps."""

    def __init__(self, path: Path, video: Video):
        self.video = video
        self._source = _open_video(path)
        self._frame = None

    def __enter__(self):
        self._container, self._stream = self._source.__enter__()
        self._frames = self._container.decode(self._stream)
        return self

    def __exit__(self, *args):
        self._source.__exit__(*args)

    def at(self, time: float, max_width: int = 1600) -> tuple[float, np.ndarray]:
        target = self.video.timestamps[self.video.index(time)] + self.video.start
        current = self._frame.time if self._frame is not None else self.video.start
        if target < current - 1e-6 or target - current > 0.75:
            self._container.seek(round(target / self._stream.time_base), stream=self._stream)
            self._frames = self._container.decode(self._stream)
            self._frame = None
        while self._frame is None or self._frame.time < target - 1e-6:
            try:
                self._frame = next(self._frames)
            except StopIteration as exc:
                raise MediaError("Не удалось найти выбранный кадр.") from exc
        frame = self._frame
        scale = min(1, max_width / max(frame.width, frame.height))
        rgb = frame.reformat(
            width=max(1, round(frame.width * scale)),
            height=max(1, round(frame.height * scale)),
            format="rgb24",
        ).to_ndarray()
        if frame.rotation:
            rgb = np.ascontiguousarray(np.rot90(rgb, frame.rotation // 90))
        return frame.time - self.video.start, rgb
