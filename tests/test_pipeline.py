from __future__ import annotations

import ast
from dataclasses import dataclass
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from dt_builder_research import pipeline as pipeline_module
from dt_builder_research.contracts import (
    AttachmentDescriptor,
    ObjectiveSpec,
    ParameterIntent,
    RequestPack,
    SkeletonDraft,
    skeleton_draft_schema,
)
from dt_builder_research.pipeline import (
    _compile_package_from_skeleton_draft,
    _normalize_request_pack,
    _normalize_skeleton_draft,
    _run_id,
    run_build,
)
from dt_builder_research.pipeline_compile import _design_brief_from_skeleton_draft
from dt_builder_research.pipeline_skeleton import _request_has_numeric_target_evidence
from dt_builder_research.contracts import StructuredTurnResult

from dt_builder_backend.packages.contracts import CustomComponentArtifact
from dt_builder_backend.packages.evaluation import evaluation_contract_from_design_brief


def _function_line_count(relative_path: str, function_name: str) -> int:
    module = ast.parse(Path(relative_path).read_text(encoding="utf-8"))
    for node in module.body:
        if isinstance(node, ast.FunctionDef) and node.name == function_name:
            start_lineno = node.body[0].lineno if node.body else node.lineno
            return int(getattr(node, "end_lineno", node.lineno)) - start_lineno + 1
    raise AssertionError(f"function not found: {relative_path}::{function_name}")


def test_pipeline_has_single_active_run_build_definition() -> None:
    source = Path(pipeline_module.__file__).read_text(encoding="utf-8")
    module = ast.parse(source)
    run_build_defs = [
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef) and node.name == "run_build"
    ]
    assert len(run_build_defs) == 1


def test_pipeline_exposes_extracted_helper_implementations() -> None:
    assert _normalize_request_pack.__module__ == "dt_builder_research.pipeline_request"
    assert (
        _normalize_skeleton_draft.__module__ == "dt_builder_research.pipeline_skeleton"
    )
    assert (
        _compile_package_from_skeleton_draft.__module__
        == "dt_builder_research.pipeline_compile"
    )
    assert (
        _design_brief_from_skeleton_draft.__module__
        == "dt_builder_research.pipeline_compile"
    )


def test_pipeline_source_no_longer_defines_extracted_helper_bodies() -> None:
    source = Path(pipeline_module.__file__).read_text(encoding="utf-8")
    module = ast.parse(source)
    helper_names = {
        "_normalize_request_pack",
        "_normalize_skeleton_draft",
        "_compile_package_from_skeleton_draft",
        "_design_brief_from_skeleton_draft",
        "_candidate_skills_v2",
        "_select_best_candidate",
    }
    defined = {
        node.name
        for node in module.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    assert helper_names.isdisjoint(defined)


def test_wave6_ast_size_guards_hold() -> None:
    assert (
        _function_line_count(
            "src/dt_builder_research/pipeline.py", "_build_candidate_v2"
        )
        <= 40
    )
    assert (
        _function_line_count("src/dt_builder_research/pipeline.py", "run_build") <= 50
    )

    for node_name in {
        node.name
        for node in ast.parse(
            Path("src/dt_builder_research/pipeline.py").read_text(encoding="utf-8")
        ).body
        if isinstance(node, ast.FunctionDef)
    }:
        if node_name in {"_build_candidate_v2", "run_build"}:
            continue
        assert (
            _function_line_count("src/dt_builder_research/pipeline.py", node_name)
            <= 120
        )


def test_run_id_hashes_attachment_content_instead_of_paths(tmp_path: Path) -> None:
    left = tmp_path / "left" / "attachment.json"
    right = tmp_path / "right" / "attachment.json"
    left.parent.mkdir(parents=True, exist_ok=True)
    right.parent.mkdir(parents=True, exist_ok=True)
    left.write_text('{"sample": 1}\n', encoding="utf-8")
    right.write_text('{"sample": 1}\n', encoding="utf-8")

    left_run_id = _run_id("Design a Bitcoin twin", [str(left)])
    right_run_id = _run_id("Design a Bitcoin twin", [str(right)])

    assert left_run_id == right_run_id

    right.write_text('{"sample": 2}\n', encoding="utf-8")

    assert _run_id("Design a Bitcoin twin", [str(left)]) != _run_id(
        "Design a Bitcoin twin", [str(right)]
    )


def test_design_brief_from_skeleton_draft_preserves_dynamic_scoring_surface() -> None:
    request_pack = RequestPack(
        normalized_problem="Design an EVM PoS twin",
        evaluation_signals=("minimize calibration error",),
    )
    draft = SkeletonDraft(
        summary="EVM PoS calibration twin",
        chain_profile="evm_pos",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ),
        parameter_intents=(
            ParameterIntent(
                parameter_key="consensus.block_interval_sec",
                lower_bound=8.0,
                upper_bound=16.0,
            ),
        ),
        objective_specs=(
            ObjectiveSpec(
                name="tps_tracking",
                direction="max",
                weight=1.0,
                metric="tps",
                expression="dt_kpis.tps",
                target="tps",
            ),
        ),
        constraints=tuple(),
        acceptance_rules={"all_of": []},
        primary_progress_metric="tps",
    )
    design_brief = _design_brief_from_skeleton_draft(
        draft=draft,
        request_pack=request_pack,
        lineage_id="lineage_1",
        selected_skills=("reference-family-evm-pos",),
    )
    assert design_brief.objectives["tps_tracking"] == 1.0
    evaluation_contract = evaluation_contract_from_design_brief(
        design_brief,
        compatibility_lane=False,
        metadata={"test": True},
    )
    assert "tps" in evaluation_contract.objective_ids


def test_design_brief_from_skeleton_draft_normalizes_request_pack_metadata() -> None:
    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin",
        chain_family_candidates=("bitcoin",),
        unresolved_gaps=("missing mempool trace",),
    )
    draft = SkeletonDraft(
        summary="Bitcoin twin",
        chain_profile="bitcoin",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ),
        parameter_intents=(
            ParameterIntent(
                parameter_key="mempool.max_pool_size",
                lower_bound=1000,
                upper_bound=10000,
            ),
        ),
        objective_specs=(
            ObjectiveSpec(
                name="blocksim_fit_error",
                direction="min",
                weight=1.0,
                metric="blocksim_fit_error",
                target="blocksim_fit_error",
            ),
        ),
        constraints=tuple(),
        acceptance_rules={},
        primary_progress_metric="blocksim_fit_error",
    )
    design_brief = _design_brief_from_skeleton_draft(
        draft=draft,
        request_pack=request_pack,
        lineage_id="lineage_2",
    )
    assert "missing mempool trace" in design_brief.unresolved_gaps
    assert design_brief.metadata["request_pack"]["chain_family_candidates"] == [
        "bitcoin"
    ]


def test_normalize_skeleton_draft_strips_unsupported_targetless_scoring_terms() -> None:
    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin with throughput and fee pressure",
        evaluation_signals=("throughput", "fee pressure"),
    )
    draft = _normalize_skeleton_draft(
        {
            "summary": "Bitcoin candidate",
            "chain_profile": "bitcoin",
            "rationale": "",
            "chain_family_hypothesis": "bitcoin",
            "requested_capabilities": [],
            "enabled_modules": [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "telemetry",
            ],
            "component_selections": [],
            "parameter_intents": [],
            "discrete_choices": [],
            "objective_specs": [
                {
                    "name": "mempool_pressure_proxy",
                    "direction": "min",
                    "weight": 0.2,
                    "metric": None,
                    "expression": "raw.mempool_utilization",
                    "target": None,
                    "fallback_value": None,
                    "rationale": "",
                },
                {
                    "name": "block_time_avg_error",
                    "direction": "min",
                    "weight": 0.5,
                    "metric": "block_time_avg_error",
                    "expression": "abs(dt_kpis.block_time_avg - targets.block_time_avg)",
                    "target": "block_time_avg",
                    "fallback_value": None,
                    "rationale": "",
                },
            ],
            "constraints": [],
            "derived_metrics": [
                {
                    "name": "mempool_pressure_proxy",
                    "expression": "raw.mempool_utilization",
                }
            ],
            "acceptance_rules": {
                "all_of": ["must have targets"],
                "any_of": [],
                "notes": [],
            },
            "redesign_policy": {
                "allow_repair": True,
                "allow_structural_redesign": False,
                "notes": [],
            },
            "parameter_priors": {},
            "primary_progress_metric": "block_time_avg_error",
            "assumptions": [],
            "unresolved_gaps": [],
            "component_intents": [],
            "evidence_confidence": 0.7,
            "metadata": {"selected_references": [], "notes": []},
        },
        request_pack=request_pack,
    )

    assert all(
        "raw." not in (item.get("expression", "")) for item in draft.derived_metrics
    )
    assert draft.acceptance_rules["all_of"] == []
    assert all(spec.metric != "block_time_avg_error" for spec in draft.objective_specs)
    assert draft.primary_progress_metric in {
        spec.name for spec in draft.objective_specs
    }
    assert any("No numeric target evidence" in gap for gap in draft.unresolved_gaps)
    assert any(spec.name == "blocksim_fit_error" for spec in draft.objective_specs)


def test_normalize_request_pack_reconciles_attachment_inventory_to_real_inputs(
    tmp_path: Path,
) -> None:
    actual_attachment = tmp_path / "actual.csv"
    actual_attachment.write_text("height,txs\n1,10\n", encoding="utf-8")

    normalized = _normalize_request_pack(
        {
            "normalized_problem": "Design a Bitcoin twin",
            "attachment_inventory": [
                {
                    "path": "C:/stale/notes.pdf",
                    "kind": "pdf",
                    "exists": True,
                    "notes": "",
                }
            ],
            "metadata": {"ingest_notes": [], "dataset_kinds": []},
        },
        [str(actual_attachment)],
    )

    assert [item.path for item in normalized.attachment_inventory] == [
        str(actual_attachment.resolve())
    ]


def test_request_has_numeric_target_evidence_requires_explicit_dataset_metadata(
    tmp_path: Path,
) -> None:
    pdf_attachment = tmp_path / "notes.pdf"
    pdf_attachment.write_text("not numeric", encoding="utf-8")

    pdf_only_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin",
        attachment_inventory=(
            AttachmentDescriptor(
                path=str(pdf_attachment.resolve()),
                kind="pdf",
                exists=True,
            ),
        ),
        metadata={"dataset_kinds": []},
    )
    dataset_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin",
        metadata={"dataset_kinds": ["spreadsheet"]},
    )

    assert _request_has_numeric_target_evidence(pdf_only_pack) is False
    assert _request_has_numeric_target_evidence(dataset_pack) is True


def test_normalize_skeleton_draft_strips_target_logic_when_only_document_attachments_exist(
    tmp_path: Path,
) -> None:
    pdf_attachment = tmp_path / "notes.pdf"
    pdf_attachment.write_text("notes only", encoding="utf-8")

    request_pack = RequestPack(
        normalized_problem="Design a Bitcoin twin with block-time targets",
        attachment_inventory=(
            AttachmentDescriptor(
                path=str(pdf_attachment.resolve()),
                kind="pdf",
                exists=True,
            ),
        ),
        metadata={"dataset_kinds": []},
    )

    draft = _normalize_skeleton_draft(
        {
            "summary": "Bitcoin candidate",
            "chain_profile": "bitcoin",
            "rationale": "",
            "chain_family_hypothesis": "bitcoin",
            "requested_capabilities": [],
            "enabled_modules": [
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "telemetry",
            ],
            "component_selections": [],
            "parameter_intents": [],
            "discrete_choices": [],
            "objective_specs": [
                {
                    "name": "target_expr",
                    "direction": "min",
                    "weight": 1.0,
                    "metric": None,
                    "expression": "abs(dt_kpis.block_time_avg - targets.block_time_avg)",
                    "target": "block_time_avg",
                    "fallback_value": None,
                    "rationale": "",
                }
            ],
            "constraints": [],
            "derived_metrics": [],
            "acceptance_rules": {
                "all_of": ["must_have_target"],
                "any_of": [],
                "notes": [],
            },
            "redesign_policy": {
                "allow_repair": True,
                "allow_structural_redesign": False,
                "notes": [],
            },
            "parameter_priors": {},
            "primary_progress_metric": "target_expr",
            "assumptions": [],
            "unresolved_gaps": [],
            "component_intents": [],
            "evidence_confidence": 0.7,
            "metadata": {"selected_references": [], "notes": []},
        },
        request_pack=request_pack,
    )

    assert draft.acceptance_rules["all_of"] == []
    assert all(spec.target is None for spec in draft.objective_specs)
    assert any("No numeric target evidence" in gap for gap in draft.unresolved_gaps)


def test_normalize_skeleton_draft_records_profile_and_module_fallback_notes() -> None:
    draft = _normalize_skeleton_draft(
        {
            "summary": "Fallback-heavy candidate",
            "chain_profile": "mystery-chain",
            "rationale": "",
            "chain_family_hypothesis": "",
            "requested_capabilities": [],
            "enabled_modules": [],
            "component_selections": [],
            "parameter_intents": [],
            "discrete_choices": [],
            "objective_specs": [],
            "constraints": [],
            "derived_metrics": [],
            "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
            "redesign_policy": {
                "allow_repair": True,
                "allow_structural_redesign": False,
                "notes": [],
            },
            "parameter_priors": {},
            "primary_progress_metric": "blocksim_fit_error",
            "assumptions": [],
            "unresolved_gaps": [],
            "component_intents": [],
            "evidence_confidence": 0.7,
            "metadata": {"selected_references": [], "notes": []},
        }
    )

    assert draft.chain_profile == "evm_pos"
    assert draft.enabled_modules == (
        "network",
        "mempool",
        "consensus",
        "execution",
        "state",
        "telemetry",
    )
    notes = list(draft.metadata.get("notes", []) or [])
    assert any("Unrecognized chain profile `mystery-chain`" in note for note in notes)
    assert any("No enabled modules were supplied" in note for note in notes)


def test_normalize_skeleton_draft_preserves_component_parameter_notes() -> None:
    draft = _normalize_skeleton_draft(
        {
            "summary": "Component-intent candidate",
            "chain_profile": "bitcoin",
            "rationale": "",
            "chain_family_hypothesis": "bitcoin",
            "requested_capabilities": [],
            "enabled_modules": ["network", "mempool", "consensus", "execution"],
            "component_selections": [],
            "parameter_intents": [],
            "discrete_choices": [],
            "objective_specs": [],
            "constraints": [],
            "derived_metrics": [],
            "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
            "redesign_policy": {
                "allow_repair": True,
                "allow_structural_redesign": False,
                "notes": [],
            },
            "parameter_priors": {},
            "primary_progress_metric": "blocksim_fit_error",
            "assumptions": [],
            "unresolved_gaps": [],
            "component_intents": [
                {
                    "name": "mempool_overlay",
                    "intent": "Track mempool pressure",
                    "mode": "overlay",
                    "insert_after": "mempool",
                    "parameters": [
                        {"key": "sensitivity", "value": 0.5, "notes": "tuning knob"}
                    ],
                    "notes": "bounded overlay",
                }
            ],
            "evidence_confidence": 0.7,
            "metadata": {"selected_references": [], "notes": []},
        }
    )

    assert draft.component_intents[0]["parameters"] == {"sensitivity": 0.5}
    assert draft.component_intents[0]["parameter_notes"] == {
        "sensitivity": "tuning knob"
    }


def test_skeleton_draft_schema_accepts_rich_component_intents() -> None:
    payload = {
        "summary": "Bitcoin candidate",
        "chain_profile": "bitcoin",
        "rationale": "",
        "chain_family_hypothesis": "bitcoin",
        "requested_capabilities": [],
        "enabled_modules": [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        "component_selections": [],
        "parameter_intents": [],
        "discrete_choices": [],
        "objective_specs": [],
        "constraints": [],
        "derived_metrics": [],
        "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
        "redesign_policy": {
            "allow_repair": True,
            "allow_structural_redesign": False,
            "notes": [],
        },
        "parameter_priors": {},
        "primary_progress_metric": "blocksim_fit_error",
        "assumptions": [],
        "unresolved_gaps": [],
        "component_intents": [
            {
                "name": "mempool_overlay",
                "intent": "Track mempool pressure",
                "mode": "overlay",
                "insert_after": "mempool",
                "replacement_node": None,
                "replaces": None,
                "runtime_prefix": "mm_",
                "reads": ["runtime.pending_txs"],
                "writes": ["runtime.mm_pressure"],
                "telemetry": ["mm_pressure"],
                "parameters": [
                    {"key": "sensitivity", "value": 0.5, "notes": "tuning knob"}
                ],
                "invariants": ["pending_txs_non_negative"],
                "required_runtime_keys": ["pending_txs"],
                "provided_runtime_keys": ["mm_pressure"],
                "produced_block_schema": None,
                "notes": "bounded package-scoped overlay",
            }
        ],
        "evidence_confidence": 0.7,
        "metadata": {"selected_references": [], "notes": []},
    }

    errors = list(Draft202012Validator(skeleton_draft_schema()).iter_errors(payload))
    assert errors == []


@dataclass
class _FakeArtifact:
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return dict(self.payload)


class _FakePackage:
    def __init__(
        self,
        *,
        custom_components: tuple[Any, ...] = tuple(),
        runtime_capability_contract: Any | None = None,
        payload: dict[str, Any] | None = None,
    ) -> None:
        self.custom_components = tuple(custom_components)
        self.runtime_capability_contract = runtime_capability_contract or {
            "fidelity_gate_status": "warning"
        }
        self._payload = dict(payload or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            **dict(self._payload),
            "custom_components": [
                item.to_dict() if hasattr(item, "to_dict") else dict(item)
                for item in self.custom_components
            ],
        }


class _FakeCompiledPackage:
    def __init__(
        self,
        *,
        candidate_index: int,
        custom_components: tuple[dict[str, Any], ...] = tuple(),
        runtime_requirements: dict[str, Any] | None = None,
        scoring_plan: dict[str, Any] | None = None,
    ) -> None:
        self.candidate_index = candidate_index
        self.custom_components = tuple(custom_components)
        self.runtime_requirements = dict(runtime_requirements or {})
        self.scoring_plan = dict(scoring_plan or {})
        self.skeleton_contract = {
            "enabled_modules": ["network"],
            "chain_profile": "bitcoin",
        }
        self.metadata = {}
        self.baseline_kpis = {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_index": self.candidate_index,
            "content_hash": f"hash_{self.candidate_index}",
            "custom_components": list(self.custom_components),
            "runtime_requirements": dict(self.runtime_requirements),
            "scoring_plan": dict(self.scoring_plan),
            "skeleton_contract": dict(self.skeleton_contract),
            "metadata": dict(self.metadata),
        }


class _FakeAgent:
    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self._payloads = list(payloads)
        self.prompts: list[str] = []
        self.thread_instructions: list[str] = []

    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        self.thread_instructions.append(developer_instructions)
        return "thread_1"

    def list_available_skills(
        self,
        *,
        cwd: str,
        extra_skill_root: str | None = None,
    ) -> list[dict[str, Any]]:
        return []

    def run_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_pack: Any,
        skills: Any,
        cwd: str,
        timeout_seconds: int = 900,
    ) -> StructuredTurnResult:
        self.prompts.append(prompt_pack.prompt_text)
        payload = self._payloads.pop(0)
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f"turn_{len(self.prompts)}",
            stage=prompt_pack.stage,
            status="completed",
            final_text="{}",
            payload=payload,
        )

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: dict[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult:
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f"raw_{len(self.prompts)}",
            stage=stage,
            status="completed",
            final_text='{"ok": true}',
            payload={"ok": True},
        )

    def close(self) -> None:
        return None


def _fake_compile_result(
    *, candidate_index: int, chain_profile: str = "bitcoin"
) -> dict[str, Any]:
    payload = {"candidate_index": candidate_index}
    compiled_package = _FakeArtifact(
        {"candidate_index": candidate_index, "content_hash": f"hash_{candidate_index}"}
    )
    return {
        "lineage_id": f"lineage_{candidate_index}",
        "request_envelope": _FakeArtifact(payload),
        "evidence_pack": _FakeArtifact(payload),
        "design_brief": _FakeArtifact(payload),
        "problem_formulation": _FakeArtifact(payload),
        "evaluation_contract": _FakeArtifact(
            {"primary_progress_metric": "blocksim_fit_error"}
        ),
        "skeleton_contract": _FakeArtifact(payload),
        "authored_package": _FakeArtifact({"candidate_index": candidate_index}),
        "compiled_artifacts": SimpleNamespace(
            compiled_package=compiled_package,
            compile_report={"candidate_index": candidate_index, "status": "ok"},
        ),
        "compiled_skeleton": {
            "skeleton_id": f"skeleton_{candidate_index}",
            "chain_profile": chain_profile,
            "parameter_bounds": {"x": [0.0, 1.0]},
            "discrete_choices": [{"parameter": "mode"}],
            "evaluation_contract": {"primary_progress_metric": "blocksim_fit_error"},
            "compiled_package_hash": f"hash_{candidate_index}",
        },
    }


def test_compile_package_from_skeleton_draft_skips_custom_synthesis_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    author_calls: list[dict[str, Any]] = []

    def fake_author(**kwargs: Any) -> _FakePackage:
        author_calls.append(kwargs)
        return _FakePackage(custom_components=tuple(kwargs["custom_components"]))

    def fake_compile(package: _FakePackage) -> Any:
        compiled_package = _FakeCompiledPackage(candidate_index=1)
        return SimpleNamespace(
            compiled_package=compiled_package,
            compile_report={"status": "ok"},
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.authored_package_from_request_intake",
        fake_author,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.compile_skeleton_package", fake_compile
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.synthesize_custom_components",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("should not synthesize")),
    )

    request_pack = RequestPack(normalized_problem="Design a Bitcoin twin")
    draft = SkeletonDraft(
        summary="Bitcoin candidate",
        chain_profile="bitcoin",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ),
        component_intents=(
            {
                "name": "mempool_overlay",
                "intent": "Track mempool pressure",
                "replacement_node": None,
                "notes": "bounded overlay",
            },
        ),
        metadata={"selected_references": [], "notes": []},
    )

    result = _compile_package_from_skeleton_draft(
        request_text="Design a Bitcoin twin",
        attachments=(),
        request_pack=request_pack,
        skeleton_draft=draft,
        selected_skills=("reference-family-bitcoin",),
        enable_custom_runtime=False,
    )

    assert len(author_calls) == 1
    assert author_calls[0]["requirements"]["runtime_codegen"] == "disabled"
    assert result["custom_components"] == tuple()


def test_compile_package_from_skeleton_draft_synthesizes_custom_components_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    author_calls: list[dict[str, Any]] = []
    synthesis_calls: list[dict[str, Any]] = []

    custom_component = CustomComponentArtifact(
        artifact_kind="custom_component_artifact",
        lineage_id="lineage_1",
        revision=1,
        name="mempool_overlay",
        source_code="def run(state, **_):\n    return state",
        component_spec={"name": "mempool_overlay", "mode": "overlay"},
        validation_report={"valid": True},
        verifier_verdict={"verdict": "PASS"},
        metadata={},
    )

    def fake_author(**kwargs: Any) -> _FakePackage:
        author_calls.append(kwargs)
        return _FakePackage(
            custom_components=tuple(kwargs["custom_components"]),
            runtime_capability_contract={"fidelity_gate_status": "warning"},
        )

    def fake_synthesize(**kwargs: Any) -> tuple[CustomComponentArtifact, ...]:
        synthesis_calls.append(kwargs)
        return (custom_component,)

    def fake_compile(package: _FakePackage) -> Any:
        compiled_package = _FakeCompiledPackage(
            candidate_index=1,
            custom_components=tuple(
                item.to_dict() if hasattr(item, "to_dict") else dict(item)
                for item in package.custom_components
            ),
            runtime_requirements={"package_scoped_runtime": True},
        )
        return SimpleNamespace(
            compiled_package=compiled_package,
            compile_report={"status": "ok"},
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.authored_package_from_request_intake",
        fake_author,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.synthesize_custom_components",
        fake_synthesize,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.compile_skeleton_package", fake_compile
    )

    request_pack = RequestPack(normalized_problem="Design a Bitcoin twin")
    draft = SkeletonDraft(
        summary="Bitcoin candidate",
        chain_profile="bitcoin",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ),
        component_intents=(
            {
                "name": "mempool_overlay",
                "intent": "Track mempool pressure",
                "mode": "overlay",
                "insert_after": "mempool",
                "replacement_node": None,
                "notes": "bounded overlay",
            },
        ),
        metadata={"selected_references": [], "notes": []},
    )

    result = _compile_package_from_skeleton_draft(
        request_text="Design a Bitcoin twin",
        attachments=(),
        request_pack=request_pack,
        skeleton_draft=draft,
        selected_skills=("reference-family-bitcoin",),
        enable_custom_runtime=True,
        worker_client=object(),
        worker_name="codex_app_server",
        verifier_client=object(),
        verifier_name="codex_app_server",
        cwd=".",
    )

    assert len(author_calls) == 2
    assert author_calls[0]["custom_components"] == tuple()
    assert author_calls[0]["requirements"]["runtime_codegen"] == "package_scoped"
    assert len(author_calls[1]["custom_components"]) == 1
    assert len(synthesis_calls) == 1
    assert len(result["custom_components"]) == 1


def test_compile_package_from_skeleton_draft_bubbles_custom_component_validation_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.authored_package_from_request_intake",
        lambda **kwargs: _FakePackage(
            custom_components=tuple(kwargs["custom_components"]),
            runtime_capability_contract={"fidelity_gate_status": "warning"},
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_compile.synthesize_custom_components",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("custom_component_validation_failed:mempool_overlay")
        ),
    )

    request_pack = RequestPack(normalized_problem="Design a Bitcoin twin")
    draft = SkeletonDraft(
        summary="Bitcoin candidate",
        chain_profile="bitcoin",
        enabled_modules=(
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ),
        component_intents=(
            {
                "name": "mempool_overlay",
                "intent": "Track mempool pressure",
                "replacement_node": None,
                "notes": "bounded overlay",
            },
        ),
        metadata={"selected_references": [], "notes": []},
    )

    with pytest.raises(RuntimeError, match="custom_component_validation_failed"):
        _compile_package_from_skeleton_draft(
            request_text="Design a Bitcoin twin",
            attachments=(),
            request_pack=request_pack,
            skeleton_draft=draft,
            selected_skills=("reference-family-bitcoin",),
            enable_custom_runtime=True,
            worker_client=object(),
            worker_name="codex_app_server",
            verifier_client=object(),
            verifier_name="codex_app_server",
            cwd=".",
        )


def test_run_build_persists_seed_metadata(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "bitcoin",
                "rationale": "",
                "chain_family_hypothesis": "bitcoin",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {
                    "allow_repair": True,
                    "allow_structural_redesign": False,
                    "notes": [],
                },
                "parameter_priors": {},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"selected_references": [], "notes": []},
            },
        ]
    )

    def fake_stage2(**kwargs: Any) -> Any:
        return SimpleNamespace(
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        )

    def fake_score_report(
        *, compiled_package: Any, best_record: Any, summary: Any
    ) -> dict[str, Any]:
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(candidate_index=1),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        seed=7,
        repair_attempts=0,
        agent=agent,
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )
    candidate_record = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_01" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )

    assert run_manifest["seed"] == 7
    assert result.candidate_summaries[0]["stage2_seed"] == 7
    assert candidate_record["stage2_seed"] == 7


def test_run_build_persists_custom_runtime_flag_and_propagates_compiled_components(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "bitcoin",
                "rationale": "",
                "chain_family_hypothesis": "bitcoin",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {
                    "allow_repair": True,
                    "allow_structural_redesign": False,
                    "notes": [],
                },
                "parameter_priors": {},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"selected_references": [], "notes": []},
            },
        ]
    )
    propagated: dict[str, Any] = {}

    compiled_package = _FakeCompiledPackage(
        candidate_index=1,
        custom_components=(
            {
                "name": "mempool_overlay",
                "component_spec": {"name": "mempool_overlay", "mode": "overlay"},
            },
        ),
        runtime_requirements={"package_scoped_runtime": True},
    )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: {
            **_fake_compile_result(candidate_index=1),
            "authored_package": _FakePackage(
                custom_components=(
                    _FakeArtifact(
                        {
                            "name": "mempool_overlay",
                            "component_spec": {"name": "mempool_overlay"},
                        }
                    ),
                )
            ),
            "custom_components": (
                _FakeArtifact(
                    {
                        "name": "mempool_overlay",
                        "component_spec": {"name": "mempool_overlay"},
                    }
                ),
            ),
            "compiled_artifacts": SimpleNamespace(
                compiled_package=compiled_package,
                compile_report={"candidate_index": 1, "status": "ok"},
            ),
        },
    )

    def fake_stage2(**kwargs: Any) -> Any:
        propagated["runtime_requirements"] = dict(
            kwargs["compiled_package"].runtime_requirements
        )
        propagated["custom_components"] = list(
            kwargs["compiled_package"].custom_components
        )
        return SimpleNamespace(
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=compiled_package,
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=1,
        seed=7,
        repair_attempts=0,
        enable_custom_runtime=True,
        agent=agent,
    )

    run_manifest = json.loads(
        (tmp_path / "run" / "run.json").read_text(encoding="utf-8")
    )

    assert run_manifest["enable_custom_runtime"] is True
    assert result.enable_custom_runtime is True
    assert propagated["runtime_requirements"]["package_scoped_runtime"] is True
    assert propagated["custom_components"][0]["name"] == "mempool_overlay"


def test_run_build_uses_outer_loop_after_candidate_compile_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin", "evm_pos"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "bitcoin",
                "rationale": "",
                "chain_family_hypothesis": "bitcoin",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
            {
                "summary": "candidate two",
                "chain_profile": "evm_pos",
                "rationale": "",
                "chain_family_hypothesis": "evm_pos",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )

    compile_calls = {"count": 0}

    def fake_compile(**kwargs: Any) -> dict[str, Any]:
        compile_calls["count"] += 1
        if compile_calls["count"] == 1:
            raise RuntimeError("unsupported_parameter_key")
        return _fake_compile_result(candidate_index=2, chain_profile="evm_pos")

    def fake_stage2(**kwargs: Any) -> Any:
        return SimpleNamespace(
            summary={
                "best_configuration": {"candidate_index": 2},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 2}),
            best_simulation={"candidate_index": 2},
            final_compiled_package=_FakeArtifact({"candidate_index": 2}),
        )

    def fake_score_report(
        *, compiled_package: Any, best_record: Any, summary: Any
    ) -> dict[str, Any]:
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.15,
            "accepted": False,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.15},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    assert result.best_candidate_index == 2
    assert "unsupported_parameter_key" in agent.prompts[2]
    assert (
        tmp_path / "run" / "candidates" / "candidate_01" / "feedback" / "summary.json"
    ).is_file()
    assert (tmp_path / "run" / "package" / "compiled_package.json").is_file()
    candidate_record = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_01" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )
    compile_error = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_01"
            / "attempts"
            / "attempt_01"
            / "compile_error.json"
        ).read_text(encoding="utf-8")
    )
    assert (
        candidate_record["metadata"]["final_compile_traceback"]
        == candidate_record["compile_attempts"][0]["metadata"]["compile_traceback"]
    )
    assert "RuntimeError: unsupported_parameter_key" in compile_error["traceback"]
    assert (
        compile_error["traceback"]
        == candidate_record["metadata"]["final_compile_traceback"]
    )


def test_run_build_ranks_candidates_from_score_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin", "evm_pos"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "bitcoin",
                "rationale": "",
                "chain_family_hypothesis": "bitcoin",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
            {
                "summary": "candidate two",
                "chain_profile": "evm_pos",
                "rationale": "",
                "chain_family_hypothesis": "evm_pos",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )

    def fake_compile(**kwargs: Any) -> dict[str, Any]:
        draft = kwargs["skeleton_draft"]
        candidate_index = 1 if draft.chain_profile == "bitcoin" else 2
        return _fake_compile_result(
            candidate_index=candidate_index, chain_profile=draft.chain_profile
        )

    def fake_stage2(**kwargs: Any) -> Any:
        candidate_index = kwargs["authored_package"].to_dict()["candidate_index"]
        return SimpleNamespace(
            summary={
                "best_configuration": {"candidate_index": candidate_index},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(
                best_configuration={"candidate_index": candidate_index}
            ),
            best_simulation={"candidate_index": candidate_index},
            final_compiled_package=_FakeArtifact({"candidate_index": candidate_index}),
        )

    def fake_score_report(
        *, compiled_package: Any, best_record: Any, summary: Any
    ) -> dict[str, Any]:
        candidate_index = best_record.best_configuration["candidate_index"]
        if candidate_index == 1:
            return {
                "primary_progress_metric": "blocksim_fit_error",
                "primary_progress_value": 0.3,
                "accepted": False,
                "constraint_ratio": 0.9,
                "best_iteration_index": 1,
                "objective_values": {"blocksim_fit_error": 0.3},
                "derived_metrics": {},
                "acceptance_details": {},
            }
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 0.8,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    assert result.best_candidate_index == 2
    assert any(summary["selected"] for summary in result.candidate_summaries)


def test_run_build_continues_after_stage2_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design a Bitcoin twin",
                "evidence_summary": [],
                "chain_family_candidates": ["bitcoin", "evm_pos"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "bitcoin",
                "rationale": "",
                "chain_family_hypothesis": "bitcoin",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
            {
                "summary": "candidate two",
                "chain_profile": "evm_pos",
                "rationale": "",
                "chain_family_hypothesis": "evm_pos",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )

    def fake_compile(**kwargs: Any) -> dict[str, Any]:
        draft = kwargs["skeleton_draft"]
        candidate_index = 1 if draft.chain_profile == "bitcoin" else 2
        return _fake_compile_result(
            candidate_index=candidate_index, chain_profile=draft.chain_profile
        )

    stage2_calls = {"count": 0}

    def fake_stage2(**kwargs: Any) -> Any:
        stage2_calls["count"] += 1
        candidate_index = kwargs["authored_package"].to_dict()["candidate_index"]
        if candidate_index == 1:
            raise RuntimeError("unknown_attribute:mempool_utilization")
        return SimpleNamespace(
            summary={
                "best_configuration": {"candidate_index": candidate_index},
                "primary_progress_direction": "min",
            },
            best_record=SimpleNamespace(
                best_configuration={"candidate_index": candidate_index}
            ),
            best_simulation={"candidate_index": candidate_index},
            final_compiled_package=_FakeArtifact({"candidate_index": candidate_index}),
        )

    def fake_score_report(
        *, compiled_package: Any, best_record: Any, summary: Any
    ) -> dict[str, Any]:
        candidate_index = best_record.best_configuration["candidate_index"]
        return {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1 if candidate_index == 2 else 0.5,
            "accepted": candidate_index == 2,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {
                "blocksim_fit_error": 0.1 if candidate_index == 2 else 0.5
            },
            "derived_metrics": {},
            "acceptance_details": {},
        }

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        fake_compile,
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report", fake_score_report
    )

    result = run_build(
        request_text="Design a Bitcoin twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=2,
        stage2_max_iterations=1,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    assert stage2_calls["count"] == 2
    assert result.best_candidate_index == 2
    assert any(
        summary["status"] == "stage2_failed" for summary in result.candidate_summaries
    )
    assert (
        tmp_path
        / "run"
        / "candidates"
        / "candidate_01"
        / "optimize"
        / "stage2_error.json"
    ).is_file()
    candidate_record = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_01" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )
    stage2_error = json.loads(
        (
            tmp_path
            / "run"
            / "candidates"
            / "candidate_01"
            / "optimize"
            / "stage2_error.json"
        ).read_text(encoding="utf-8")
    )
    assert (
        "RuntimeError: unknown_attribute:mempool_utilization"
        in stage2_error["traceback"]
    )
    assert (
        candidate_record["metadata"]["final_stage2_traceback"]
        == stage2_error["traceback"]
    )


def test_run_build_enables_stage2_redesign_by_default_and_persists_redesign_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design an EVM PoW twin",
                "evidence_summary": [],
                "chain_family_candidates": ["evm_pow"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "evm_pow",
                "rationale": "",
                "chain_family_hypothesis": "evm_pow",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )
    captured: dict[str, Any] = {}

    def fake_stage2(**kwargs: Any) -> Any:
        captured.update(kwargs)
        record = SimpleNamespace(
            index=1,
            feedback_payload={"primary_progress_metric": "blocksim_fit_error"},
            redesign_output={
                "output_skeleton_id": "skeleton_2",
                "effective_change": True,
            },
            optimization_input={
                "input_skeleton_id": "skeleton_1",
                "input_package_revision": 1,
            },
            package_revision_output={
                "output_package_revision": 2,
                "output_compiled_package_hash": "hash_2",
            },
        )
        return SimpleNamespace(
            records=[record],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
                "redesign_events": 1,
                "redesign_attempts": 1,
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(
            candidate_index=1, chain_profile="evm_pow"
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    result = run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=2,
        repair_attempts=0,
        agent=agent,
    )

    requirements = dict(captured["extra_requirements"])
    assert requirements["enable_structural_feedback_loop"] is True
    assert requirements["structural_feedback_use_llm"] is True
    assert requirements["stage2_redesign_worker"] == "codex_app_server"
    assert requirements["stage2_redesign_safety_worker"] == "codex_app_server"
    assert captured["redesign_worker"] is not None

    candidate_record = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_01" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )
    assert candidate_record["metadata"]["stage2_redesign_enabled"] is True
    assert candidate_record["metadata"]["stage2_redesign_event_count"] == 1
    assert Path(candidate_record["metadata"]["stage2_redesign_path"]).is_file()
    assert Path(candidate_record["metadata"]["stage2_package_journal_path"]).is_file()
    assert Path(candidate_record["metadata"]["stage2_feedback_payload_path"]).is_file()

    deliverables = json.loads(
        (tmp_path / "run" / "deliverables" / "manifest.json").read_text(
            encoding="utf-8"
        )
    )
    assert "stage2_redesign" in deliverables
    assert result.candidate_summaries[0]["stage2_redesign_enabled"] is True


def test_run_build_supports_stage2_redesign_opt_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design an EVM PoW twin",
                "evidence_summary": [],
                "chain_family_candidates": ["evm_pow"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "evm_pow",
                "rationale": "",
                "chain_family_hypothesis": "evm_pow",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )
    captured: dict[str, Any] = {}

    def fake_stage2(**kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(
            records=[],
            summary={
                "best_configuration": {"candidate_index": 1},
                "primary_progress_direction": "min",
                "redesign_events": 0,
                "redesign_attempts": 0,
            },
            best_record=SimpleNamespace(best_configuration={"candidate_index": 1}),
            best_simulation={"candidate_index": 1},
            final_compiled_package=_FakeArtifact({"candidate_index": 1}),
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(
            candidate_index=1, chain_profile="evm_pow"
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.2,
            "accepted": False,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.2},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=1,
        stage2_max_iterations=2,
        repair_attempts=0,
        enable_stage2_redesign=False,
        agent=agent,
    )

    requirements = dict(captured["extra_requirements"])
    assert requirements["enable_structural_feedback_loop"] is False
    assert requirements["structural_feedback_use_llm"] is False
    assert captured["redesign_worker"] is None

    candidate_record = json.loads(
        (tmp_path / "run" / "candidates" / "candidate_01" / "candidate.json").read_text(
            encoding="utf-8"
        )
    )
    assert candidate_record["metadata"]["stage2_redesign_enabled"] is False


def test_run_build_keeps_feedback_history_candidate_level_when_redesign_is_enabled(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    agent = _FakeAgent(
        [
            {
                "normalized_problem": "Design an EVM PoW twin",
                "evidence_summary": [],
                "chain_family_candidates": ["evm_pow"],
                "requested_outcomes": [],
                "evaluation_signals": ["calibration error"],
                "assumptions": [],
                "unresolved_gaps": [],
                "attachment_inventory": [],
                "metadata": {"ingest_notes": [], "dataset_kinds": []},
            },
            {
                "summary": "candidate one",
                "chain_profile": "evm_pow",
                "rationale": "",
                "chain_family_hypothesis": "evm_pow",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
            {
                "summary": "candidate two",
                "chain_profile": "evm_pow",
                "rationale": "",
                "chain_family_hypothesis": "evm_pow",
                "requested_capabilities": [],
                "enabled_modules": [
                    "network",
                    "mempool",
                    "consensus",
                    "execution",
                    "state",
                    "telemetry",
                ],
                "component_selections": [],
                "parameter_intents": [],
                "discrete_choices": [],
                "objective_specs": [],
                "constraints": [],
                "derived_metrics": [],
                "acceptance_rules": {"all_of": [], "any_of": [], "notes": []},
                "redesign_policy": {"enabled": False, "notes": ""},
                "parameter_priors": {"strategy": "none", "notes": []},
                "primary_progress_metric": "blocksim_fit_error",
                "assumptions": [],
                "unresolved_gaps": [],
                "component_intents": [],
                "evidence_confidence": 0.7,
                "metadata": {"author_notes": [], "risk_flags": []},
            },
        ]
    )
    calls = {"count": 0}

    def fake_stage2(**kwargs: Any) -> Any:
        calls["count"] += 1
        candidate_index = calls["count"]
        record = SimpleNamespace(
            index=1,
            feedback_payload={"primary_progress_metric": "blocksim_fit_error"},
            redesign_output={"output_skeleton_id": f"skeleton_{candidate_index}_r1"},
            optimization_input={
                "input_skeleton_id": f"skeleton_{candidate_index}",
                "input_package_revision": candidate_index,
            },
            package_revision_output={
                "output_package_revision": candidate_index + 1,
                "output_compiled_package_hash": f"hash_{candidate_index + 1}",
            },
        )
        return SimpleNamespace(
            records=[record],
            summary={
                "best_configuration": {"candidate_index": candidate_index},
                "primary_progress_direction": "min",
                "redesign_events": 1,
                "redesign_attempts": 1,
            },
            best_record=SimpleNamespace(
                best_configuration={"candidate_index": candidate_index}
            ),
            best_simulation={"candidate_index": candidate_index},
            final_compiled_package=_FakeArtifact({"candidate_index": candidate_index}),
        )

    monkeypatch.setattr(
        "dt_builder_research.pipeline._compile_package_from_skeleton_draft",
        lambda **kwargs: _fake_compile_result(
            candidate_index=calls["count"] + 1, chain_profile="evm_pow"
        ),
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline.run_stage2_package_pipeline", fake_stage2
    )
    monkeypatch.setattr(
        "dt_builder_research.pipeline_ranking.build_score_report",
        lambda **kwargs: {
            "primary_progress_metric": "blocksim_fit_error",
            "primary_progress_value": 0.1,
            "accepted": True,
            "constraint_ratio": 1.0,
            "best_iteration_index": 1,
            "objective_values": {"blocksim_fit_error": 0.1},
            "derived_metrics": {},
            "acceptance_details": {},
        },
    )

    run_build(
        request_text="Design an EVM PoW twin",
        output_dir=str(tmp_path / "run"),
        candidate_budget=2,
        stage2_max_iterations=2,
        repair_attempts=0,
        committee_mode="off",
        agent=agent,
    )

    second_candidate_prompt = agent.prompts[2]
    assert "Prior candidate feedback summaries:" in second_candidate_prompt
    assert "candidate 1 | outcome=stage2_evaluated" in second_candidate_prompt
    assert "stage2_redesign" not in second_candidate_prompt
    assert "output_skeleton_id" not in second_candidate_prompt
