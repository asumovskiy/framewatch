import csv
import io
import json
from dataclasses import asdict
from pathlib import Path

from .detection import DEFAULTS, Event, Kind, Settings
from .media import SAMPLE_RATE, Video

LABELS = {
    Kind.BLUR: "Размытие",
    Kind.FREEZE: "Зависание",
    Kind.DARK: "Тёмный кадр",
    Kind.BRIGHT: "Пересвет",
}
COLORS = {
    Kind.BLUR: "#f7b85b",
    Kind.FREEZE: "#aa96ff",
    Kind.DARK: "#ff797b",
    Kind.BRIGHT: "#61baff",
}


def format_time(seconds: float) -> str:
    whole, fraction = divmod(int(seconds * 100 + 0.5), 100)
    minutes, secs = divmod(whole, 60)
    hours, minutes = divmod(minutes, 60)
    prefix = f"{hours:02}:" if hours else ""
    return f"{prefix}{minutes:02}:{secs:02}.{fraction:02}"


def normal_time(video: Video, events: list[Event]) -> float:
    return max(0.0, video.duration - sum(event.duration for event in events))


def _rows(events: list[Event]):
    for event in events:
        yield {
            "kind": event.kind.value,
            "start_s": round(event.start, 6),
            "end_s": round(event.end, 6),
            "duration_s": round(event.duration, 6),
        }


def report_data(video: Video, settings: Settings = DEFAULTS) -> dict:
    events = video.events(settings)
    return {
        "duration_s": round(video.duration, 6),
        "width": video.width,
        "height": video.height,
        "frames": video.frames,
        "fps": round(video.fps, 3),
        "samples": len(video.readings),
        "sample_rate_hz": SAMPLE_RATE,
        "settings": asdict(settings),
        "unflagged_s": round(normal_time(video, events), 6),
        "events": list(_rows(events)),
    }


def json_report(video: Video, settings: Settings = DEFAULTS) -> str:
    return json.dumps(report_data(video, settings), indent=2) + "\n"


def _csv(events: list[Event]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=("kind", "start_s", "end_s", "duration_s"))
    writer.writeheader()
    writer.writerows(_rows(events))
    return output.getvalue()


def _html(video: Video, settings: Settings) -> str:
    events = video.events(settings)
    ratio = normal_time(video, events) / video.duration
    segments, rows = [], []
    for event in events:
        start, end = format_time(event.start), format_time(event.end)
        kind = LABELS[event.kind]
        segments.append(
            f'<span title="{kind} · {start}" style="left:{100 * event.start / video.duration:.5f}%;'
            f'width:{100 * event.duration / video.duration:.5f}%;background:{COLORS[event.kind]}"></span>'
        )
        rows.append(
            f"<tr><td>{kind}</td><td>{start}</td><td>{end}</td><td>{event.duration:.2f} с</td></tr>"
        )
    return f"""<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>FrameWatch · Анализ записи</title>
<style>
body{{max-width:880px;margin:6vh auto;padding:0 4vw;color:#202731;font:16px/1.55 system-ui}}
h1{{margin:18px 0 0;font-size:30px}}b{{color:#007866}}p{{color:#505c69}}
div{{position:relative;background:#9fe4d5;height:18px;border-radius:6px;overflow:hidden}}
span{{position:absolute;height:100%}}table{{width:100%;text-align:left;border-collapse:collapse}}
td,th{{padding:10px 0;border-bottom:1px solid #dde2e7;font-variant-numeric:tabular-nums}}
small{{display:block;margin-top:26px;color:#505c69}}@media print{{*{{print-color-adjust:exact}}}}
</style><body><b>FrameWatch</b><h1>Анализ видеозаписи</h1>
<p>{format_time(video.duration)} · {video.width} × {video.height} · {video.fps:.2f} кадр/с</p>
<h2>{ratio:.1%} без замечаний</h2><div>{"".join(segments)}</div>
<h3>События ({len(events)})</h3>
<table><thead><tr><th>Тип</th><th>Начало</th><th>Конец</th><th>Длительность</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<small>Выборка до {SAMPLE_RATE} кадров/с. Минимальный интервал: {settings.min_duration:g} с.
Пороги яркости: {settings.dark} и {settings.bright}. Резкость ниже {settings.sharpness:g}.
Изменение до {settings.change:g}% пикселей при средней разнице не более 0,65.
<br>Проверьте отмеченные участки вручную. Неподвижная сцена может выглядеть как зависание.</small>
</body></html>"""


def save_report(path: Path, video: Video, settings: Settings = DEFAULTS):
    suffix = path.suffix.lower()
    if suffix == ".json":
        text = json_report(video, settings)
    elif suffix == ".csv":
        text = _csv(video.events(settings))
    elif suffix == ".html":
        text = _html(video, settings)
    else:
        raise ValueError("Выберите формат HTML, CSV или JSON.")
    data = text.encode("utf-8-sig" if suffix == ".csv" else "utf-8")
    with path.open("xb") as output:
        output.write(data)
