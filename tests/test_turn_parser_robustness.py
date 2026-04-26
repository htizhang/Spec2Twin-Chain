from __future__ import annotations

import pytest

from dt_builder_research.app_server import AppServerError, CodexAppServerClient


@pytest.mark.parametrize(
    ("text", "expected"),
    (
        ('{"answer":"ok"}', {"answer": "ok"}),
        ('  {"answer":"ok"}  ', {"answer": "ok"}),
        ('```json\n{"answer":"ok"}\n```', {"answer": "ok"}),
        ('Result follows:\n{"answer":"ok"}', {"answer": "ok"}),
        ('prefix {"answer":"ok"} suffix', {"answer": "ok"}),
        ('```text\nignored\n{"answer":"ok"}\n```', {"answer": "ok"}),
    ),
)
def test_extract_json_handles_common_turn_perturbations(
    text: str, expected: dict[str, str]
) -> None:
    assert CodexAppServerClient._extract_json(text) == expected


def test_extract_json_rejects_non_mapping_payload() -> None:
    with pytest.raises(AppServerError, match="structured_output_not_valid_json"):
        CodexAppServerClient._extract_json("[1, 2, 3]")


def test_extract_final_text_falls_back_to_last_agent_message() -> None:
    thread_snapshot = {
        "turns": [
            {
                "id": "turn_1",
                "items": [
                    {"type": "agentMessage", "phase": "commentary", "text": "working"},
                    {
                        "type": "agentMessage",
                        "phase": "commentary",
                        "text": '{"ok": true}',
                    },
                ],
            }
        ]
    }
    assert (
        CodexAppServerClient._extract_final_text(
            thread_snapshot=thread_snapshot,
            turn_id="turn_1",
            deltas={},
        )
        == '{"ok": true}'
    )


def test_extract_final_text_falls_back_to_deltas_when_turn_snapshot_is_missing() -> (
    None
):
    assert (
        CodexAppServerClient._extract_final_text(
            thread_snapshot={"turns": []},
            turn_id="turn_404",
            deltas={"item_1": '{"ok": true}'},
        )
        == '{"ok": true}'
    )
