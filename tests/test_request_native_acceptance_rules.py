from __future__ import annotations

from dt_builder_research.contracts import RequestPack
from dt_builder_research.pipeline_skeleton import _normalize_skeleton_draft


def _base_payload() -> dict:
    return {
        "summary": "Part 1 calibration draft",
        "chain_profile": "evm_pow",
        "enabled_modules": [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ],
        "parameter_intents": [],
        "discrete_choices": [],
        "objective_specs": [
            {
                "name": "blocksim_fit_error",
                "direction": "min",
                "weight": 1.0,
                "metric": "blocksim_fit_error",
            }
        ],
        "constraints": [],
        "derived_metrics": [],
        "primary_progress_metric": "blocksim_fit_error",
        "assumptions": [],
        "unresolved_gaps": [],
        "component_intents": [],
        "metadata": {"dataset_kinds": ["kpi"]},
    }


def test_normalize_skeleton_draft_preserves_structured_acceptance_rules() -> None:
    payload = _base_payload()
    payload["acceptance_rules"] = {
        "all_of": [
            {"name": "enough_blocks_sampled", "metric": "blocks", "op": ">=", "value": 25}
        ],
        "any_of": [],
        "notes": [],
    }
    request_pack = RequestPack(
        normalized_problem="Calibrate Ethereum PoW against BlockSim",
        evaluation_signals=("baseline_kpis available",),
        metadata={"dataset_kinds": ["kpi"]},
    )

    draft = _normalize_skeleton_draft(payload, request_pack=request_pack)

    assert isinstance(draft.acceptance_rules["all_of"][0], dict)
    assert draft.acceptance_rules["all_of"][0]["metric"] == "blocks"


def test_normalize_skeleton_draft_decodes_json_encoded_acceptance_rules() -> None:
    payload = _base_payload()
    payload["acceptance_rules"] = {
        "all_of": [
            '{"name":"enough_blocks_sampled","metric":"blocks","op":">=","value":25}'
        ],
        "any_of": [],
        "notes": [],
    }
    request_pack = RequestPack(
        normalized_problem="Calibrate Ethereum PoW against BlockSim",
        evaluation_signals=("baseline_kpis available",),
        metadata={"dataset_kinds": ["kpi"]},
    )

    draft = _normalize_skeleton_draft(payload, request_pack=request_pack)

    assert isinstance(draft.acceptance_rules["all_of"][0], dict)
    assert draft.acceptance_rules["all_of"][0]["name"] == "enough_blocks_sampled"
