"""Artifact and result helpers shared by methodology experiment harnesses."""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence, cast

from .archive import extract_stage2_frontier


def compile_skeleton_package(*args: Any, **kwargs: Any) -> Any:
    from dt_builder_backend.packages import compile_skeleton_package as _impl

    return _impl(*args, **kwargs)


def write_authored_package(*args: Any, **kwargs: Any) -> Any:
    from dt_builder_backend.packages import write_authored_package as _impl

    return _impl(*args, **kwargs)


def write_compiled_package(*args: Any, **kwargs: Any) -> Any:
    from dt_builder_backend.packages import write_compiled_package as _impl

    return _impl(*args, **kwargs)


def jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return jsonable(asdict(cast(Any, value)))
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return jsonable(to_dict())
    if isinstance(value, SimpleNamespace):
        return jsonable(vars(value))
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(jsonable(payload), indent=2, sort_keys=True), encoding="utf-8"
    )


def _source_index(stage2_result: Any) -> int | None:
    summary = dict(getattr(stage2_result, "summary", {}) or {})
    value = summary.get("best_iteration_index")
    return int(value) if isinstance(value, int) else None


def _fallback_metric(
    best_simulation: Mapping[str, Any], primary_metric_key: str | None
) -> tuple[str, float] | None:
    if primary_metric_key:
        value = best_simulation.get(primary_metric_key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return primary_metric_key, float(value)
    objectives = best_simulation.get("objectives") or best_simulation.get(
        "best_objectives"
    )
    if isinstance(objectives, Mapping):
        for key, value in sorted(objectives.items()):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return str(key), float(value)
    for key, value in sorted(best_simulation.items()):
        if key.startswith("best_") or isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return str(key), float(value)
    return None


def frontier_or_best(
    stage2_result: Any,
    *,
    primary_metric_key: str | None = None,
    primary_direction: str = "min",
) -> tuple[list[dict[str, Any]], int | None]:
    frontier, source_index = extract_stage2_frontier(stage2_result)
    if frontier:
        return [dict(item) for item in frontier], source_index
    if hasattr(stage2_result, "frontier"):
        explicit = [
            dict(item)
            for item in getattr(stage2_result, "frontier", ()) or ()
            if isinstance(item, Mapping)
        ]
        if explicit:
            return explicit, source_index
    best_simulation = dict(getattr(stage2_result, "best_simulation", {}) or {})
    metric = _fallback_metric(best_simulation, primary_metric_key)
    if metric is None:
        return [], (
            source_index if source_index is not None else _source_index(stage2_result)
        )
    metric_key, metric_value = metric
    direction = str(primary_direction or "min")
    return [
        {
            "configuration": dict(best_simulation.get("best_configuration", {}) or {}),
            "objectives": {metric_key: metric_value},
            "constraints_satisfied": True,
            "constraint_ratio": 1.0,
            "score_evaluation": {
                "objective_weights": {metric_key: 1.0},
                "objective_directions": {metric_key: direction},
                "primary_progress_metric": metric_key,
                "primary_progress_direction": direction,
                "primary_progress_value": metric_value,
            },
        }
    ], (source_index if source_index is not None else _source_index(stage2_result))


def best_iteration(
    iterations: Sequence[Mapping[str, Any]],
    *,
    metric_key: str = "fit_error",
    direction: str = "min",
) -> Mapping[str, Any] | None:
    parsed: list[tuple[float, Mapping[str, Any]]] = []
    for entry in iterations:
        value = entry.get(metric_key)
        if value is None:
            continue
        try:
            parsed.append((float(value), entry))
        except (TypeError, ValueError):
            continue
    if not parsed:
        return None
    reverse = str(direction).lower() == "max"
    return sorted(parsed, key=lambda item: item[0], reverse=reverse)[0][1]


def runtime_result_payload(result: Any) -> dict[str, Any]:
    archive_state = getattr(result, "archive_state", None)
    archive_to_dict = getattr(archive_state, "to_dict", None)
    return {
        "status": getattr(result, "status", None),
        "candidate_budget_status": getattr(result, "candidate_budget_status", None),
        "diagnostics": dict(getattr(result, "diagnostics", {}) or {}),
        "iterations": [
            jsonable(item) for item in tuple(getattr(result, "iterations", ()) or ())
        ],
        "archive_state": (
            archive_to_dict()
            if callable(archive_to_dict)
            else jsonable(archive_state)
        ),
    }


def write_stage2_outputs(stage2_dir: Path, stage2_result: Any) -> None:
    stage2_dir.mkdir(parents=True, exist_ok=True)
    write_authored_package(stage2_result.final_package, stage2_dir / "final_package")
    write_compiled_package(
        stage2_result.final_compiled_artifacts, stage2_dir / "final_package"
    )
    revisions_root = stage2_dir / "package_revisions"
    for revision, package in sorted(
        dict(getattr(stage2_result, "package_revisions", {}) or {}).items()
    ):
        revision_dir = revisions_root / f"rev_{int(revision)}"
        write_authored_package(package, revision_dir)
        artifacts = (
            stage2_result.final_compiled_artifacts
            if int(revision)
            == int(getattr(stage2_result.final_package, "revision", revision))
            else compile_skeleton_package(package)
        )
        write_compiled_package(artifacts, revision_dir)
    best_simulation = dict(getattr(stage2_result, "best_simulation", {}) or {})
    write_json(
        stage2_dir / "summary.json", dict(getattr(stage2_result, "summary", {}) or {})
    )
    write_json(stage2_dir / "best_simulation.json", best_simulation)
    write_json(
        stage2_dir / "dt_kpis.json", dict(best_simulation.get("dt_kpis", {}) or {})
    )
    write_json(
        stage2_dir / "dt_block_history.json",
        list(best_simulation.get("dt_block_history", []) or []),
    )


__all__ = [
    "best_iteration",
    "frontier_or_best",
    "jsonable",
    "runtime_result_payload",
    "write_json",
    "write_stage2_outputs",
]
