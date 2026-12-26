"""Optional interactive review. No input path, encoded frames or network service needed."""

import hashlib
import json
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from operator import attrgetter
from pathlib import Path

from . import ASSETS
from .detection import DEFAULTS, Event, Kind, Reading, Settings
from .media import Video
from .report import COLORS, LABELS, report_data

FORMAT = "framewatch-review/1"
MAX_POINTS = 16_384
VERDICTS = ("confirmed", "dismissed", None)


@dataclass(frozen=True, slots=True)
class Moment:
    # Use the timestamp for labels and PyAV. Seeking inside the frame avoids
    # selecting the previous frame when the browser rounds a boundary.
    time: float
    seek: float


def _moment(video: Video, time: float) -> Moment:
    index = video.index(time)
    start = video.timestamps[index]
    end = video.timestamps[index + 1] if index + 1 < video.frames else video.duration
    return Moment(start, (start + end) / 2)


def _observation(video: Video, event: Event) -> Reading:
    sample = video.reading(event.middle)
    if event.kind == Kind.FREEZE and sample.time == event.start:
        # The first frame of a freeze may be included retroactively. Its change
        # relative to the frame *before* the freeze doesn't explain the alert.
        pos = bisect_right(video.readings, event.start, key=attrgetter("time"))
        if pos < len(video.readings) and video.readings[pos].time < event.end:
            return video.readings[pos]
    return sample


def _points(readings: list[Reading]) -> Iterator[Reading]:
    """Keep a bounded plot, preserving extrema and their actual timestamps."""
    if len(readings) <= MAX_POINTS:
        yield from readings
        return
    # At most eight points per bucket: two endpoints and three pairs of extrema.
    buckets = MAX_POINTS // 8
    step = (len(readings) + buckets - 1) // buckets
    for i in range(0, len(readings), step):
        part = readings[i : i + step]
        chosen = {part[0], part[-1]}
        for name in ("sharpness", "light", "change"):
            available = [r for r in part if getattr(r, name) is not None]
            if available:
                chosen.add(min(available, key=attrgetter(name)))
                chosen.add(max(available, key=attrgetter(name)))
        yield from sorted(chosen, key=attrgetter("time"))


def _identifier(report: dict, readings: list[Reading]) -> str:
    # Bind marks to a particular analysis, even if two files have the same
    # duration and event boundaries. This is not an identity check on the video.
    canonical = {**report, "settings": {k: float(v) for k, v in report["settings"].items()}}
    digest = hashlib.sha256(json.dumps(canonical, sort_keys=True).encode("ascii"))
    for r in readings:
        change = "-" if r.change is None else f"{r.change:.6f}"
        motion = "-" if r.motion is None else f"{r.motion:.6f}"
        digest.update(f"\n{r.time:.6f},{r.light:.4f},{r.sharpness:.4f},{change},{motion}".encode())
    return digest.hexdigest()


def review_data(video: Video, settings: Settings = DEFAULTS) -> dict:
    report = report_data(video, settings)
    details = []
    for event in video.events(settings):
        before = _moment(video, max(0, event.start - 0.5)) if event.start > 0 else None
        details.append(
            {
                "before": asdict(before) if before else None,
                "during": asdict(_moment(video, event.middle)),
                "sample": asdict(_observation(video, event)),
            }
        )
    return {
        "format": FORMAT,
        "report_id": _identifier(report, video.readings),
        "analysis": report,
        "labels": LABELS,
        "colors": COLORS,
        "details": details,
        "points": [
            [
                round(r.time, 6),
                round(r.sharpness, 4),
                None if r.change is None else round(r.change, 6),
                round(r.light, 4),
            ]
            for r in _points(video.readings)
        ],
    }


def render(data: dict, *, demo: bool = False) -> str:
    """Build a standalone document. Only the public sample uses relative media URLs."""
    template = (ASSETS / "review.html").read_text(encoding="utf-8")
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    js = "\n".join(
        (ASSETS / file).read_text(encoding="utf-8")
        for file in ("plot.js", "player.js", "review.js")
    )
    source = (
        '<a href="CREDITS.txt" target="_blank" rel="noopener">Wikideas1 · CC0</a>'
        ' <a href="https://github.com/asumovskiy/framewatch" target="_blank" '
        'rel="noopener noreferrer">Исходный код ↗</a>'
    )
    return (
        template.replace("__CSS__", (ASSETS / "review.css").read_text(encoding="utf-8"))
        .replace("__JS__", f'(() => {{"use strict";\n{js}\n}})();')
        .replace("__SOURCE__", source if demo else "")
        .replace("__MEDIA__", "'self'" if demo else "")
        .replace("__DEMO__", "true" if demo else "false")
        .replace("__DATA__", raw.replace("<", "\\u003c"))
    )


def save_review(path: Path, video: Video, settings: Settings = DEFAULTS) -> None:
    if path.suffix.lower() != ".html":
        raise ValueError("Для интерактивного отчёта укажите новый файл .html.")
    html = render(review_data(video, settings))
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(html)


def _unique(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("В файле проверки есть повторяющиеся поля.")
    return result


def summarize(path: Path, video: Video, settings: Settings = DEFAULTS) -> dict:
    """Validate a browser export before attributing any of its decisions to this run."""
    report = report_data(video, settings)
    events = report["events"]
    limit = 4096 + 256 * len(events)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Файл отметок слишком велик для этого отчёта.")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (RecursionError, json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError("Нужен JSON с отметками проверки в UTF-8.") from exc
    if (
        not isinstance(data, dict)
        or set(data) != {"format", "report_id", "events"}
        or data["format"] != FORMAT
        or data["report_id"] != _identifier(report, video.readings)
        or not isinstance(data["events"], list)
        or len(data["events"]) != len(events)
    ):
        raise ValueError("Отметки не соответствуют этому анализу.")

    totals = {key or "pending": {"count": 0, "duration_s": 0.0} for key in VERDICTS}
    for position, (event, row) in enumerate(zip(events, data["events"], strict=True), 1):
        if (
            not isinstance(row, dict)
            or row.get("verdict") not in VERDICTS
            or row != {**event, "verdict": row.get("verdict")}
            or any(isinstance(value, bool) for value in row.values())
        ):
            raise ValueError(f"Неверные данные у события №{position}.")
        bucket = totals[row["verdict"] or "pending"]
        bucket["count"] += 1
        bucket["duration_s"] += event["duration_s"]
    for item in totals.values():
        item["duration_s"] = round(item["duration_s"], 6)
    return {"report_id": data["report_id"], "events": len(events), **totals}
