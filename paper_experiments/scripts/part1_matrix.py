from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Iterable, Iterator, Mapping

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_json(path: str | Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"JSON object required: {path}")
    return payload


def write_json(path: str | Path, payload: Mapping[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(dict(payload), indent=2, sort_keys=True), encoding="utf-8")
    return target


def deep_merge(base: dict[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    for key, value in incoming.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, Mapping):
            deep_merge(base[key], value)
        else:
            base[key] = copy.deepcopy(value)
    return base


def resolve_repo_path(raw: str | Path) -> Path:
    candidate = Path(raw)
    if candidate.is_absolute():
        return candidate.resolve()
    return (REPO_ROOT / candidate).resolve()


def load_matrix(path: str | Path) -> dict[str, Any]:
    matrix_path = resolve_repo_path(path)
    matrix = read_json(matrix_path)
    matrix["_matrix_path"] = str(matrix_path)
    matrix["_base_dir"] = str(matrix_path.parent)
    return matrix


def _row_seed_list(row: Mapping[str, Any], default: Iterable[int]) -> list[int]:
    seeds = row.get("seeds")
    if seeds is None:
        return [int(item) for item in default]
    return [int(item) for item in list(seeds)]


def _row_mode_list(row: Mapping[str, Any], default: Iterable[str]) -> list[str]:
    modes = row.get("modes")
    if modes is None:
        return [str(item) for item in default]
    return [str(item) for item in list(modes)]


def iter_matrix_runs(matrix: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
    default_modes = [str(item) for item in list(matrix.get("modes", []))]
    default_seeds = [int(item) for item in list(matrix.get("seeds", []))]
    default_base = str(matrix.get("base_config_path", "")).strip()
    default_outer_iterations = int(matrix.get("outer_iterations", 1) or 1)
    default_top_k_exemplars = int(matrix.get("top_k_exemplars", 3))
    for row in list(matrix.get("configs", [])):
        if not isinstance(row, Mapping):
            continue
        config_id = str(row.get("config_id", "")).strip()
        if not config_id:
            continue
        base_config_path = str(row.get("base_config_path", default_base)).strip()
        if not base_config_path:
            raise ValueError(f"missing_base_config_path:{config_id}")
        overrides = dict(row.get("config_overrides", {}) or {})
        notes = str(row.get("notes", "")).strip()
        for mode in _row_mode_list(row, default_modes):
            for seed in _row_seed_list(row, default_seeds):
                yield {
                    "config_id": config_id,
                    "base_config_path": base_config_path,
                    "config_overrides": copy.deepcopy(overrides),
                    "mode": str(mode),
                    "seed": int(seed),
                    "notes": notes,
                    "outer_iterations": max(
                        1,
                        int(row.get("outer_iterations", default_outer_iterations) or 1),
                    ),
                    "top_k_exemplars": int(
                        row.get("top_k_exemplars", default_top_k_exemplars)
                    ),
                }


def materialize_config(row: Mapping[str, Any], destination: str | Path) -> Path:
    base_path = resolve_repo_path(str(row.get("base_config_path", "")))
    config = read_json(base_path)
    merged = deep_merge(config, dict(row.get("config_overrides", {}) or {}))
    simulation = dict(merged.get("simulation", {}) or {})
    simulation["seed"] = int(row.get("seed", 0))
    merged["simulation"] = simulation
    stage2 = dict(merged.get("stage2", {}) or {})
    stage2["seed"] = int(row.get("seed", 0))
    merged["stage2"] = stage2
    target = Path(destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    return target


def is_complete_run(run_root: str | Path) -> bool:
    root = Path(run_root)
    manifest_path = root / "run_manifest.json"
    if manifest_path.exists():
        try:
            manifest = read_json(manifest_path)
        except (OSError, ValueError, json.JSONDecodeError):
            manifest = {}
        stage2_output = dict(manifest.get("stage2", {}) or {}).get("output_dir")
        if stage2_output:
            stage2_dir = Path(str(stage2_output))
            return all(
                (stage2_dir / rel).exists()
                for rel in (
                    "summary.json",
                    "final_package/compiled_package.json",
                )
            )
    return all(
        (root / rel).exists()
        for rel in (
            "run_manifest.json",
            "stage2/summary.json",
            "stage2/final_package/compiled_package.json",
        )
    )
