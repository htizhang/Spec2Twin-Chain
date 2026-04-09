from __future__ import annotations

from dt_builder_backend.builder.stage2.redesign_graph import _projected_safety_skeleton


def test_projected_safety_skeleton_prefers_candidate_and_drops_stale_metadata() -> None:
    current = {
        "chain_profile": "evm-pos",
        "enabled_modules": [
            "consensus",
            "execution",
            "fee_market",
            "mempool",
            "network",
            "staking",
        ],
        "discrete_choices": [
            {
                "component": "consensus",
                "parameter": "consensus_technique",
                "default": "pow",
                "options": ["pow"],
            }
        ],
        "parameter_bounds": {
            "pow_hash_rate": [1.0, 10.0],
            "pow_difficulty": [1.0, 10.0],
        },
        "metadata": {"novel_components_required": ["mining"]},
        "unresolved_gaps": ["novel_component_required:mining"],
    }
    candidate = {
        "enabled_modules": [
            "consensus",
            "execution",
            "fee_market",
            "mempool",
            "network",
            "staking",
            "state",
            "telemetry",
        ],
        "discrete_choices": [
            {
                "component": "consensus",
                "parameter": "consensus_technique",
                "default": "pos",
                "options": ["pos"],
            }
        ],
        "parameter_bounds": {
            "block_interval_sec": [8.0, 16.0],
            "validator_count": [1.0, 1000000.0],
        },
        "component_overrides": {
            "consensus": {"name": "consensus", "intent": "use pos"},
            "state": {"name": "state", "intent": "keep compiler-owned"},
        },
    }

    projected = _projected_safety_skeleton(current, candidate)

    assert projected["enabled_modules"] == candidate["enabled_modules"]
    assert projected["discrete_choices"] == candidate["discrete_choices"]
    assert projected["parameter_bounds"] == candidate["parameter_bounds"]
    assert "metadata" not in projected
    assert "unresolved_gaps" not in projected
