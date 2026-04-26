from __future__ import annotations

from types import SimpleNamespace

import pytest

from dt_builder_research.pareto_archive import (
    ArchiveMember,
    archive_bucket_key,
    archive_member_utility,
    build_archive_members,
    exemplar_payload,
    extract_stage2_frontier,
    merge_archive_state,
    new_archive_state,
    objective_signature_from_payload,
)


def _member(
    *,
    candidate_index: int,
    signature: tuple[tuple[str, str], ...] = (("fit", "max"), ("risk", "max")),
    objective_values: dict[str, float] | None = None,
    primary_progress_value: float | None = None,
) -> ArchiveMember:
    values = dict(objective_values or {"fit": 0.5, "risk": 0.5})
    return ArchiveMember(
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
        primary_progress_value=(
            values["fit"] if primary_progress_value is None else primary_progress_value
        ),
        source_paths={},
    )


def test_extract_stage2_frontier_prefers_best_record_payload() -> None:
    stage2 = SimpleNamespace(
        best_record=SimpleNamespace(
            index=2,
            optimization_output={
                "optimization_result": {
                    "pareto_frontier": [{"objectives": {"fit": 0.8}}]
                }
            },
        ),
        summary={"best_iteration_index": 1},
        records=[],
    )

    frontier, source_iteration_index = extract_stage2_frontier(stage2)

    assert source_iteration_index == 2
    assert frontier == [{"objectives": {"fit": 0.8}}]


def test_extract_stage2_frontier_falls_back_via_stage2_records() -> None:
    stage2 = SimpleNamespace(
        best_record=SimpleNamespace(index=2, optimization_output={}),
        summary={"best_iteration_index": 1},
        records=[
            SimpleNamespace(
                index=1,
                optimization_output={
                    "optimization_result": {
                        "pareto_frontier": [{"objectives": {"fit": 0.7}}]
                    }
                },
            )
        ],
    )

    frontier, source_iteration_index = extract_stage2_frontier(stage2)

    assert source_iteration_index == 1
    assert frontier == [{"objectives": {"fit": 0.7}}]


def test_objective_signature_uses_active_nonzero_weighted_objectives() -> None:
    signature = objective_signature_from_payload(
        objective_weights={"latency": 0.0, "throughput": 2.0, "cost": 1.5},
        objective_directions={"throughput": "max", "cost": "min"},
        primary_progress_metric="throughput",
        primary_progress_direction="max",
    )

    assert signature == (("cost", "min"), ("throughput", "max"))


def test_objective_signature_falls_back_to_primary_progress_metric() -> None:
    signature = objective_signature_from_payload(
        objective_weights={},
        objective_directions={},
        primary_progress_metric="blocksim_fit_error",
        primary_progress_direction="min",
    )

    assert signature == (("blocksim_fit_error", "min"),)


def test_build_archive_members_uses_real_frontier_payload_shape() -> None:
    members = build_archive_members(
        frontier=[
            {
                "configuration": {"candidate_index": 2},
                "objectives": {"fit": 0.8, "risk": 0.2},
                "constraints_satisfied": True,
                "violations": [],
                "constraint_ratio": 1.0,
                "score_evaluation": {
                    "objective_weights": {"fit": 2.0, "risk": 1.0},
                    "objective_directions": {"fit": "max", "risk": "min"},
                    "primary_progress_metric": "fit",
                    "primary_progress_direction": "max",
                    "primary_progress_value": 0.8,
                },
            }
        ],
        source_iteration_index=3,
        candidate_index=2,
        candidate_dir="run/candidates/candidate_02",
        compiled_skeleton={
            "skeleton_id": "skeleton_2",
            "chain_profile": "bitcoin",
            "enabled_modules": ["network", "telemetry"],
            "compiled_package_hash": "hash_2",
            "evaluation_contract": {"primary_progress_metric": "fit"},
        },
        compiled_scoring_plan=None,
        source_paths={
            "candidate_json": "candidate.json",
            "local_frontier": "local_frontier.json",
        },
    )

    assert len(members) == 1
    member = members[0]
    assert member.objective_signature == (("fit", "max"), ("risk", "min"))
    assert member.source_iteration_index == 3
    assert member.source_paths["local_frontier"] == "local_frontier.json"


def test_build_archive_members_falls_back_to_compiled_scoring_plan_when_needed() -> (
    None
):
    members = build_archive_members(
        frontier=[
            {
                "configuration": {"candidate_index": 2},
                "objectives": {"fit": 0.8, "risk": 0.2},
                "constraints_satisfied": True,
                "violations": [],
                "constraint_ratio": 1.0,
                "score_evaluation": {
                    "primary_progress_metric": "fit",
                    "primary_progress_direction": "max",
                    "primary_progress_value": 0.8,
                },
            }
        ],
        source_iteration_index=3,
        candidate_index=2,
        candidate_dir="run/candidates/candidate_02",
        compiled_skeleton={
            "skeleton_id": "skeleton_2",
            "chain_profile": "bitcoin",
            "enabled_modules": ["network", "telemetry"],
            "compiled_package_hash": "hash_2",
            "evaluation_contract": {"primary_progress_metric": "fit"},
        },
        compiled_scoring_plan={
            "primary_progress_metric": "fit",
            "primary_progress_direction": "max",
            "objective_weights": {"fit": 2.0, "risk": 1.0},
            "objective_directions": {"fit": "max", "risk": "max"},
        },
        source_paths={"local_frontier": "local_frontier.json"},
    )

    assert members[0].objective_signature == (("fit", "max"), ("risk", "max"))


def test_merge_archive_state_removes_dominated_members_and_can_shrink() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="legacy_rank",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    signature = (("fit", "max"), ("risk", "max"))
    left = _member(
        candidate_index=1,
        signature=signature,
        objective_values={"fit": 1.0, "risk": 0.0},
    )
    right = _member(
        candidate_index=2,
        signature=signature,
        objective_values={"fit": 0.0, "risk": 1.0},
    )
    dominating = _member(
        candidate_index=3,
        signature=signature,
        objective_values={"fit": 1.0, "risk": 1.0},
    )

    archive_state = merge_archive_state(archive_state, (left, right))
    assert archive_state.member_count == 2

    archive_state = merge_archive_state(archive_state, (dominating,))
    bucket = archive_state.buckets[0]

    assert archive_state.member_count == 1
    assert bucket.members[0].candidate_index == 3


def test_merge_archive_state_separates_incompatible_signatures() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="legacy_rank",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )

    archive_state = merge_archive_state(
        archive_state,
        (
            _member(candidate_index=1, signature=(("fit", "max"),)),
            _member(candidate_index=2, signature=(("latency", "min"),)),
        ),
    )

    assert archive_state.bucket_count == 2
    assert {bucket.bucket_key for bucket in archive_state.buckets} == {
        archive_bucket_key((("fit", "max"),)),
        archive_bucket_key((("latency", "min"),)),
    }


def test_archive_member_utility_is_bucket_local_and_direction_aware() -> None:
    archive_state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    members = (
        _member(
            candidate_index=1,
            objective_values={"fit": 0.4, "risk": 0.8},
        ),
        _member(
            candidate_index=2,
            objective_values={"fit": 0.9, "risk": 0.2},
        ),
    )
    archive_state = merge_archive_state(archive_state, members)
    bucket = archive_state.buckets[0]

    utility_values = {
        member.candidate_index: archive_member_utility(bucket, member)
        for member in bucket.members
    }

    assert utility_values[1] == pytest.approx(0.5)
    assert utility_values[2] == pytest.approx(0.5)


def test_exemplar_payload_records_empty_and_multi_signature_fallbacks() -> None:
    empty_state = new_archive_state(
        enabled=True,
        strategy_requested="legacy_rank",
        exemplars_enabled=True,
        exemplar_top_k=3,
    )
    empty_payload = exemplar_payload(empty_state, top_k=3)
    assert empty_payload["members"] == []
    assert empty_payload["fallback_reason"] == "archive_empty"

    multi_state = merge_archive_state(
        empty_state,
        (
            _member(candidate_index=1, signature=(("fit", "max"),)),
            _member(candidate_index=2, signature=(("latency", "min"),)),
        ),
    )
    multi_payload = exemplar_payload(multi_state, top_k=3)
    assert multi_payload["members"] == []
    assert (
        multi_payload["fallback_reason"]
        == "multi_signature_archive_no_deterministic_target_bucket"
    )
