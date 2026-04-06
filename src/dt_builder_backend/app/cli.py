"""Top-level CLI for dt_engine."""

from __future__ import annotations

import argparse
from typing import Sequence

from dt_builder_backend.app.commands import (
    build_build_parser,
    build_optimize_parser,
    build_preflight_parser,
    build_skeleton_parser,
    build_validate_parser,
)


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dt-engine",
        description="Digital twin engine CLI",
    )
    subparsers = parser.add_subparsers(dest="command")
    build_build_parser(subparsers)
    build_skeleton_parser(subparsers)
    build_optimize_parser(subparsers)
    build_preflight_parser(subparsers)
    build_validate_parser(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = create_parser()
    args = parser.parse_args(argv)
    command_fn = getattr(args, "command_fn", None)
    if command_fn is None:
        parser.print_help()
        return 0
    return int(command_fn(args))


if __name__ == "__main__":
    raise SystemExit(main())
