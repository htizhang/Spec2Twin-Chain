"""Command-line entry point."""

from __future__ import annotations

import argparse


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="spec2twin",
        description="Construct and evaluate blockchain digital twins.",
    )
    parser.parse_args()
    parser.print_help()
