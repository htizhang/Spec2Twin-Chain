"""Convenience launcher for the research builder package."""

from __future__ import annotations

from pathlib import Path
import sys


def main() -> int:
    package_src = Path(__file__).resolve().parent / "src"
    text = str(package_src)
    if text not in sys.path:
        sys.path.insert(0, text)
    from dt_builder_research.cli import main as cli_main

    return int(cli_main())


if __name__ == "__main__":
    raise SystemExit(main())
