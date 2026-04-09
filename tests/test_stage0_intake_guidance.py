from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.builder.stage0.intake import (
    _apply_evidence_surface_guidance,
    _parse_attachment_file,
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
    assert updated["component_intents"] == [{"component": "consensus", "intent": "keep"}]
