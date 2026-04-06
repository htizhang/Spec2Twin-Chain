"""Deterministic Stage-1 input parser and manifest enricher."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Sequence


def load_manifest_payload(path: str | None) -> Dict[str, Any]:
    """Load manifest JSON, or treat text manifests as unstructured requests."""
    if not path:
        return {}
    manifest_path = Path(path)
    text = manifest_path.read_text(encoding="utf-8")
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        if manifest_path.suffix.lower() in {".txt", ".md"}:
            return {"request": text}
        raise ValueError("Input manifest must be a JSON object.")
    if not isinstance(payload, dict):
        raise ValueError("Input manifest must be a JSON object.")
    return payload


def _manifest_root(path: str | None) -> Path:
    if not path:
        return Path(".").resolve()
    return Path(path).resolve().parent


def _resolve_candidate_path(raw: Any, root: Path) -> str:
    text = str(raw).strip()
    candidate = Path(text)
    if candidate.is_absolute():
        return str(candidate)
    return str((root / candidate).resolve())


def _collect_source_candidates(manifest: Mapping[str, Any], root: Path) -> list[str]:
    raw_sources = (
        manifest.get("sources")
        or manifest.get("source_paths")
        or manifest.get("attachments")
    )
    if raw_sources is None:
        return []

    items: Sequence[Any]
    if isinstance(raw_sources, Sequence) and not isinstance(raw_sources, (str, bytes)):
        items = list(raw_sources)
    else:
        items = [raw_sources]

    candidates: list[str] = []
    for item in items:
        if isinstance(item, Mapping):
            for key in ("path", "file", "filepath", "source"):
                value = item.get(key)
                if value:
                    candidates.append(_resolve_candidate_path(value, root))
                    break
            continue
        if item:
            candidates.append(_resolve_candidate_path(item, root))
    return candidates


def _guess_paths_from_sources(candidates: Sequence[str]) -> Dict[str, Any]:
    guessed: Dict[str, Any] = {}
    json_candidates: list[str] = []

    for value in candidates:
        path = Path(str(value))
        name = path.name.lower()
        suffix = path.suffix.lower()

        if not guessed.get("trace") and (suffix == ".jsonl" or "trace" in name):
            guessed["trace"] = str(path)
            continue
        if not guessed.get("inputs_config") and (
            name == "inputsconfig.py"
            or "inputs_config" in name
            or "inputsconfig" in name
        ):
            guessed["inputs_config"] = str(path)
            continue
        if (
            not guessed.get("requirements")
            and "requirement" in name
            and suffix == ".json"
        ):
            guessed["requirements"] = str(path)
            continue
        if not guessed.get("baseline_kpis") and (
            "baseline" in name or ("kpi" in name and suffix == ".json")
        ):
            guessed["baseline_kpis"] = str(path)
            continue
        if not guessed.get("blocksim_spec") and (
            "blocksim" in name and suffix == ".json"
        ):
            guessed["blocksim_spec"] = str(path)
            continue

        if suffix == ".json":
            json_candidates.append(str(path))

    if not guessed.get("blocksim_spec"):
        filtered = [
            item
            for item in json_candidates
            if item not in {guessed.get("requirements"), guessed.get("baseline_kpis")}
        ]
        if len(filtered) == 1:
            guessed["blocksim_spec"] = filtered[0]

    return guessed


def _guess_from_request_text(manifest: Mapping[str, Any], root: Path) -> Dict[str, Any]:
    text = "\n".join(
        str(manifest.get(key, ""))
        for key in ("request", "prompt", "description")
        if str(manifest.get(key, "")).strip()
    )
    if not text.strip():
        return {}

    guessed: Dict[str, Any] = {}
    patterns = {
        "trace": r"(?<!\S)([\w./\\-]+\.jsonl)\b",
        "requirements": r"(?<!\S)([\w./\\-]*requirements?[\w./\\-]*\.json)\b",
        "baseline_kpis": r"(?<!\S)([\w./\\-]*(?:baseline|kpi)[\w./\\-]*\.json)\b",
        "blocksim_spec": r"(?<!\S)([\w./\\-]*blocksim[\w./\\-]*\.json)\b",
        "inputs_config": r"(?<!\S)([\w./\\-]*inputs?_config[\w./\\-]*\.py)\b",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if not match:
            continue
        guessed[key] = _resolve_candidate_path(match.group(1).strip(), root)
    return guessed


def _required_missing_fields(
    arg_overrides: Mapping[str, Any], manifest: Mapping[str, Any]
) -> list[str]:
    def _resolved(name: str) -> Any:
        value = arg_overrides.get(name)
        if value is not None:
            return value
        return manifest.get(name)

    missing: list[str] = []
    if not _resolved("trace"):
        missing.append("trace")
    if not (_resolved("blocksim_spec") or _resolved("inputs_config")):
        missing.append("blocksim_spec|inputs_config")
    return missing


def _looks_unstructured(manifest: Mapping[str, Any]) -> bool:
    return any(
        key in manifest
        for key in (
            "request",
            "prompt",
            "description",
            "sources",
            "source_paths",
            "attachments",
        )
    )


def enrich_manifest_for_stage1(
    *,
    manifest: Mapping[str, Any],
    arg_overrides: Mapping[str, Any],
    manifest_path: str | None = None,
    workspace_root: str | Path | None = None,
) -> Dict[str, Any]:
    """Auto-enrich Stage-1 manifest using deterministic hints only."""
    _ = workspace_root
    missing = _required_missing_fields(arg_overrides, manifest)
    if not missing:
        return dict(manifest)
    if not _looks_unstructured(manifest):
        return dict(manifest)

    root = _manifest_root(manifest_path)
    candidates = _collect_source_candidates(manifest, root)
    merged = dict(manifest)

    for key, value in _guess_paths_from_sources(candidates).items():
        if value and not merged.get(key):
            merged[key] = value

    for key, value in _guess_from_request_text(merged, root).items():
        if value and not merged.get(key):
            merged[key] = value

    return merged


__all__ = ["load_manifest_payload", "enrich_manifest_for_stage1"]
