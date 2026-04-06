"""Private Stage-1 output serialization helpers for CLI commands."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from dt_builder_backend.contracts.setup_artifacts import SetupArtifacts


def _stage1_common_payload(artifacts: SetupArtifacts) -> Dict[str, Any]:
    return {
        "duration_ticks": int(artifacts.duration_ticks),
        "requirements": dict(artifacts.requirements),
        "baseline_kpis": dict(artifacts.baseline_kpis),
        "calibration_summary": dict(artifacts.calibration_summary),
        "execution_context": dict(artifacts.execution_context),
        "skeleton_authoring_contract": dict(artifacts.skeleton_authoring_contract),
        "skeleton_resolution_report": dict(artifacts.skeleton_resolution_report),
    }


def serialize_stage1_setup_payload(
    artifacts: SetupArtifacts,
    *,
    skeleton_contract_path: Path | str,
) -> Dict[str, Any]:
    """Serialize Stage-1 payload for `skeleton` command output."""
    return {
        "blocksim_spec": artifacts.blocksim_spec.to_dict(),
        **_stage1_common_payload(artifacts),
        "calibration_overrides": dict(artifacts.calibration_overrides),
        "skeleton_contract_path": str(skeleton_contract_path),
    }


def serialize_stage1_build_payload(artifacts: SetupArtifacts) -> Dict[str, Any]:
    """Serialize Stage-1 payload for `build_result.json`."""
    return {
        **_stage1_common_payload(artifacts),
        "skeleton_contract": (
            artifacts.skeleton_contract.to_dict() if artifacts.skeleton_contract else {}
        ),
    }


__all__ = ["serialize_stage1_build_payload", "serialize_stage1_setup_payload"]
