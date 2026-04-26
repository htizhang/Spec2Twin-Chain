from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from dt_builder_backend.optimization._telemetry import (  # noqa: E402
    load_telemetry_events,
    summarize_telemetry_events,
)


def main(argv: list[str] | None = None) -> int:
    args = list(argv or sys.argv[1:])
    if len(args) != 1:
        raise SystemExit("usage: python bench/replay.py <telemetry-jsonl-or-dir>")
    target = Path(args[0]).resolve()
    events = load_telemetry_events(target)
    summary = {
        "source": str(target),
        **summarize_telemetry_events(events),
    }
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
