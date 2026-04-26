from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]

try:  # pragma: no cover
    from .part1_matrix import read_json, write_json
except ImportError:  # pragma: no cover
    from part1_matrix import read_json, write_json


def _default_bounds() -> dict[str, list[float]]:
    seed = read_json(REPO_ROOT / "app_bundle" / "seeds" / "family-evm-pow.json")
    return {
        str(key): [float(value[0]), float(value[1])]
        for key, value in dict(seed.get("draft_seed", {}).get("parameter_bounds", {}) or {}).items()
        if isinstance(value, list) and len(value) == 2
    }


def _normalize_bounds(payload: Mapping[str, Any]) -> dict[str, list[float]]:
    normalized: dict[str, list[float]] = {}
    for key, value in payload.items():
        if isinstance(value, (list, tuple)) and len(value) == 2:
            normalized[str(key)] = [float(value[0]), float(value[1])]
    return normalized


def compute_proposal_delta(run_dir: str | Path, output_path: str | Path) -> Path:
    root = Path(run_dir).resolve()
    defaults = _default_bounds()
    design_brief = read_json(root / "package" / "design_brief.json")
    compiled_skeleton = read_json(root / "package" / "compiled_skeleton.json")
    authored = _normalize_bounds(dict(design_brief.get("parameter_bounds", {}) or {}))
    compiled = _normalize_bounds(dict(compiled_skeleton.get("parameter_bounds", {}) or {}))

    rows: list[dict[str, Any]] = []
    for key in sorted(set(defaults) | set(authored) | set(compiled)):
        default_bounds = defaults.get(key)
        authored_bounds = authored.get(key)
        compiled_bounds = compiled.get(key)
        rows.append(
            {
                "parameter_key": key,
                "default_bounds": default_bounds,
                "authored_bounds": authored_bounds,
                "compiled_bounds": compiled_bounds,
                "authored_changed": authored_bounds != default_bounds,
                "compiled_changed": compiled_bounds != default_bounds,
                "compiled_preserved_authored": compiled_bounds == authored_bounds,
            }
        )
    payload = {
        "row_count": len(rows),
        "changed_authored_count": sum(1 for row in rows if row["authored_changed"]),
        "changed_compiled_count": sum(1 for row in rows if row["compiled_changed"]),
        "compiled_preserved_authored_count": sum(
            1 for row in rows if row["compiled_preserved_authored"]
        ),
        "rows": rows,
    }
    return write_json(output_path, payload)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Compute authored-vs-compiled proposal delta for Part 1 v3.")
    parser.add_argument("--run-dir", required=True)
    parser.add_argument("--output", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    path = compute_proposal_delta(args.run_dir, args.output)
    print(json.dumps({"output": str(Path(path).resolve())}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
