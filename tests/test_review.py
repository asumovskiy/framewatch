import json
import os
import re
import subprocess
import sys
from array import array
from dataclasses import replace

import pytest

from framewatch.cli import main
from framewatch.detection import DEFAULTS, Reading, Settings
from framewatch.media import Video
from framewatch.report import json_report
from framewatch.review import MAX_POINTS, render, review_data, save_review, summarize


def test_help_in_a_redirected_non_cyrillic_console():
    command = [sys.executable, "-m", "framewatch.cli", "--help"]
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    output = subprocess.check_output(command, env=env, timeout=30)
    assert "Проверка качества" in output.decode("utf-8")


@pytest.fixture
def clip():
    readings = [
        Reading(0, 10, 1, None, None),
        Reading(1.0, 95, 340, 85, 95),
        Reading(1.5, 122, 324, 27, 87),
        Reading(2.45, 122, 324, 0, 0),
        Reading(2.5, 118, 325, 4, 50),
        Reading(3, 110, 2, 8, 10),
    ]
    times = array("d", [0, 0.25, 0.7, 1, 1.5, 1.7, 2.1, 2.45, 2.5, 3, 3.35, 3.9])
    return Video(640, 480, 134.56, 4, times, readings)


def export(clip, verdicts):
    payload = review_data(clip)
    return {
        "format": payload["format"],
        "report_id": payload["report_id"],
        "events": [
            dict(row, verdict=v)
            for row, v in zip(payload["analysis"]["events"], verdicts, strict=True)
        ],
    }


def test_review_uses_report_timestamps_and_actual_freeze_observation(clip):
    payload = review_data(clip)
    assert payload["analysis"] == json.loads(json_report(clip))
    dark, freeze, blur = payload["details"]
    assert dark["before"] is None
    assert freeze["before"]["time"] == 1
    assert freeze["during"]["time"] == 1.7
    assert freeze["during"]["seek"] == pytest.approx(1.9)
    assert freeze["sample"]["time"] == 2.45 and freeze["sample"]["change"] == 0
    assert blur["before"]["time"] == 2.5
    assert blur["during"]["time"] == 3.35
    assert len(payload["points"]) == len(clip.readings)


def test_id_accounts_for_signal_and_configuration_even_when_intervals_are_identical(clip):
    original = review_data(clip)
    assert review_data(clip, Settings(sharpness=25.0))["report_id"] == original["report_id"]
    assert review_data(clip, Settings(dark=17))["report_id"] != original["report_id"]
    clip.readings[0] = replace(clip.readings[0], light=9)
    updated = review_data(clip)
    assert updated["analysis"] == original["analysis"]
    assert updated["report_id"] != original["report_id"]


def test_large_plot_preserves_timestamps_and_extrema(clip):
    size = MAX_POINTS * 3 + 14
    clip.readings = [Reading(i / 8, 105, 500, 10, 1) for i in range(size)]
    clip.duration = size / 8
    clip.readings[0] = replace(clip.readings[0], change=None, motion=None)
    for i, field, value in [
        (201, "light", 250),
        (202, "light", 2),
        (203, "sharpness", 2000),
        (204, "sharpness", 2),
        (205, "change", 99),
        (206, "change", 0),
    ]:
        clip.readings[i] = replace(clip.readings[i], **{field: value})
    payload = review_data(clip)
    assert payload["analysis"]["samples"] == size
    points = payload["points"]
    assert 0 < len(points) <= MAX_POINTS
    times = [point[0] for point in points]
    assert times == sorted(set(times))
    assert times[0] == 0 and times[-1] == (size - 1) / 8
    assert all(i / 8 in times for i in range(201, 207))


def test_interactive_file_excludes_paths_and_pictures(clip, tmp_path):
    page = tmp_path / "секретный файл.html"
    save_review(page, clip, Settings(min_duration=5))
    original = page.read_text(encoding="utf8")
    assert 'data-demo="false"' in original and "media-src blob:" in original
    assert "секретный файл" not in original and "roundabout.mp4" not in original
    assert "data:image/webp" not in original and "https://" not in original
    assert not re.search(r"__[A-Z]+__", original)
    raw = re.search(r'<script id="data" type="application/json">(.*?)</script>', original, re.S)
    assert raw and json.loads(raw[1])["analysis"]["events"] == []
    with pytest.raises(FileExistsError):
        save_review(page, clip)
    assert page.read_text(encoding="utf8") == original
    with pytest.raises(ValueError):
        save_review(tmp_path / "review.csv", clip)


def test_payload_cannot_end_its_container(clip):
    data = review_data(clip)
    data["labels"] = {"blur": "</script><h1>example"}
    assert "</script><h1>example" not in render(data)


def test_summarize_only_counts_validated_decisions(clip, tmp_path, monkeypatch, capsys):
    path = tmp_path / "results.json"
    doc = export(clip, [None, "confirmed", "dismissed"])
    path.write_text(json.dumps(doc, indent=2), encoding="utf-8-sig")
    result = summarize(path, clip)
    assert result == {
        "report_id": doc["report_id"],
        "events": 3,
        "confirmed": {"count": 1, "duration_s": 1},
        "dismissed": {"count": 1, "duration_s": 1},
        "pending": {"count": 1, "duration_s": 1},
    }
    monkeypatch.setattr("framewatch.cli.inspect_video", lambda _: clip)
    assert main(["--demo", "--decisions", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == result
    assert main(["--demo", "--dark", "17", "--decisions", str(path)]) == 1
    assert not capsys.readouterr().out
    page = tmp_path / "check.html"
    assert main(["--demo", "--interactive", "-o", str(page)]) == 0
    assert page.read_text(encoding="utf8") == render(review_data(clip, DEFAULTS))


@pytest.mark.parametrize(
    "case", ["order", "count", "kind", "time", "boolean", "extra", "verdict", "id", "missing"]
)
def test_mismatched_export_is_rejected(clip, tmp_path, case):
    path = tmp_path / "results.json"
    doc = export(clip, [None, "confirmed", "dismissed"])
    rows = doc["events"]
    if case == "order":
        rows.reverse()
    elif case == "count":
        rows.pop()
    elif case == "kind":
        rows[2]["kind"] = "dark"
    elif case == "time":
        rows[0]["end_s"] = 1.5
    elif case == "boolean":
        rows[0]["end_s"] = True
    elif case == "extra":
        rows[0]["comment"] = "other"
    elif case == "verdict":
        rows[0]["verdict"] = "pending"
    elif case == "missing":
        del rows[0]["verdict"]
    else:
        doc["report_id"] = "other"
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        summarize(path, clip)


@pytest.mark.parametrize("raw", [b"[]", b"[" * 1500, b"\xff", b'{"x":0,"x":0}', b" " * 5000])
def test_malformed_decisions(clip, tmp_path, raw):
    path = tmp_path / "bad.json"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        summarize(path, clip)


@pytest.mark.parametrize(
    "args",
    [
        ["--interactive"],
        ["--interactive", "-o", "a.csv"],
        ["--decisions", "a.json", "-o", "b.json"],
        ["--interactive", "--decisions", "a.json"],
    ],
)
def test_incompatible_modes_are_argument_errors(args):
    with pytest.raises(SystemExit) as exc:
        main(["--demo", *args])
    assert exc.value.code == 2
