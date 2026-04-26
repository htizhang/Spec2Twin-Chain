"""Inspectable run ledger for the research builder."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Mapping

from .contracts import (
    CompileCacheSummary,
    PromptPack,
    RunManifest,
    StructuredTurnResult,
    WarmStartSummary,
)


def utc_now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


class CandidateLedger:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.prompts_dir = self.root / "prompts"
        self.worker_dir = self.root / "worker"
        self.attempts_dir = self.root / "attempts"
        self.package_dir = self.root / "package"
        self.optimize_dir = self.root / "optimize"
        self.committee_dir = self.root / "committee"
        self.feedback_dir = self.root / "feedback"
        for directory in (
            self.prompts_dir,
            self.worker_dir,
            self.attempts_dir,
            self.package_dir,
            self.optimize_dir,
            self.feedback_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def write_json(self, relative_path: str | Path, payload: Any) -> Path:
        path = self.root / Path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return path

    def write_text(self, relative_path: str | Path, text: str) -> Path:
        path = self.root / Path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(text), encoding="utf-8")
        return path

    def save_prompt(self, prompt_pack: PromptPack, *, label: str) -> tuple[Path, Path]:
        json_path = self.write_json(
            self.prompts_dir / f"{label}.json", prompt_pack.to_dict()
        )
        text_path = self.write_text(
            self.prompts_dir / f"{label}.md", prompt_pack.prompt_text
        )
        return json_path, text_path

    def save_turn_result(
        self, result: StructuredTurnResult, *, label: str
    ) -> tuple[Path, Path]:
        json_path = self.write_json(self.worker_dir / f"{label}.json", result.to_dict())
        text_path = self.write_text(self.worker_dir / f"{label}.txt", result.final_text)
        return json_path, text_path

    def attempt_dir(self, attempt_index: int) -> Path:
        path = self.attempts_dir / f"attempt_{attempt_index:02d}"
        path.mkdir(parents=True, exist_ok=True)
        return path


class RunLedger:
    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.request_dir = self.run_dir / "request"
        self.skills_dir = self.run_dir / "skills"
        self.candidates_dir = self.run_dir / "candidates"
        self.package_dir = self.run_dir / "package"
        self.optimize_dir = self.run_dir / "optimize"
        self.archive_dir = self.run_dir / "archive"
        self.deliverables_dir = self.run_dir / "deliverables"
        for directory in (
            self.request_dir,
            self.skills_dir,
            self.candidates_dir,
            self.package_dir,
            self.optimize_dir,
            self.archive_dir,
            self.deliverables_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        self._manifest: dict[str, Any] = {}

    @property
    def run_manifest_path(self) -> Path:
        return self.run_dir / "run.json"

    def write_json(self, relative_path: str | Path, payload: Any) -> Path:
        path = self.run_dir / Path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        return path

    def write_text(self, relative_path: str | Path, text: str) -> Path:
        path = self.run_dir / Path(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(text), encoding="utf-8")
        return path

    def init_manifest(self, manifest: RunManifest) -> Path:
        self._manifest = manifest.to_dict()
        return self.write_json("run.json", self._manifest)

    def update_manifest(self, **updates: Any) -> Path:
        for key, value in updates.items():
            self._manifest[key] = value
        self._manifest["updated_at_utc"] = utc_now_iso()
        return self.write_json("run.json", self._manifest)

    def set_stage_status(self, stage: str, status: str, **metadata: Any) -> Path:
        stage_status = dict(self._manifest.get("stage_status", {}) or {})
        stage_status[str(stage)] = {"status": str(status), **metadata}
        return self.update_manifest(stage_status=stage_status)

    def set_candidates(self, candidates: list[Mapping[str, Any]]) -> Path:
        return self.update_manifest(candidates=[dict(item) for item in candidates])

    def set_deliverables(self, deliverables: Mapping[str, str]) -> Path:
        return self.update_manifest(deliverables=dict(deliverables))

    def _feature_metadata_from_deliverables(
        self,
        deliverables: Mapping[str, str],
    ) -> dict[str, Any]:
        promoted: dict[str, Any] = {}
        for key in ("compile_report", "score_report"):
            raw_path = deliverables.get(key)
            if not raw_path:
                continue
            target = Path(str(raw_path))
            if not target.is_absolute():
                target = (self.run_dir / target).resolve()
            if not target.is_file():
                continue
            try:
                payload = json.loads(target.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            if "compile_cache" not in promoted and isinstance(
                payload.get("compile_cache"), Mapping
            ):
                promoted["compile_cache"] = dict(payload.get("compile_cache", {}) or {})
            if "warm_start" not in promoted and isinstance(
                payload.get("warm_start"), Mapping
            ):
                promoted["warm_start"] = dict(payload.get("warm_start", {}) or {})
        return promoted

    def merge_metadata(self, **updates: Any) -> Path:
        metadata = dict(self._manifest.get("metadata", {}) or {})
        metadata.update(
            {
                str(key): (
                    value.to_dict()
                    if isinstance(value, (CompileCacheSummary, WarmStartSummary))
                    else dict(value) if isinstance(value, Mapping) else value
                )
                for key, value in updates.items()
            }
        )
        return self.update_manifest(metadata=metadata)

    def record_compile_cache(
        self,
        payload: Mapping[str, Any] | CompileCacheSummary,
    ) -> Path:
        normalized = (
            payload
            if isinstance(payload, CompileCacheSummary)
            else CompileCacheSummary.from_dict(payload)
        )
        return self.merge_metadata(compile_cache=normalized)

    def record_warm_start(
        self,
        payload: Mapping[str, Any] | WarmStartSummary,
    ) -> Path:
        normalized = (
            payload
            if isinstance(payload, WarmStartSummary)
            else WarmStartSummary.from_dict(payload)
        )
        return self.merge_metadata(warm_start=normalized)

    def candidate(self, candidate_index: int) -> CandidateLedger:
        return CandidateLedger(self.candidates_dir / f"candidate_{candidate_index:02d}")

    def save_deliverables_manifest(self, deliverables: Mapping[str, str]) -> Path:
        path = self.write_json(
            self.deliverables_dir / "manifest.json", dict(deliverables)
        )
        feature_metadata = self._feature_metadata_from_deliverables(deliverables)
        if feature_metadata:
            self.merge_metadata(**feature_metadata)
        return path

    @property
    def archive_state_path(self) -> Path:
        return self.archive_dir / "archive_state.json"

    @property
    def exemplar_history_path(self) -> Path:
        return self.archive_dir / "exemplar_history.json"

    @property
    def selection_summary_path(self) -> Path:
        return self.archive_dir / "selection_summary.json"

    @property
    def hypervolume_history_path(self) -> Path:
        return self.archive_dir / "hypervolume_history.jsonl"

    def save_archive_state(self, payload: Any) -> Path:
        return self.write_json(self.archive_state_path, payload)

    def save_exemplar_history(self, payload: Any) -> Path:
        return self.write_json(self.exemplar_history_path, payload)

    def save_selection_summary(self, payload: Any) -> Path:
        return self.write_json(self.selection_summary_path, payload)

    def append_hypervolume_history(self, payload: Mapping[str, Any]) -> Path:
        path = self.hypervolume_history_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(dict(payload), sort_keys=True))
            handle.write("\n")
        return path
