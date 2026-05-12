from __future__ import annotations

import json

from dt_builder_backend.methodology import (
    MethodologyRuntimeInputs,
    ProposalRequest,
    build_methodology_request_text,
)


def _request(**overrides: object) -> ProposalRequest:
    values = {
        "iteration_index": 2,
        "request_inputs": MethodologyRuntimeInputs(),
        "methodology_prompt_history": {
            "previous_feedback": {"runner_feedback": {"fit_error": 0.2}}
        },
        "methodology_exemplars": {"top_k": [{"id": "candidate-1"}]},
        "candidate_budget": 1,
        "methodology_prompt_history_hash": "history-hash",
    }
    values.update(overrides)
    return ProposalRequest(**values)  # type: ignore[arg-type]


def _payload(text: str) -> dict[str, object]:
    marker = "METHODOLOGY_RUNTIME_CONTEXT_JSON:\n"
    assert text.count(marker) == 1
    return json.loads(text.split(marker, 1)[1])


def test_build_methodology_request_text_appends_context_json_once() -> None:
    text = build_methodology_request_text(
        base_request_text="Build the requested twin.", request=_request()
    )

    assert text.startswith("Build the requested twin.")
    assert text.count("METHODOLOGY_RUNTIME_CONTEXT_JSON") == 1


def test_build_methodology_request_text_uses_proposal_request_fields() -> None:
    payload = _payload(
        build_methodology_request_text(
            base_request_text="Base", request=_request(candidate_budget=3)
        )
    )

    assert payload["iteration_index"] == 2
    assert payload["candidate_budget"] == 3
    assert payload["methodology_prompt_history_hash"] == "history-hash"


def test_build_methodology_request_text_exposes_previous_feedback_and_exemplars() -> (
    None
):
    payload = _payload(
        build_methodology_request_text(base_request_text="Base", request=_request())
    )

    history = payload["methodology_prompt_history"]
    exemplars = payload["methodology_exemplars"]
    assert isinstance(history, dict)
    assert isinstance(exemplars, dict)
    assert history["previous_feedback"] == {"runner_feedback": {"fit_error": 0.2}}
    assert exemplars["top_k"] == [{"id": "candidate-1"}]


def test_build_methodology_request_text_uses_canonical_json_not_repr() -> None:
    text = build_methodology_request_text(base_request_text="Base", request=_request())

    assert "'previous_feedback'" not in text
    assert '"previous_feedback"' in text
    assert json.dumps(_payload(text), sort_keys=True)
