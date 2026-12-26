from fractions import Fraction
from pathlib import Path

import av
import numpy as np
import pytest

from framewatch import DEMO
from framewatch.detection import Kind
from framewatch.media import Cancelled, FrameReader, MediaError, inspect_video


@pytest.fixture(scope="module")
def demo():
    return inspect_video(DEMO)


def test_reference_recording(demo):
    assert (demo.width, demo.height, demo.frames, demo.fps) == (1280, 720, 768, 24)
    assert demo.duration == pytest.approx(32)
    events = demo.events()
    expected = [
        (Kind.BLUR, 4, 6.75),
        (Kind.FREEZE, 10, 13),
        (Kind.DARK, 17.5, 19.75),
        (Kind.BRIGHT, 24.25, 26.75),
    ]
    assert len(events) == len(expected)
    for event, (kind, start, end) in zip(events, expected, strict=True):
        assert event.kind == kind
        assert event.start == pytest.approx(start, abs=0.125)
        assert event.end == pytest.approx(end, abs=0.125)


def test_seek_in_both_directions_and_frame_step(demo):
    with FrameReader(DEMO, demo) as reader:
        for t in (0, 18.125, 11, 11.125, 26, 4, 31.95, 0):
            actual, rgb = reader.at(t)
            assert actual == pytest.approx(t, abs=1 / 24)
            assert rgb.shape == (720, 1280, 3)
            if t == 18.125:
                assert rgb.mean() < 10
            if t == 26:
                assert rgb.mean() > 240


def test_cancel_stops_before_end():
    calls = []
    with pytest.raises(Cancelled):
        inspect_video(DEMO, cancelled=lambda: calls.append(1) or len(calls) == 6)
    assert len(calls) == 6


def test_reject_broken_file_and_non_video(tmp_path: Path):
    for name in ("empty.mp4", "notes.txt", "list.m3u8"):
        path = tmp_path / name
        path.write_bytes(b"")
        with pytest.raises(MediaError):
            inspect_video(path)
    with pytest.raises(MediaError):
        inspect_video(tmp_path)


@pytest.mark.parametrize("ext", ["mov", "mkv", "mp4", "m4v", "avi"])
def test_nonzero_start_irregular_times_and_portrait_frames(tmp_path, ext):
    path = tmp_path / f"sample.{ext}"
    with av.open(str(path), "w", format="mp4" if ext == "m4v" else None) as output:
        stream = output.add_stream("mpeg4", rate=25)
        stream.width, stream.height = 120, 82
        stream.pix_fmt = "yuv420p"
        if ext == "mov":
            stream.set_display_rotation(90)
        for n in range(100):
            rgb = np.full((82, 120, 3), 50 + n, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            frame.pts = n + 30 + 10 * (n >= 50)
            frame.time_base = Fraction(1, 25)
            output.mux(stream.encode(frame))
        output.mux(stream.encode())
    video = inspect_video(path)
    if ext != "avi":
        assert video.start == pytest.approx(1.2)
        assert video.duration == pytest.approx(4.4)
        assert video.timestamps[50] == pytest.approx(2.4)
    if ext == "mov":
        assert (video.width, video.height) == (82, 120)
    with FrameReader(path, video) as reader:
        for t in (0, 2.3, 3.44, 1.02, 0, 20):
            time, rgb = reader.at(t)
            assert time == pytest.approx(video.timestamps[video.index(t)])
            assert rgb.shape == (video.height, video.width, 3)
