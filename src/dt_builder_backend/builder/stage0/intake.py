"""Request-native intake pipeline for authored package generation."""

from __future__ import annotations

import ast
import csv
from dataclasses import dataclass
import importlib
import importlib.util
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from dt_builder_backend.builder.shared import extract_json
from dt_builder_backend.catalog.components import known_components
from dt_builder_backend.catalog.defaults import DEFAULT_CHAIN_PROFILE
from dt_builder_backend.catalog.parameter_registry import (
    parameter_registry_prompt_fragment,
)
from dt_builder_backend.catalog.spec.design_spec import DesignSpec
from dt_builder_backend.catalog.templates import DEFAULT_INTERACTION_TEMPLATE
from dt_builder_backend.interfaces import (
    WorkerClient,
    WorkerRequest,
    verdict_from_mapping,
)
from dt_builder_backend.orchestration import (
    build_orchestration_rules as _shared_orchestration_rules,
    normalize_orchestration_metadata as _shared_orchestration_metadata,
)
from dt_builder_backend.packages.authoring_contracts import compile_parameter_surface
from dt_builder_backend.packages.compiler import (
    build_attachment_record,
    deterministic_lineage_id,
)
from dt_builder_backend.packages.contracts import (
    AttachmentRecord,
    DesignBrief,
    EvaluationContract,
    EvidencePack,
    ProblemFormulation,
    RequestEnvelope,
)
from dt_builder_backend.packages.evaluation import (
    compile_evaluation_contract,
    problem_formulation_to_design_brief,
)
from dt_builder_backend.packages.runtime_capabilities import (
    build_runtime_capability_prompt_context,
)
from dt_builder_backend.methodology.parameter_surface import (
    ObjectiveParameterSurfaceRequest,
    discover_parameter_surface,
    normalize_discovery_mode,
    sanitize_parameter_surface_discovery_report,
)

_SUPPORTED_SUFFIXES = {
    ".md",
    ".txt",
    ".pdf",
    ".docx",
    ".xlsx",
    ".csv",
    ".json",
    ".jsonl",
}
_TEXT_EXCERPT_LIMIT = 4000
_PREVIEW_ROW_LIMIT = 10
_CONFIDENCE_ALIASES = {
    "high": 0.9,
    "medium": 0.6,
    "low": 0.3,
}
_NON_SURFACE_PARAMETER_KEYS = {
    "duration_sec",
    "node_count",
    "sim_time_sec",
    "simulation.duration_sec",
    "simulation_time_sec",
}
_NON_SURFACE_DISCRETE_KEYS = {
    "algorithm",
    "difficulty_adjustment",
    "propagation_model",
    "tx_ordering_policy",
}
_STAGE0_REFINEMENT_ATTEMPTS = 2
_PROBLEM_FORMULATION_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "chain_profile": {"type": ["string", "object"]},
        "requested_capabilities": {"type": "array"},
        "enabled_modules": {"type": "array"},
        "component_overrides": {"type": ["array", "object"]},
        "parameter_bounds": {"type": "object"},
        "discrete_choices": {"type": "array"},
        "objectives": {"type": ["object", "array"]},
        "constraints": {"type": "array"},
        "interaction_template": {"type": "string"},
        "assumptions": {"type": "array"},
        "unresolved_gaps": {"type": "array"},
        "evidence_confidence": {"type": ["number", "string"]},
        "component_intents": {"type": "array"},
        "scoring_intent": {"type": "object"},
    },
    "required": [
        "summary",
        "enabled_modules",
        "parameter_bounds",
        "discrete_choices",
        "component_intents",
        "scoring_intent",
    ],
    "additionalProperties": False,
}
_PROBLEM_FORMULATION_VERDICT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string"},
        "confidence": {"type": ["number", "string"]},
        "required_fixes": {"type": "array", "items": {"type": ["string", "object"]}},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "metadata": {"type": "object"},
    },
    "required": ["verdict", "required_fixes"],
    "additionalProperties": False,
}
_FIDELITY_GUARDRAIL_RULES = (
    "Do not positively describe the shipped core runtime as faithful, protocol-faithful, exact, per-node, event-driven, or BlockSim-equivalent.",
    "When those concepts matter, frame them as limitations or unsupported targets using approximate wording such as heuristic, aggregate, inspired, or rather-than statements.",
    "Do not put unsupported fidelity phrases into summary, assumptions, unresolved_gaps, objectives, constraints, or scoring_intent unless they are explicitly negated as limitations.",
)
_FIDELITY_LIMITATION_MARKERS = (
    "not ",
    "rather than ",
    "instead of ",
    "without ",
    "avoid ",
    "avoids ",
    "avoiding ",
    "approximate",
    "approximation",
    "heuristic",
    "coarse",
    "aggregate",
    "inspired",
    "limited",
    "limitation",
    "unsupported",
)
_FIDELITY_LIMITATION_REPLACEMENTS = (
    ("protocol-faithful", "protocol-level"),
    ("blocksim-equivalent", "BlockSim-matched"),
    ("per-node", "node-level"),
    ("event-driven", "discrete-event"),
)
_EXACT_LIMITATION_PATTERN = re.compile(
    r"\bexact\s+(simulator|parity|protocol|miner reward|uncle|stale|execution)\b",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class IntakeArtifacts:
    """Versioned request-native intake outputs."""

    request_envelope: RequestEnvelope
    evidence_pack: EvidencePack
    problem_formulation: ProblemFormulation
    evaluation_contract: EvaluationContract
    design_brief: DesignBrief


def _clamp_confidence(value: Any) -> float:
    if isinstance(value, str):
        alias = _CONFIDENCE_ALIASES.get(str(value).strip().lower())
        if alias is not None:
            return alias
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return 0.0
    return max(0.0, min(1.0, numeric))


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace")


def _trim_text(text: str, *, limit: int = _TEXT_EXCERPT_LIMIT) -> str:
    normalized = str(text or "").strip()
    if len(normalized) <= limit:
        return normalized
    return normalized[: limit - 3].rstrip() + "..."


def _sanitize_fidelity_limitation_text(text: Any) -> str:
    normalized = str(text or "").strip()
    lowered = normalized.lower()
    if not normalized or not any(
        marker in lowered for marker in _FIDELITY_LIMITATION_MARKERS
    ):
        return normalized
    updated = normalized
    for phrase, replacement in _FIDELITY_LIMITATION_REPLACEMENTS:
        updated = re.sub(re.escape(phrase), replacement, updated, flags=re.IGNORECASE)
    updated = _EXACT_LIMITATION_PATTERN.sub(
        lambda match: f"high-resolution {match.group(1)}",
        updated,
    )
    return updated


def _normalize_component_intent(payload: Mapping[str, Any]) -> dict[str, Any]:
    normalized = dict(payload)
    raw_name = (
        normalized.get("name")
        or normalized.get("component_name")
        or normalized.get("component")
        or normalized.get("component_id")
        or normalized.get("id")
    )
    if str(raw_name or "").strip():
        normalized["name"] = str(raw_name).strip()
    description = (
        normalized.get("description")
        or normalized.get("intent")
        or normalized.get("reason")
    )
    if str(description or "").strip():
        normalized["description"] = str(description).strip()
    insert_after = str(normalized.get("insert_after", "")).strip()
    if insert_after:
        normalized["insert_after"] = insert_after
    runtime_prefix = str(normalized.get("runtime_prefix", "")).strip()
    if runtime_prefix:
        normalized["runtime_prefix"] = runtime_prefix
    return normalized


def _first_string_option(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        for item in value:
            candidate = str(item).strip()
            if candidate:
                return candidate
    return ""


def _coerce_chain_profile(value: Any) -> str:
    if isinstance(value, Mapping):
        for key in (
            "preferred",
            "chain_profile",
            "profile",
            "family",
            "baseline_model",
        ):
            candidate = str(value.get(key, "")).strip()
            if candidate:
                return candidate
        return DEFAULT_CHAIN_PROFILE
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return DEFAULT_CHAIN_PROFILE
        if text.startswith("{") and text.endswith("}"):
            for parser in (json.loads, ast.literal_eval):
                try:
                    parsed = parser(text)
                except Exception:
                    continue
                if isinstance(parsed, Mapping):
                    return _coerce_chain_profile(parsed)
        return text
    return DEFAULT_CHAIN_PROFILE


def _infer_insert_after(component_name: str) -> str:
    normalized = str(component_name or "").strip().lower().replace("-", "_")
    known = sorted(str(item) for item in known_components())
    for candidate in known:
        token = f"{candidate}_overlay"
        if normalized.endswith(token):
            return candidate
    return ""


def _infer_runtime_prefix(
    component_name: str,
    discrete_choices: Sequence[Mapping[str, Any]],
) -> str:
    normalized = str(component_name or "").strip().lower().replace("-", "_")
    for item in discrete_choices:
        component = (
            str(
                item.get("component")
                or item.get("name")
                or item.get("component_name")
                or ""
            )
            .strip()
            .lower()
            .replace("-", "_")
        )
        if component != normalized:
            continue
        parameter = str(item.get("parameter", "")).strip().lower()
        if parameter not in {"runtime_keys", "runtime_prefix", "runtime_key_prefix"}:
            continue
        options = (
            item.get("options")
            or item.get("values")
            or item.get("choices")
            or item.get("value")
        )
        candidate = _first_string_option(options)
        if candidate:
            return candidate
    return ""


def _apply_component_intent_defaults(
    intent: Mapping[str, Any],
    *,
    discrete_choices: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    normalized = _normalize_component_intent(intent)
    component_name = str(normalized.get("name", "")).strip()
    if component_name and not str(normalized.get("insert_after", "")).strip():
        inferred_anchor = _infer_insert_after(component_name)
        if inferred_anchor:
            normalized["insert_after"] = inferred_anchor
    if component_name and not str(normalized.get("runtime_prefix", "")).strip():
        inferred_prefix = _infer_runtime_prefix(component_name, discrete_choices)
        if inferred_prefix:
            normalized["runtime_prefix"] = inferred_prefix
    return normalized


def _scoring_objective_names(
    scoring_intent: Mapping[str, Any], authored_objectives: Mapping[str, Any]
) -> tuple[str, ...]:
    names: list[str] = []
    raw_objectives = scoring_intent.get("objectives")
    if isinstance(raw_objectives, Mapping):
        for key in raw_objectives.keys():
            candidate = str(key).strip()
            if candidate and candidate not in names:
                names.append(candidate)
    elif isinstance(raw_objectives, Sequence) and not isinstance(
        raw_objectives, (str, bytes)
    ):
        for item in raw_objectives:
            if not isinstance(item, Mapping):
                continue
            candidate = str(item.get("name", "")).strip()
            if candidate and candidate not in names:
                names.append(candidate)
    raw_specs = scoring_intent.get("objective_specs")
    if isinstance(raw_specs, Sequence) and not isinstance(raw_specs, (str, bytes)):
        for item in raw_specs:
            if not isinstance(item, Mapping):
                continue
            candidate = str(item.get("name", "")).strip()
            if candidate and candidate not in names:
                names.append(candidate)
    if names:
        return tuple(names)
    return tuple(
        str(key).strip() for key in authored_objectives.keys() if str(key).strip()
    )


def _resolve_primary_progress_metric(
    scoring_intent: Mapping[str, Any], authored_objectives: Mapping[str, Any]
) -> str:
    objective_names = _scoring_objective_names(scoring_intent, authored_objectives)
    if not objective_names:
        return "blocksim_fit_error"
    requested = str(scoring_intent.get("primary_progress_metric", "")).strip()
    if requested and requested in objective_names:
        return requested
    if "blocksim_fit_error" in objective_names:
        return "blocksim_fit_error"
    return objective_names[0]


def _normalize_objective_weights(
    raw_objectives: Any, fallback: Mapping[str, Any]
) -> dict[str, float]:
    def _coerce_weight(value: Any) -> float:
        if isinstance(value, Mapping):
            candidate = value.get("weight", 1.0)
        elif isinstance(value, str):
            candidate_text = value.strip().lower()
            if candidate_text in {
                "min",
                "max",
                "minimize",
                "maximize",
                "minimum",
                "maximum",
            }:
                candidate = 1.0
            else:
                candidate = value
        else:
            candidate = value
        try:
            return float(candidate or 1.0)
        except (TypeError, ValueError):
            return 1.0

    if isinstance(raw_objectives, Mapping):
        single_name = str(
            raw_objectives.get("name")
            or raw_objectives.get("metric")
            or raw_objectives.get("objective")
            or ""
        ).strip()
        if single_name:
            return {single_name: _coerce_weight(raw_objectives)}
        normalized = {
            str(key): _coerce_weight(value)
            for key, value in raw_objectives.items()
            if str(key).strip()
        }
        if normalized:
            return normalized
    if isinstance(raw_objectives, Sequence) and not isinstance(
        raw_objectives, (str, bytes)
    ):
        normalized: dict[str, float] = {}
        for item in raw_objectives:
            if not isinstance(item, Mapping):
                continue
            name = str(
                item.get("name") or item.get("metric") or item.get("objective") or ""
            ).strip()
            if not name:
                continue
            normalized[name] = _coerce_weight(item)
        if normalized:
            return normalized
    return {str(key): float(value) for key, value in fallback.items()}


def _normalize_acceptance_rules(raw_rules: Any) -> dict[str, Any]:
    if isinstance(raw_rules, Mapping):
        return dict(raw_rules)
    if isinstance(raw_rules, str):
        candidate = raw_rules.strip()
        return {"rules": [candidate]} if candidate else {}
    if isinstance(raw_rules, Sequence) and not isinstance(raw_rules, (str, bytes)):
        rules = [str(item).strip() for item in raw_rules if str(item).strip()]
        return {"rules": rules} if rules else {}
    return {}


def _normalize_redesign_policy(raw_policy: Any) -> dict[str, Any]:
    if isinstance(raw_policy, Mapping):
        return dict(raw_policy)
    if isinstance(raw_policy, str):
        candidate = raw_policy.strip()
        return {"summary": candidate} if candidate else {}
    if isinstance(raw_policy, Sequence) and not isinstance(raw_policy, (str, bytes)):
        steps = [str(item).strip() for item in raw_policy if str(item).strip()]
        return {"steps": steps} if steps else {}
    return {}


def _normalize_scoring_intent(
    raw_scoring_intent: Any,
    *,
    objectives: Mapping[str, Any],
) -> dict[str, Any]:
    scoring_intent = (
        dict(raw_scoring_intent) if isinstance(raw_scoring_intent, Mapping) else {}
    )
    scoring_intent["acceptance_rules"] = _normalize_acceptance_rules(
        scoring_intent.get("acceptance_rules", {})
    )
    scoring_intent["redesign_policy"] = _normalize_redesign_policy(
        scoring_intent.get("redesign_policy", {})
    )
    targets = scoring_intent.get("targets", {})
    scoring_intent["targets"] = dict(targets) if isinstance(targets, Mapping) else {}
    derived_metrics = scoring_intent.get("derived_metrics", [])
    scoring_intent["derived_metrics"] = [
        dict(item) for item in derived_metrics or [] if isinstance(item, Mapping)
    ]
    scoring_intent["primary_progress_metric"] = _resolve_primary_progress_metric(
        scoring_intent,
        objectives,
    )
    return scoring_intent


def _split_non_surface_parameter_bounds(
    raw_bounds: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    surface_bounds: dict[str, Any] = {}
    extracted_hints: dict[str, Any] = {}
    for raw_key, raw_value in dict(raw_bounds or {}).items():
        key = str(raw_key).strip()
        key_suffix = key.split(".")[-1].strip()
        if (
            key in _NON_SURFACE_PARAMETER_KEYS
            or key_suffix in _NON_SURFACE_PARAMETER_KEYS
        ):
            extracted_hints[key] = raw_value
            continue
        surface_bounds[key] = raw_value
    return surface_bounds, extracted_hints


def _split_non_surface_discrete_choices(
    raw_choices: Sequence[Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    surface_choices: list[dict[str, Any]] = []
    extracted_hints: list[dict[str, Any]] = []
    for item in raw_choices or ():
        if not isinstance(item, Mapping):
            continue
        choice = dict(item)
        parameter = str(
            choice.get("parameter") or choice.get("config_key") or ""
        ).strip()
        parameter_suffix = parameter.split(".")[-1].strip() if parameter else ""
        if (
            parameter in _NON_SURFACE_DISCRETE_KEYS
            or parameter_suffix in _NON_SURFACE_DISCRETE_KEYS
            or any(
                parameter_suffix.endswith(token)
                for token in ("algorithm", "policy", "strategy", "model")
            )
        ):
            extracted_hints.append(choice)
            continue
        surface_choices.append(choice)
    return surface_choices, extracted_hints


def _expand_attachment_paths(raw_paths: Sequence[str | Path]) -> list[Path]:
    expanded: list[Path] = []
    for raw_path in raw_paths:
        candidate = Path(raw_path).expanduser().resolve()
        if candidate.is_dir():
            for child in sorted(
                path for path in candidate.rglob("*") if path.is_file()
            ):
                expanded.append(child.resolve())
        else:
            expanded.append(candidate)
    deduped: list[Path] = []
    seen: set[str] = set()
    for item in expanded:
        key = str(item)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def _parse_json(path: Path) -> dict[str, Any]:
    payload = json.loads(_read_text(path))
    if isinstance(payload, dict):
        return payload
    return {"value": payload}


def _parse_jsonl(path: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    line_count = 0
    with path.open("r", encoding="utf-8-sig", errors="replace") as handle:
        for raw_line in handle:
            stripped = raw_line.strip()
            if not stripped:
                continue
            line_count += 1
            if len(rows) >= _PREVIEW_ROW_LIMIT:
                continue
            try:
                payload = json.loads(stripped)
            except json.JSONDecodeError:
                payload = {"raw": stripped}
            rows.append(payload if isinstance(payload, dict) else {"value": payload})
    return {
        "line_count": line_count,
        "preview_rows": rows,
    }


def _parse_csv(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[dict[str, Any]] = []
        row_count = 0
        for row in reader:
            row_count += 1
            if len(rows) < _PREVIEW_ROW_LIMIT:
                rows.append({str(key): value for key, value in dict(row).items()})
    return {
        "columns": list(reader.fieldnames or []),
        "row_count": row_count,
        "preview_rows": rows,
    }


def _parse_pdf(path: Path) -> dict[str, Any]:
    if importlib.util.find_spec("pypdf") is None:
        raise RuntimeError("pdf_parser_dependency_missing:pypdf")
    reader_module = importlib.import_module("pypdf")
    reader = reader_module.PdfReader(str(path))
    pages = []
    for page in list(reader.pages)[: min(len(reader.pages), 3)]:
        pages.append(_trim_text(page.extract_text() or "", limit=1200))
    return {
        "page_count": int(len(reader.pages)),
        "text_excerpt": "\n\n".join(item for item in pages if item).strip(),
    }


def _parse_docx(path: Path) -> dict[str, Any]:
    if importlib.util.find_spec("docx") is None:
        raise RuntimeError("docx_parser_dependency_missing:docx")
    docx_module = importlib.import_module("docx")
    document = docx_module.Document(str(path))
    paragraphs = [
        _trim_text(paragraph.text, limit=400)
        for paragraph in document.paragraphs
        if str(paragraph.text).strip()
    ]
    return {
        "paragraph_count": int(len(document.paragraphs)),
        "text_excerpt": "\n".join(paragraphs[:10]).strip(),
    }


def _parse_xlsx(path: Path) -> dict[str, Any]:
    if importlib.util.find_spec("openpyxl") is None:
        raise RuntimeError("xlsx_parser_dependency_missing:openpyxl")
    openpyxl = importlib.import_module("openpyxl")
    workbook = openpyxl.load_workbook(
        filename=str(path), read_only=True, data_only=True
    )
    previews: list[dict[str, Any]] = []
    for sheet in workbook.worksheets[:3]:
        rows = []
        iterator = sheet.iter_rows(values_only=True)
        for _, row in zip(range(_PREVIEW_ROW_LIMIT), iterator):
            rows.append([cell for cell in row])
        previews.append(
            {
                "sheet": str(sheet.title),
                "preview_rows": rows,
            }
        )
    return {
        "sheet_names": [str(sheet.title) for sheet in workbook.worksheets],
        "sheet_previews": previews,
    }


def _parse_attachment_file(
    path: Path,
) -> tuple[AttachmentRecord, dict[str, Any] | None]:
    suffix = path.suffix.lower()
    extracted_ref = f"evidence://{path.name}"
    if suffix not in _SUPPORTED_SUFFIXES:
        record = AttachmentRecord(
            path=str(path),
            media_type="application/octet-stream",
            parser="unsupported",
            sha256=build_attachment_record(path, parser="unsupported").sha256,
            status="unsupported",
            warnings=("unsupported_attachment_type",),
            extracted_ref=extracted_ref,
        )
        return record, None

    record = build_attachment_record(path, parser=suffix.lstrip(".") or "file")
    record = AttachmentRecord(
        path=record.path,
        media_type=record.media_type,
        parser=record.parser,
        sha256=record.sha256,
        status="ok",
        warnings=tuple(),
        extracted_ref=extracted_ref,
    )

    if suffix in {".txt", ".md"}:
        return record, {
            "kind": suffix.lstrip("."),
            "path": str(path),
            "text_excerpt": _trim_text(_read_text(path)),
        }
    if suffix == ".json":
        parsed = _parse_json(path)
        return record, {
            "kind": "json",
            "path": str(path),
            "top_level_keys": sorted(parsed.keys()),
            "payload": parsed,
            "text_excerpt": _trim_text(json.dumps(parsed, indent=2, ensure_ascii=True)),
        }
    if suffix == ".jsonl":
        parsed_jsonl = _parse_jsonl(path)
        return record, {
            "kind": "jsonl",
            "path": str(path),
            **parsed_jsonl,
        }
    if suffix == ".csv":
        return record, {
            "kind": "csv",
            "path": str(path),
            **_parse_csv(path),
        }
    if suffix == ".pdf":
        return record, {
            "kind": "pdf",
            "path": str(path),
            **_parse_pdf(path),
        }
    if suffix == ".docx":
        return record, {
            "kind": "docx",
            "path": str(path),
            **_parse_docx(path),
        }
    if suffix == ".xlsx":
        return record, {
            "kind": "xlsx",
            "path": str(path),
            **_parse_xlsx(path),
        }
    return record, None


def _evidence_surface_guidance(evidence_pack: EvidencePack) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for item in evidence_pack.extracted_items:
        if not isinstance(item, Mapping):
            continue
        if str(item.get("kind", "")).strip().lower() != "json":
            continue
        payload = item.get("payload")
        if not isinstance(payload, Mapping):
            continue
        for key in (
            "enabled_modules",
            "package_first_targets",
            "canonical_parameter_bounds",
            "canonical_discrete_choices",
            "suggested_objectives",
            "suggested_scoring_intent",
        ):
            value = payload.get(key)
            if value in (None, "", [], {}):
                continue
            merged[key] = value
    return merged


def _apply_evidence_surface_guidance(
    payload: Mapping[str, Any],
    *,
    evidence_pack: EvidencePack,
) -> dict[str, Any]:
    normalized = dict(payload)
    guidance = _evidence_surface_guidance(evidence_pack)
    if not guidance:
        return normalized

    if (
        not normalized.get("enabled_modules")
        and isinstance(guidance.get("enabled_modules"), Sequence)
        and not isinstance(guidance.get("enabled_modules"), (str, bytes))
    ):
        normalized["enabled_modules"] = list(guidance["enabled_modules"])

    parameter_bounds = normalized.get("parameter_bounds")
    if (
        (not isinstance(parameter_bounds, Mapping) or not dict(parameter_bounds))
        and isinstance(guidance.get("canonical_parameter_bounds"), Mapping)
        and dict(guidance["canonical_parameter_bounds"])
    ):
        normalized["parameter_bounds"] = dict(guidance["canonical_parameter_bounds"])

    guidance_choices = guidance.get("canonical_discrete_choices")
    current_choices = (
        list(normalized.get("discrete_choices", []) or [])
        if isinstance(normalized.get("discrete_choices", []), Sequence)
        and not isinstance(normalized.get("discrete_choices", []), (str, bytes))
        else []
    )
    if (
        isinstance(guidance_choices, Sequence)
        and not isinstance(guidance_choices, (str, bytes))
        and guidance_choices
        and (
            not current_choices
            or not all(
                isinstance(item, Mapping) and str(item.get("parameter", "")).strip()
                for item in current_choices
            )
        )
    ):
        normalized["discrete_choices"] = list(guidance_choices)

    guidance_objectives = guidance.get("suggested_objectives")
    current_objectives = (
        list(normalized.get("objectives", []) or [])
        if isinstance(normalized.get("objectives", []), Sequence)
        and not isinstance(normalized.get("objectives", []), (str, bytes))
        else []
    )
    if (
        isinstance(guidance_objectives, Sequence)
        and not isinstance(guidance_objectives, (str, bytes))
        and guidance_objectives
        and (
            not current_objectives
            or not all(
                isinstance(item, Mapping) and str(item.get("name", "")).strip()
                for item in current_objectives
            )
        )
    ):
        normalized["objectives"] = list(guidance_objectives)

    scoring_intent = (
        dict(normalized.get("scoring_intent", {}) or {})
        if isinstance(normalized.get("scoring_intent", {}), Mapping)
        else {}
    )
    suggested_scoring = guidance.get("suggested_scoring_intent")
    if isinstance(suggested_scoring, Mapping):
        for key, value in dict(suggested_scoring).items():
            if key in {
                "objectives",
                "primary_progress_metric",
                "derived_metrics",
                "acceptance_rules",
                "redesign_policy",
                "targets",
                "parameter_priors",
            }:
                scoring_intent[key] = value
                continue
            if scoring_intent.get(key) not in (None, "", [], {}):
                continue
            scoring_intent[key] = value
        if scoring_intent:
            normalized["scoring_intent"] = scoring_intent

    if isinstance(guidance.get("package_first_targets"), Sequence) and not isinstance(
        guidance.get("package_first_targets"), (str, bytes)
    ):
        package_targets = [
            str(item).strip()
            for item in guidance["package_first_targets"]
            if str(item).strip()
        ]
        if package_targets:
            normalized["component_overrides"] = list(package_targets)
            raw_component_intents = normalized.get("component_intents")
            if isinstance(raw_component_intents, Sequence) and not isinstance(
                raw_component_intents, (str, bytes)
            ):
                filtered_intents: list[Any] = []
                target_set = {item.lower() for item in package_targets}
                for item in raw_component_intents:
                    if isinstance(item, Mapping):
                        component_name = (
                            str(
                                item.get("component")
                                or item.get("name")
                                or item.get("component_name")
                                or ""
                            )
                            .strip()
                            .lower()
                        )
                        if component_name in target_set:
                            filtered_intents.append(dict(item))
                    elif isinstance(item, str):
                        lowered = item.lower()
                        if any(target in lowered for target in target_set):
                            filtered_intents.append(item)
                if not filtered_intents:
                    filtered_intents = [
                        {
                            "component": target,
                            "name": target,
                            "intent": f"Implement bounded package-first {target} behavior from evidence guidance.",
                        }
                        for target in package_targets
                    ]
                normalized["component_intents"] = filtered_intents

    return normalized


def _discovery_report_from_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
) -> tuple[str, dict[str, Any] | None]:
    metadata = dict(benchmark_metadata or {})
    mode = normalize_discovery_mode(metadata.get("discovery_mode"))
    if not bool(metadata.get("parameter_surface_discovery_enabled", False)):
        mode = "off"
    raw_report = metadata.get("parameter_surface_discovery_report")
    report = dict(raw_report) if isinstance(raw_report, Mapping) else None
    if mode == "off":
        return mode, None
    return mode, sanitize_parameter_surface_discovery_report(
        report, discovery_mode=mode
    )


def _discovery_prompt_guidance(
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    mode, report = _discovery_report_from_metadata(benchmark_metadata)
    if mode != "suggest" or not report:
        return {}
    if report.get("integrity_status") == "hash_mismatch":
        return {}
    canonical_bounds = dict(report.get("selected_for_guidance_bounds", {}) or {})
    if not canonical_bounds:
        canonical_bounds = dict(report.get("suggested_canonical_bounds", {}) or {})
    if not canonical_bounds:
        return {}
    return {
        "canonical_parameter_bounds": canonical_bounds,
        "selected_keys": [
            str(key)
            for key in report.get("selected_keys", []) or []
            if str(key) in canonical_bounds
        ],
        "discovery_mode": "suggest",
    }


def _prompt_safe_discovery_report(report: Mapping[str, Any]) -> dict[str, Any]:
    prompt_report = dict(report)
    prompt_report.pop("provenance_summary", None)
    return prompt_report


def _apply_parameter_surface_discovery_guidance(
    payload: Mapping[str, Any],
    *,
    discovery_report: Mapping[str, Any] | None,
    discovery_mode: str,
) -> dict[str, Any]:
    """Apply advisory discovery to Stage-0 payloads without bypassing compiler gates."""
    mode = normalize_discovery_mode(discovery_mode)
    discovery_report = sanitize_parameter_surface_discovery_report(
        discovery_report, discovery_mode=mode
    )
    if mode == "off" or not isinstance(discovery_report, Mapping):
        return dict(payload)
    normalized = dict(payload)
    if mode != "suggest":
        return normalized
    metadata = dict(normalized.get("metadata", {}) or {})
    metadata["parameter_surface_discovery_report"] = _prompt_safe_discovery_report(
        discovery_report
    )
    metadata["parameter_surface_discovery_mode"] = mode
    normalized["metadata"] = metadata
    if discovery_report.get("integrity_status") == "hash_mismatch":
        return normalized
    current_bounds = normalized.get("parameter_bounds")
    if isinstance(current_bounds, Mapping) and dict(current_bounds):
        return normalized
    canonical_bounds = dict(
        discovery_report.get("selected_for_guidance_bounds", {}) or {}
    )
    if not canonical_bounds:
        canonical_bounds = dict(
            discovery_report.get("suggested_canonical_bounds", {}) or {}
        )
    if canonical_bounds:
        normalized["parameter_bounds"] = canonical_bounds
    return normalized


def _ensure_parameter_surface_discovery_metadata(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    metadata = dict(benchmark_metadata or {})
    mode = normalize_discovery_mode(metadata.get("discovery_mode"))
    enabled = bool(metadata.get("parameter_surface_discovery_enabled", False))
    if not enabled or mode == "off":
        return metadata
    if isinstance(metadata.get("parameter_surface_discovery_report"), Mapping):
        return metadata
    guidance = _evidence_surface_guidance(evidence_pack)
    report = discover_parameter_surface(
        ObjectiveParameterSurfaceRequest(
            request_text=request_text,
            enabled_modules=tuple(
                str(item)
                for item in guidance.get("enabled_modules", []) or []
                if str(item).strip()
            ),
            enabled_capabilities=tuple(
                str(item)
                for item in guidance.get("package_first_targets", []) or []
                if str(item).strip()
            ),
            scoring_intent=(
                dict(guidance.get("suggested_scoring_intent", {}) or {})
                if isinstance(guidance.get("suggested_scoring_intent"), Mapping)
                else {}
            ),
            objectives=tuple(guidance.get("suggested_objectives", []) or ()),
            raw_requested_bounds=(
                dict(guidance.get("canonical_parameter_bounds", {}) or {})
                if isinstance(guidance.get("canonical_parameter_bounds"), Mapping)
                else {}
            ),
            discovery_mode=mode,
            metadata=metadata,
        )
    ).to_dict()
    metadata["parameter_surface_discovery_report"] = report
    return metadata


def _normalize_requested_capabilities(
    payload: Mapping[str, Any], enabled_modules: Sequence[str]
) -> tuple[str, ...]:
    requested = payload.get("requested_capabilities")
    if isinstance(requested, list):
        values = [str(item).strip() for item in requested if str(item).strip()]
        if values:
            return tuple(values)
    return tuple(str(item) for item in enabled_modules)


def _coerce_parameter_bounds_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return {}
    normalized: dict[str, Any] = {}
    for index, item in enumerate(raw, start=1):
        if not isinstance(item, Mapping):
            continue
        raw_key = (
            item.get("parameter")
            or item.get("key")
            or item.get("name")
            or item.get("metric")
        )
        if not str(raw_key or "").strip():
            continue
        key = str(raw_key).strip()
        component_name = str(item.get("component", "")).strip()
        if component_name and "." not in key:
            key = f"{component_name}.{key}"
        bounds = item.get("bounds") or item.get("range")
        if (
            bounds is None
            and item.get("min") is not None
            and item.get("max") is not None
        ):
            bounds = [item.get("min"), item.get("max")]
        if bounds is None:
            bounds = item.get("value")
        normalized[key or f"parameter_{index}"] = bounds
    return normalized


def _coerce_component_overrides_payload(raw: Any) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        return dict(raw)
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return {}
    normalized: dict[str, Any] = {}
    for index, item in enumerate(raw, start=1):
        if isinstance(item, Mapping):
            key = str(
                item.get("name")
                or item.get("component")
                or item.get("component_name")
                or item.get("id")
                or f"override_{index}"
            ).strip()
            normalized[key] = dict(item)
        elif str(item).strip():
            normalized[f"override_{index}"] = {"name": str(item).strip()}
    return normalized


def _normalize_top_level_constraints(
    raw: Any,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return [], []
    normalized: list[dict[str, Any]] = []
    narrative: list[str] = []
    for item in raw:
        if isinstance(item, Mapping):
            metric = str(item.get("metric", "")).strip()
            expression = str(item.get("expression", "")).strip()
            if metric or expression:
                normalized.append(dict(item))
                continue
            name = str(item.get("name", "constraint")).strip() or "constraint"
            value = item.get("value")
            if value is None:
                rendered = json.dumps(dict(item), ensure_ascii=True)
            elif isinstance(value, (list, tuple)):
                rendered = ", ".join(
                    str(entry) for entry in value if str(entry).strip()
                )
            else:
                rendered = str(value).strip()
            narrative.append(f"{name}: {rendered}".strip(": "))
            continue
        text = str(item).strip()
        if text:
            narrative.append(text)
    return normalized, narrative


def _model_hint(chain_profile: str, request_text: str, summary: str) -> str:
    haystack = " ".join([str(chain_profile), str(request_text), str(summary)]).lower()
    if "bitcoin" in haystack or "utxo" in haystack:
        return "bitcoin"
    return "ethereum"


def _orchestration_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
) -> dict[str, Any]:
    return _shared_orchestration_metadata(benchmark_metadata)


def _orchestration_rules(benchmark_metadata: Mapping[str, Any] | None) -> list[str]:
    return _shared_orchestration_rules(
        benchmark_metadata,
        task_label="request-build task",
        final_artifact="JSON object",
    )


def _build_orchestration_task_kind(
    benchmark_metadata: Mapping[str, Any] | None,
) -> str:
    orchestration = _orchestration_metadata(benchmark_metadata)
    return (
        str(
            orchestration.get(
                "orchestration_session_label", "request_build_orchestration"
            )
        ).strip()
        or "request_build_orchestration"
    )


def _merge_build_session_metadata(
    benchmark_metadata: Mapping[str, Any] | None,
    *,
    session_id: str | None,
) -> dict[str, Any]:
    merged = dict(benchmark_metadata or {})
    normalized_session_id = str(session_id or "").strip()
    if normalized_session_id and not str(merged.get("build_session_id", "")).strip():
        merged["build_session_id"] = normalized_session_id
    return merged


def _should_reuse_build_session_for_verifier(
    *,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    worker_cwd: str | None,
    verifier_client: WorkerClient | None,
    verifier_name: str | None,
    verifier_bundle_paths: Sequence[str],
    verifier_bundle_manifest_path: str | None,
    verifier_cwd: str | None,
) -> bool:
    if verifier_client is None or verifier_client is not worker_client:
        return False
    if (
        str(verifier_name or worker_name or "").strip()
        != str(worker_name or "").strip()
    ):
        return False
    resolved_worker_cwd = str(Path(worker_cwd or Path.cwd()).resolve())
    resolved_verifier_cwd = str(
        Path(verifier_cwd or worker_cwd or Path.cwd()).resolve()
    )
    if resolved_worker_cwd != resolved_verifier_cwd:
        return False
    active_verifier_bundle_paths = tuple(
        str(item) for item in (verifier_bundle_paths or bundle_paths)
    )
    if tuple(str(item) for item in bundle_paths) != active_verifier_bundle_paths:
        return False
    active_verifier_bundle_manifest_path = (
        verifier_bundle_manifest_path
        if verifier_bundle_manifest_path is not None
        else bundle_manifest_path
    )
    return (
        str(bundle_manifest_path or "").strip()
        == str(active_verifier_bundle_manifest_path or "").strip()
    )


def _prompt_context(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    manifest_path: str | None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    extracted_items = [dict(item) for item in evidence_pack.extracted_items[:12]]
    context = {
        "request_text": request_text,
        "source_manifest": manifest_path,
        "evidence_warnings": list(evidence_pack.warnings),
        "unresolved_gaps": list(evidence_pack.unresolved_gaps),
        "evidence_items": extracted_items,
        "capability_context": build_runtime_capability_prompt_context(),
        "orchestration_metadata": _orchestration_metadata(benchmark_metadata),
    }
    discovery_guidance = _discovery_prompt_guidance(benchmark_metadata)
    if discovery_guidance:
        context["parameter_surface_discovery_guidance"] = discovery_guidance
    return context


def _design_prompt(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    manifest_path: str | None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    known = sorted(known_components())
    context = _prompt_context(
        request_text=request_text,
        evidence_pack=evidence_pack,
        manifest_path=manifest_path,
        benchmark_metadata=benchmark_metadata,
    )
    instructions = {
        "required_keys": [
            "summary",
            "chain_profile",
            "requested_capabilities",
            "enabled_modules",
            "component_overrides",
            "parameter_bounds",
            "discrete_choices",
            "objectives",
            "constraints",
            "interaction_template",
            "assumptions",
            "unresolved_gaps",
            "evidence_confidence",
            "component_intents",
            "scoring_intent",
        ],
        "known_enabled_modules_only": known,
        "rules": [
            "Return one JSON object only.",
            "Do not use markdown fences or prose outside the JSON object.",
            "enabled_modules must contain only known built-in modules from known_enabled_modules_only.",
            "If the request implies new logic outside the built-in modules, record it in component_intents instead of inventing a new enabled module.",
            "parameter_bounds values must be [min, max] numeric pairs.",
            "discrete_choices items must have component, parameter, and options keys.",
            "Use config keys from parameter_registry_fragment for parameter_bounds and discrete_choices; do not invent synonyms when a canonical key is available.",
            "If the evidence includes canonical_parameter_bounds, canonical_discrete_choices, suggested_objectives, or suggested_scoring_intent, treat them as the preferred bounded optimization surface and copy them into the output unless they directly conflict with the request.",
            "Do not leave parameter_bounds, discrete_choices, objectives, or scoring_intent empty when the evidence already provides canonical benchmark guidance for them.",
            "If you need to mention simulation duration or topology hints that are not runtime-effective tunables, keep them concise and separate from the main optimization surface when possible.",
            "Choose objectives that can be optimized from runtime KPI outputs whenever possible.",
            "Set scoring_intent.primary_progress_metric to the main objective key.",
            "When the request defines custom success criteria, encode them in scoring_intent.derived_metrics, scoring_intent.objectives, scoring_intent.acceptance_rules, and scoring_intent.redesign_policy.",
            "scoring_intent.objectives may use per-objective records with name, expression, weight, and direction when simple KPI weights are not sufficient.",
            "Put narrative safety or determinism requirements in assumptions instead of scoring_intent.constraints whenever they are not numeric scoring constraints.",
            "Prefer structured scoring_intent.acceptance_rules with all_of/any_of metric/operator/value entries; if no numeric threshold is grounded in the evidence, omit the rule instead of inventing a placeholder.",
            "Use the default interaction template unless the request clearly requires another supported template.",
            *_FIDELITY_GUARDRAIL_RULES,
            *_orchestration_rules(benchmark_metadata),
        ],
        "parameter_registry_fragment": parameter_registry_prompt_fragment(),
    }
    return "\n".join(
        [
            "You are the DT engine Stage-0 intake planner.",
            "Convert the user request and evidence into a bounded problem-formulation payload for a blockchain digital twin build.",
            "Return JSON only.",
            json.dumps(
                {"instructions": instructions, "context": context},
                indent=2,
                ensure_ascii=True,
            ),
        ]
    )


def _problem_formulation_verifier_prompt(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    candidate_payload: Mapping[str, Any],
    manifest_path: str | None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    context = _prompt_context(
        request_text=request_text,
        evidence_pack=evidence_pack,
        manifest_path=manifest_path,
        benchmark_metadata=benchmark_metadata,
    )
    instructions = {
        "required_keys": [
            "verdict",
            "confidence",
            "required_fixes",
            "strengths",
        ],
        "rules": [
            "Return one JSON object only.",
            "Use PASS when the candidate is grounded in the provided evidence and stays within the bounded Stage-0 contract.",
            "Use FAIL only for concrete evidence or contract mismatches.",
            "required_fixes must be short concrete bullets when verdict is FAIL.",
            "FAIL if parameter_bounds or discrete_choices use keys that are outside parameter_registry_fragment without a clear evidence-grounded reason.",
            "FAIL if the evidence provides canonical_parameter_bounds, canonical_discrete_choices, suggested_objectives, or suggested_scoring_intent and the candidate leaves those corresponding fields empty or replaces them with weaker narrative placeholders.",
            "FAIL if scoring_intent.constraints or scoring_intent.acceptance_rules contain narrative prose that should live in assumptions instead of the scoring surface.",
            "FAIL if the candidate positively claims faithful, protocol-faithful, exact, per-node, event-driven, or BlockSim-equivalent fidelity for the shipped core runtime instead of framing those terms as limitations or unsupported targets.",
            *_orchestration_rules(benchmark_metadata),
        ],
        "parameter_registry_fragment": parameter_registry_prompt_fragment(),
    }
    return "\n".join(
        [
            "You are the DT engine Stage-0 evaluation verifier.",
            "Review the candidate problem formulation against the request and evidence.",
            "Return JSON only.",
            json.dumps(
                {
                    "instructions": instructions,
                    "context": context,
                    "candidate_problem_formulation": dict(candidate_payload),
                },
                indent=2,
                ensure_ascii=True,
            ),
        ]
    )


def _problem_formulation_refinement_prompt(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    candidate_payload: Mapping[str, Any],
    required_fixes: Sequence[str],
    manifest_path: str | None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> str:
    context = _prompt_context(
        request_text=request_text,
        evidence_pack=evidence_pack,
        manifest_path=manifest_path,
        benchmark_metadata=benchmark_metadata,
    )
    instructions = {
        "rules": [
            "Return one corrected JSON object only.",
            "Do not include markdown fences or explanatory prose.",
            "Preserve valid fields from the candidate unless a required fix forces a change.",
            "Address every required fix concretely.",
            "Keep parameter_bounds and discrete_choices on canonical config keys from parameter_registry_fragment.",
            "If the evidence contains canonical_parameter_bounds, canonical_discrete_choices, suggested_objectives, or suggested_scoring_intent, use those values directly unless a required fix or the request itself forces a narrow adjustment.",
            "Use structured scoring_intent.acceptance_rules when possible; move narrative requirements to assumptions.",
            "If a numeric threshold is not grounded, omit that acceptance rule instead of inventing one.",
            *_FIDELITY_GUARDRAIL_RULES,
            *_orchestration_rules(benchmark_metadata),
        ],
        "parameter_registry_fragment": parameter_registry_prompt_fragment(),
    }
    return "\n".join(
        [
            "You are the DT engine Stage-0 evaluation refinement worker.",
            "Correct the candidate problem formulation so it satisfies the compiler-owned Stage-0 contract.",
            "Return JSON only.",
            json.dumps(
                {
                    "instructions": instructions,
                    "context": context,
                    "candidate_problem_formulation": dict(candidate_payload),
                    "required_fixes": [
                        str(item) for item in required_fixes if str(item).strip()
                    ],
                },
                indent=2,
                ensure_ascii=True,
            ),
        ]
    )


def _compile_problem_formulation(
    *,
    payload: Mapping[str, Any],
    request_text: str,
    evidence_pack: EvidencePack,
    worker_name: str,
    lineage_id: str,
    revision: int,
    verifier_name: str | None = None,
    verifier_verdict: Mapping[str, Any] | None = None,
    worker_session_id: str | None = None,
    verifier_session_id: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> ProblemFormulation:
    request_summary = _sanitize_fidelity_limitation_text(
        str(payload.get("summary", "")).strip() or _trim_text(request_text, limit=240)
    )
    chain_profile = _coerce_chain_profile(payload.get("chain_profile"))
    model_hint = _model_hint(chain_profile, request_text, request_summary)
    defaults = DesignSpec.default_for_model(model_hint).normalize()
    requested_capabilities = _normalize_requested_capabilities(
        payload, defaults.enabled_modules
    )
    component_overrides = _coerce_component_overrides_payload(
        payload.get("component_overrides", {})
    )
    normalized_constraints, narrative_constraints = _normalize_top_level_constraints(
        payload.get("constraints") or []
    )
    payload_assumptions = [
        _sanitize_fidelity_limitation_text(item)
        for item in payload.get("assumptions", []) or []
        if str(item).strip()
    ]

    authored_design = DesignSpec.from_dict(
        {
            "enabled_modules": payload.get("enabled_modules")
            or list(defaults.enabled_modules),
            "parameter_bounds": _coerce_parameter_bounds_payload(
                payload.get("parameter_bounds")
            )
            or dict(defaults.parameter_bounds),
            "objectives": _normalize_objective_weights(
                payload.get("objectives"),
                defaults.objectives,
            ),
            "constraints": normalized_constraints,
            "discrete_choices": payload.get("discrete_choices") or [],
            "component_overrides": component_overrides,
            "interaction_template": payload.get("interaction_template")
            or defaults.interaction_template
            or DEFAULT_INTERACTION_TEMPLATE,
        }
    ).normalize()
    filtered_parameter_bounds, non_surface_parameter_hints = (
        _split_non_surface_parameter_bounds(authored_design.parameter_bounds)
    )
    filtered_discrete_choices, non_surface_discrete_hints = (
        _split_non_surface_discrete_choices(authored_design.discrete_choices)
    )
    parameter_surface = compile_parameter_surface(
        parameter_bounds=filtered_parameter_bounds,
        discrete_choices=filtered_discrete_choices,
        compatibility_lane=False,
    )

    known = set(known_components())
    filtered_modules = [
        item for item in authored_design.enabled_modules if item in known
    ]
    unknown_modules = [
        item for item in authored_design.enabled_modules if item not in known
    ]
    component_intents: list[dict[str, Any]] = []
    for item in payload.get("component_intents", []) or []:
        if isinstance(item, Mapping):
            component_intents.append(dict(item))
            continue
        if str(item).strip():
            component_intents.append({"name": str(item).strip()})
    for module_name in unknown_modules:
        component_intents.append(
            {
                "name": module_name,
                "reason": "requested capability is not a built-in module",
                "source": "enabled_modules",
            }
        )
    if not filtered_modules:
        filtered_modules = list(defaults.enabled_modules)

    normalized_component_intents = [
        _apply_component_intent_defaults(
            item,
            discrete_choices=tuple(
                dict(choice)
                for choice in parameter_surface.discrete_choices
                if isinstance(choice, Mapping)
            ),
        )
        for item in component_intents
    ]

    return ProblemFormulation(
        artifact_kind="problem_formulation",
        lineage_id=lineage_id,
        revision=revision,
        summary=request_summary,
        chain_profile=chain_profile,
        requested_capabilities=requested_capabilities,
        enabled_modules=tuple(filtered_modules),
        component_overrides=component_overrides,
        parameter_bounds=dict(parameter_surface.parameter_bounds),
        discrete_choices=tuple(
            dict(item) for item in parameter_surface.discrete_choices
        ),
        interaction_template=authored_design.interaction_template
        or DEFAULT_INTERACTION_TEMPLATE,
        assumptions=tuple(
            dict.fromkeys(
                [
                    *payload_assumptions,
                    *[
                        _sanitize_fidelity_limitation_text(item)
                        for item in narrative_constraints
                    ],
                ]
            )
        ),
        unresolved_gaps=tuple(
            _sanitize_fidelity_limitation_text(item)
            for item in payload.get("unresolved_gaps", []) or []
        ),
        evidence_confidence=_clamp_confidence(payload.get("evidence_confidence", 0.0)),
        component_intents=tuple(normalized_component_intents),
        metadata={
            "request_native": True,
            "worker": worker_name,
            "verifier_worker": verifier_name,
            "verification_outcome": _verification_outcome(verifier_verdict),
            "worker_session_id": str(worker_session_id or "").strip(),
            "verifier_session_id": str(verifier_session_id or "").strip(),
            "verifier_verdict": dict(verifier_verdict or {}),
            "evidence_warnings": list(evidence_pack.warnings),
            "non_surface_parameter_hints": dict(non_surface_parameter_hints),
            "non_surface_discrete_hints": list(non_surface_discrete_hints),
            "raw_payload": dict(payload),
            **dict(benchmark_metadata or {}),
        },
    )


def _normalize_stage0_verifier_verdict(payload: str | Mapping[str, Any]) -> Any:
    if isinstance(payload, Mapping):
        return verdict_from_mapping(payload)
    parsed = extract_json(str(payload or ""))
    if not isinstance(parsed, Mapping):
        raise RuntimeError("stage0_verifier_invalid_json")
    return verdict_from_mapping(parsed)


def _verification_outcome(verifier_verdict: Mapping[str, Any] | None) -> str:
    if not verifier_verdict:
        return "not_run"
    verdict = str(verifier_verdict.get("verdict", "")).strip().upper()
    if verdict == "PASS":
        return "pass"
    if verdict:
        return "rejected"
    return "not_run"


def _invoke_problem_formulation_worker(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    lineage_id: str,
    manifest_path: str | None,
    task_id: str,
    worker_cwd: str | None = None,
    session_id: str | None = None,
    required_fixes: Sequence[str] = (),
    candidate_payload: Mapping[str, Any] | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], Any]:
    request_metadata = _merge_build_session_metadata(
        benchmark_metadata,
        session_id=session_id,
    )
    task_kind = _build_orchestration_task_kind(request_metadata)
    if candidate_payload is None and not required_fixes:
        prompt = _design_prompt(
            request_text=request_text,
            evidence_pack=evidence_pack,
            manifest_path=manifest_path,
            benchmark_metadata=request_metadata,
        )
    else:
        prompt = _problem_formulation_refinement_prompt(
            request_text=request_text,
            evidence_pack=evidence_pack,
            candidate_payload=dict(candidate_payload or {}),
            required_fixes=required_fixes,
            manifest_path=manifest_path,
            benchmark_metadata=request_metadata,
        )
    response = worker_client.invoke(
        WorkerRequest(
            worker=str(worker_name),
            prompt=prompt,
            task_id=task_id,
            cwd=str(Path(worker_cwd or Path.cwd()).resolve()),
            bundle_paths=tuple(str(item) for item in bundle_paths),
            bundle_manifest_path=bundle_manifest_path,
            task_kind=task_kind,
            session_id=session_id,
            resume_session=bool(session_id),
            output_schema=_PROBLEM_FORMULATION_OUTPUT_SCHEMA,
            output_contract_name="request_build_orchestration",
            require_session_id_on_success=True,
            metadata={
                "role": "stage0_request_build_orchestrator",
                "orchestration_role": "stage0_request_build_orchestrator",
                "lineage_id": lineage_id,
                **request_metadata,
            },
        )
    )
    if not response.success:
        raise RuntimeError(
            "stage0_worker_failed:"
            + str(response.metadata.get("transport_status", "unknown"))
        )
    payload = extract_json(response.text)
    if not isinstance(payload, dict):
        raise RuntimeError("stage0_design_brief_invalid_json")
    return payload, response


def _review_problem_formulation_payload(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    candidate_payload: Mapping[str, Any],
    verifier_client: WorkerClient | None,
    worker_name: str,
    verifier_name: str | None,
    verifier_bundle_paths: Sequence[str],
    verifier_bundle_manifest_path: str | None,
    lineage_id: str,
    strict_verification: bool,
    manifest_path: str | None,
    verifier_cwd: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    session_id: str | None = None,
    reuse_build_session: bool = False,
) -> dict[str, Any]:
    if verifier_client is None:
        if strict_verification:
            raise RuntimeError("request_native_requires_verifier_worker")
        return {}
    response = verifier_client.invoke(
        WorkerRequest(
            worker=str(verifier_name or worker_name or "codex"),
            prompt=_problem_formulation_verifier_prompt(
                request_text=request_text,
                evidence_pack=evidence_pack,
                candidate_payload=candidate_payload,
                manifest_path=manifest_path,
                benchmark_metadata=benchmark_metadata,
            ),
            task_id="stage0-intake-evaluation-verification",
            cwd=str(Path(verifier_cwd or Path.cwd()).resolve()),
            bundle_paths=tuple(str(item) for item in verifier_bundle_paths),
            bundle_manifest_path=verifier_bundle_manifest_path,
            task_kind=_build_orchestration_task_kind(benchmark_metadata),
            session_id=session_id,
            resume_session=bool(reuse_build_session and str(session_id or "").strip()),
            output_schema=_PROBLEM_FORMULATION_VERDICT_SCHEMA,
            output_contract_name="request_build_orchestration_verdict",
            require_session_id_on_success=bool(reuse_build_session),
            metadata={
                "role": "stage0_evaluation_verifier",
                "lineage_id": lineage_id,
                **dict(benchmark_metadata or {}),
            },
        )
    )
    if not response.success:
        raise RuntimeError(
            "stage0_verifier_failed:"
            + str(response.metadata.get("transport_status", "unknown"))
        )
    verdict = _normalize_stage0_verifier_verdict(response.text)
    return {
        "verdict": verdict.verdict,
        "confidence": float(verdict.confidence),
        "required_fixes": list(verdict.required_fixes),
        "strengths": list(verdict.strengths),
        "metadata": dict(verdict.metadata),
        "worker": verifier_name,
        "session_id": (
            str(session_id or "").strip() or str(response.session_id or "").strip()
            if reuse_build_session
            else response.session_id
        ),
    }


def author_problem_formulation(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    lineage_id: str,
    revision: int,
    verifier_client: WorkerClient | None = None,
    verifier_name: str | None = None,
    verifier_bundle_paths: Sequence[str] = (),
    verifier_bundle_manifest_path: str | None = None,
    strict_verification: bool = False,
    manifest_path: str | None = None,
    worker_cwd: str | None = None,
    verifier_cwd: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> tuple[ProblemFormulation, EvaluationContract, DesignBrief]:
    benchmark_metadata = _ensure_parameter_surface_discovery_metadata(
        request_text=request_text,
        evidence_pack=evidence_pack,
        benchmark_metadata=benchmark_metadata,
    )
    payload, response = _invoke_problem_formulation_worker(
        request_text=request_text,
        evidence_pack=evidence_pack,
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        lineage_id=lineage_id,
        manifest_path=manifest_path,
        task_id="stage0-request-build-orchestration",
        worker_cwd=worker_cwd,
        benchmark_metadata=benchmark_metadata,
    )
    payload = _apply_evidence_surface_guidance(payload, evidence_pack=evidence_pack)
    discovery_mode, discovery_report = _discovery_report_from_metadata(
        benchmark_metadata
    )
    payload = _apply_parameter_surface_discovery_guidance(
        payload,
        discovery_report=discovery_report,
        discovery_mode=discovery_mode,
    )
    current_session_id = response.session_id
    verifier_verdict: dict[str, Any] = {}
    last_compile_error: Exception | None = None
    reuse_verifier_session = _should_reuse_build_session_for_verifier(
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        worker_cwd=worker_cwd,
        verifier_client=verifier_client,
        verifier_name=verifier_name,
        verifier_bundle_paths=verifier_bundle_paths,
        verifier_bundle_manifest_path=verifier_bundle_manifest_path,
        verifier_cwd=verifier_cwd,
    )

    for attempt in range(_STAGE0_REFINEMENT_ATTEMPTS + 1):
        active_benchmark_metadata = _merge_build_session_metadata(
            benchmark_metadata,
            session_id=current_session_id,
        )
        verifier_verdict = _review_problem_formulation_payload(
            request_text=request_text,
            evidence_pack=evidence_pack,
            candidate_payload=payload,
            verifier_client=verifier_client,
            worker_name=worker_name,
            verifier_name=verifier_name,
            verifier_bundle_paths=verifier_bundle_paths,
            verifier_bundle_manifest_path=verifier_bundle_manifest_path,
            lineage_id=lineage_id,
            strict_verification=strict_verification,
            manifest_path=manifest_path,
            verifier_cwd=verifier_cwd,
            benchmark_metadata=active_benchmark_metadata,
            session_id=current_session_id if reuse_verifier_session else None,
            reuse_build_session=reuse_verifier_session,
        )
        if verifier_verdict and verifier_verdict.get("verdict") != "PASS":
            if attempt >= _STAGE0_REFINEMENT_ATTEMPTS:
                if strict_verification:
                    raise RuntimeError(
                        "stage0_verifier_rejected:"
                        + ";".join(
                            str(item)
                            for item in verifier_verdict.get("required_fixes", [])
                        )
                    )
                break
            payload, response = _invoke_problem_formulation_worker(
                request_text=request_text,
                evidence_pack=evidence_pack,
                worker_client=worker_client,
                worker_name=worker_name,
                bundle_paths=bundle_paths,
                bundle_manifest_path=bundle_manifest_path,
                lineage_id=lineage_id,
                manifest_path=manifest_path,
                task_id=f"stage0-request-build-orchestration-refinement-{attempt + 1}",
                worker_cwd=worker_cwd,
                session_id=current_session_id,
                required_fixes=tuple(
                    str(item)
                    for item in verifier_verdict.get("required_fixes", []) or []
                ),
                candidate_payload=payload,
                benchmark_metadata=_merge_build_session_metadata(
                    benchmark_metadata,
                    session_id=current_session_id,
                ),
            )
            payload = _apply_evidence_surface_guidance(
                payload, evidence_pack=evidence_pack
            )
            payload = _apply_parameter_surface_discovery_guidance(
                payload,
                discovery_report=discovery_report,
                discovery_mode=discovery_mode,
            )
            current_session_id = response.session_id or current_session_id
            continue

        try:
            problem_formulation = _compile_problem_formulation(
                payload=payload,
                request_text=request_text,
                evidence_pack=evidence_pack,
                worker_name=worker_name,
                lineage_id=lineage_id,
                revision=revision,
                verifier_name=verifier_name,
                verifier_verdict=verifier_verdict,
                worker_session_id=current_session_id,
                verifier_session_id=str(verifier_verdict.get("session_id", "")).strip(),
                benchmark_metadata=active_benchmark_metadata,
            )
            evaluation_contract = compile_evaluation_contract(
                lineage_id=lineage_id,
                revision=revision,
                raw_payload=payload,
                compatibility_lane=False,
                metadata={
                    "request_native": True,
                    "worker": worker_name,
                    "verifier_worker": verifier_name,
                    "verification_outcome": _verification_outcome(verifier_verdict),
                    "worker_session_id": str(current_session_id or "").strip(),
                    "verifier_session_id": str(
                        verifier_verdict.get("session_id", "")
                    ).strip(),
                    "raw_payload": dict(payload),
                    **active_benchmark_metadata,
                },
            )
            design_brief = problem_formulation_to_design_brief(
                problem_formulation,
                evaluation_contract=evaluation_contract,
                metadata={
                    "request_native": True,
                    "worker": worker_name,
                    "verifier_worker": verifier_name,
                    "verification_outcome": _verification_outcome(verifier_verdict),
                    "worker_session_id": str(current_session_id or "").strip(),
                    "verifier_session_id": str(
                        verifier_verdict.get("session_id", "")
                    ).strip(),
                    "raw_payload": dict(payload),
                    "verifier_verdict": verifier_verdict,
                    **active_benchmark_metadata,
                },
            )
            return problem_formulation, evaluation_contract, design_brief
        except Exception as exc:
            last_compile_error = exc
            if attempt >= _STAGE0_REFINEMENT_ATTEMPTS:
                raise
            compiler_fix = (
                "Compiler rejected the current JSON: "
                + str(exc)
                + ". Normalize scoring/objective/acceptance content into canonical JSON."
            )
            payload, response = _invoke_problem_formulation_worker(
                request_text=request_text,
                evidence_pack=evidence_pack,
                worker_client=worker_client,
                worker_name=worker_name,
                bundle_paths=bundle_paths,
                bundle_manifest_path=bundle_manifest_path,
                lineage_id=lineage_id,
                manifest_path=manifest_path,
                task_id=f"stage0-request-build-orchestration-compile-fix-{attempt + 1}",
                worker_cwd=worker_cwd,
                session_id=current_session_id,
                required_fixes=tuple(
                    [
                        *(
                            str(item)
                            for item in verifier_verdict.get("required_fixes", []) or []
                        ),
                        compiler_fix,
                    ]
                ),
                candidate_payload=payload,
                benchmark_metadata=_merge_build_session_metadata(
                    benchmark_metadata,
                    session_id=current_session_id,
                ),
            )
            payload = _apply_evidence_surface_guidance(
                payload, evidence_pack=evidence_pack
            )
            current_session_id = response.session_id or current_session_id

    if last_compile_error is not None:
        raise last_compile_error
    raise RuntimeError("stage0_problem_formulation_unresolved")


def author_design_brief(
    *,
    request_text: str,
    evidence_pack: EvidencePack,
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None,
    lineage_id: str,
    revision: int,
    manifest_path: str | None = None,
    worker_cwd: str | None = None,
    verifier_cwd: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> DesignBrief:
    _, _, design_brief = author_problem_formulation(
        request_text=request_text,
        evidence_pack=evidence_pack,
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        lineage_id=lineage_id,
        revision=revision,
        manifest_path=manifest_path,
        worker_cwd=worker_cwd,
        verifier_cwd=verifier_cwd,
        benchmark_metadata=benchmark_metadata,
    )
    return design_brief


def run_request_intake(
    *,
    request_text: str,
    attachments: Sequence[str | Path],
    worker_client: WorkerClient,
    worker_name: str,
    bundle_paths: Sequence[str],
    bundle_manifest_path: str | None = None,
    verifier_client: WorkerClient | None = None,
    verifier_name: str | None = None,
    verifier_bundle_paths: Sequence[str] = (),
    verifier_bundle_manifest_path: str | None = None,
    strict_verification: bool = False,
    manifest_path: str | None = None,
    lineage_id: str | None = None,
    revision: int = 1,
    worker_cwd: str | None = None,
    verifier_cwd: str | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
) -> IntakeArtifacts:
    normalized_request = str(request_text or "").strip()
    expanded_attachments = _expand_attachment_paths(attachments)
    if not normalized_request and not expanded_attachments:
        raise ValueError("request_native_intake_requires_request_or_attachments")

    lineage = lineage_id or deterministic_lineage_id(
        "request_native",
        normalized_request,
        str(manifest_path or ""),
        [str(item) for item in expanded_attachments],
    )
    attachment_records: list[AttachmentRecord] = []
    extracted_items: list[dict[str, Any]] = []
    warnings: list[str] = []
    unresolved_gaps: list[str] = []

    if normalized_request:
        extracted_items.append(
            {
                "kind": "request_text",
                "path": None,
                "text_excerpt": _trim_text(normalized_request),
            }
        )
    else:
        unresolved_gaps.append("request_text_missing")

    for path in expanded_attachments:
        record, extracted = _parse_attachment_file(path)
        attachment_records.append(record)
        if record.status != "ok":
            warnings.append(f"{record.status}:{path.name}")
        if extracted is not None:
            extracted_items.append(extracted)

    if not extracted_items:
        raise RuntimeError("request_native_intake_produced_no_usable_evidence")

    request_envelope = RequestEnvelope(
        artifact_kind="request_envelope",
        lineage_id=lineage,
        revision=revision,
        request_text=normalized_request,
        input_mode="request_native",
        source_manifest=manifest_path,
        attachments=tuple(attachment_records),
        metadata={
            "canonical_mode": True,
            "request_native": True,
        },
    )
    evidence_pack = EvidencePack(
        artifact_kind="evidence_pack",
        lineage_id=lineage,
        revision=revision,
        extracted_items=tuple(extracted_items),
        warnings=tuple(warnings),
        unresolved_gaps=tuple(unresolved_gaps),
        metadata={"request_native": True},
    )
    problem_formulation, evaluation_contract, design_brief = author_problem_formulation(
        request_text=normalized_request,
        evidence_pack=evidence_pack,
        worker_client=worker_client,
        worker_name=worker_name,
        bundle_paths=bundle_paths,
        bundle_manifest_path=bundle_manifest_path,
        verifier_client=verifier_client,
        verifier_name=verifier_name,
        verifier_bundle_paths=verifier_bundle_paths,
        verifier_bundle_manifest_path=verifier_bundle_manifest_path,
        strict_verification=strict_verification,
        lineage_id=lineage,
        revision=revision,
        manifest_path=manifest_path,
        worker_cwd=worker_cwd,
        verifier_cwd=verifier_cwd,
        benchmark_metadata=benchmark_metadata,
    )
    return IntakeArtifacts(
        request_envelope=request_envelope,
        evidence_pack=evidence_pack,
        problem_formulation=problem_formulation,
        evaluation_contract=evaluation_contract,
        design_brief=design_brief,
    )


__all__ = [
    "IntakeArtifacts",
    "author_design_brief",
    "author_problem_formulation",
    "run_request_intake",
]
