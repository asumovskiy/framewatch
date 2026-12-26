import csv
import json
from array import array

import pytest

from framewatch.cli import main
from framewatch.detection import DEFAULTS, Reading, Settings
from framewatch.media import Video
from framewatch.report import format_time, save_report


@pytest.fixture
def clip():
    readings = [Reading(0, 233, 100, None, None), Reading(1, 3, 2, 230, 100)]
    return Video(100, 80, 12.0, 2.0, array("d", [0, 1]), readings)


def test_reports_use_the_active_thresholds_and_no_local_filename(clip, tmp_path):
    path = tmp_path / "sensitive-name.json"
    save_report(path, clip, Settings(min_duration=1.5))
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["settings"]["min_duration"] == 1.5
    assert data["events"] == []
    assert "sensitive-name" not in str(data)
    with pytest.raises(FileExistsError):
        save_report(path, clip, DEFAULTS)
    assert json.loads(path.read_text(encoding="utf-8")) == data


def test_csv_and_html_share_the_same_result(clip, tmp_path):
    table = tmp_path / "summary.csv"
    page = tmp_path / "summary.html"
    save_report(table, clip, DEFAULTS)
    save_report(page, clip, DEFAULTS)
    with table.open(encoding="utf-8-sig", newline="") as f:
        (row,) = csv.DictReader(f)
    assert row["kind"] == "dark" and float(row["start_s"]) == 1
    text = page.read_text(encoding="utf-8")
    assert "00:01.00" in text and "00:02.00" in text
    assert "https:" not in text and "file:" not in text and "<script" not in text


def test_cli_demo_and_invalid_input(tmp_path, capsys):
    assert main(["--demo"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert len(data["events"]) == 4 and data["duration_s"] == 32
    assert main([str(tmp_path / "absent.mov")]) == 1
    assert not capsys.readouterr().out


@pytest.mark.parametrize(
    ("time", "text"), [(0, "00:00.00"), (59.999, "01:00.00"), (3723.125, "01:02:03.13")]
)
def test_timestamp_rounding(time, text):
    assert format_time(time) == text
