from __future__ import annotations

import json

from dt_builder_backend.methodology.archive import (
    ArchiveMember,
    exemplar_payload,
    merge_archive_state,
    new_archive_state,
)
from dt_builder_backend.methodology.context import build_methodology_prompt_history


def _member(candidate_index: int, fit: float, risk: float) -> ArchiveMember:
    return ArchiveMember(
        candidate_index=candidate_index,
        source_iteration_index=1,
        candidate_dir=f"candidate_{candidate_index:02d}",
        skeleton_id=f"skeleton_{candidate_index}",
        compiled_package_hash=f"hash_{candidate_index}",
        chain_profile="evm_pow",
        enabled_modules=("consensus", "execution"),
        configuration={"candidate_index": candidate_index},
        objective_values={"fit": fit, "risk": risk},
        objective_weights={"fit": 2.0, "risk": 1.0},
        objective_directions={"fit": "max", "risk": "max"},
        objective_signature=(("fit", "max"), ("risk", "max")),
        constraints_satisfied=True,
        constraint_ratio=1.0,
        primary_progress_metric="fit",
        primary_progress_direction="max",
        primary_progress_value=fit,
        source_paths={},
    )


def test_top_k_exemplars_are_utility_ranked_and_prompt_safe() -> None:
    state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    state = merge_archive_state(
        state,
        (
            _member(1, fit=0.1, risk=0.1),
            _member(2, fit=1.0, risk=0.5),
            _member(3, fit=0.5, risk=1.0),
        ),
    )

    payload = exemplar_payload(state, top_k=2)

    json.dumps(payload)
    assert payload["selected_bucket_key"] == "fit:max|risk:max"
    assert payload["selected_bucket_signature"] == [["fit", "max"], ["risk", "max"]]
    assert payload["top_k"] == 2
    assert payload["fallback_reason"] is None
    assert [member["candidate_index"] for member in payload["members"]] == [2, 3]


def test_prompt_history_records_algorithm2_iteration_fields() -> None:
    state = new_archive_state(
        enabled=True,
        strategy_requested="top_k",
        exemplars_enabled=True,
        exemplar_top_k=2,
    )
    state = merge_archive_state(state, (_member(1, fit=0.8, risk=0.4),))
    selected_exemplars = exemplar_payload(state, top_k=2)

    history = build_methodology_prompt_history(
        iteration_index=1,
        archive_state=state,
        selected_exemplars=selected_exemplars,
        previous_feedback={"fit_error": 0.2},
    )

    assert history["iteration_index"] == 1
    assert history["archive_member_count"] == 1
    assert history["selected_exemplars"] == selected_exemplars
    assert history["objective_signature"] == [["fit", "max"], ["risk", "max"]]
    assert history["fallback_reason"] is None
    assert history["previous_feedback"] == {"fit_error": 0.2}
    json.dumps(history)
