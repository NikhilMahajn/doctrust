"""Command-line entry point for DocTrust."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from doctrust import __version__


def build_parser() -> argparse.ArgumentParser:
    """Build the initial DocTrust command-line parser."""
    parser = argparse.ArgumentParser(
        prog="doctrust",
        description="DocTrust academic document verification system.",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print the installed DocTrust version and exit.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the DocTrust CLI."""
    parser = build_parser()
    parser.parse_args(argv)
    print(f"DocTrust {__version__}")
    return 0
