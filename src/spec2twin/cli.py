"""Command line entry point."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from spec2twin.experiment import run_config


def main(arguments: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if arguments is None else arguments)
    if len(args) != 3 or args[0] != "run":
        raise SystemExit("usage: spec2twin run CONFIG OUTDIR")
    run_config(Path(args[1]), Path(args[2]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
