from dataclasses import dataclass
from enum import Enum

import cv2
import numpy as np


class Kind(str, Enum):
    BLUR = "blur"
    FREEZE = "freeze"
    DARK = "dark"
    BRIGHT = "overexposure"


@dataclass(frozen=True, slots=True)
class Settings:
    min_duration: float = 0.75
    dark: int = 18
    bright: int = 238
    sharpness: float = 25
    change: float = 0.02

    def __post_init__(self):
        if not 0.125 <= self.min_duration <= 60:
            raise ValueError("Minimum duration must be between 0.125 and 60 seconds")
        if not 0 <= self.dark < self.bright <= 255:
            raise ValueError("Brightness thresholds must satisfy 0 <= dark < bright <= 255")
        if not 0 <= self.sharpness <= 5000 or not 0 <= self.change <= 100:
            raise ValueError("Invalid sharpness or motion threshold")


DEFAULTS = Settings()


@dataclass(frozen=True, slots=True)
class Reading:
    time: float
    light: float
    sharpness: float
    motion: float | None
    change: float | None


@dataclass(frozen=True, slots=True)
class Event:
    kind: Kind
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start

    @property
    def middle(self) -> float:
        return (self.start + self.end) / 2


def measure(time: float, grey: np.ndarray, previous: np.ndarray | None) -> Reading:
    light = cv2.mean(grey)[0]
    edges = cv2.Laplacian(grey, cv2.CV_32F)
    sharpness = cv2.meanStdDev(edges)[1].item() ** 2
    motion = change = None
    if previous is not None and grey.shape == previous.shape:
        delta = cv2.absdiff(grey, previous)
        motion = cv2.mean(delta)[0]
        change = 100 * cv2.countNonZero(cv2.compare(delta, 5, cv2.CMP_GT)) / grey.size
    return Reading(time, light, sharpness, motion, change)


def _classify(sample: Reading, settings: Settings) -> Kind | None:
    # A black frame is also featureless and static. Report only the exposure problem.
    if sample.light <= settings.dark:
        return Kind.DARK
    if sample.light >= settings.bright:
        return Kind.BRIGHT
    if sample.sharpness < settings.sharpness:
        return Kind.BLUR
    if (
        sample.change is not None
        and sample.change <= settings.change
        and sample.motion is not None
        and sample.motion <= 0.65
    ):
        return Kind.FREEZE
    return None


def detect(readings: list[Reading], duration: float, settings: Settings = DEFAULTS) -> list[Event]:
    """Group consecutive samples into disjoint half-open intervals [start, end)."""
    events = []
    current = None
    start = 0.0

    def close(end: float):
        if current and end - start >= settings.min_duration - 1e-6:
            events.append(Event(current, start, end))

    for i, sample in enumerate(readings):
        kind = _classify(sample, settings)
        if kind != current:
            close(sample.time)
            # Two matching observations identify the first frame of a freeze retroactively.
            if kind is Kind.FREEZE and i and current is None:
                start = readings[i - 1].time
            else:
                start = sample.time
            current = kind
    close(duration)
    return events
