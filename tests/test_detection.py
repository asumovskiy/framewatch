from dataclasses import replace

import numpy as np
import pytest

from framewatch.detection import Event, Kind, Reading, Settings, detect, measure


def sample(t, **changes):
    base = Reading(t, light=105, sharpness=110, motion=1.0, change=0.65)
    return replace(base, **changes)


def test_measurements_are_in_pixel_units():
    grey = np.full((10, 10), 102, dtype=np.uint8)
    first = measure(0, grey, None)
    assert first.light == 102 and first.sharpness == 0
    assert first.motion is None and first.change is None
    changed = grey.copy()
    changed[0, 0] = 202
    second = measure(0.125, changed, grey)
    assert second.sharpness > 0
    assert second.motion == pytest.approx(1)
    assert second.change == pytest.approx(1)


def test_uninterrupted_motion_has_no_events():
    readings = [sample(i / 8) for i in range(80)]
    assert detect(readings, 10) == []


def test_black_still_frames_do_not_raise_three_overlapping_events():
    black = dict(light=3, sharpness=0, motion=0, change=0)
    readings = [sample(0)] + [sample(i / 8, **black) for i in range(1, 10)] + [sample(1.25)]
    assert detect(readings, 1.375) == [Event(Kind.DARK, 0.125, 1.25)]


def test_freeze_starts_at_first_copy_and_ends_at_new_frame():
    readings = [sample(0), sample(0.125)]
    readings += [sample(i / 8, motion=0.2, change=0.01) for i in range(2, 10)]
    readings += [sample(1.25), sample(1.375)]
    assert detect(readings, 1.5) == [Event(Kind.FREEZE, 0.125, 1.25)]


def test_dark_first_frame_does_not_get_backdated_as_frozen():
    readings = [sample(0, light=2)]
    readings += [sample(i / 8, motion=0, change=0) for i in range(1, 9)]
    assert detect(readings, 1.125) == [Event(Kind.FREEZE, 0.125, 1.125)]


def test_dark_cuts_neither_merge_nor_hide_the_last_interval():
    readings = [sample(i / 8, light=1) for i in range(5)]
    readings.append(sample(0.625))
    readings += [sample(i / 8, light=1) for i in range(6, 12)]
    readings += [sample(i / 8, light=250) for i in range(12, 20)]
    assert detect(readings, 2.5) == [Event(Kind.DARK, 0.75, 1.5), Event(Kind.BRIGHT, 1.5, 2.5)]


def test_duration_comes_from_timestamps_instead_of_sample_count():
    readings = [sample(t, sharpness=3) for t in (0, 0.09, 0.36, 0.81)]
    assert detect(readings, 0.92) == [Event(Kind.BLUR, 0, 0.92)]
    assert detect(readings, 0.92, Settings(min_duration=1)) == []
    assert detect(readings, 0.92, Settings(sharpness=2)) == []


def test_freeze_requires_two_samples_and_ignores_small_moving_objects():
    assert detect([sample(0, motion=None, change=None)], 2) == []
    assert detect([sample(i / 8, motion=0.2, change=0.5) for i in range(16)], 2) == []


@pytest.mark.parametrize(
    "options",
    [
        dict(min_duration=-1),
        dict(dark=230, bright=180),
        dict(change=float("nan")),
        dict(sharpness=float("inf")),
    ],
)
def test_invalid_settings(options):
    with pytest.raises(ValueError):
        Settings(**options)
