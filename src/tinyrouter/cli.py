"""Command-line entry point for TinyRouter. Implements R10.1; follows TD-005 (accessibility)."""

import argparse
import os

from rich.console import Console

from tinyrouter import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tinyrouter",
        description="Send small models only the MCP tools they need.",
    )
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_argument("--no-color", action="store_true", help="disable colored output")
    return parser


def _make_console(no_color: bool) -> Console:
    # color_system=None emits no ANSI codes at all, even if FORCE_COLOR is set (TD-005).
    if no_color or os.environ.get("NO_COLOR"):
        return Console(color_system=None, highlight=False)
    return Console(highlight=False)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    console = _make_console(args.no_color)

    if args.version:
        console.print(f"[bold cyan]tinyrouter[/] {__version__}")
        return 0

    parser.print_help()
    return 0
