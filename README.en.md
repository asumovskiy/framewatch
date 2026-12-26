# FrameWatch

FrameWatch finds sections of a recording worth reviewing: frozen video, lost focus and extreme changes in exposure. Open a local file, pick an event and replay the surrounding seconds. The desktop app and command line use the same detector.

![FrameWatch showing a traffic recording with four events and a motion graph](docs/main.png)

## Try it

Use Python 3.10 or newer in a virtual environment. From the repository root:

```sh
python -m pip install ".[desktop]"
python -m framewatch
```

The app opens a 32-second silent clip. Choose the first event, **Размытие**, then click **Сравнить** or press **C**. Drag the divider to compare a frame from half a second before the incident with one from its midpoint. Press **L** to loop the segment with a little context on either side.

![Comparison of a clear frame and one from the blurred interval](docs/compare.png)

The UI is in Russian. Drop a recording into the window, use **Ctrl+O**, or run `python -m framewatch recording.mp4`. Open the sliders in the toolbar to change detection thresholds without decoding the file again. **F1** opens the help and lets you reload the demo.

| Control | Function |
| --- | --- |
| Space, Left, Right | Play or pause, previous or next frame |
| F, Esc | Toggle full screen, leave the current mode |
| C, L | Compare, loop the current event |
| Ctrl+S | Save the current preview frame as PNG, without overlays |
| Ctrl+E | Export all events, regardless of the list filter |

The graph shows motion, brightness or sharpness. Hover for measured values and drag to seek. Motion and sharpness peaks are clipped on the graph to keep smaller changes visible. The percentage in the sidebar is the share of playback time outside flagged intervals.

## Command line

For a headless installation, use `python -m pip install .`. Run these examples from an activated environment:

```sh
framewatch --demo
framewatch recording.mp4 --min-duration 1.5 -o review.html
framewatch recording.mkv --dark 12 --bright 245 -o events.csv
framewatch recording.webm -o events.json
```

Omit `-o` for JSON on standard output. Existing files are never overwritten. Reports omit the source filename, path and frames. HTML is standalone and printable. A separately saved PNG can contain sensitive details from the video.

## Detection

PyAV decodes the first video track and keeps presentation timestamps for frame stepping and variable frame rates. At up to eight samples per second, FrameWatch measures a grayscale image with the long edge capped at 384 pixels. OpenCV computes the following signals:

| Rule | Default condition |
| --- | --- |
| Dark | Mean brightness ≤ 18 on a 0 to 255 scale |
| Overexposure | Mean brightness ≥ 238 |
| Blur | Variance of the Laplacian below 25 |
| Freeze | At most 0.02% of pixels change by more than five levels and the mean absolute difference is ≤ 0.65 |

Exposure takes priority over blur, then freeze. This keeps a black interval from generating three simultaneous alerts. Consecutive matches lasting at least 0.75 seconds become events. Times are relative to the first decoded frame. The end timestamp is exclusive.

These thresholds are starting points. A blank wall can look out of focus, a motionless scene can resemble a frozen frame, and a night scene may be intentionally dark. Short glitches between samples may be missed. Review the footage before drawing conclusions about a camera.

### Supported input

Local MP4, M4V, MOV, WebM, MKV and AVI files with video timestamps. Codec support depends on the installed PyAV build. The declared frame area is limited to 4096 × 2304 pixels. The preview is silent and scaled to a maximum long edge of 1600 pixels. Full analysis decodes the recording once. Measurement history and timestamps grow with duration; full frames are decoded on demand.

## Reference clip

The included [demo](src/framewatch/assets/roundabout.mp4) uses a crop of [Roundabout 14 61](https://commons.wikimedia.org/wiki/File:Roundabout_14_61.webm) by Wikideas1 ([CC0](https://creativecommons.org/publicdomain/zero/1.0/)). `tools/make_demo.py` adds four known intervals. The detector receives only the finished video. The integration test checks the boundaries within one sampling interval.

| Start | End | Inserted change |
| ---: | ---: | --- |
| 4.00 s | 6.75 s | Gaussian blur |
| 10.00 s | 13.00 s | Repeated frame |
| 17.50 s | 19.75 s | Near-black image |
| 24.25 s | 26.75 s | Washed-out highlights |

To regenerate the clip, download the original WebM linked above and run `python tools/make_demo.py "Roundabout 14 61.webm"`. Encoding requires a PyAV build with libx264. The demo tests timing and basic classification on a controlled example. Accuracy across different cameras has not been measured.

## Development

```sh
python -m pip install -e ".[desktop,dev]"
python -m pytest -q
ruff check .
ruff format --check .
```

On Windows, `python tools/build_windows.py` creates an unsigned local build in `dist/FrameWatch/`. Run `FrameWatch.exe` alongside its `_internal` folder. Review the licenses of Qt, PyQt6, FFmpeg and other dependencies before redistributing binaries.
