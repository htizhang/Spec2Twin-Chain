from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from dt_builder_research.contracts import StructuredTurnResult


@dataclass
class FixtureAgent:
    stage_payloads: dict[str, list[dict[str, Any]]]
    discovered_skills: list[dict[str, Any]]

    @classmethod
    def from_path(cls, path: str | Path) -> "FixtureAgent":
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        raw_stage_payloads = dict(payload.get("stage_payloads", {}) or {})
        stage_payloads = {
            str(stage): [dict(item) for item in items or [] if isinstance(item, dict)]
            for stage, items in raw_stage_payloads.items()
        }
        discovered_skills = [
            dict(item)
            for item in payload.get("discovered_skills", []) or []
            if isinstance(item, dict)
        ]
        return cls(stage_payloads=stage_payloads, discovered_skills=discovered_skills)

    def close(self) -> None:
        return None

    def start_thread(self, *, cwd: str, developer_instructions: str) -> str:
        return "fixture-thread"

    def list_available_skills(
        self,
        *,
        cwd: str,
        extra_skill_root: str | None = None,
    ) -> list[dict[str, Any]]:
        return list(self.discovered_skills)

    def run_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_pack: Any,
        skills: Any,
        cwd: str,
        timeout_seconds: int = 900,
    ) -> StructuredTurnResult:
        stage = str(getattr(prompt_pack, "stage", ""))
        queue = self.stage_payloads.setdefault(stage, [])
        if not queue:
            raise RuntimeError(f"fixture_agent_missing_stage_payload:{stage}")
        payload = queue.pop(0)
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f"fixture_{stage}_{len(queue)}",
            stage=stage,
            status="completed",
            final_text=json.dumps(payload, sort_keys=True),
            payload=payload,
        )

    def run_raw_structured_turn(
        self,
        *,
        thread_id: str,
        prompt_text: str,
        output_schema: Mapping[str, Any],
        cwd: str,
        timeout_seconds: int = 900,
        stage: str = "worker_request",
    ) -> StructuredTurnResult:
        queue = self.stage_payloads.setdefault(stage, [])
        payload = queue.pop(0) if queue else {}
        return StructuredTurnResult(
            thread_id=thread_id,
            turn_id=f"fixture_raw_{stage}_{len(queue)}",
            stage=stage,
            status="completed",
            final_text=json.dumps(payload, sort_keys=True),
            payload=payload,
        )
