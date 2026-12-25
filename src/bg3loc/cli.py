from __future__ import annotations

import argparse
from collections.abc import Sequence

from bg3loc import __version__
from bg3loc.commands import ai, extract, human, rebuild, scan, validate
from bg3loc.errors import BG3LocError
from bg3loc.logging import Logger


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bg3loc",
        description="Cross-platform Baldur's Gate 3 localization pipeline",
        epilog=(
            "Start with 'bg3loc ai extract --help' (AI agents translate) or "
            "'bg3loc human extract --help' (people translate CSV files). "
            "See README.md and docs/ai-workflow.md."
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable diagnostic output")

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    for module in (ai, human, scan, extract, validate, rebuild):
        module.register(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logger = Logger(verbose=args.verbose)
    try:
        return int(args.handler(args))
    except BG3LocError as exc:
        logger.error(str(exc))
        return exc.code


if __name__ == "__main__":
    raise SystemExit(main())
