"""Tier 7 live benchmark verdict harness."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
import json
import os
from pathlib import Path
import tempfile
import time
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from dt_builder_backend.app.commands._worker_audit import write_worker_audit_artifacts
from dt_builder_backend.app.commands._worker_runtime import (
    WorkerRuntime,
    create_worker_runtime,
)
from dt_builder_backend.builder.stage0.intake import (
    author_problem_formulation,
    run_request_intake,
)
from dt_builder_backend.experiment_runner.pipeline import (
    RequestBuildInputs,
    run_build_pipeline,
)
from dt_builder_backend.interfaces import WorkerRequest, WorkerResponse
from dt_builder_backend.packages.compiler import (
    authored_package_from_request_intake,
    compile_skeleton_package,
    revise_skeleton_package,
    skeleton_contract_from_design_brief,
)
from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.packages.contracts import (
    ARTIFACT_SCHEMA_V1,
    EvidencePack,
    RequestEnvelope,
    SkeletonPackage,
    stable_content_hash,
)
from dt_builder_backend.packages.evaluation import build_evaluation_gate_report
from dt_builder_backend.packages.normalization_assets import registry_report
from dt_builder_backend.packages.pipeline import (
    run_request_native_stage1_pipeline,
    run_stage2_package_pipeline,
)
from dt_builder_backend.packages.preflight import run_preflight

_MASTER_LIVE_ENV = "DT_ENGINE_RUN_REAL_LLM_TESTS"
_LIVE_BENCHMARK_ENV = "DT_ENGINE_RUN_TIER7_LIVE_BENCHMARKS"
_REPEAT_COUNT_ENV = "DT_ENGINE_TIER7_REPEAT_COUNT"
_DEFAULT_REPEAT_COUNT = 1
_SUPPORTED_TIER7_BENCHMARK_MODES = (
    "deterministic_replay",
    "live_codex_only",
    "live_codex_primary",
    "stability",
)
_BENCHMARK_TASK_KEYS = (
    "request_build_orchestration",
    "package_redesign_orchestration",
)


@dataclass(frozen=True)
class _RequestPackCase:
    case_id: str
    source_path: str
    request_text: str
    attachments: tuple[str, ...]
    expected_chain_profile: str
    replay_worker_payload: Mapping[str, Any]
    replay_verifier_payload: Mapping[str, Any]


def _coerce_dict(value: Any) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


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
        {"suite": suite, "case_id": case_id, "payload": dict(fingerprint_payload)}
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
        elif role == "stage1_custom_component_writer":
            component_name = str(request.metadata.get("component_name", "")).strip() or "component"
            payload = _replay_component_generation_payload(component_name)
            worker = self._worker_name
        elif role == "stage1_custom_component_verifier":
            payload = {
                "verdict": "PASS",
                "confidence": 0.95,
                "required_fixes": [],
                "strengths": ["component payload grounded"],
                "metadata": {},
            }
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


def _replay_component_generation_payload(component_name: str) -> dict[str, Any]:
    normalized = (
        str(component_name or "component").strip().lower().replace("-", "_") or "component"
    )
    runtime_prefix = f"{normalized}_"
    signal_key = f"{runtime_prefix}signal"
    recent_key = f"{runtime_prefix}recent_blocks"
    source_code = "\n".join(
        [
            "def run(state, *, rng=None, profile=None, **_):",
            "    runtime = state.runtime",
            "    if not isinstance(runtime, dict):",
            "        return state",
            "    config = state.config if isinstance(state.config, dict) else {}",
            "    history = state.block_history if isinstance(state.block_history, list) else []",
            "    interval = config.get('block_interval_sec', 12.0)",
            "    if not isinstance(interval, (int, float)):",
            "        interval = 12.0",
            f"    runtime['{signal_key}'] = float(interval)",
            f"    runtime['{recent_key}'] = float(len(history[-4:])) if history else 0.0",
            "    return state",
        ]
    )
    return {
        "description": f"Deterministic replay component for {normalized}.",
        "source_code": source_code,
        "writes": [signal_key, recent_key],
        "telemetry": [signal_key, recent_key],
        "metadata": {"replay": True},
    }


def _resolve_path(relative_path: str) -> Path:
    return (_repo_root() / relative_path).resolve()


def _request_case_fingerprint(case: _RequestPackCase) -> dict[str, Any]:
    attachment_stats = []
    for raw_path in case.attachments:
        path = Path(raw_path)
        if not path.exists():
            attachment_stats.append({"path": str(path), "missing": True})
            continue
        stat = path.stat()
        attachment_stats.append(
            {
                "path": str(path.resolve()),
                "size": int(stat.st_size),
                "mtime_ns": int(stat.st_mtime_ns),
            }
        )
    return {
        "request_text": case.request_text,
        "attachments": attachment_stats,
        "source_path": case.source_path,
        "expected_chain_profile": case.expected_chain_profile,
        "worker_payload": dict(case.replay_worker_payload),
        "verifier_payload": dict(case.replay_verifier_payload),
    }


def _load_request_pack_cases() -> tuple[_RequestPackCase, ...]:
    repo_root = _repo_root()
    manifest_path = (
        repo_root
        / "experiments"
        / "packs"
        / "request_native_blocksim_components"
        / "manifest.json"
    )
    manifest = _read_json(manifest_path)
    manifest_dir = manifest_path.parent
    blocksim_attachments = tuple(
        str((manifest_dir / Path(raw_path)).resolve())
        for raw_path in manifest.get("attachments", [])
    )
    scenario_1_path = (
        repo_root
        / "experiments"
        / "packs"
        / "phase_e"
        / "scenario_1_execution_replacement.json"
    )
    scenario_5_path = (
        repo_root
        / "experiments"
        / "packs"
        / "phase_e"
        / "scenario_5_custom_scoring.json"
    )
    scenario_6_path = (
        repo_root / "experiments" / "packs" / "phase_e" / "scenario_6_novel_chain.json"
    )
    scenario_1 = _read_json(scenario_1_path)
    scenario_5 = _read_json(scenario_5_path)
    scenario_6 = _read_json(scenario_6_path)
    verifier_payload = {
        "verdict": "PASS",
        "confidence": 0.95,
        "required_fixes": [],
        "strengths": ["grounded"],
    }
    return (
        _RequestPackCase(
            case_id="blocksim_request_native_pack",
            source_path=str(manifest_path.resolve()),
            request_text=str(manifest.get("request", "")).strip(),
            attachments=blocksim_attachments,
            expected_chain_profile="evm-pow",
            replay_worker_payload={
                "summary": "BlockSim-style Ethereum twin with overlay components.",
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
                "assumptions": ["Use BlockSim evidence as the calibration target."],
                "unresolved_gaps": [],
                "evidence_confidence": 0.95,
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
            replay_verifier_payload=verifier_payload,
        ),
        _RequestPackCase(
            case_id="scenario_1_execution_replacement",
            source_path=str(scenario_1_path.resolve()),
            request_text=str(scenario_1.get("request_text", "")).strip(),
            attachments=tuple(),
            expected_chain_profile="evm-pow",
            replay_worker_payload={
                "summary": "EVM PoW twin with execution replacement intent.",
                "chain_profile": "evm-pow",
                "requested_capabilities": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                ],
                "enabled_modules": ["network", "mempool", "consensus", "execution"],
                "parameter_bounds": {"block_size_mb": [1.0, 3.0]},
                "discrete_choices": [],
                "assumptions": [
                    "Execution replacement remains bounded by compiler contracts."
                ],
                "unresolved_gaps": [],
                "evidence_confidence": 0.85,
                "component_intents": tuple(
                    scenario_1.get("component_intents", []) or []
                ),
                "scoring_intent": {
                    "objectives": [
                        {
                            "name": "blocksim_fit_error",
                            "direction": "minimize",
                            "weight": 1.0,
                        }
                    ],
                    "primary_progress_metric": "blocksim_fit_error",
                },
            },
            replay_verifier_payload=verifier_payload,
        ),
        _RequestPackCase(
            case_id="scenario_5_custom_scoring",
            source_path=str(scenario_5_path.resolve()),
            request_text=str(scenario_5.get("request_text", "")).strip(),
            attachments=tuple(),
            expected_chain_profile="evm-pow",
            replay_worker_payload={
                "summary": "Execution replacement with custom scoring.",
                "chain_profile": "evm-pow",
                "requested_capabilities": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                ],
                "enabled_modules": ["network", "mempool", "consensus", "execution"],
                "parameter_bounds": {"network_latency_ms": [50.0, 120.0]},
                "discrete_choices": [],
                "assumptions": ["Custom scoring should normalize before compilation."],
                "unresolved_gaps": [],
                "evidence_confidence": 0.8,
                "component_intents": tuple(
                    scenario_5.get("component_intents", []) or []
                ),
                "scoring_intent": dict(scenario_5.get("scoring_intent", {}) or {}),
            },
            replay_verifier_payload=verifier_payload,
        ),
        _RequestPackCase(
            case_id="scenario_6_novel_chain",
            source_path=str(scenario_6_path.resolve()),
            request_text=str(scenario_6.get("request_text", "")).strip(),
            attachments=tuple(),
            expected_chain_profile="solana",
            replay_worker_payload={
                "summary": "Solana-style high-throughput novel chain.",
                "chain_profile": "solana",
                "requested_capabilities": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                ],
                "enabled_modules": ["network", "mempool", "consensus", "execution"],
                "parameter_bounds": {"base_tx_per_tick": [1000.0, 1000.0]},
                "discrete_choices": [],
                "assumptions": ["Parallel execution semantics stay package-first."],
                "unresolved_gaps": [],
                "evidence_confidence": 0.85,
                "component_intents": tuple(
                    scenario_6.get("component_intents", []) or []
                ),
                "scoring_intent": {
                    "objectives": [
                        {
                            "name": "tx_throughput",
                            "direction": "maximize",
                            "weight": 1.0,
                        }
                    ],
                    "primary_progress_metric": "tx_throughput",
                },
            },
            replay_verifier_payload=verifier_payload,
        ),
    )


def _fixture_missing_results(
    *,
    case_ids: Sequence[str] | None,
    mode: str,
    case_suffix: str = "",
    detail: str,
) -> list[dict[str, Any]]:
    active_case_ids = [
        str(item).strip() for item in case_ids or () if str(item).strip()
    ] or ["benchmark_fixtures"]
    return [
        {
            "benchmark_case_id": f"{case_id}{case_suffix}",
            "benchmark_mode": mode,
            "pipeline_surface": "command",
            "status": "skipped",
            "skip_reason": "benchmark_fixtures_unavailable",
            "runtime_status": "fixtures_unavailable",
            "verification_outcome": "not_run",
            "detail": detail,
        }
        for case_id in active_case_ids
    ]


def _request_envelope(case: _RequestPackCase) -> RequestEnvelope:
    return RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=f"tier7::{case.case_id}",
        revision=1,
        request_text=case.request_text,
        input_mode="request_native",
        attachments=tuple(),
        metadata={"benchmark_case_id": case.case_id, "pipeline_surface": "command"},
    )


def _evidence_pack(case: _RequestPackCase) -> EvidencePack:
    return EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=f"tier7::{case.case_id}",
        revision=1,
        extracted_items=(
            {"kind": "request_text", "text_excerpt": case.request_text[:240]},
            *(
                {
                    "kind": "attachment",
                    "path": str(path),
                    "text_excerpt": Path(path).name,
                }
                for path in case.attachments
            ),
        ),
        warnings=tuple(),
        unresolved_gaps=tuple(),
        metadata={"benchmark_case_id": case.case_id},
    )


def _build_deterministic_request_native_package(
    case: _RequestPackCase,
) -> SkeletonPackage:
    evidence_pack = _evidence_pack(case)
    replay = _ReplayWorker(
        worker_payload=case.replay_worker_payload,
        verifier_payload=case.replay_verifier_payload,
    )
    problem_formulation, evaluation_contract, design_brief = author_problem_formulation(
        request_text=case.request_text,
        evidence_pack=evidence_pack,
        worker_client=replay,
        worker_name="codex",
        bundle_paths=(),
        bundle_manifest_path=None,
        lineage_id=f"tier7::{case.case_id}",
        revision=1,
        verifier_client=replay,
        verifier_name="codex",
        verifier_bundle_paths=(),
        verifier_bundle_manifest_path=None,
        strict_verification=True,
        benchmark_metadata={
            "benchmark_case_id": case.case_id,
            "benchmark_mode": "deterministic_replay",
            "pipeline_surface": "command",
        },
    )
    skeleton_contract = skeleton_contract_from_design_brief(design_brief)
    return authored_package_from_request_intake(
        request_envelope=_request_envelope(case),
        evidence_pack=evidence_pack,
        design_brief=design_brief,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        skeleton_contract=skeleton_contract,
        custom_components=tuple(),
        requirements={
            "request_native": True,
            "agent_mode": "required",
            "orchestrator_worker": "codex",
            "verifier_worker": "codex",
        },
    )


def _seed_reduced_structure_package(package: SkeletonPackage) -> SkeletonPackage:
    guidance_payload: dict[str, Any] = {}
    if package.evidence_pack is not None:
        for item in package.evidence_pack.extracted_items:
            if not isinstance(item, Mapping):
                continue
            if str(item.get("kind", "")).strip().lower() != "json":
                continue
            payload = item.get("payload")
            if not isinstance(payload, Mapping):
                continue
            if payload.get("reference_family") or payload.get(
                "canonical_parameter_bounds"
            ):
                guidance_payload = dict(payload)
                break

    normalized_family = str(
        guidance_payload.get("reference_family")
        or package.metadata.get("reference_family", "")
        or package.metadata.get("anchor_family", "")
        or package.design_brief.chain_profile
    ).strip().replace("-", "_")
    full_modules = [
        str(item).strip()
        for item in (
            guidance_payload.get("enabled_modules")
            or package.skeleton_contract.get("enabled_modules", [])
            or []
        )
        if str(item).strip()
    ]
    reduced_modules = [
        item for item in full_modules if item not in {"state", "telemetry"}
    ]
    skeleton_payload = dict(package.skeleton_contract)
    if normalized_family:
        skeleton_payload["chain_profile"] = normalized_family
    if reduced_modules:
        skeleton_payload["enabled_modules"] = reduced_modules
    canonical_bounds = guidance_payload.get("canonical_parameter_bounds")
    if isinstance(canonical_bounds, Mapping) and canonical_bounds:
        skeleton_payload["parameter_bounds"] = {
            str(key): [float(value[0]), float(value[1])]
            for key, value in canonical_bounds.items()
            if isinstance(value, Sequence)
            and not isinstance(value, (str, bytes))
            and len(value) >= 2
        }
    canonical_choices = guidance_payload.get("canonical_discrete_choices")
    if isinstance(canonical_choices, Sequence) and not isinstance(
        canonical_choices, (str, bytes)
    ):
        normalized_choices: list[dict[str, Any]] = []
        for item in canonical_choices:
            if not isinstance(item, Mapping):
                continue
            choice = dict(item)
            parameter = str(choice.get("parameter", "")).strip()
            if parameter and not str(choice.get("config_key", "")).strip():
                choice["config_key"] = parameter
            normalized_choices.append(choice)
        if normalized_choices:
            skeleton_payload["discrete_choices"] = normalized_choices
    suggested_objectives = guidance_payload.get("suggested_objectives")
    if isinstance(suggested_objectives, Sequence) and not isinstance(
        suggested_objectives, (str, bytes)
    ):
        skeleton_payload["objectives"] = {
            str(item.get("name", "")).strip(): float(item.get("weight", 1.0) or 1.0)
            for item in suggested_objectives
            if isinstance(item, Mapping) and str(item.get("name", "")).strip()
        } or skeleton_payload.get("objectives", {})
    skeleton_payload.setdefault("metadata", {})
    if isinstance(skeleton_payload["metadata"], Mapping):
        skeleton_payload["metadata"] = {
            **dict(skeleton_payload["metadata"]),
            "reference_family": normalized_family,
            "anchor_family": normalized_family,
        }

    package_payload = package.to_dict()
    design_brief_payload = dict(package_payload.get("design_brief", {}) or {})
    if normalized_family:
        design_brief_payload["chain_profile"] = normalized_family
    if full_modules:
        design_brief_payload["enabled_modules"] = list(full_modules)
    if isinstance(canonical_bounds, Mapping) and canonical_bounds:
        design_brief_payload["parameter_bounds"] = {
            str(key): [float(value[0]), float(value[1])]
            for key, value in canonical_bounds.items()
            if isinstance(value, Sequence)
            and not isinstance(value, (str, bytes))
            and len(value) >= 2
        }
    if "discrete_choices" in skeleton_payload:
        design_brief_payload["discrete_choices"] = list(
            skeleton_payload.get("discrete_choices", [])
        )
    if "objectives" in skeleton_payload:
        design_brief_payload["objectives"] = dict(skeleton_payload.get("objectives", {}))
    design_brief_payload.setdefault("metadata", {})
    if isinstance(design_brief_payload["metadata"], Mapping):
        design_brief_payload["metadata"] = {
            **dict(design_brief_payload["metadata"]),
            "reference_family": normalized_family,
            "anchor_family": normalized_family,
        }
    package_payload["design_brief"] = design_brief_payload
    package_payload["metadata"] = {
        **dict(package_payload.get("metadata", {}) or {}),
        "reference_family": normalized_family,
        "anchor_family": normalized_family,
    }
    canonical_package = SkeletonPackage.from_dict(package_payload)
    skeleton_contract = SkeletonContract.from_dict(skeleton_payload)
    return revise_skeleton_package(
        canonical_package,
        skeleton_contract=skeleton_contract,
        iteration_index=0,
        redesign_artifact={
            "reason": "benchmark_seed",
            "input_skeleton_id": str(
                canonical_package.skeleton_contract.get("skeleton_id", "")
            ).strip(),
            "output_skeleton_id": str(
                skeleton_payload.get(
                    "skeleton_id", canonical_package.skeleton_contract.get("skeleton_id", "")
                )
            ).strip()
            or str(canonical_package.skeleton_contract.get("skeleton_id", "")).strip(),
        },
        feedback={"primary_progress_metric": "blocksim_fit_error"},
    )


def _deterministic_request_pack_case(case: _RequestPackCase) -> dict[str, Any]:
    package = _build_deterministic_request_native_package(case)
    compiled = compile_skeleton_package(package).compiled_package
    gate_report = build_evaluation_gate_report(
        evaluation_contract=package.evaluation_contract,
        problem_formulation=package.problem_formulation,
        stage="tier7_benchmark",
        source="deterministic_replay",
        raw_payload=dict(case.replay_worker_payload),
    )
    return {
        "benchmark_case_id": case.case_id,
        "benchmark_mode": "deterministic_replay",
        "pipeline_surface": "command",
        "status": "ok",
        "skip_reason": "",
        "runtime_status": "not_run",
        "verification_outcome": str(
            package.metadata.get("verification_outcome", "not_run")
        ),
        "chain_profile": package.design_brief.chain_profile,
        "enabled_modules": list(package.design_brief.enabled_modules),
        "objective_ids": list(package.evaluation_contract.objective_ids),
        "primary_progress_metric": package.evaluation_contract.primary_progress_metric,
        "normalization_warnings": list(
            package.evaluation_contract.normalization_warnings
        ),
        "normalization_asset_hits": [
            dict(item)
            for item in package.evaluation_contract.metadata.get(
                "normalization_asset_hits", []
            )
            or []
            if isinstance(item, Mapping)
        ],
        "problem_formulation_hash": package.problem_formulation.to_dict().get(
            "content_hash", ""
        ),
        "evaluation_contract_hash": package.evaluation_contract.to_dict().get(
            "content_hash", ""
        ),
        "compiled_package_hash": compiled.to_dict().get("content_hash", ""),
        "evaluation_gate_status": str(gate_report.get("status", "")),
    }


def _load_tier6_baseline() -> dict[str, Any]:
    reports_root = _repo_root() / "experiments" / "reports"
    candidates = sorted(
        reports_root.glob("tier6_quality_*/tier6_quality_report.json"),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )
    if not candidates:
        return {}
    return _read_json(candidates[0])


def _bundle_snapshot(
    task_kind: str, *, include_unknown_fallback: bool = False
) -> dict[str, Any]:
    dt_workers = import_module("dt_workers")
    bundle_paths = tuple(
        str(value) for _, value in sorted(dt_workers.default_bundle_paths().items())
    )
    skills_root = Path(dt_workers.default_bundle_paths()["skills"])
    full_skill_count = len([path for path in skills_root.iterdir() if path.is_dir()])
    with tempfile.TemporaryDirectory(prefix="tier7-bundle-") as runtime_root:
        delivery = dt_workers.prepare_task_bundle_delivery(
            bundle_paths=bundle_paths,
            bundle_manifest_path=None,
            task_kind=(
                task_kind if not include_unknown_fallback else "unknown_task_kind"
            ),
            runtime_root=runtime_root,
            metadata={
                "benchmark_case_id": task_kind,
                "benchmark_mode": "deterministic_replay",
                "pipeline_surface": "command",
            },
        )
        audit_payload = (
            _read_json(Path(delivery.bundle_audit_path))
            if delivery.bundle_audit_path
            else {}
        )
    return {
        "task_kind": task_kind,
        "skill_delivery_mode": delivery.skill_delivery_mode,
        "included_skills": list(delivery.included_skills),
        "included_skill_count": len(delivery.included_skills),
        "full_skill_count": full_skill_count,
        "excluded_skill_count": max(
            0, full_skill_count - len(delivery.included_skills)
        ),
        "file_count": int(audit_payload.get("file_count", 0) or 0),
        "estimated_text_footprint_bytes": int(
            audit_payload.get("estimated_text_footprint_bytes", 0) or 0
        ),
        "warnings": list(delivery.warnings),
    }


def _bundle_policy_tuning_report(*, output_dir: Path) -> dict[str, Any]:
    baseline = _load_tier6_baseline()
    baseline_map = {
        str(item.get("task_kind", "")).strip(): dict(item)
        for item in baseline.get("bundle_context_comparison", []) or []
        if str(item.get("task_kind", "")).strip()
    }
    current = [_bundle_snapshot(task_kind) for task_kind in _BENCHMARK_TASK_KEYS]
    fallback = [
        _bundle_snapshot(task_kind, include_unknown_fallback=True)
        for task_kind in _BENCHMARK_TASK_KEYS
    ]
    fallback_map = {item["task_kind"]: item for item in fallback}
    cases = []
    for record in current:
        task_kind = str(record["task_kind"])
        baseline_record = baseline_map.get(task_kind, {})
        fallback_record = fallback_map.get(task_kind, {})
        cases.append(
            {
                **record,
                "tier6_baseline_included_skill_count": int(
                    baseline_record.get(
                        "included_skill_count", record["included_skill_count"]
                    )
                ),
                "tier6_baseline_estimated_text_footprint_bytes": int(
                    baseline_record.get(
                        "estimated_text_footprint_bytes",
                        record["estimated_text_footprint_bytes"],
                    )
                ),
                "full_bundle_fallback_skill_count": int(
                    fallback_record.get("full_skill_count", record["full_skill_count"])
                ),
                "full_bundle_fallback_file_count": int(
                    fallback_record.get("file_count", 0)
                ),
                "skill_count_delta_vs_tier6": int(record["included_skill_count"])
                - int(
                    baseline_record.get(
                        "included_skill_count", record["included_skill_count"]
                    )
                ),
            }
        )
    report = {
        "artifact_kind": "bundle_policy_tuning_report",
        "schema_version": ARTIFACT_SCHEMA_V1,
        "benchmark_mode": "deterministic_replay",
        "cases": cases,
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(output_dir / "bundle_policy_tuning_report.json", report)
    return report


def _blocksim_request_inputs() -> dict[str, Any]:
    manifest_path = _resolve_path(
        "experiments/packs/request_native_blocksim_components/manifest.json"
    )
    manifest = _read_json(manifest_path)
    manifest_dir = manifest_path.parent
    resolved = [
        str((manifest_dir / Path(raw_path)).resolve())
        for raw_path in manifest.get("attachments", [])
    ]
    return {
        "manifest_path": str(manifest_path.resolve()),
        "request_text": str(manifest.get("request", "")).strip(),
        "attachments": tuple(resolved),
    }


def _parity_slice() -> list[dict[str, Any]]:
    inputs = _blocksim_request_inputs()
    replay = _ReplayWorker(
        worker_payload={
            "summary": "BlockSim-style Ethereum twin with overlay components.",
            "chain_profile": "evm-pow",
            "requested_capabilities": ["network", "mempool", "consensus", "execution"],
            "enabled_modules": ["network", "mempool", "consensus", "execution"],
            "parameter_bounds": {"block.block_size_mb": [0.5, 2.0]},
            "discrete_choices": [],
            "assumptions": ["Use BlockSim evidence as the calibration target."],
            "unresolved_gaps": [],
            "evidence_confidence": 0.95,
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
    )
    replay_runtime = SimpleNamespace(
        worker_name="codex",
        client=replay,
        bundle_paths=tuple(),
        bundle_manifest_path=None,
    )
    request_inputs = RequestBuildInputs(
        request_text=str(inputs["request_text"]),
        attachments=tuple(str(item) for item in inputs["attachments"]),
        manifest_path=str(inputs["manifest_path"]),
    )
    pipeline = run_request_native_stage1_pipeline(
        request_text=request_inputs.request_text,
        attachments=request_inputs.attachments,
        manifest_path=request_inputs.manifest_path,
        worker_runtime=replay_runtime,
        verifier_runtime=replay_runtime,
        requirements={"request_native": True, "agent_mode": "required"},
        benchmark_metadata={
            "benchmark_case_id": "blocksim_request_native_pack",
            "benchmark_mode": "deterministic_replay",
            "pipeline_surface": "parity",
        },
    )
    experiment_result = run_build_pipeline(
        request_inputs,
        max_iterations=1,
        seed=7,
        worker_runtime=replay_runtime,
        verifier_runtime=replay_runtime,
    )
    pipeline_stage2 = run_stage2_package_pipeline(
        authored_package=pipeline.authored_package,
        compiled_package=pipeline.compiled_artifacts.compiled_package,
        baseline_kpis=dict(pipeline.compiled_artifacts.compiled_package.baseline_kpis),
        max_iterations=1,
        seed=7,
    )
    experiment_final_package_payload = dict(
        experiment_result.stage2_records[-1].package_revision_output.get(
            "output_package", {}
        )
        or {}
    )
    experiment_final_package = SkeletonPackage.from_dict(
        experiment_final_package_payload
    )
    experiment_final_compiled = compile_skeleton_package(
        experiment_final_package
    ).compiled_package
    return [
        {
            "benchmark_case_id": "blocksim_request_native_stage1",
            "benchmark_mode": "deterministic_replay",
            "pipeline_surface": "parity",
            "status": "ok",
            "skip_reason": "",
            "chain_profile_command": pipeline.authored_package.design_brief.chain_profile,
            "chain_profile_experiment_runner": experiment_result.stage1.skeleton_contract.chain_profile,
            "objective_ids_command": list(
                pipeline.authored_package.evaluation_contract.objective_ids
            ),
            "objective_ids_experiment_runner": sorted(
                str(key)
                for key in experiment_result.stage1.skeleton_contract.objectives.keys()
            ),
            "primary_progress_metric_command": pipeline.authored_package.evaluation_contract.primary_progress_metric,
            "primary_progress_metric_experiment_runner": str(
                experiment_result.stage2_summary.get("primary_progress_metric", "")
            ),
        },
        {
            "benchmark_case_id": "blocksim_request_native_stage2",
            "benchmark_mode": "deterministic_replay",
            "pipeline_surface": "parity",
            "status": "ok",
            "skip_reason": "",
            "package_revision_command": int(pipeline_stage2.final_package.revision),
            "package_revision_experiment_runner": int(
                experiment_final_package.revision
            ),
            "compiled_package_hash_command": pipeline_stage2.final_compiled_package.to_dict().get(
                "content_hash",
                "",
            ),
            "compiled_package_hash_experiment_runner": experiment_final_compiled.to_dict().get(
                "content_hash",
                "",
            ),
        },
    ]


def _deterministic_redesign_case(case: _RequestPackCase) -> dict[str, Any]:
    package = _seed_reduced_structure_package(
        _build_deterministic_request_native_package(case)
    )
    compiled = compile_skeleton_package(package).compiled_package
    pipeline = run_stage2_package_pipeline(
        authored_package=package,
        compiled_package=compiled,
        baseline_kpis=dict(compiled.baseline_kpis),
        max_iterations=2,
        seed=7,
        extra_requirements={
            "enable_structural_feedback_loop": True,
            "force_structural_redesign": True,
            "max_structural_redesigns": 1,
        },
    )
    final_package = pipeline.final_package
    redesign_journal = [
        dict(record.redesign_output)
        for record in pipeline.records
        if dict(record.redesign_output)
    ]
    return {
        "benchmark_case_id": f"{case.case_id}_redesign",
        "benchmark_mode": "deterministic_replay",
        "pipeline_surface": "command",
        "status": "ok",
        "skip_reason": "",
        "runtime_status": "not_run",
        "verification_outcome": str(
            package.metadata.get("verification_outcome", "not_run")
        ),
        "initial_revision": int(package.revision),
        "final_revision": int(final_package.revision),
        "redesign_intent_hash": str(
            final_package.metadata.get("redesign_intent_hash", "")
        ),
        "package_revision_contract_hash": str(
            final_package.metadata.get("package_revision_contract_hash", "")
        ),
        "redesign_events": int(pipeline.summary.get("redesign_events", 0)),
        "redesign_attempts": int(pipeline.summary.get("redesign_attempts", 0)),
        "redesign_journal": redesign_journal,
        "bounded_revision": bool(
            final_package.metadata.get("redesign_intent_hash")
            and final_package.metadata.get("package_revision_contract_hash")
        ),
    }


def _runtime_status(worker: str) -> tuple[str, WorkerRuntime | None, str]:
    gate_reason, gate_detail = _gate_status(require_benchmark_gate=True)
    if gate_reason:
        return gate_reason, None, gate_detail
    preflight = run_preflight(worker=worker, require_worker=True)
    if not bool(preflight.get("ok", False)):
        runtime_status = str(
            dict(preflight.get("worker", {}) or {}).get(
                "runtime_status", "runtime_unavailable"
            )
        )
        return (
            runtime_status or "runtime_unavailable",
            None,
            ";".join(str(item) for item in preflight.get("failures", [])),
        )
    try:
        return "", create_worker_runtime(worker), ""
    except Exception as exc:  # pragma: no cover - environment-dependent
        return "runtime_unavailable", None, str(exc)


def _error_skip_reason(exc: Exception) -> str:
    message = str(exc).lower()
    if "worker_executable_not_found" in message or "not found" in message:
        return "missing_binary"
    if any(token in message for token in ("auth", "api key", "unauthorized", "login")):
        return "missing_auth"
    if any(
        token in message
        for token in ("quota_exceeded", "quota exceeded", "billing details")
    ):
        return "quota_exceeded"
    return ""


def _verification_outcome_from_error(exc: Exception) -> str:
    message = str(exc).lower()
    if "stage0_verifier_rejected:" in message:
        return "rejected"
    if any(
        token in message
        for token in (
            "stage0_verifier_failed:",
            "request_native_requires_verifier_worker",
            "stage0_verifier_invalid_json",
        )
    ):
        return "worker_failed"
    return "not_run"


def _master_live_gate_enabled() -> bool:
    value = os.getenv(_MASTER_LIVE_ENV, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _live_gate_enabled() -> bool:
    value = os.getenv(_LIVE_BENCHMARK_ENV, "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _gate_status(*, require_benchmark_gate: bool) -> tuple[str, str]:
    if not _master_live_gate_enabled():
        return (
            "live_gate_disabled",
            f"set {_MASTER_LIVE_ENV}=1 to run live LLM benchmarks",
        )
    if require_benchmark_gate and not _live_gate_enabled():
        return (
            "live_gate_disabled",
            f"set {_LIVE_BENCHMARK_ENV}=1 to run Tier 7 live benchmarks",
        )
    return "", ""


def _repeat_count(mode: str, explicit_repeat_count: int | None = None) -> int:
    if explicit_repeat_count is not None:
        return max(1, int(explicit_repeat_count))
    env_value = os.getenv(_REPEAT_COUNT_ENV, "").strip()
    if env_value:
        try:
            return max(1, int(env_value))
        except ValueError:
            pass
    return 3 if mode == "stability" else _DEFAULT_REPEAT_COUNT


def _stability_case_key(record: Mapping[str, Any]) -> str:
    case_id = str(record.get("benchmark_case_id", "")).strip()
    operation = str(record.get("operation", "")).strip()
    return f"{case_id}::{operation}" if operation else case_id


def _stability_summary(results: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for record in results:
        grouped.setdefault(_stability_case_key(record), []).append(record)
    summary: list[dict[str, Any]] = []
    for key in sorted(grouped):
        items = grouped[key]
        statuses = [str(item.get("status", "")).strip() for item in items]
        success_count = sum(1 for status in statuses if status == "ok")
        failure_count = sum(1 for status in statuses if status == "error")
        skip_count = sum(1 for status in statuses if status == "skipped")
        summary.append(
            {
                "case_key": key,
                "benchmark_case_id": str(items[0].get("benchmark_case_id", "")).strip(),
                "operation": str(items[0].get("operation", "")).strip(),
                "success_count": success_count,
                "failure_count": failure_count,
                "skip_count": skip_count,
                "repeat_count": len(items),
                "flake_detected": len(set(statuses)) > 1
                and (success_count + failure_count) > 0,
            }
        )
    return summary


def _live_codex_only_case(
    case: _RequestPackCase, *, benchmark_mode: str, output_dir: Path
) -> dict[str, Any]:
    skip_reason, runtime, detail = _runtime_status("codex")
    if runtime is None:
        return {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "skipped",
            "skip_reason": skip_reason,
            "runtime_status": skip_reason,
            "verification_outcome": "not_run",
            "detail": detail,
        }
    try:
        intake = run_request_intake(
            request_text=case.request_text,
            attachments=case.attachments,
            worker_client=runtime.client,
            worker_name=runtime.worker_name,
            bundle_paths=runtime.bundle_paths,
            bundle_manifest_path=runtime.bundle_manifest_path,
            verifier_client=runtime.client,
            verifier_name=runtime.worker_name,
            verifier_bundle_paths=runtime.bundle_paths,
            verifier_bundle_manifest_path=runtime.bundle_manifest_path,
            strict_verification=True,
            benchmark_metadata={
                "benchmark_case_id": case.case_id,
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
            },
        )
        audit = write_worker_audit_artifacts(
            out_dir=output_dir / case.case_id, runtimes=(runtime,)
        )
        return {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "ok",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": str(
                intake.design_brief.metadata.get("verification_outcome", "pass")
            ),
            "chain_profile": intake.problem_formulation.chain_profile,
            "objective_ids": list(intake.evaluation_contract.objective_ids),
            "primary_progress_metric": intake.evaluation_contract.primary_progress_metric,
            "normalization_asset_hits": [
                dict(item)
                for item in intake.evaluation_contract.metadata.get(
                    "normalization_asset_hits", []
                )
                or []
                if isinstance(item, Mapping)
            ],
            "worker_audit": audit,
        }
    except Exception as exc:  # pragma: no cover - environment-dependent
        skip_reason = _error_skip_reason(exc)
        if skip_reason:
            return {
                "benchmark_case_id": case.case_id,
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
                "status": "skipped",
                "skip_reason": skip_reason,
                "runtime_status": (
                    "ready" if skip_reason == "quota_exceeded" else skip_reason
                ),
                "verification_outcome": _verification_outcome_from_error(exc),
                "detail": str(exc),
                "failure_kind": exc.__class__.__name__,
            }
        return {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "error",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": _verification_outcome_from_error(exc),
            "detail": str(exc),
            "failure_kind": exc.__class__.__name__,
        }


def _live_codex_primary_stage1_case(
    case: _RequestPackCase,
    *,
    benchmark_mode: str,
    operation: str,
    output_dir: Path,
) -> dict[str, Any]:
    codex_reason, codex_runtime, codex_detail = _runtime_status("codex")
    if codex_runtime is None:
        return {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "operation": operation,
            "status": "skipped",
            "skip_reason": codex_reason,
            "runtime_status": codex_reason,
            "verification_outcome": "not_run",
            "detail": codex_detail,
        }
    try:
        stage1 = run_request_native_stage1_pipeline(
            request_text=case.request_text,
            attachments=case.attachments,
            manifest_path=case.source_path,
            worker_runtime=codex_runtime,
            verifier_runtime=None,
            requirements={"request_native": True, "agent_mode": "required"},
            benchmark_metadata={
                "benchmark_case_id": case.case_id,
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
            },
        )
        result: dict[str, Any] = {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "operation": operation,
            "status": "ok",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": str(
                stage1.authored_package.metadata.get("verification_outcome", "pass")
            ),
            "chain_profile": stage1.authored_package.design_brief.chain_profile,
            "objective_ids": list(
                stage1.authored_package.evaluation_contract.objective_ids
            ),
            "primary_progress_metric": stage1.authored_package.evaluation_contract.primary_progress_metric,
        }
        if operation == "build":
            stage2 = run_stage2_package_pipeline(
                authored_package=stage1.authored_package,
                compiled_package=stage1.compiled_artifacts.compiled_package,
                baseline_kpis=dict(
                    stage1.compiled_artifacts.compiled_package.baseline_kpis
                ),
                max_iterations=1,
                seed=7,
            )
            result["final_package_revision"] = int(stage2.final_package.revision)
            result[
                "compiled_package_hash"
            ] = stage2.final_compiled_package.to_dict().get(
                "content_hash",
                "",
            )
        audit = write_worker_audit_artifacts(
            out_dir=output_dir / f"{case.case_id}_{operation}",
            runtimes=(codex_runtime,),
        )
        result["worker_audit"] = audit
        return result
    except Exception as exc:  # pragma: no cover - environment-dependent
        skip_reason = _error_skip_reason(exc)
        if skip_reason:
            return {
                "benchmark_case_id": case.case_id,
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
                "operation": operation,
                "status": "skipped",
                "skip_reason": skip_reason,
                "runtime_status": (
                    "ready" if skip_reason == "quota_exceeded" else skip_reason
                ),
                "verification_outcome": _verification_outcome_from_error(exc),
                "detail": str(exc),
                "failure_kind": exc.__class__.__name__,
            }
        return {
            "benchmark_case_id": case.case_id,
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "operation": operation,
            "status": "error",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": _verification_outcome_from_error(exc),
            "detail": str(exc),
            "failure_kind": exc.__class__.__name__,
        }


def _live_codex_primary_redesign_case(
    case: _RequestPackCase,
    *,
    benchmark_mode: str,
    output_dir: Path,
) -> dict[str, Any]:
    codex_reason, codex_runtime, codex_detail = _runtime_status("codex")
    if codex_runtime is None:
        return {
            "benchmark_case_id": f"{case.case_id}_redesign",
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "skipped",
            "skip_reason": codex_reason,
            "runtime_status": codex_reason,
            "verification_outcome": "not_run",
            "detail": codex_detail,
        }
    try:
        stage1 = run_request_native_stage1_pipeline(
            request_text=case.request_text,
            attachments=case.attachments,
            manifest_path=case.source_path,
            worker_runtime=codex_runtime,
            verifier_runtime=None,
            requirements={"request_native": True, "agent_mode": "required"},
            benchmark_metadata={
                "benchmark_case_id": f"{case.case_id}_redesign",
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
            },
        )
        seeded_package = _seed_reduced_structure_package(stage1.authored_package)
        seeded_compiled = compile_skeleton_package(seeded_package).compiled_package
        stage2 = run_stage2_package_pipeline(
            authored_package=seeded_package,
            compiled_package=seeded_compiled,
            baseline_kpis=dict(
                seeded_compiled.baseline_kpis
            ),
            max_iterations=2,
            seed=13,
            redesign_worker=codex_runtime.client,
            redesign_context={
                "stage2_redesign_worker": codex_runtime.worker_name,
                "stage2_redesign_safety_worker": codex_runtime.worker_name,
                "stage2_redesign_safety_worker_client": codex_runtime.client,
                "worker_name": codex_runtime.worker_name,
                "bundle_paths": codex_runtime.bundle_paths,
                "bundle_manifest_path": codex_runtime.bundle_manifest_path,
                "worker_cwd": getattr(codex_runtime, "runtime_root", None),
                "verifier_client": codex_runtime.client,
                "verifier_name": codex_runtime.worker_name,
                "verifier_bundle_paths": codex_runtime.bundle_paths,
                "verifier_bundle_manifest_path": codex_runtime.bundle_manifest_path,
                "verifier_cwd": getattr(codex_runtime, "runtime_root", None),
                "benchmark_metadata": {
                    "benchmark_case_id": f"{case.case_id}_redesign",
                    "benchmark_mode": benchmark_mode,
                    "pipeline_surface": "command",
                },
            },
            extra_requirements={
                "enable_structural_feedback_loop": True,
                "force_structural_redesign": True,
                "structural_feedback_use_llm": True,
                "structural_feedback_require_real_llm": True,
                "max_structural_redesigns": 1,
                "chain_profile": str(case.expected_chain_profile).replace("-", "_"),
            },
        )
        audit = write_worker_audit_artifacts(
            out_dir=output_dir / f"{case.case_id}_redesign",
            runtimes=(codex_runtime,),
        )
        final_package = stage2.final_package
        redesign_journal = [
            dict(record.redesign_output)
            for record in stage2.records
            if dict(record.redesign_output)
        ]
        package_journal = [
            dict(record.package_revision_output)
            for record in stage2.records
            if dict(record.package_revision_output)
        ]
        return {
            "benchmark_case_id": f"{case.case_id}_redesign",
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "ok",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": str(
                seeded_package.metadata.get("verification_outcome", "pass")
            ),
            "initial_revision": int(seeded_package.revision),
            "final_revision": int(final_package.revision),
            "redesign_intent_hash": str(
                final_package.metadata.get("redesign_intent_hash", "")
            ),
            "package_revision_contract_hash": str(
                final_package.metadata.get("package_revision_contract_hash", "")
            ),
            "redesign_events": int(stage2.summary.get("redesign_events", 0)),
            "redesign_attempts": int(stage2.summary.get("redesign_attempts", 0)),
            "redesign_journal": redesign_journal,
            "package_journal": package_journal,
            "worker_audit": audit,
        }
    except Exception as exc:  # pragma: no cover - environment-dependent
        skip_reason = _error_skip_reason(exc)
        if skip_reason:
            return {
                "benchmark_case_id": f"{case.case_id}_redesign",
                "benchmark_mode": benchmark_mode,
                "pipeline_surface": "command",
                "status": "skipped",
                "skip_reason": skip_reason,
                "runtime_status": (
                    "ready" if skip_reason == "quota_exceeded" else skip_reason
                ),
                "verification_outcome": _verification_outcome_from_error(exc),
                "detail": str(exc),
                "failure_kind": exc.__class__.__name__,
            }
        return {
            "benchmark_case_id": f"{case.case_id}_redesign",
            "benchmark_mode": benchmark_mode,
            "pipeline_surface": "command",
            "status": "error",
            "skip_reason": "",
            "runtime_status": "ready",
            "verification_outcome": _verification_outcome_from_error(exc),
            "detail": str(exc),
            "failure_kind": exc.__class__.__name__,
        }


def _request_pack_benchmark_report(
    *,
    output_dir: Path,
    mode: str,
    repeat_count: int,
    case_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    try:
        cases = _load_request_pack_cases()
    except FileNotFoundError as exc:
        results = _fixture_missing_results(
            case_ids=case_ids,
            mode=mode,
            detail=str(exc),
        )
        report = {
            "artifact_kind": "request_pack_benchmark_report",
            "schema_version": ARTIFACT_SCHEMA_V1,
            "benchmark_mode": mode,
            "repeat_count": int(repeat_count),
            "case_count": len(results),
            "success_count": 0,
            "skip_count": len(results),
            "failure_count": 0,
            "cases": results,
            "stability_summary": _stability_summary(results),
            "flake_count": 0,
        }
        report["content_hash"] = stable_content_hash(report)
        _write_json(output_dir / "request_pack_benchmark_report.json", report)
        return report
    active_case_ids = {
        str(item).strip() for item in case_ids or () if str(item).strip()
    }
    if active_case_ids:
        cases = tuple(case for case in cases if case.case_id in active_case_ids)
    cache_root = output_dir / ".cache"
    results: list[dict[str, Any]] = []
    deterministic_mode = mode == "deterministic_replay"
    if deterministic_mode:
        for case in cases:
            results.append(
                _load_or_compute(
                    cache_root=cache_root,
                    suite="tier7_request_pack",
                    case_id=case.case_id,
                    fingerprint_payload=_request_case_fingerprint(case),
                    compute=lambda case=case: _deterministic_request_pack_case(case),
                )
            )
    elif mode in {"live_codex_only", "live_codex_primary", "stability"}:
        gate_reason, gate_detail = _gate_status(require_benchmark_gate=True)
        if gate_reason:
            results = [
                {
                    "benchmark_case_id": case.case_id,
                    "benchmark_mode": mode,
                    "pipeline_surface": "command",
                    "status": "skipped",
                    "skip_reason": gate_reason,
                    "detail": gate_detail,
                }
                for case in cases
            ]
        else:
            for repeat_index in range(repeat_count):
                for case in cases:
                    if mode == "live_codex_only":
                        result = _live_codex_only_case(
                            case,
                            benchmark_mode=mode,
                            output_dir=output_dir / f"repeat_{repeat_index + 1}",
                        )
                        result["repeat_index"] = repeat_index + 1
                        results.append(result)
                        continue
                    if mode in {"live_codex_primary", "stability"}:
                        if case.case_id not in {
                            "blocksim_request_native_pack",
                            "scenario_5_custom_scoring",
                            "scenario_6_novel_chain",
                        }:
                            continue
                        for operation in ("skeleton", "build"):
                            result = _live_codex_primary_stage1_case(
                                case,
                                benchmark_mode=mode,
                                operation=operation,
                                output_dir=output_dir / f"repeat_{repeat_index + 1}",
                            )
                            result["repeat_index"] = repeat_index + 1
                            results.append(result)
                        continue
    report = {
        "artifact_kind": "request_pack_benchmark_report",
        "schema_version": ARTIFACT_SCHEMA_V1,
        "benchmark_mode": mode,
        "repeat_count": int(repeat_count),
        "case_count": len(results),
        "success_count": sum(1 for item in results if item.get("status") == "ok"),
        "skip_count": sum(1 for item in results if item.get("status") == "skipped"),
        "failure_count": sum(1 for item in results if item.get("status") == "error"),
        "cases": results,
        "parity_cases": _parity_slice() if deterministic_mode else [],
        "stability_summary": _stability_summary(results),
        "flake_count": sum(
            1
            for item in _stability_summary(results)
            if bool(item.get("flake_detected", False))
        ),
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(output_dir / "request_pack_benchmark_report.json", report)
    return report


def _live_redesign_benchmark_report(
    *,
    output_dir: Path,
    mode: str,
    repeat_count: int,
    case_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    try:
        cases = _load_request_pack_cases()
    except FileNotFoundError as exc:
        results = _fixture_missing_results(
            case_ids=case_ids,
            mode=mode,
            case_suffix="_redesign",
            detail=str(exc),
        )
        report = {
            "artifact_kind": "live_redesign_benchmark_report",
            "schema_version": ARTIFACT_SCHEMA_V1,
            "benchmark_mode": mode,
            "repeat_count": int(repeat_count),
            "case_count": len(results),
            "success_count": 0,
            "skip_count": len(results),
            "failure_count": 0,
            "cases": results,
            "stability_summary": _stability_summary(results),
            "flake_count": 0,
        }
        report["content_hash"] = stable_content_hash(report)
        _write_json(output_dir / "live_redesign_benchmark_report.json", report)
        return report
    active_case_ids = {
        str(item).strip() for item in case_ids or () if str(item).strip()
    }
    redesign_cases = [
        case
        for case in cases
        if case.case_id in {"blocksim_request_native_pack", "scenario_6_novel_chain"}
        and (not active_case_ids or case.case_id in active_case_ids)
    ]
    cache_root = output_dir / ".cache"
    results: list[dict[str, Any]] = []
    if mode == "deterministic_replay":
        for case in redesign_cases:
            results.append(
                _load_or_compute(
                    cache_root=cache_root,
                    suite="tier7_redesign",
                    case_id=f"{case.case_id}_redesign",
                    fingerprint_payload=_request_case_fingerprint(case),
                    compute=lambda case=case: _deterministic_redesign_case(case),
                )
            )
    elif mode in {"live_codex_primary", "stability"}:
        gate_reason, gate_detail = _gate_status(require_benchmark_gate=True)
        if gate_reason:
            results = [
                {
                    "benchmark_case_id": f"{case.case_id}_redesign",
                    "benchmark_mode": mode,
                    "pipeline_surface": "command",
                    "status": "skipped",
                    "skip_reason": gate_reason,
                    "detail": gate_detail,
                }
                for case in redesign_cases
            ]
        else:
            for repeat_index in range(repeat_count):
                for case in redesign_cases:
                    result = _live_codex_primary_redesign_case(
                        case,
                        benchmark_mode=mode,
                        output_dir=output_dir / f"repeat_{repeat_index + 1}",
                    )
                    result["repeat_index"] = repeat_index + 1
                    results.append(result)
    report = {
        "artifact_kind": "live_redesign_benchmark_report",
        "schema_version": ARTIFACT_SCHEMA_V1,
        "benchmark_mode": mode,
        "repeat_count": int(repeat_count),
        "case_count": len(results),
        "success_count": sum(1 for item in results if item.get("status") == "ok"),
        "skip_count": sum(1 for item in results if item.get("status") == "skipped"),
        "failure_count": sum(1 for item in results if item.get("status") == "error"),
        "cases": results,
        "stability_summary": _stability_summary(results),
        "flake_count": sum(
            1
            for item in _stability_summary(results)
            if bool(item.get("flake_detected", False))
        ),
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(output_dir / "live_redesign_benchmark_report.json", report)
    return report


def _normalization_asset_report(
    *,
    output_dir: Path,
    request_report: Mapping[str, Any],
    redesign_report: Mapping[str, Any],
) -> dict[str, Any]:
    used_hits: list[dict[str, Any]] = []
    for report in (request_report, redesign_report):
        for item in report.get("cases", []) or []:
            for hit in item.get("normalization_asset_hits", []) or []:
                if isinstance(hit, Mapping):
                    used_hits.append(dict(hit))
    report = registry_report(used_hits=used_hits)
    report.update(
        {
            "benchmark_mode": str(
                request_report.get("benchmark_mode", "deterministic_replay")
            ),
            "source_reports": {
                "request_pack_benchmark_report": str(
                    (output_dir / "request_pack_benchmark_report.json").resolve()
                ),
                "live_redesign_benchmark_report": str(
                    (output_dir / "live_redesign_benchmark_report.json").resolve()
                ),
            },
        }
    )
    report["content_hash"] = stable_content_hash(report)
    _write_json(output_dir / "normalization_asset_report.json", report)
    return report


def _aggregate_verdict(
    *,
    mode: str,
    request_report: Mapping[str, Any],
    redesign_report: Mapping[str, Any],
) -> dict[str, Any]:
    if mode == "deterministic_replay":
        request_failures = int(request_report.get("failure_count", 0))
        redesign_failures = int(redesign_report.get("failure_count", 0))
        request_successes = int(request_report.get("success_count", 0))
        redesign_successes = int(redesign_report.get("success_count", 0))
        request_skips = int(request_report.get("skip_count", 0))
        redesign_skips = int(redesign_report.get("skip_count", 0))
        total_failures = request_failures + redesign_failures
        total_successes = request_successes + redesign_successes
        total_skips = request_skips + redesign_skips
        return {
            "status": (
                "error"
                if total_failures > 0
                else ("ok" if total_successes > 0 else ("skipped" if total_skips > 0 else "error"))
            ),
            "request_pack_success_count": request_successes,
            "request_pack_case_count": int(request_report.get("case_count", 0)),
            "redesign_success_count": redesign_successes,
            "redesign_case_count": int(redesign_report.get("case_count", 0)),
            "skip_count": total_skips,
            "failure_count": total_failures,
        }
    skipped = int(request_report.get("skip_count", 0)) + int(
        redesign_report.get("skip_count", 0)
    )
    successes = int(request_report.get("success_count", 0)) + int(
        redesign_report.get("success_count", 0)
    )
    failures = int(request_report.get("failure_count", 0)) + int(
        redesign_report.get("failure_count", 0)
    )
    return {
        "status": (
            "error"
            if failures > 0
            else ("ok" if successes > 0 else ("skipped" if skipped > 0 else "error"))
        ),
        "request_pack_success_count": int(request_report.get("success_count", 0)),
        "request_pack_case_count": int(request_report.get("case_count", 0)),
        "redesign_success_count": int(redesign_report.get("success_count", 0)),
        "redesign_case_count": int(redesign_report.get("case_count", 0)),
        "skip_count": skipped,
        "failure_count": failures,
    }


def run_tier7_live_quality_benchmarks(
    *,
    output_dir: str | Path,
    mode: str = "deterministic_replay",
    repeat_count: int | None = None,
    request_case_ids: Sequence[str] | None = None,
    redesign_case_ids: Sequence[str] | None = None,
) -> dict[str, Any]:
    normalized_mode = str(mode).strip().lower()
    # Tier 7 is worker-runtime backed only; the retired direct OpenAI/live_api
    # benchmark path must not reappear as a supported mode.
    if normalized_mode not in _SUPPORTED_TIER7_BENCHMARK_MODES:
        raise ValueError(f"unsupported_tier7_benchmark_mode:{mode}")
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    active_repeat_count = _repeat_count(
        normalized_mode, explicit_repeat_count=repeat_count
    )
    request_report = _request_pack_benchmark_report(
        output_dir=target,
        mode=normalized_mode,
        repeat_count=active_repeat_count,
        case_ids=request_case_ids,
    )
    redesign_report = _live_redesign_benchmark_report(
        output_dir=target,
        mode=normalized_mode,
        repeat_count=active_repeat_count,
        case_ids=redesign_case_ids,
    )
    try:
        bundle_policy = _bundle_policy_tuning_report(output_dir=target)
    except Exception as exc:  # pragma: no cover - environment-dependent
        bundle_policy = {
            "artifact_kind": "bundle_policy_tuning_report",
            "schema_version": ARTIFACT_SCHEMA_V1,
            "status": "skipped",
            "skip_reason": "bundle_policy_dependencies_unavailable",
            "detail": str(exc),
            "cases": [],
        }
        bundle_policy["content_hash"] = stable_content_hash(bundle_policy)
        _write_json(target / "bundle_policy_tuning_report.json", bundle_policy)
    normalization_assets = _normalization_asset_report(
        output_dir=target,
        request_report=request_report,
        redesign_report=redesign_report,
    )
    report = {
        "artifact_kind": "tier7_live_quality_report",
        "schema_version": ARTIFACT_SCHEMA_V1,
        "benchmark_mode": normalized_mode,
        "repeat_count": int(active_repeat_count),
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "request_pack_benchmark_report": {
            "path": str((target / "request_pack_benchmark_report.json").resolve()),
            "success_count": int(request_report.get("success_count", 0)),
            "case_count": int(request_report.get("case_count", 0)),
        },
        "live_redesign_benchmark_report": {
            "path": str((target / "live_redesign_benchmark_report.json").resolve()),
            "success_count": int(redesign_report.get("success_count", 0)),
            "case_count": int(redesign_report.get("case_count", 0)),
        },
        "bundle_policy_tuning_report": {
            "path": str((target / "bundle_policy_tuning_report.json").resolve()),
            "case_count": len(bundle_policy.get("cases", []) or []),
        },
        "normalization_asset_report": {
            "path": str((target / "normalization_asset_report.json").resolve()),
            "asset_count": int(normalization_assets.get("asset_count", 0)),
            "used_asset_count": int(normalization_assets.get("used_asset_count", 0)),
        },
        "verdict": _aggregate_verdict(
            mode=normalized_mode,
            request_report=request_report,
            redesign_report=redesign_report,
        ),
    }
    report["content_hash"] = stable_content_hash(report)
    _write_json(target / "tier7_live_quality_report.json", report)
    return report


__all__ = ["run_tier7_live_quality_benchmarks"]
