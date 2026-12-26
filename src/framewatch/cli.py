import argparse
import sys
from dataclasses import asdict
from pathlib import Path

from . import DEMO
from .detection import DEFAULTS, Settings
from .media import MediaError, inspect_video
from .report import json_report, save_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="framewatch", description="Inspect a local video for quality issues."
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("video", nargs="?", type=Path)
    inputs.add_argument("--demo", action="store_true", help="use the bundled 32-second recording")
    parser.add_argument(
        "-o", "--output", type=Path, help="new .html, .csv or .json file (default: JSON to stdout)"
    )
    for name, default in asdict(DEFAULTS).items():
        value_type = int if name in ("dark", "bright") else float
        parser.add_argument(
            f"--{name.replace('_', '-')}",
            type=value_type,
            default=default,
            help="default: %(default)s",
        )
    args = parser.parse_args(argv)
    try:
        settings = Settings(**{name: getattr(args, name) for name in asdict(DEFAULTS)})
        video = inspect_video(DEMO if args.demo else args.video)
        if args.output:
            save_report(args.output, video, settings)
        else:
            sys.stdout.write(json_report(video, settings))
    except (MediaError, OSError, ValueError) as exc:
        print(f"framewatch: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
