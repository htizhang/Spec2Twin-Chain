from __future__ import annotations

import pytest

from dt_builder_research import pareto_archive as research_archive
from dt_builder_backend.methodology import archive as backend_archive


def _member(
    module,
    *,
    candidate_index: int,
    signature=(("fit", "max"), ("risk", "max")),
    objective_values=None,
):  # noqa: ANN001
    values = dict(objective_values or {"fit": 0.5, "risk": 0.5})
    return module.ArchiveMember(
        candidate_index=candidate_index,
        source_iteration_index=1,
        candidate_dir=f"candidate_{candidate_index:02d}",
        skeleton_id=f"skeleton_{candidate_index}",
        compiled_package_hash=f"hash_{candidate_index}",
        chain_profile="bitcoin",
        enabled_modules=("network", "telemetry"),
        configuration={"candidate_index": candidate_index},
        objective_values=values,
        objective_weights={name: 1.0 for name, _direction in signature},
        objective_directions={name: direction for name, direction in signature},
        objective_signature=signature,
        constraints_satisfied=True,
        constraint_ratio=1.0,
        primary_progress_metric="fit",
        primary_progress_direction="max",
        primary_progress_value=values.get("fit"),
        source_paths={},
    )


def _scenario_payload(module):  # noqa: ANN001
    state = module.new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    state = module.merge_archive_state(
        state,
        (
            _member(
                module, candidate_index=1, objective_values={"fit": 1.0, "risk": 0.0}
            ),
            _member(
                module, candidate_index=2, objective_values={"fit": 0.0, "risk": 1.0}
            ),
            _member(
                module, candidate_index=3, objective_values={"fit": 1.0, "risk": 1.0}
            ),
        ),
    )
    bucket = state.buckets[0]
    return {
        "state": state.to_dict(),
        "bucket_key": module.archive_bucket_key((("fit", "max"), ("risk", "max"))),
        "utilities": [
            module.archive_member_utility(bucket, member) for member in bucket.members
        ],
        "payload": module.exemplar_payload(state, top_k=2),
    }


def test_backend_archive_preserves_existing_research_archive_contract() -> None:
    research = _scenario_payload(research_archive)
    backend = _scenario_payload(backend_archive)

    assert backend["state"] == research["state"]
    assert backend["bucket_key"] == research["bucket_key"]
    assert backend["utilities"] == pytest.approx(research["utilities"])
    assert backend["payload"] == research["payload"]


def test_backend_archive_preserves_existing_fallback_contracts() -> None:
    for module in (research_archive, backend_archive):
        empty_state = module.new_archive_state(
            enabled=True,
            strategy_requested="legacy_rank",
            exemplars_enabled=True,
            exemplar_top_k=3,
        )
        assert (
            module.exemplar_payload(empty_state, top_k=3)["fallback_reason"]
            == "archive_empty"
        )

        multi_state = module.merge_archive_state(
            empty_state,
            (
                _member(module, candidate_index=1, signature=(("fit", "max"),)),
                _member(
                    module,
                    candidate_index=2,
                    signature=(("latency", "min"),),
                    objective_values={"latency": 10.0},
                ),
            ),
        )
        assert multi_state.bucket_count == 2
        assert (
            module.exemplar_payload(multi_state, top_k=3)["fallback_reason"]
            == "multi_signature_archive_no_deterministic_target_bucket"
        )
