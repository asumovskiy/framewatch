"""Rebuild the test clip from a local copy of the CC0 WebM listed in CREDITS.txt."""

import argparse
import hashlib
from fractions import Fraction
from pathlib import Path

import av
import cv2
import numpy as np

SOURCE_HASH = "c48d060436a7d3cdd226855a0d31591afeb3d74eb5e77dd47ebcf418d86709b3"
OUTPUT = Path(__file__).resolve().parents[1] / "src/framewatch/assets/roundabout.mp4"
FPS = 24


def crop(frame):
    pixels = frame.to_ndarray(format="bgr24")[60:888, 183:1655]
    return cv2.resize(pixels, (1280, 720), interpolation=cv2.INTER_AREA)


def make_demo(source: Path):
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_HASH:
        raise ValueError("Expected the original Roundabout 14 61.webm file")

    with av.open(str(source)) as video, av.open(str(OUTPUT), "w") as output:
        stream = output.add_stream("libx264", rate=FPS)
        stream.width, stream.height = 1280, 720
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "24", "preset": "medium", "g": "48"}
        frames = video.decode(video=0)
        for _ in range(48):
            next(frames)
        for i in range(32 * FPS):
            t = i / FPS
            image = crop(next(frames))
            if 4 <= t < 6.75:
                image = cv2.GaussianBlur(image, (41, 41), 9)
            if i == 10 * FPS:
                frozen = image
            if 10 <= t < 13:
                image = frozen
            if 17.5 <= t < 19.75:
                image = np.full_like(image, 4)
            if 24.25 <= t < 26.75:
                image = cv2.convertScaleAbs(image, alpha=0.085, beta=238)
            frame = av.VideoFrame.from_ndarray(image, format="bgr24")
            frame.pts, frame.time_base = i, Fraction(1, FPS)
            output.mux(stream.encode(frame))
        output.mux(stream.encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    make_demo(parser.parse_args().source)
