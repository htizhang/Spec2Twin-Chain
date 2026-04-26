from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

import pytest

from dt_builder_backend.app.commands import optimize as optimize_command
from dt_builder_backend.packages import write_authored_package
from tests.conftest import make_minimal_skeleton_package

EXPECTED_OPTIMIZE_OUTPUT_FILES = {
    "best_configuration.json",
    "compiled/compile_report.json",
    "compiled/parameter_admission_report.json",
    "compiled/scoring_plan.json",
    "compiled_package.json",
    "custom_components/index.json",
    "design_brief.json",
    "dt_block_history.json",
    "dt_kpis.json",
    "evaluation_contract.json",
    "evaluation_gate_report.json",
    "evidence_pack.json",
    "fit_report.json",
    "llm_artifacts.json",
    "optimization_result.json",
    "package_revision_contract.json",
    "package_revisions/rev_1/compiled/compile_report.json",
    "package_revisions/rev_1/compiled/parameter_admission_report.json",
    "package_revisions/rev_1/compiled/scoring_plan.json",
    "package_revisions/rev_1/compiled_package.json",
    "package_revisions/rev_1/custom_components/index.json",
    "package_revisions/rev_1/design_brief.json",
    "package_revisions/rev_1/evaluation_contract.json",
    "package_revisions/rev_1/evaluation_gate_report.json",
    "package_revisions/rev_1/evidence_pack.json",
    "package_revisions/rev_1/package_revision_contract.json",
    "package_revisions/rev_1/problem_formulation.json",
    "package_revisions/rev_1/redesign_intent.json",
    "package_revisions/rev_1/request_envelope.json",
    "package_revisions/rev_1/runtime_capability_contract.json",
    "package_revisions/rev_1/runtime_capability_report.json",
    "package_revisions/rev_1/scoring_spec.json",
    "package_revisions/rev_1/skeleton_contract.json",
    "package_revisions/rev_1/skeleton_package.json",
    "problem_formulation.json",
    "redesign_intent.json",
    "request_envelope.json",
    "run_manifest.json",
    "runtime_capability_contract.json",
    "runtime_capability_report.json",
    "score_report.json",
    "scoring_spec.json",
    "skeleton_contract.json",
    "skeleton_package.json",
    "worker_bundle_audit.json",
    "worker_context_report.json",
}


def _relative_file_set(root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix() for path in root.rglob("*") if path.is_file()
    }


def _optimize_args(
    *, out_dir: Path, skeleton: Path | None, package: Path | None
) -> Namespace:
    return Namespace(
        skeleton=str(skeleton) if skeleton is not None else None,
        package=str(package) if package is not None else None,
        baseline_kpis=None,
        requirements=None,
        max_iterations=1,
        seed=0,
        output_dir=str(out_dir),
        worker="codex",
        verifier_worker=None,
    )


@pytest.mark.parametrize("input_mode", ("skeleton", "package"))
def test_optimize_run_preserves_expected_artifact_layout(
    tmp_path: Path, input_mode: str
) -> None:
    package = make_minimal_skeleton_package()
    out_dir = tmp_path / f"optimize-{input_mode}"

    if input_mode == "skeleton":
        skeleton_path = tmp_path / "skeleton_contract.json"
        skeleton_path.write_text(
            json.dumps(package.skeleton_contract, indent=2),
            encoding="utf-8",
        )
        args = _optimize_args(out_dir=out_dir, skeleton=skeleton_path, package=None)
    else:
        package_dir = tmp_path / "package"
        write_authored_package(package, package_dir)
        args = _optimize_args(out_dir=out_dir, skeleton=None, package=package_dir)

    assert optimize_command.run(args) == 0
    assert _relative_file_set(out_dir) == EXPECTED_OPTIMIZE_OUTPUT_FILES

    run_manifest = json.loads(
        (out_dir / "run_manifest.json").read_text(encoding="utf-8")
    )
    assert run_manifest["command"] == "optimize"
    assert run_manifest["settings"] == {
        "max_iterations": 1,
        "seed": 0,
        "worker": "codex",
        "verifier_worker": "codex",
    }
    assert run_manifest["outputs"]["best_iteration_index"] == 1
    assert run_manifest["runtime"]["runtime_status"] == "not_run"
    assert run_manifest["runtime"]["verification_outcome"] == "not_run"
