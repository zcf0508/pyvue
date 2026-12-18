from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .sfc.check import CheckError, CheckerUnavailable, check_paths


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pvue", description="PyVue command line tools"
    )
    subparsers = parser.add_subparsers(dest="command")
    check_parser = subparsers.add_parser(
        "check", help="Type-check .pvue single-file components"
    )
    check_parser.add_argument(
        "paths",
        nargs="*",
        default=["."],
        help="Files or directories to check (default: current directory)",
    )
    check_parser.add_argument(
        "--checker",
        choices=("auto", "mypy", "pyright", "basedpyright"),
        default="auto",
        help="Type checker to use (default: auto)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command != "check":
        parser.print_help()
        return 0
    paths = [Path(value) for value in args.paths]
    try:
        outcome = check_paths(paths, checker=args.checker)
    except (CheckerUnavailable, CheckError) as exc:
        print(f"pvue: {exc}", file=sys.stderr)
        return 2
    cwd = Path.cwd()
    for diagnostic in outcome.diagnostics:
        print(diagnostic.format(cwd=cwd))
    errors = [
        diagnostic
        for diagnostic in outcome.diagnostics
        if diagnostic.severity == "error"
    ]
    if errors:
        error_files = len({item.path for item in errors})
        print(f"Found {len(errors)} error(s) in {error_files} file(s)")
        return 1
    if outcome.checked_files == 0:
        print("No .pvue files found")
        return 0
    checker_name = outcome.checker or "auto"
    print(
        f"Success: no issues found in {outcome.checked_files} file(s) "
        f"(checked with {checker_name})"
    )
    return 0
