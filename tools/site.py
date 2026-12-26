"""Build a file://-compatible review bundle from the bundled CC0 clip only."""

import shutil
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import av
import cv2
import numpy as np

from framewatch import ASSETS, DEMO
from framewatch.media import FrameReader, Video, inspect_video
from framewatch.review import render, review_data

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "build/pages"
ZIP = ROOT / "dist/FrameWatch-0.2.0-demo.zip"
FRAMES = 24


def _picture(path: Path, rgb: np.ndarray, quality: int = 87) -> None:
    ok, encoded = cv2.imencode(
        ".webp", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_WEBP_QUALITY, quality]
    )
    if not ok:
        raise OSError("WebP encoding failed")
    path.write_bytes(encoded.tobytes())


def _stills(folder: Path, video: Video, data: dict) -> None:
    with FrameReader(DEMO, video) as reader:
        for number, detail in enumerate(data["details"], 1):
            for side in ("before", "during"):
                time = detail[side]["time"]
                actual, rgb = reader.at(time)
                if abs(time - actual) > 1e-6:
                    raise ValueError("Unexpected frame time")
                _picture(folder / f"{number}-{side}.webp", rgb)
        # Evenly spaced samples. The film strip is purely a navigation aid.
        strip = [
            reader.at(video.duration * (i + 0.5) / FRAMES, max_width=144)[1] for i in range(FRAMES)
        ]
        _picture(folder / "strip.webp", np.hstack(strip), 78)


def _webm(target: Path) -> None:
    """Optional playback fallback for browsers that do not ship an H.264 decoder."""
    with av.open(str(DEMO)) as source, av.open(str(target), mode="w") as output:
        stream = output.add_stream("libvpx-vp9", rate=24)
        stream.width, stream.height = 960, 540
        stream.pix_fmt = "yuv420p"
        stream.thread_count = 4
        stream.options = {"crf": "31", "cpu-used": "5", "row-mt": "1", "g": "48"}
        stream.bit_rate = 0
        for i, image in enumerate(source.decode(video=0)):
            frame = image.reformat(width=960, height=540, format="yuv420p")
            frame.pts, frame.time_base = i, Fraction(1, 24)
            output.mux(stream.encode(frame))
        output.mux(stream.encode())
    with av.open(str(target)) as check:
        times = [f.time for f in check.decode(video=0)]
    if len(times) != 768 or any(abs(t - i / 24) > 0.001 for i, t in enumerate(times)):
        raise ValueError("Unexpected timestamps in playback fallback")


def build() -> None:
    video = inspect_video(DEMO)
    data = review_data(video)
    if [e["kind"] for e in data["analysis"]["events"]] != [
        "blur",
        "freeze",
        "dark",
        "overexposure",
    ]:
        raise ValueError("The bundled example no longer matches the four reference events")
    SITE.parent.mkdir(exist_ok=True)
    ZIP.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=SITE.parent) as tmp:
        folder = Path(tmp)
        _stills(folder, video, data)
        _webm(folder / "preview.webm")
        shutil.copyfile(DEMO, folder / "video.mp4")
        shutil.copyfile(ASSETS / "CREDITS.txt", folder / "CREDITS.txt")
        (folder / "index.html").write_text(render(data, demo=True), encoding="utf-8", newline="\n")
        with ZipFile(ZIP, "w", compression=ZIP_DEFLATED) as archive:
            for path in sorted(folder.iterdir()):
                archive.write(path, f"FrameWatch/{path.name}")
        if SITE.exists():
            shutil.rmtree(SITE)
        shutil.copytree(folder, SITE)
    print(f"{len(list(SITE.iterdir()))} files in {SITE}, archive {ZIP.stat().st_size} bytes")


if __name__ == "__main__":
    if sys.stdout.encoding and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    build()
