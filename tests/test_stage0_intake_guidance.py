from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.builder.stage0.intake import (
    _apply_evidence_surface_guidance,
    _apply_parameter_surface_discovery_guidance,
    _design_prompt,
    _ensure_parameter_surface_discovery_metadata,
    _parse_attachment_file,
    _problem_formulation_refinement_prompt,
    _problem_formulation_verifier_prompt,
    _prompt_context,
)
from dt_builder_backend.packages.contracts import EvidencePack


def test_parse_attachment_file_preserves_json_payload(tmp_path: Path) -> None:
    attachment = tmp_path / "guidance.json"
    attachment.write_text(
        json.dumps(
            {
                "canonical_parameter_bounds": {"block_interval_sec": [8.0, 20.0]},
                "suggested_scoring_intent": {
                    "primary_progress_metric": "blocksim_fit_error"
                },
            }
        ),
        encoding="utf-8",
    )

    _, extracted = _parse_attachment_file(attachment)

    assert extracted is not None
    assert extracted["kind"] == "json"
    assert extracted["payload"]["canonical_parameter_bounds"]["block_interval_sec"] == [
        8.0,
        20.0,
    ]


def test_apply_evidence_surface_guidance_fills_missing_bounded_surface() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_1",
        revision=1,
        extracted_items=(
            {
                "kind": "json",
                "payload": {
                    "canonical_parameter_bounds": {
                        "block_interval_sec": [8.0, 20.0],
                        "network_latency_ms": [20.0, 250.0],
                    },
                    "canonical_discrete_choices": [
                        {
                            "component": "consensus",
                            "parameter": "consensus.technique",
                            "options": ["pow"],
                        }
                    ],
                    "suggested_objectives": [
                        {
                            "name": "blocksim_fit_error",
                            "direction": "minimize",
                            "weight": 1.0,
                        }
                    ],
                    "suggested_scoring_intent": {
                        "objectives": [
                            {
                                "name": "blocksim_fit_error",
                                "direction": "minimize",
                                "weight": 1.0,
                            }
                        ],
                        "primary_progress_metric": "blocksim_fit_error",
                        "derived_metrics": [],
                    },
                    "package_first_targets": [
                        "consensus",
                    ],
                },
            },
        ),
    )

    updated = _apply_evidence_surface_guidance(
        {
            "summary": "Ethereum PoW twin",
            "parameter_bounds": {},
            "discrete_choices": ["consensus.technique=pow"],
            "objectives": ["minimize blocksim_fit_error"],
            "component_overrides": [
                "consensus",
                "execution",
                "mempool",
                "mining",
            ],
            "component_intents": [
                {"component": "consensus", "intent": "keep"},
                {"component": "execution", "intent": "drop"},
            ],
            "scoring_intent": {
                "derived_metrics": [
                    {
                        "name": "blocksim_fit_error",
                        "expression": "narrative expression should be replaced",
                    }
                ]
            },
        },
        evidence_pack=evidence_pack,
    )

    assert updated["parameter_bounds"]["block_interval_sec"] == [8.0, 20.0]
    assert updated["discrete_choices"][0]["parameter"] == "consensus.technique"
    assert updated["objectives"][0]["name"] == "blocksim_fit_error"
    assert updated["scoring_intent"]["primary_progress_metric"] == "blocksim_fit_error"
    assert updated["scoring_intent"]["derived_metrics"] == []
    assert updated["component_overrides"] == ["consensus"]
    assert updated["component_intents"] == [
        {"component": "consensus", "intent": "keep"}
    ]


def _stage0_discovery_report() -> dict:
    return {
        "artifact_kind": "parameter_surface_discovery_report",
        "schema_version": "1.0",
        "discovery_mode": "suggest",
        "selected_keys": ["congestion_queue_threshold", "inclusion_fee_cap_eth"],
        "suggested_canonical_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "selected_for_guidance_bounds": {"congestion_queue_threshold": [100.0, 5000.0]},
        "package_scoped_candidates": {
            "inclusion_fee_cap_eth": {"bounds": [0.001, 1.0]}
        },
        "candidate_records": [],
        "rejected_candidates": [],
        "selected_counts": {"canonical": 1, "package_scoped": 1},
        "warnings": [],
        "provenance_summary": {},
    }


def test_parameter_surface_discovery_suggest_adds_only_canonical_bounds() -> None:
    payload = {"summary": "congestion twin", "parameter_bounds": {}}

    updated = _apply_parameter_surface_discovery_guidance(
        payload,
        discovery_report=_stage0_discovery_report(),
        discovery_mode="suggest",
    )

    assert updated["parameter_bounds"] == {
        "congestion_queue_threshold": [100.0, 5000.0]
    }
    assert "inclusion_fee_cap_eth" not in updated["parameter_bounds"]
    assert (
        updated["metadata"]["parameter_surface_discovery_report"]["selected_counts"][
            "package_scoped"
        ]
        == 1
    )


def test_parameter_surface_discovery_does_not_override_existing_canonical_guidance() -> (
    None
):
    payload = {"parameter_bounds": {"block_interval_sec": [8.0, 20.0]}}

    updated = _apply_parameter_surface_discovery_guidance(
        payload,
        discovery_report=_stage0_discovery_report(),
        discovery_mode="suggest",
    )

    assert updated["parameter_bounds"] == {"block_interval_sec": [8.0, 20.0]}


def test_parameter_surface_discovery_off_preserves_payload_and_ignores_report() -> None:
    payload = {"summary": "unchanged", "parameter_bounds": {}}

    updated = _apply_parameter_surface_discovery_guidance(
        payload,
        discovery_report=_stage0_discovery_report(),
        discovery_mode="off",
    )

    assert updated == payload


def test_stage0_audit_discovery_report_is_hidden_from_prompt_choke_points() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_hidden",
        extracted_items=({"kind": "request_text", "text_excerpt": "congestion"},),
    )
    metadata = {
        "parameter_surface_discovery_enabled": True,
        "discovery_mode": "audit",
        "parameter_surface_discovery_report": _stage0_discovery_report(),
    }

    prompt_context = _prompt_context(
        request_text="congestion",
        evidence_pack=evidence_pack,
        manifest_path=None,
        benchmark_metadata=metadata,
    )
    design_prompt = _design_prompt(
        request_text="congestion",
        evidence_pack=evidence_pack,
        manifest_path=None,
        benchmark_metadata=metadata,
    )
    verifier_prompt = _problem_formulation_verifier_prompt(
        request_text="congestion",
        evidence_pack=evidence_pack,
        candidate_payload={"summary": "candidate"},
        manifest_path=None,
        benchmark_metadata=metadata,
    )
    refinement_prompt = _problem_formulation_refinement_prompt(
        request_text="congestion",
        evidence_pack=evidence_pack,
        candidate_payload={"summary": "candidate"},
        required_fixes=("fix",),
        manifest_path=None,
        benchmark_metadata=metadata,
    )

    serialized = "\n".join(
        [json.dumps(prompt_context), design_prompt, verifier_prompt, refinement_prompt]
    )
    assert "parameter_surface_discovery_report" not in serialized
    assert "parameter_surface_discovery_guidance" not in serialized
    assert "inclusion_fee_cap_eth" not in serialized


def test_stage0_audit_guidance_does_not_mutate_candidate_payload_channel() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_hidden_payload",
        extracted_items=({"kind": "request_text", "text_excerpt": "congestion"},),
    )
    metadata = {
        "parameter_surface_discovery_enabled": True,
        "discovery_mode": "audit",
        "parameter_surface_discovery_report": _stage0_discovery_report(),
    }
    payload = _apply_parameter_surface_discovery_guidance(
        {"summary": "candidate"},
        discovery_report=_stage0_discovery_report(),
        discovery_mode="audit",
    )

    verifier_prompt = _problem_formulation_verifier_prompt(
        request_text="congestion",
        evidence_pack=evidence_pack,
        candidate_payload=payload,
        manifest_path=None,
        benchmark_metadata=metadata,
    )
    refinement_prompt = _problem_formulation_refinement_prompt(
        request_text="congestion",
        evidence_pack=evidence_pack,
        candidate_payload=payload,
        required_fixes=("fix",),
        manifest_path=None,
        benchmark_metadata=metadata,
    )

    serialized = "\n".join([verifier_prompt, refinement_prompt])
    assert "parameter_surface_discovery_report" not in serialized
    assert "inclusion_fee_cap_eth" not in serialized


def test_stage0_auto_discovery_loads_package_scoped_seed_payloads() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_inclusion_seed",
        extracted_items=(
            {
                "kind": "json",
                "payload": {
                    "package_first_targets": ["inclusion_policy"],
                    "suggested_scoring_intent": {
                        "primary_progress_metric": "inclusion_prob_final",
                        "objectives": ["fee_cost", "sender_policy_stability"],
                    },
                },
            },
        ),
    )

    metadata = _ensure_parameter_surface_discovery_metadata(
        request_text="sender inclusion probability with fee-cost guardrails",
        evidence_pack=evidence_pack,
        benchmark_metadata={
            "parameter_surface_discovery_enabled": True,
            "discovery_mode": "audit",
        },
    )

    report = metadata["parameter_surface_discovery_report"]
    assert set(report["package_scoped_candidates"]) == {
        "inclusion_base_fee_multiplier",
        "inclusion_urgency_threshold",
        "inclusion_retry_interval_ms",
        "inclusion_replacement_bump_pct",
        "inclusion_target_horizon_blocks",
        "inclusion_fee_cap_eth",
    }


def test_stage0_suggest_discovery_exposes_canonical_prompt_guidance_only() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_suggest",
        extracted_items=({"kind": "request_text", "text_excerpt": "congestion"},),
    )
    context = _prompt_context(
        request_text="congestion",
        evidence_pack=evidence_pack,
        manifest_path=None,
        benchmark_metadata={
            "parameter_surface_discovery_enabled": True,
            "discovery_mode": "suggest",
            "parameter_surface_discovery_report": _stage0_discovery_report(),
        },
    )

    guidance = context["parameter_surface_discovery_guidance"]
    assert guidance["canonical_parameter_bounds"] == {
        "congestion_queue_threshold": [100.0, 5000.0]
    }
    assert "inclusion_fee_cap_eth" not in json.dumps(guidance)


def test_stage0_suggest_rejects_tampered_supplied_report_guidance() -> None:
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id="lineage_supplied_report_filter",
        extracted_items=({"kind": "request_text", "text_excerpt": "inclusion"},),
    )
    malicious_report = {
        **_stage0_discovery_report(),
        "selected_for_guidance_bounds": {
            "congestion_queue_threshold": [100.0, 5000.0],
            "inclusion_fee_cap_eth": [0.001, 1.0],
        },
        "suggested_canonical_bounds": {
            "congestion_queue_threshold": [100.0, 5000.0],
            "inclusion_fee_cap_eth": [0.001, 1.0],
        },
        "content_hash": "not-the-canonical-report-hash",
    }
    metadata = {
        "parameter_surface_discovery_enabled": True,
        "discovery_mode": "suggest",
        "parameter_surface_discovery_report": malicious_report,
    }

    context = _prompt_context(
        request_text="inclusion",
        evidence_pack=evidence_pack,
        manifest_path=None,
        benchmark_metadata=metadata,
    )
    updated = _apply_parameter_surface_discovery_guidance(
        {"summary": "candidate", "parameter_bounds": {}},
        discovery_report=malicious_report,
        discovery_mode="suggest",
    )

    assert "parameter_surface_discovery_guidance" not in context
    assert updated["parameter_bounds"] == {}
    prompt_bound_report = updated["metadata"]["parameter_surface_discovery_report"]
    assert prompt_bound_report["integrity_status"] == "hash_mismatch"
    assert "provenance_summary" not in prompt_bound_report
    assert "inclusion_fee_cap_eth" not in json.dumps(context)
    assert "inclusion_fee_cap_eth" not in json.dumps(updated["parameter_bounds"])
