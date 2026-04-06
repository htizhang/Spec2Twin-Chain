"""Tier 6 quality benchmark harness for formulation, evaluation, and redesign."""

from __future__ import annotations

from dataclasses import dataclass
import importlib
import json
from pathlib import Path
import tempfile
from typing import Any, Mapping, Sequence

from dt_builder_backend.builder.stage0.intake import author_problem_formulation
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.interfaces import WorkerRequest, WorkerResponse

from .compiler import authored_package_from_skeleton_payload, revise_skeleton_package
from .contracts import EvidencePack, stable_content_hash
from .evaluation import build_evaluation_gate_report, compile_evaluation_contract
from .redesign import compile_package_revision_contract, compile_redesign_intent


@dataclass(frozen=True)
class _FormulationCase:
    case_id: str
    request_text: str
    evidence_excerpt: str
    worker_payload: Mapping[str, Any]
    verifier_payload: Mapping[str, Any]


@dataclass(frozen=True)
class _EvaluationCase:
    case_id: str
    raw_payload: Mapping[str, Any]
    expected_status: str


def _write_json(path: Path, payload: Mapping[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(payload), indent=2), encoding="utf-8")
    return path


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    return dict(payload if isinstance(payload, Mapping) else {})


def _cache_path(
    *,
    cache_root: Path,
    suite: str,
    case_id: str,
    fingerprint_payload: Mapping[str, Any],
) -> Path:
    digest = stable_content_hash(
        {
            "suite": suite,
            "case_id": case_id,
            "payload": dict(fingerprint_payload),
        }
    )[:16]
    return cache_root / suite / f"{case_id}_{digest}.json"


def _load_or_compute(
    *,
    cache_root: Path,
    suite: str,
    case_id: str,
    fingerprint_payload: Mapping[str, Any],
    compute: Any,
) -> dict[str, Any]:
    path = _cache_path(
        cache_root=cache_root,
        suite=suite,
        case_id=case_id,
        fingerprint_payload=fingerprint_payload,
    )
    if path.exists():
        payload = _read_json(path)
        payload["cache_hit"] = True
        return payload
    payload = dict(compute())
    payload["cache_hit"] = False
    _write_json(path, payload)
    return payload


class _ReplayWorker:
    def __init__(
        self,
        *,
        worker_payload: Mapping[str, Any],
        verifier_payload: Mapping[str, Any],
        worker_name: str = "codex",
        verifier_worker_name: str = "codex",
    ) -> None:
        self._worker_payload = dict(worker_payload)
        self._verifier_payload = dict(verifier_payload)
        self._worker_name = str(worker_name or "codex")
        self._verifier_worker_name = str(verifier_worker_name or self._worker_name)

    def invoke(self, request: WorkerRequest) -> WorkerResponse:
        role = str(request.metadata.get("role", "")).strip()
        if role == "stage0_evaluation_verifier":
            payload = self._verifier_payload
            worker = self._verifier_worker_name
        else:
            payload = self._worker_payload
            worker = self._worker_name
        return WorkerResponse(
            worker=worker,
            text=json.dumps(payload),
            success=True,
            metadata={"task_kind": request.task_kind},
        )


def _formulation_cases() -> tuple[_FormulationCase, ...]:
    return (
        _FormulationCase(
            case_id="fit_objective_natural_language",
            request_text="Build a BlockSim-inspired Ethereum twin and minimize calibration error.",
            evidence_excerpt="Need a calibrated Ethereum twin with explicit fit objective.",
            worker_payload={
                "summary": "BlockSim-style Ethereum twin for calibration.",
                "chain_profile": "evm-pow",
                "requested_capabilities": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                ],
                "enabled_modules": ["network", "mempool", "consensus", "execution"],
                "parameter_bounds": {"block.block_size_mb": [0.5, 2.0]},
                "discrete_choices": [],
                "assumptions": ["Use calibration traces as the target."],
                "unresolved_gaps": [],
                "evidence_confidence": 0.9,
                "component_intents": [],
                "scoring_intent": {
                    "objectives": [
                        {
                            "name": "Minimize blocksim_fit_error",
                            "direction": "minimize",
                            "weight": 1.0,
                        }
                    ],
                    "primary_progress_metric": "Minimize blocksim_fit_error",
                },
            },
            verifier_payload={
                "verdict": "PASS",
                "confidence": 0.95,
                "required_fixes": [],
                "strengths": ["grounded"],
            },
        ),
        _FormulationCase(
            case_id="live_tps_tracking_alias",
            request_text="Build a fast EVM twin and track TPS tightly.",
            evidence_excerpt="Target throughput and latency tracking for EVM.",
            worker_payload={
                "summary": "High-throughput EVM twin.",
                "chain_profile": "evm-pos",
                "requested_capabilities": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                ],
                "enabled_modules": ["network", "mempool", "consensus", "execution"],
                "parameter_bounds": {"network.propagation_delay_sec": [0.05, 0.2]},
                "discrete_choices": [],
                "assumptions": ["Favor throughput tracking."],
                "unresolved_gaps": [],
                "evidence_confidence": "high",
                "component_intents": [],
                "scoring_intent": {
                    "objectives": [
                        {"name": "tps_tracking", "direction": "maximize", "weight": 1.0}
                    ],
                    "primary_progress_metric": "tps_tracking",
                },
            },
            verifier_payload={
                "verdict": "PASS",
                "confidence": 0.9,
                "required_fixes": [],
                "strengths": ["coherent"],
            },
        ),
        _FormulationCase(
            case_id="hybrid_capability_request",
            request_text="Build a Solana appchain with IBC routing and MEV-aware sequencing.",
            evidence_excerpt="Hybrid request with non-default capabilities and bounded scoring.",
            worker_payload={
                "summary": "Solana-derived appchain with IBC and MEV hooks.",
                "chain_profile": "solana",
                "requested_capabilities": [
                    "network",
                    "execution",
                    "programs",
                    "ibc",
                    "mev_pbs",
                ],
                "enabled_modules": [
                    "network",
                    "execution",
                    "programs",
                    "ibc",
                    "mev_pbs",
                ],
                "parameter_bounds": {"block_size_mb": [1.0, 3.0]},
                "discrete_choices": [{"parameter": "technique", "options": ["pos"]}],
                "assumptions": ["Composition should stay package-first."],
                "unresolved_gaps": [],
                "evidence_confidence": 0.85,
                "component_intents": [],
                "scoring_intent": {
                    "objectives": [
                        {
                            "name": "finality_time",
                            "direction": "minimize",
                            "weight": 1.0,
                        }
                    ],
                    "primary_progress_metric": "finality_time",
                },
            },
            verifier_payload={
                "verdict": "PASS",
                "confidence": 0.9,
                "required_fixes": [],
                "strengths": ["specific"],
            },
        ),
    )


def _evaluation_cases() -> tuple[_EvaluationCase, ...]:
    return (
        _EvaluationCase(
            case_id="natural_language_fit_objective",
            raw_payload={
                "scoring_intent": {
                    "objectives": [
                        {"name": "Minimize blocksim_fit_error", "direction": "minimize"}
                    ],
                    "primary_progress_metric": "Minimize blocksim_fit_error",
                }
            },
            expected_status="ok",
        ),
        _EvaluationCase(
            case_id="live_tps_tracking_alias",
            raw_payload={
                "scoring_intent": {
                    "objectives": [{"name": "tps_tracking", "direction": "maximize"}],
                    "primary_progress_metric": "tps_tracking",
                }
            },
            expected_status="ok",
        ),
        _EvaluationCase(
            case_id="unsupported_free_form_acceptance_rule",
            raw_payload={"scoring_intent": {"acceptance_rules": "keep it realistic"}},
            expected_status="error",
        ),
    )


def _evidence_pack(case: _FormulationCase) -> EvidencePack:
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=f"tier6::{case.case_id}",
        revision=1,
        extracted_items=(
            {"kind": "request_text", "text_excerpt": case.request_text},
            {"kind": "attachment", "text_excerpt": case.evidence_excerpt},
        ),
        warnings=tuple(),
        unresolved_gaps=tuple(),
        metadata={"benchmark_case": case.case_id},
    )


def _run_formulation_case(case: _FormulationCase) -> dict[str, Any]:
    evidence_pack = _evidence_pack(case)
    replay = _ReplayWorker(
        worker_payload=case.worker_payload,
        verifier_payload=case.verifier_payload,
    )
    problem_formulation, evaluation_contract, design_brief = author_problem_formulation(
        request_text=case.request_text,
        evidence_pack=evidence_pack,
        worker_client=replay,
        worker_name="codex",
        bundle_paths=(),
        bundle_manifest_path=None,
        lineage_id=f"tier6::{case.case_id}",
        revision=1,
        verifier_client=replay,
        verifier_name="codex",
        verifier_bundle_paths=(),
        verifier_bundle_manifest_path=None,
        strict_verification=True,
    )
    return {
        "case_id": case.case_id,
        "status": "ok",
        "chain_profile": problem_formulation.chain_profile,
        "enabled_modules": list(problem_formulation.enabled_modules),
        "effective_parameter_keys": sorted(problem_formulation.parameter_bounds.keys()),
        "objective_ids": list(evaluation_contract.objective_ids),
        "primary_progress_metric": evaluation_contract.primary_progress_metric,
        "normalization_warnings": list(evaluation_contract.normalization_warnings),
        "design_brief_primary_progress_metric": str(
            design_brief.scoring_intent.get("primary_progress_metric", "")
        ),
        "problem_formulation_hash": problem_formulation.to_dict().get(
            "content_hash", ""
        ),
        "evaluation_contract_hash": evaluation_contract.to_dict().get(
            "content_hash", ""
        ),
    }


def run_formulation_benchmarks(*, output_dir: str | Path) -> dict[str, Any]:
    target = Path(output_dir)
    cache_root = target / ".cache"
    cases = []
    for case in _formulation_cases():
        cases.append(
            _load_or_compute(
                cache_root=cache_root,
                suite="formulation",
                case_id=case.case_id,
                fingerprint_payload={
                    "request_text": case.request_text,
                    "worker_payload": dict(case.worker_payload),
                    "verifier_payload": dict(case.verifier_payload),
                },
                compute=lambda case=case: _run_formulation_case(case),
            )
        )
    report = {
        "artifact_kind": "formulation_benchmark_report",
        "schema_version": "1.0",
        "mode": "deterministic_replay",
        "case_count": len(cases),
        "success_count": sum(1 for item in cases if item.get("status") == "ok"),
        "cases": cases,
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(target / "formulation_benchmark_report.json", report)
    return report


def _run_evaluation_case(case: _EvaluationCase) -> dict[str, Any]:
    try:
        contract = compile_evaluation_contract(
            lineage_id=f"tier6::{case.case_id}",
            revision=1,
            raw_payload=case.raw_payload,
            compatibility_lane=False,
        )
        return {
            "case_id": case.case_id,
            "status": "ok",
            "objective_ids": list(contract.objective_ids),
            "primary_progress_metric": contract.primary_progress_metric,
            "normalization_warnings": list(contract.normalization_warnings),
            "normalization_errors": list(contract.normalization_errors),
        }
    except Exception as exc:
        return {
            "case_id": case.case_id,
            "status": "error",
            "error": str(exc),
        }


def run_evaluation_benchmarks(*, output_dir: str | Path) -> dict[str, Any]:
    target = Path(output_dir)
    cache_root = target / ".cache"
    cases = []
    for case in _evaluation_cases():
        cases.append(
            _load_or_compute(
                cache_root=cache_root,
                suite="evaluation",
                case_id=case.case_id,
                fingerprint_payload={"raw_payload": dict(case.raw_payload)},
                compute=lambda case=case: _run_evaluation_case(case),
            )
        )
    success_count = sum(
        1
        for case, result in zip(_evaluation_cases(), cases, strict=False)
        if result.get("status") == case.expected_status
    )
    report = {
        "artifact_kind": "evaluation_benchmark_report",
        "schema_version": "1.0",
        "mode": "deterministic_replay",
        "case_count": len(cases),
        "success_count": success_count,
        "cases": cases,
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(target / "evaluation_benchmark_report.json", report)
    return report


def _package_and_skeleton() -> tuple[Any, SkeletonContract]:
    package = authored_package_from_skeleton_payload(
        skeleton_payload={
            "skeleton_id": "tier6_redesign_case",
            "chain_profile": "evm-pos",
            "enabled_modules": ["network", "mempool", "consensus", "execution"],
            "parameter_bounds": {
                "network_latency_ms": [80.0, 160.0],
                "base_tx_per_tick": [4.0, 18.0],
            },
            "discrete_choices": [],
            "objectives": {"blocksim_fit_error": 1.0},
            "constraints": [],
            "metadata": {"duration_ticks": 6, "request_native": True},
        },
        baseline_kpis={"tps": 8.0},
        requirements={"execution_profile": "deterministic_opt"},
    )
    return package, SkeletonContract.from_dict(package.skeleton_contract)


def _run_redesign_case() -> dict[str, Any]:
    package, skeleton = _package_and_skeleton()
    redesign_intent = compile_redesign_intent(
        package,
        skeleton_contract=skeleton,
        feedback={
            "acceptance_passed": False,
            "violated_constraints": ["blocksim_fit_error"],
            "primary_progress_metric": "blocksim_fit_error",
        },
        redesign_artifact={
            "reason": "metric_plateau",
            "input_skeleton_id": skeleton.skeleton_id,
            "output_skeleton_id": skeleton.skeleton_id,
        },
        iteration_index=2,
    )
    contract = compile_package_revision_contract(
        package,
        skeleton_contract=skeleton,
        redesign_intent=redesign_intent,
    )
    revised = revise_skeleton_package(
        package,
        skeleton_contract=skeleton,
        iteration_index=2,
        redesign_artifact={"reason": "metric_plateau"},
        feedback={"acceptance_passed": False},
        redesign_intent=redesign_intent,
        package_revision_contract=contract,
    )
    gate_report = build_evaluation_gate_report(
        evaluation_contract=revised.evaluation_contract,
        problem_formulation=revised.problem_formulation,
    )
    return {
        "case_id": "bounded_redesign_contract",
        "status": "ok",
        "allowed_parameter_keys": list(contract.allowed_parameter_keys),
        "revision_gap_ids": [gap.gap_id for gap in contract.revision_gaps],
        "frozen_fields": list(contract.frozen_fields),
        "redesign_intent_hash": redesign_intent.to_dict().get("content_hash", ""),
        "package_revision_contract_hash": contract.to_dict().get("content_hash", ""),
        "revised_revision": int(revised.revision),
        "evaluation_gate_status": str(gate_report.get("status", "")),
        "evaluation_gate_warnings": list(gate_report.get("warnings", []) or []),
        "bounded": bool(contract.revision_gaps and contract.frozen_fields),
    }


def run_redesign_benchmarks(*, output_dir: str | Path) -> dict[str, Any]:
    target = Path(output_dir)
    cache_root = target / ".cache"
    result = _load_or_compute(
        cache_root=cache_root,
        suite="redesign",
        case_id="bounded_redesign_contract",
        fingerprint_payload={"version": 1},
        compute=_run_redesign_case,
    )
    report = {
        "artifact_kind": "redesign_benchmark_report",
        "schema_version": "1.0",
        "mode": "deterministic_replay",
        "case_count": 1,
        "success_count": 1 if result.get("status") == "ok" else 0,
        "cases": [result],
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(target / "redesign_benchmark_report.json", report)
    return report


def _bundle_context_snapshot(task_kind: str) -> dict[str, Any]:
    module = importlib.import_module("dt_workers")
    bundle_paths = tuple(
        str(value) for _, value in sorted(module.default_bundle_paths().items())
    )
    skills_root = Path(module.default_bundle_paths()["skills"])
    full_skill_count = len([path for path in skills_root.iterdir() if path.is_dir()])
    with tempfile.TemporaryDirectory(prefix="tier6-bundle-") as runtime_root:
        delivery = module.prepare_task_bundle_delivery(
            bundle_paths=bundle_paths,
            bundle_manifest_path=None,
            task_kind=task_kind,
            runtime_root=runtime_root,
        )
        audit_payload = (
            _read_json(Path(delivery.bundle_audit_path))
            if delivery.bundle_audit_path
            else {}
        )
        return {
            "task_kind": task_kind,
            "full_skill_count": full_skill_count,
            "included_skill_count": len(delivery.included_skills),
            "excluded_skill_count": max(
                0, full_skill_count - len(delivery.included_skills)
            ),
            "skill_delivery_mode": delivery.skill_delivery_mode,
            "warnings": list(delivery.warnings),
            "estimated_text_footprint_bytes": int(
                audit_payload.get("estimated_text_footprint_bytes", 0) or 0
            ),
            "file_count": int(audit_payload.get("file_count", 0) or 0),
            "included_skills": list(delivery.included_skills),
        }


def run_tier6_quality_benchmarks(*, output_dir: str | Path) -> dict[str, Any]:
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    formulation = run_formulation_benchmarks(output_dir=target)
    evaluation = run_evaluation_benchmarks(output_dir=target)
    redesign = run_redesign_benchmarks(output_dir=target)
    bundle_context = [
        _bundle_context_snapshot(task_kind)
        for task_kind in (
            "request_build_orchestration",
            "request_build_orchestration",
            "package_redesign_orchestration",
        )
    ]
    report = {
        "artifact_kind": "tier6_quality_report",
        "schema_version": "1.0",
        "mode": "deterministic_replay",
        "formulation_benchmark_report": {
            "path": str((target / "formulation_benchmark_report.json").resolve()),
            "success_count": int(formulation.get("success_count", 0)),
            "case_count": int(formulation.get("case_count", 0)),
        },
        "evaluation_benchmark_report": {
            "path": str((target / "evaluation_benchmark_report.json").resolve()),
            "success_count": int(evaluation.get("success_count", 0)),
            "case_count": int(evaluation.get("case_count", 0)),
        },
        "redesign_benchmark_report": {
            "path": str((target / "redesign_benchmark_report.json").resolve()),
            "success_count": int(redesign.get("success_count", 0)),
            "case_count": int(redesign.get("case_count", 0)),
        },
        "bundle_context_comparison": bundle_context,
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(target / "tier6_quality_report.json", report)
    return report


__all__ = [
    "run_evaluation_benchmarks",
    "run_formulation_benchmarks",
    "run_redesign_benchmarks",
    "run_tier6_quality_benchmarks",
]
