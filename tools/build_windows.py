import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "src" / "framewatch"


def main():
    build = ROOT / "build"
    build.mkdir(exist_ok=True)
    icon = build / "framewatch.ico"
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(PACKAGE / "assets" / "framewatch.svg")).render(painter)
    painter.end()
    if not image.save(str(icon)):
        raise OSError("Could not write icon")
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--windowed",
            "--onedir",
            "--noupx",
            "--name",
            "FrameWatch",
            "--icon",
            str(icon),
            "--specpath",
            str(build),
            "--paths",
            str(ROOT / "src"),
            "--add-data",
            f"{PACKAGE / 'assets'}:framewatch/assets",
            "--log-level",
            "WARN",
            str(PACKAGE / "__main__.py"),
        ],
        cwd=ROOT,
        check=True,
    )


if __name__ == "__main__":
    main()
