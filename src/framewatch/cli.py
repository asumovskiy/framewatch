import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import DEMO
from .detection import DEFAULTS, Settings
from .media import MediaError, inspect_video
from .report import json_report, save_report
from .review import save_review, summarize


def main(argv: list[str] | None = None) -> int:
    # Help and diagnostics also need Cyrillic on redirected Windows streams.
    if argv is None:
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty() and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        prog="framewatch", description="Проверка качества локальной видеозаписи."
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("video", nargs="?", type=Path, help="путь к локальной записи")
    inputs.add_argument("--demo", action="store_true", help="контрольная запись длиной 32 секунды")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="новый файл .html, .csv или .json (по умолчанию JSON в stdout)",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--interactive",
        action="store_true",
        help="создать интерактивный отчёт без кадров (-o .html)",
    )
    mode.add_argument(
        "--decisions", type=Path, help="сверить JSON ручной проверки и вывести сводку"
    )
    for name, default in asdict(DEFAULTS).items():
        value_type = int if name in ("dark", "bright") else float
        parser.add_argument(
            f"--{name.replace('_', '-')}",
            type=value_type,
            default=default,
            help="по умолчанию: %(default)s",
        )
    args = parser.parse_args(argv)
    if args.interactive and (not args.output or args.output.suffix.lower() != ".html"):
        parser.error("--interactive требует -o с именем нового файла .html")
    if args.decisions and args.output:
        parser.error("сводка --decisions выводится в stdout, уберите -o")
    try:
        settings = Settings(**{name: getattr(args, name) for name in asdict(DEFAULTS)})
        video = inspect_video(DEMO if args.demo else args.video)
        if args.decisions:
            print(json.dumps(summarize(args.decisions, video, settings), indent=2))
        elif args.interactive:
            save_review(args.output, video, settings)
        elif args.output:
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
