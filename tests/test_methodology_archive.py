from __future__ import annotations

from dt_builder_backend.methodology.archive import (
    ArchiveMember,
    merge_archive_state,
    new_archive_state,
)


def _member(
    *,
    candidate_index: int,
    objective_values: dict[str, float] | None = None,
    constraints_satisfied: bool = True,
    constraint_ratio: float | None = 1.0,
) -> ArchiveMember:
    values = dict(objective_values or {"fit": 0.5, "risk": 0.5})
    return ArchiveMember(
        candidate_index=candidate_index,
        source_iteration_index=1,
        candidate_dir=f"candidate_{candidate_index:02d}",
        skeleton_id=f"design_{candidate_index}",
        compiled_package_hash=f"hash_{candidate_index}",
        chain_profile="evm_pow",
        enabled_modules=("consensus", "execution"),
        configuration={"block_interval_sec": 12.0 + candidate_index},
        objective_values=values,
        objective_weights={"fit": 1.0, "risk": 1.0},
        objective_directions={"fit": "max", "risk": "max"},
        objective_signature=(("fit", "max"), ("risk", "max")),
        constraints_satisfied=constraints_satisfied,
        constraint_ratio=constraint_ratio,
        primary_progress_metric="fit",
        primary_progress_direction="max",
        primary_progress_value=values["fit"],
        source_paths={"manifest": f"candidate_{candidate_index:02d}/manifest.json"},
    )


def test_methodology_archive_merges_non_dominated_members() -> None:
    state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    dominated = _member(candidate_index=1, objective_values={"fit": 0.2, "risk": 0.2})
    survivor = _member(candidate_index=2, objective_values={"fit": 0.8, "risk": 0.8})

    merged = merge_archive_state(state, (dominated, survivor))

    assert merged.member_count == 1
    only_member = merged.buckets[0].members[0]
    assert only_member.skeleton_id == "design_2"
    assert only_member.configuration == {"block_interval_sec": 14.0}
    assert only_member.objective_values == {"fit": 0.8, "risk": 0.8}
    assert only_member.constraints_satisfied is True
    assert only_member.source_paths["manifest"] == "candidate_02/manifest.json"


def test_methodology_archive_uses_constraint_dominance() -> None:
    state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    infeasible = _member(
        candidate_index=1,
        objective_values={"fit": 1.0, "risk": 1.0},
        constraints_satisfied=False,
        constraint_ratio=0.4,
    )
    feasible = _member(
        candidate_index=2,
        objective_values={"fit": 0.1, "risk": 0.1},
        constraints_satisfied=True,
        constraint_ratio=1.0,
    )

    merged = merge_archive_state(state, (infeasible, feasible))

    assert merged.member_count == 1
    assert merged.buckets[0].members[0].candidate_index == 2
