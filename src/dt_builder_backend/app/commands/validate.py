"""Validate command."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.packages import load_authored_package, load_compiled_package
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_report,
    validate_runtime_capability_coherence,
)
from dt_builder_backend.runtime.backend_registry import (
    resolve_backend_request,
    unsupported_backend_failure,
)


def build_parser(subparsers: argparse._SubParsersAction) -> argparse.ArgumentParser:
    parser = subparsers.add_parser(
        "validate",
        help="Validate contracts and artifacts.",
        description="Validate skeleton, optimization outputs, and artifact structure.",
    )
    parser.add_argument(
        "--path", required=True, help="Path to artifact file or directory."
    )
    parser.set_defaults(command_fn=run)
    return parser


def _load_json(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError(f"Artifact must be a JSON object: {path}")
    return payload


def _validate_skeleton(path: Path) -> None:
    payload = _load_json(path)
    contract = SkeletonContract.from_dict(payload)
    contract.validate()


def _validate_package_backend_support(
    *,
    authored_package: Any | None = None,
    compiled_package: Any | None = None,
) -> None:
    compiled_requirements = (
        dict(getattr(compiled_package, "runtime_requirements", {}) or {})
        if compiled_package is not None
        else dict(
            getattr(authored_package, "metadata", {}).get("stage1_requirements", {})
            or {}
        )
    )
    request_metadata = (
        dict(
            getattr(getattr(authored_package, "request_envelope", None), "metadata", {})
            or {}
        )
        if authored_package is not None
        else {}
    )
    resolution = resolve_backend_request(
        compiled_runtime_requirements=compiled_requirements,
        request_metadata=request_metadata,
    )
    backend_failure = unsupported_backend_failure(resolution)
    if backend_failure is not None:
        raise ValueError(backend_failure)


def _validate_build_dir(path: Path) -> None:
    common_required = [
        "skeleton_package.json",
        "compiled_package.json",
        "runtime_capability_report.json",
        "request_envelope.json",
        "evidence_pack.json",
        "problem_formulation.json",
        "evaluation_contract.json",
        "design_brief.json",
        "scoring_spec.json",
    ]
    missing_common = [name for name in common_required if not (path / name).exists()]
    if missing_common:
        raise ValueError(f"Missing required package artifacts: {missing_common}")

    build_required = [
        "optimization_result.json",
        "best_configuration.json",
        "dt_kpis.json",
        "dt_block_history.json",
        "llm_artifacts.json",
        "fit_report.json",
        "score_report.json",
        "run_manifest.json",
    ]
    setup_required = [
        "stage1_setup_artifacts.json",
    ]
    if (path / "optimization_result.json").exists():
        required = build_required + common_required
    else:
        required = setup_required + common_required
    missing = [name for name in required if not (path / name).exists()]
    if missing:
        raise ValueError(f"Missing required artifacts: {missing}")
    compiled_required = [
        path / "compiled" / "compile_report.json",
        path / "compiled" / "scoring_plan.json",
        path / "custom_components" / "index.json",
    ]
    missing_compiled = [
        str(item.name) for item in compiled_required if not item.exists()
    ]
    if missing_compiled:
        raise ValueError(f"Missing compiled package artifacts: {missing_compiled}")
    if (path / "skeleton_contract.json").exists():
        _validate_skeleton(path / "skeleton_contract.json")
    authored = load_authored_package(path)
    compiled = load_compiled_package(path)
    _validate_package_backend_support(
        authored_package=authored,
        compiled_package=compiled,
    )
    authored_contract = authored.runtime_capability_contract
    if authored_contract is not None:
        mismatches = validate_runtime_capability_coherence(
            contract=authored_contract,
            compiled_report=build_runtime_capability_report(compiled_package=compiled),
        )
        if mismatches:
            raise ValueError(
                "runtime_capability_contract_mismatch:" + ";".join(mismatches)
            )
    component_root = path / "compiled" / "components"
    for manifest in compiled.custom_components:
        name = str(dict(manifest).get("name", "")).strip()
        if not name:
            continue
        if not (component_root / f"{name}.manifest.json").exists():
            raise ValueError(
                f"Missing compiled component manifest: {name}.manifest.json"
            )
        if not (component_root / f"{name}.py").exists():
            raise ValueError(f"Missing compiled component source: {name}.py")
    if (path / "optimization_result.json").exists():
        _load_json(path / "optimization_result.json")
        _load_json(path / "best_configuration.json")
        _load_json(path / "dt_kpis.json")
    if (path / "stage1_setup_artifacts.json").exists():
        _load_json(path / "stage1_setup_artifacts.json")


def run(args: argparse.Namespace) -> int:
    target = Path(args.path)
    if not target.exists():
        raise FileNotFoundError(f"Path does not exist: {target}")

    if target.is_dir():
        _validate_build_dir(target)
    else:
        if target.name == "skeleton_contract.json":
            _validate_skeleton(target)
        elif target.name == "skeleton_package.json":
            authored = load_authored_package(target)
            _validate_package_backend_support(authored_package=authored)
        elif target.name == "compiled_package.json":
            compiled = load_compiled_package(target)
            _validate_package_backend_support(compiled_package=compiled)
        else:
            _load_json(target)
    print(f"validation passed: {target}")
    return 0
