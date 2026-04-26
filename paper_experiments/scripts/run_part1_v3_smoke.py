from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

try:  # pragma: no cover
    from .part1_v3_request_builder import DEFAULT_CONFIG_DIR, DEFAULT_RESULTS_ROOT
    from .run_part1_v3_sweep import run_single
except ImportError:  # pragma: no cover
    from part1_v3_request_builder import DEFAULT_CONFIG_DIR, DEFAULT_RESULTS_ROOT
    from run_part1_v3_sweep import run_single


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run a single Part 1 v3 request-native smoke.")
    parser.add_argument("--config", required=True, help="Config id or explicit config path")
    parser.add_argument("--tier", required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--results-root", default=str(DEFAULT_RESULTS_ROOT))
    parser.add_argument("--force", action="store_true", default=False)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    config_value = str(args.config)
    if Path(config_value).suffix.lower() != ".json":
        config_value = str((Path(DEFAULT_CONFIG_DIR) / f"{config_value}.json").resolve())
    result = run_single(
        config_value,
        str(args.tier),
        seed=int(args.seed),
        phase="smoke",
        results_root=args.results_root,
        force=bool(args.force),
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
