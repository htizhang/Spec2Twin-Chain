"""Compiler-owned problem/evaluation normalization helpers."""

from __future__ import annotations

import ast
import json
import re
from typing import Any, Iterable, Mapping, Sequence

from dt_builder_backend.catalog.kpi_extractors import supported_kpi_names

from .contracts import (
    ARTIFACT_SCHEMA_V1,
    DesignBrief,
    EvaluationContract,
    ProblemFormulation,
    ScoringSpec,
    stable_content_hash,
    utc_now_iso,
)
from .normalization_assets import normalization_asset_hit, resolve_normalization_asset

_ACTION_PREFIXES = (
    "maximize",
    "maximise",
    "minimize",
    "minimise",
    "optimize",
    "optimise",
    "improve",
    "reduce",
    "increase",
    "target",
)
_SUPPORTED_KPIS = frozenset(
    {
        *supported_kpi_names("core_block_v1"),
        *supported_kpi_names("btc_block_v1"),
        *supported_kpi_names("evm_pos_block_v1"),
        *supported_kpi_names("evm_pow_block_v1"),
        *supported_kpi_names("solana_block_v1"),
        *supported_kpi_names("tendermint_block_v1"),
    }
)
_EXPR_DT_KPI_PATTERN = re.compile(r"dt_kpis\.([A-Za-z_][A-Za-z0-9_]*)")
_EXPR_TARGET_PATTERN = re.compile(r"targets\.([A-Za-z_][A-Za-z0-9_]*)")
_SYMBOLIC_THRESHOLD_PATTERN = re.compile(r"\bthreshold\b", flags=re.IGNORECASE)
_EVAL_ALLOWED_ROOTS = {
    "baseline_kpis",
    "derived",
    "dt_kpis",
    "episode_kpis",
    "metadata",
    "objectives",
    "raw",
    "targets",
}
_EVAL_SAFE_FUNCTIONS = {"abs", "clamp", "max", "min", "round"}
_EVAL_ALLOWED_BINOPS = (
    ast.Add,
    ast.Div,
    ast.Mod,
    ast.Mult,
    ast.Pow,
    ast.Sub,
)
_EVAL_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)
_EVAL_ALLOWED_BOOLOPS = (ast.And, ast.Or)
_EVAL_ALLOWED_CMPOPS = (
    ast.Eq,
    ast.Gt,
    ast.GtE,
    ast.Lt,
    ast.LtE,
    ast.NotEq,
)
_POLICY_ONLY_METRIC_TOKENS = (
    "determinism_mismatch",
    "determinism_violation",
    "deterministic_replay_mismatch",
    "dry_run_missing_prefixed_telemetry",
    "dry_run_required_telemetry",
    "fixed_seed_repeat_runs",
    "illegal_overlay_mutation",
    "non_runtime_mutation",
    "non_runtime_state_mutation",
    "overlay_writes_outside_allowed_prefixes",
    "prefixed_runtime_write_violation",
    "prefixed_runtime_write_violations",
    "overlay_component_count",
    "prefixed_runtime_key_violation",
    "prefix_write_violation",
    "required_overlay_component_count",
    "required_prefixed_telemetry",
)


def _slug(text: Any) -> str:
    raw = str(text or "").strip().lower()
    raw = re.sub(r"[^a-z0-9_.\s-]+", "_", raw)
    raw = raw.replace(".", "_").replace("-", "_")
    raw = re.sub(r"\s+", "_", raw)
    raw = re.sub(r"_+", "_", raw).strip("_")
    while True:
        removed = False
        for prefix in _ACTION_PREFIXES:
            token = f"{prefix}_"
            if raw.startswith(token):
                raw = raw[len(token) :].strip("_")
                removed = True
        if not removed:
            break
    return raw


def _record_asset_hit(
    asset_hits: list[dict[str, Any]] | None,
    *,
    observed_value: Any,
    asset_type: str,
) -> str | None:
    if asset_hits is None:
        return None
    asset = resolve_normalization_asset(observed_value, asset_type=asset_type)
    if asset is None:
        return None
    hit = normalization_asset_hit(asset=asset, observed_value=observed_value)
    signature = (
        str(hit.get("asset_id", "")),
        str(hit.get("observed_value", "")),
        str(hit.get("canonical_value", "")),
    )
    existing = {
        (
            str(item.get("asset_id", "")),
            str(item.get("observed_value", "")),
            str(item.get("canonical_value", "")),
        )
        for item in asset_hits
    }
    if signature not in existing:
        asset_hits.append(hit)
    return str(hit.get("canonical_value", "")).strip() or None


def canonical_metric_name(
    name: Any,
    *,
    asset_hits: list[dict[str, Any]] | None = None,
) -> str:
    normalized = _slug(name)
    if not normalized:
        raise ValueError("evaluation_metric_name_required")
    asset_canonical = _record_asset_hit(
        asset_hits,
        observed_value=name,
        asset_type="evaluation",
    )
    if asset_canonical:
        return asset_canonical
    for suffix in ("_abs", "_absolute", "_mape", "_mae", "_rmse", "_mse", "_ape"):
        if normalized.endswith(suffix):
            candidate = canonical_metric_name(
                normalized[: -len(suffix)],
                asset_hits=asset_hits,
            )
            if candidate in _SUPPORTED_KPIS:
                return candidate
    if normalized in _SUPPORTED_KPIS:
        return normalized
    if normalized.endswith("_error"):
        return normalized
    return normalized


def _safe_identifier(
    name: Any, *, asset_hits: list[dict[str, Any]] | None = None
) -> str:
    text = canonical_metric_name(name, asset_hits=asset_hits)
    if not text.replace("_", "").isalnum():
        raise ValueError(f"invalid_evaluation_name:{name}")
    return text


def _policy_metric_reason(*values: Any) -> str:
    for raw in values:
        normalized = _slug(raw)
        if not normalized:
            continue
        for token in _POLICY_ONLY_METRIC_TOKENS:
            if token in normalized:
                return token
    return ""


def _normalize_direction(value: Any, *, objective_name: str) -> str:
    text = str(value or "").strip().lower()
    if text in {"min", "minimize", "minimise", "minimization"}:
        return "min"
    if text in {"max", "maximize", "maximise", "maximization"}:
        return "max"
    return (
        "min"
        if objective_name == "blocksim_fit_error" or objective_name.endswith("_error")
        else "max"
    )


def _weight_from_value(value: Any) -> float:
    if isinstance(value, Mapping):
        raw_weight = value.get("weight", 1.0)
    else:
        raw_weight = value
    try:
        return float(raw_weight)
    except (TypeError, ValueError):
        return 1.0


def _default_expression(metric_name: str, *, target_name: str | None = None) -> str:
    canonical_metric = canonical_metric_name(metric_name)
    canonical_target = (
        canonical_metric_name(target_name) if target_name else canonical_metric
    )
    if canonical_metric == "blocksim_fit_error":
        return "raw.blocksim_fit_error"
    if canonical_metric.endswith("_error"):
        return f"abs(dt_kpis.{canonical_metric[:-6]} - targets.{canonical_target[:-6]})"
    return f"dt_kpis.{canonical_metric}"


def _expression_is_scoring_dsl_safe(expression: str) -> bool:
    try:
        tree = ast.parse(str(expression), mode="eval")
    except SyntaxError:
        return False

    def _validate(node: ast.AST) -> bool:
        if isinstance(node, ast.Expression):
            return _validate(node.body)
        if isinstance(node, ast.Constant):
            return isinstance(node.value, (bool, int, float))
        if isinstance(node, ast.BinOp):
            return (
                isinstance(node.op, _EVAL_ALLOWED_BINOPS)
                and _validate(node.left)
                and _validate(node.right)
            )
        if isinstance(node, ast.UnaryOp):
            return isinstance(node.op, _EVAL_ALLOWED_UNARYOPS) and _validate(
                node.operand
            )
        if isinstance(node, ast.BoolOp):
            return isinstance(node.op, _EVAL_ALLOWED_BOOLOPS) and all(
                _validate(value) for value in node.values
            )
        if isinstance(node, ast.Compare):
            return (
                _validate(node.left)
                and all(isinstance(op, _EVAL_ALLOWED_CMPOPS) for op in node.ops)
                and all(_validate(comparator) for comparator in node.comparators)
            )
        if isinstance(node, ast.Call):
            return (
                isinstance(node.func, ast.Name)
                and node.func.id in _EVAL_SAFE_FUNCTIONS
                and all(_validate(arg) for arg in node.args)
                and all(
                    keyword.arg is not None and _validate(keyword.value)
                    for keyword in node.keywords
                )
            )
        if isinstance(node, ast.Name):
            return node.id in _EVAL_ALLOWED_ROOTS or node.id in _EVAL_SAFE_FUNCTIONS
        if isinstance(node, ast.Attribute):
            root = node
            while isinstance(root, ast.Attribute):
                if not str(root.attr).replace("_", "").isalnum():
                    return False
                root = root.value
            return isinstance(root, ast.Name) and root.id in _EVAL_ALLOWED_ROOTS
        return False

    return _validate(tree)


def _normalize_expression(
    expression: Any,
    *,
    fallback_metric: str,
    warnings: list[str],
    asset_hits: list[dict[str, Any]] | None = None,
) -> str:
    text = str(expression or "").strip()
    if not text:
        return _default_expression(fallback_metric)
    raw_text = text
    text = _EXPR_DT_KPI_PATTERN.sub(
        lambda match: f"dt_kpis.{canonical_metric_name(match.group(1), asset_hits=asset_hits)}",
        text,
    )
    text = _EXPR_TARGET_PATTERN.sub(
        lambda match: f"targets.{canonical_metric_name(match.group(1), asset_hits=asset_hits)}",
        text,
    )
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        tree = None
    if tree is not None:

        class _ExpressionNormalizer(ast.NodeTransformer):
            def visit_Name(self, node: ast.Name) -> ast.AST:
                if node.id in _EVAL_ALLOWED_ROOTS or node.id in _EVAL_SAFE_FUNCTIONS:
                    return node
                candidate = canonical_metric_name(node.id, asset_hits=asset_hits)
                if candidate in _SUPPORTED_KPIS:
                    return ast.copy_location(
                        ast.Attribute(
                            value=ast.Name(id="dt_kpis", ctx=ast.Load()),
                            attr=candidate,
                            ctx=ast.Load(),
                        ),
                        node,
                    )
                return node

            def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
                node = self.generic_visit(node)
                if isinstance(node.value, ast.Name):
                    root = node.value.id
                    candidate = canonical_metric_name(node.attr, asset_hits=asset_hits)
                    if root in {"sim", "sim_kpis"} and candidate in _SUPPORTED_KPIS:
                        return ast.copy_location(
                            ast.Attribute(
                                value=ast.Name(id="dt_kpis", ctx=ast.Load()),
                                attr=candidate,
                                ctx=ast.Load(),
                            ),
                            node,
                        )
                    if root in {"baseline", "target"} and candidate in _SUPPORTED_KPIS:
                        return ast.copy_location(
                            ast.Attribute(
                                value=ast.Name(id="targets", ctx=ast.Load()),
                                attr=candidate,
                                ctx=ast.Load(),
                            ),
                            node,
                        )
                return node

        rewritten = ast.unparse(_ExpressionNormalizer().visit(tree))
        if rewritten:
            text = rewritten
    if text != raw_text:
        warnings.append(f"objective_expression_reference_normalized:{raw_text}:{text}")
    lowered = text.lower()
    if (
        lowered.startswith("objectives.")
        or "minimize_" in lowered
        or "minimise_" in lowered
    ):
        return _default_expression(fallback_metric)
    if not _expression_is_scoring_dsl_safe(text):
        warnings.append(f"objective_expression_normalized:{text}:{fallback_metric}")
        return _default_expression(fallback_metric)
    return text


def _normalize_objective_record(
    raw_name: Any,
    raw_value: Any,
    *,
    warnings: list[str],
    asset_hits: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    raw_name_text = str(raw_name or "").strip()
    objective_name = _safe_identifier(raw_name, asset_hits=asset_hits)
    explicit_expression = (
        str(raw_value.get("expression", "")).strip()
        if isinstance(raw_value, Mapping)
        else ""
    )
    raw_metric_name = (
        raw_value.get("metric", objective_name)
        if isinstance(raw_value, Mapping)
        else objective_name
    )
    fit_target: str | None = None

    def _resolve_error_target(text: Any) -> str | None:
        normalized_hint = _slug(text)
        for prefix in ("fit_", "match_", "calibrate_"):
            if normalized_hint.startswith(prefix):
                candidate = canonical_metric_name(
                    normalized_hint[len(prefix) :],
                    asset_hits=asset_hits,
                )
                if candidate in _SUPPORTED_KPIS:
                    return candidate
        for suffix in (
            "_abs_error",
            "_absolute_error",
            "_deviation",
            "_diff",
            "_difference",
            "_gap",
            "_error",
            "_mape",
            "_mae",
            "_rmse",
            "_mse",
            "_ape",
        ):
            if normalized_hint.endswith(suffix):
                candidate = canonical_metric_name(
                    normalized_hint[: -len(suffix)],
                    asset_hits=asset_hits,
                )
                if candidate in _SUPPORTED_KPIS:
                    return candidate
        return None

    normalized_metric_hint = _slug(raw_metric_name)
    normalized_name_hint = _slug(raw_name_text)
    fit_target = _resolve_error_target(raw_metric_name) or _resolve_error_target(
        raw_name_text
    )
    fit_error_like = any(
        token in normalized_metric_hint or token in normalized_name_hint
        for token in ("fit_error", "calibration_error", "blocksim_fit")
    )
    direction = _normalize_direction(
        raw_value.get("direction") if isinstance(raw_value, Mapping) else None,
        objective_name=fit_target or objective_name,
    )
    if fit_target is not None:
        metric_name = f"{fit_target}_error"
        target_name = fit_target
        direction = "min"
    elif fit_error_like:
        objective_name = "blocksim_fit_error"
        metric_name = "blocksim_fit_error"
        target_name = "blocksim_fit_error"
        direction = "min"
    else:
        metric_name = canonical_metric_name(raw_metric_name, asset_hits=asset_hits)
        target_name = (
            canonical_metric_name(
                raw_value.get("target", metric_name), asset_hits=asset_hits
            )
            if isinstance(raw_value, Mapping) and raw_value.get("target")
            else metric_name
        )
    if not explicit_expression:
        supported_metric = (
            metric_name in _SUPPORTED_KPIS or metric_name == "blocksim_fit_error"
        )
        if not supported_metric and metric_name.endswith("_error"):
            base_metric = canonical_metric_name(metric_name[:-6], asset_hits=asset_hits)
            supported_metric = base_metric in _SUPPORTED_KPIS
        if not supported_metric:
            raise ValueError(f"unsupported_evaluation_metric:{metric_name}")
    expression = _normalize_expression(
        explicit_expression or None,
        fallback_metric=metric_name,
        warnings=warnings,
        asset_hits=asset_hits,
    )
    if raw_name_text and raw_name_text != objective_name:
        warnings.append(f"objective_name_normalized:{raw_name}:{objective_name}")
    return objective_name, {
        "name": objective_name,
        "metric": metric_name,
        "expression": expression,
        "weight": _weight_from_value(raw_value),
        "direction": direction,
        "target": target_name,
    }


def _coerce_objective_records(
    raw_objectives: Any,
    *,
    warnings: list[str],
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    if isinstance(raw_objectives, Mapping):
        single_name = (
            raw_objectives.get("name")
            or raw_objectives.get("metric")
            or raw_objectives.get("objective")
        )
        if single_name:
            name, record = _normalize_objective_record(
                single_name,
                raw_objectives,
                warnings=warnings,
                asset_hits=asset_hits,
            )
            normalized[name] = record
            return normalized
        for raw_name, raw_value in raw_objectives.items():
            name, record = _normalize_objective_record(
                raw_name,
                raw_value,
                warnings=warnings,
                asset_hits=asset_hits,
            )
            normalized[name] = record
        return normalized
    if isinstance(raw_objectives, Sequence) and not isinstance(
        raw_objectives, (str, bytes)
    ):
        for item in raw_objectives:
            if not isinstance(item, Mapping):
                continue
            raw_name = item.get("name") or item.get("metric") or item.get("objective")
            if not raw_name:
                continue
            name, record = _normalize_objective_record(
                raw_name,
                item,
                warnings=warnings,
                asset_hits=asset_hits,
            )
            normalized[name] = record
    return normalized


def _normalize_condition(
    raw: Mapping[str, Any],
    *,
    default_name: str,
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    name = _safe_identifier(raw.get("name", default_name), asset_hits=asset_hits)
    raw_metric = raw.get("metric")
    if raw_metric:
        metric_name = canonical_metric_name(raw_metric, asset_hits=asset_hits)
        expression = _default_expression(metric_name)
    else:
        expression = str(raw.get("expression", "")).strip()
    if not expression:
        raise ValueError(f"evaluation_condition_requires_metric_or_expression:{name}")
    operator = str(raw.get("operator", raw.get("op", "<="))).strip()
    threshold_raw = raw.get("threshold", raw.get("value"))
    threshold = None
    if threshold_raw is not None:
        threshold = float(threshold_raw)
    return {
        "name": name,
        "expression": expression,
        "operator": operator,
        "threshold": threshold,
        "skip_on_error": bool(raw.get("skip_on_error", False)),
        "severity": str(raw.get("severity", "hard")).strip().lower() or "hard",
    }


def _parse_acceptance_text(
    text: str,
    *,
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    candidate = str(text or "").strip()
    if not candidate:
        return None
    match = re.search(
        r"(?P<metric>[A-Za-z0-9_ .-]+?)\s+(?:must|should)\s+(?:stay\s+)?(?P<op>below|under|less than|<=|above|over|greater than|>=)\s+(?P<threshold>-?\d+(?:\.\d+)?)",
        candidate,
        flags=re.IGNORECASE,
    )
    if match is None:
        return None
    metric = canonical_metric_name(match.group("metric"), asset_hits=asset_hits)
    operator_text = match.group("op").lower()
    operator = "<=" if operator_text in {"below", "under", "less than", "<="} else ">="
    return {
        "name": f"acceptance_{metric}",
        "expression": _default_expression(metric),
        "operator": operator,
        "threshold": float(match.group("threshold")),
        "skip_on_error": False,
        "severity": "hard",
    }


def _is_symbolic_threshold_rule(text: str) -> bool:
    candidate = str(text or "").strip()
    if _SYMBOLIC_THRESHOLD_PATTERN.search(candidate) is None:
        return False
    lowered = candidate.lower()
    return any(
        token in lowered
        for token in (
            "<=",
            ">=",
            "<",
            ">",
            "below",
            "under",
            "above",
            "over",
            "less than",
            "greater than",
        )
    )


def _is_narrative_acceptance_rule(text: str) -> bool:
    candidate = str(text or "").strip()
    if not candidate:
        return False
    lowered = candidate.lower()
    if lowered.startswith("do not "):
        return True
    word_count = len([part for part in re.split(r"\s+", candidate) if part])
    if word_count < 2:
        return False
    if any(
        token in lowered
        for token in (
            "blocksim_fit_error",
            "constraint",
            "finite",
            "runtime",
            "simulation",
            "telemetry",
        )
    ):
        return True
    if word_count < 5:
        return False
    return any(
        token in lowered
        for token in (
            "must",
            "should",
            "trend",
            "baseline",
            "deterministic",
            "telemetry",
            "align",
            "remain",
            "acceptance",
        )
    )


def _normalize_acceptance_rules(
    raw_rules: Any,
    *,
    compatibility_lane: bool,
    warnings: list[str],
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if isinstance(raw_rules, Mapping):
        normalized = {
            "require_constraints_satisfied": bool(
                raw_rules.get("require_constraints_satisfied", True)
            ),
            "all_of": [],
            "any_of": [],
            "rules": [],
        }
        for key, target in (
            ("all_of", "all_of"),
            ("all", "all_of"),
            ("any_of", "any_of"),
            ("any", "any_of"),
        ):
            values = raw_rules.get(key, [])
            if not isinstance(values, Sequence) or isinstance(values, (str, bytes)):
                continue
            for index, item in enumerate(values, start=1):
                if isinstance(item, Mapping):
                    normalized[target].append(
                        _normalize_condition(
                            item,
                            default_name=f"{target}_{index}",
                            asset_hits=asset_hits,
                        )
                    )
                elif isinstance(item, str):
                    parsed = _parse_acceptance_text(item, asset_hits=asset_hits)
                    if parsed is not None:
                        normalized[target].append(parsed)
                    elif _is_symbolic_threshold_rule(item):
                        warnings.append(f"acceptance_rule_symbolic_threshold:{item}")
                        normalized["rules"].append(str(item).strip())
                    elif _is_narrative_acceptance_rule(item):
                        warnings.append(f"acceptance_rule_relocated_to_rules:{item}")
                        normalized["rules"].append(str(item).strip())
                    elif compatibility_lane:
                        warnings.append(f"acceptance_rule_not_normalized:{item}")
                        normalized["rules"].append(str(item).strip())
                    else:
                        raise ValueError(f"acceptance_rule_not_normalizable:{item}")
        if not normalized["rules"]:
            normalized.pop("rules")
        return normalized
    if isinstance(raw_rules, str):
        parsed = _parse_acceptance_text(raw_rules, asset_hits=asset_hits)
        if parsed is not None:
            return {
                "require_constraints_satisfied": True,
                "all_of": [parsed],
                "any_of": [],
            }
        if _is_symbolic_threshold_rule(raw_rules):
            warnings.append(f"acceptance_rule_symbolic_threshold:{raw_rules}")
            return {
                "require_constraints_satisfied": True,
                "all_of": [],
                "any_of": [],
                "rules": [str(raw_rules).strip()],
            }
        if _is_narrative_acceptance_rule(raw_rules):
            warnings.append(f"acceptance_rule_relocated_to_rules:{raw_rules}")
            return {
                "require_constraints_satisfied": True,
                "all_of": [],
                "any_of": [],
                "rules": [str(raw_rules).strip()],
            }
        if compatibility_lane:
            warnings.append(f"acceptance_rule_not_normalized:{raw_rules}")
            return {
                "require_constraints_satisfied": True,
                "all_of": [],
                "any_of": [],
                "rules": [raw_rules],
            }
        raise ValueError(f"acceptance_rule_not_normalizable:{raw_rules}")
    if isinstance(raw_rules, Sequence) and not isinstance(raw_rules, (str, bytes)):
        normalized_items: list[dict[str, Any]] = []
        narrative_rules: list[str] = []
        for item in raw_rules:
            if isinstance(item, Mapping):
                normalized_items.append(
                    _normalize_condition(
                        item,
                        default_name="acceptance_rule",
                        asset_hits=asset_hits,
                    )
                )
            elif isinstance(item, str):
                parsed = _parse_acceptance_text(item, asset_hits=asset_hits)
                if parsed is not None:
                    normalized_items.append(parsed)
                elif _is_symbolic_threshold_rule(item):
                    warnings.append(f"acceptance_rule_symbolic_threshold:{item}")
                    narrative_rules.append(str(item).strip())
                elif _is_narrative_acceptance_rule(item):
                    warnings.append(f"acceptance_rule_relocated_to_rules:{item}")
                    narrative_rules.append(str(item).strip())
                elif compatibility_lane:
                    warnings.append(f"acceptance_rule_not_normalized:{item}")
                    narrative_rules.append(str(item).strip())
                else:
                    raise ValueError(f"acceptance_rule_not_normalizable:{item}")
        if normalized_items or narrative_rules:
            return {
                "require_constraints_satisfied": True,
                "all_of": normalized_items,
                "any_of": [],
                "rules": narrative_rules,
            }
        return {}
    return {}


def _normalize_redesign_policy(
    raw_policy: Any,
    *,
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if isinstance(raw_policy, Mapping):
        payload = dict(raw_policy)
        if payload.get("metric"):
            payload["metric"] = canonical_metric_name(
                payload["metric"],
                asset_hits=asset_hits,
            )
        return payload
    if isinstance(raw_policy, str):
        candidate = raw_policy.strip()
        return {"summary": candidate} if candidate else {}
    if isinstance(raw_policy, Sequence) and not isinstance(raw_policy, (str, bytes)):
        steps = [str(item).strip() for item in raw_policy if str(item).strip()]
        return {"steps": steps} if steps else {}
    return {}


def _normalize_targets(
    raw_targets: Any,
    *,
    warnings: list[str],
    asset_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not isinstance(raw_targets, Mapping):
        return {}
    normalized: dict[str, Any] = {}
    for raw_name, raw_value in raw_targets.items():
        name = canonical_metric_name(raw_name, asset_hits=asset_hits)
        if name != str(raw_name).strip():
            warnings.append(f"target_name_normalized:{raw_name}:{name}")
        normalized[name] = raw_value
    return normalized


def _normalize_parameter_priors(raw_priors: Any) -> dict[str, Any]:
    return dict(raw_priors) if isinstance(raw_priors, Mapping) else {}


def _kpi_references(
    *,
    objectives: Mapping[str, Any],
    derived_metrics: Sequence[Mapping[str, Any]],
    constraints: Sequence[Mapping[str, Any]],
    acceptance_rules: Mapping[str, Any],
) -> tuple[str, ...]:
    references: list[str] = []
    for record in objectives.values():
        if isinstance(record, Mapping):
            metric = canonical_metric_name(record.get("metric", record.get("name", "")))
            if metric and metric not in references:
                references.append(metric)
            for match in _EXPR_DT_KPI_PATTERN.findall(
                str(record.get("expression", ""))
            ):
                name = canonical_metric_name(match)
                if name not in references:
                    references.append(name)
    for item in (*derived_metrics, *constraints):
        if not isinstance(item, Mapping):
            continue
        for match in _EXPR_DT_KPI_PATTERN.findall(str(item.get("expression", ""))):
            name = canonical_metric_name(match)
            if name not in references:
                references.append(name)
    for collection in (
        acceptance_rules.get("all_of", []),
        acceptance_rules.get("any_of", []),
    ):
        for item in collection or []:
            if not isinstance(item, Mapping):
                continue
            for match in _EXPR_DT_KPI_PATTERN.findall(str(item.get("expression", ""))):
                name = canonical_metric_name(match)
                if name not in references:
                    references.append(name)
    return tuple(references)


def compile_evaluation_contract(
    *,
    lineage_id: str,
    revision: int,
    raw_payload: Mapping[str, Any],
    compatibility_lane: bool = False,
    metadata: Mapping[str, Any] | None = None,
) -> EvaluationContract:
    warnings: list[str] = []
    errors: list[str] = []
    narrative_constraints: list[str] = []
    policy_only_requirements: list[str] = []
    normalization_asset_hits: list[dict[str, Any]] = []
    scoring_intent = dict(raw_payload.get("scoring_intent", {}) or {})

    try:
        objectives = _coerce_objective_records(
            scoring_intent.get("objectives")
            or scoring_intent.get("objective_specs")
            or raw_payload.get("objectives")
            or {"blocksim_fit_error": 1.0},
            warnings=warnings,
            asset_hits=normalization_asset_hits,
        )
        if not objectives:
            objectives = {
                "blocksim_fit_error": {
                    "name": "blocksim_fit_error",
                    "metric": "blocksim_fit_error",
                    "expression": "raw.blocksim_fit_error",
                    "weight": 1.0,
                    "direction": "min",
                    "target": "blocksim_fit_error",
                }
            }
        filtered_objectives: dict[str, Any] = {}
        for name, record in objectives.items():
            if not isinstance(record, Mapping):
                continue
            reason = _policy_metric_reason(
                name,
                record.get("metric", ""),
                record.get("expression", ""),
            )
            if reason:
                policy_only_requirements.append(f"objective:{name}")
                warnings.append(f"objective_relocated_to_metadata:{name}")
                continue
            filtered_objectives[str(name)] = dict(record)
        objectives = filtered_objectives or {
            "blocksim_fit_error": {
                "name": "blocksim_fit_error",
                "metric": "blocksim_fit_error",
                "expression": "raw.blocksim_fit_error",
                "weight": 1.0,
                "direction": "min",
                "target": "blocksim_fit_error",
            }
        }
        raw_constraint_mappings: list[Mapping[str, Any]] = []
        for item in (
            scoring_intent.get("constraints") or raw_payload.get("constraints") or []
        ):
            if not isinstance(item, Mapping):
                continue
            if item.get("metric") or item.get("expression"):
                reason = _policy_metric_reason(
                    item.get("name", ""),
                    item.get("metric", ""),
                    item.get("expression", ""),
                )
                if reason:
                    label = (
                        str(item.get("name") or item.get("metric") or reason).strip()
                        or reason
                    )
                    policy_only_requirements.append(f"constraint:{label}")
                    warnings.append(f"constraint_relocated_to_metadata:{label}")
                    continue
                raw_constraint_mappings.append(item)
                continue
            name = str(item.get("name", "constraint")).strip() or "constraint"
            value = item.get("value")
            if isinstance(value, (list, tuple)):
                rendered = ", ".join(
                    str(entry) for entry in value if str(entry).strip()
                )
            elif value is None:
                rendered = json.dumps(dict(item), ensure_ascii=True)
            else:
                rendered = str(value).strip()
            narrative_constraints.append(f"{name}: {rendered}".strip(": "))
            warnings.append(f"constraint_mapping_relocated_to_metadata:{name}")
        normalized_constraints = [
            _normalize_condition(
                item,
                default_name=f"constraint_{index}",
                asset_hits=normalization_asset_hits,
            )
            for index, item in enumerate(raw_constraint_mappings, start=1)
        ]
        raw_constraint_strings = [
            item
            for item in (
                scoring_intent.get("constraints")
                or raw_payload.get("constraints")
                or []
            )
            if isinstance(item, str) and item.strip()
        ]
        for item in raw_constraint_strings:
            parsed = _parse_acceptance_text(item, asset_hits=normalization_asset_hits)
            if parsed is not None:
                normalized_constraints.append(parsed)
                warnings.append(f"constraint_string_normalized:{item}")
                continue
            narrative_constraints.append(str(item).strip())
            warnings.append(f"constraint_relocated_to_metadata:{item}")
        constraints = tuple(normalized_constraints)

        filtered_derived_metrics: list[dict[str, Any]] = []
        for item in scoring_intent.get("derived_metrics", []) or []:
            if not isinstance(item, Mapping):
                continue
            reason = _policy_metric_reason(
                item.get("name", ""),
                item.get("metric", ""),
                item.get("expression", ""),
            )
            if reason:
                label = (
                    str(item.get("name") or item.get("metric") or reason).strip()
                    or reason
                )
                policy_only_requirements.append(f"derived_metric:{label}")
                warnings.append(f"derived_metric_relocated_to_metadata:{label}")
                continue
            filtered_derived_metrics.append(dict(item))
        derived_metrics = tuple(filtered_derived_metrics)
        acceptance_rules = _normalize_acceptance_rules(
            scoring_intent.get("acceptance_rules", {}),
            compatibility_lane=compatibility_lane,
            warnings=warnings,
            asset_hits=normalization_asset_hits,
        )
        filtered_acceptance_rules = dict(acceptance_rules)
        for key in ("all_of", "any_of"):
            retained_rules: list[dict[str, Any]] = []
            for item in filtered_acceptance_rules.get(key, []) or []:
                if not isinstance(item, Mapping):
                    continue
                reason = _policy_metric_reason(
                    item.get("name", ""),
                    item.get("metric", ""),
                    item.get("expression", ""),
                )
                if reason:
                    label = (
                        str(item.get("name") or item.get("metric") or reason).strip()
                        or reason
                    )
                    policy_only_requirements.append(f"acceptance_rule:{label}")
                    warnings.append(f"acceptance_rule_relocated_to_metadata:{label}")
                    continue
                retained_rules.append(dict(item))
            filtered_acceptance_rules[key] = retained_rules
        acceptance_rules = filtered_acceptance_rules
        redesign_policy = _normalize_redesign_policy(
            scoring_intent.get("redesign_policy", {}),
            asset_hits=normalization_asset_hits,
        )
        targets = _normalize_targets(
            scoring_intent.get("targets", {}),
            warnings=warnings,
            asset_hits=normalization_asset_hits,
        )
        parameter_priors = _normalize_parameter_priors(
            scoring_intent.get("parameter_priors", {})
        )
        primary_metric = canonical_metric_name(
            scoring_intent.get("primary_progress_metric")
            or (
                "blocksim_fit_error"
                if "blocksim_fit_error" in objectives
                else next(iter(objectives.keys()))
            ),
            asset_hits=normalization_asset_hits,
        )
    except ValueError as exc:
        errors.append(str(exc))
        if not compatibility_lane:
            raise
        objectives = {
            "blocksim_fit_error": {
                "name": "blocksim_fit_error",
                "metric": "blocksim_fit_error",
                "expression": "raw.blocksim_fit_error",
                "weight": 1.0,
                "direction": "min",
                "target": "blocksim_fit_error",
            }
        }
        constraints = tuple()
        derived_metrics = tuple()
        acceptance_rules = {}
        redesign_policy = {}
        targets = {}
        parameter_priors = {}
        primary_metric = "blocksim_fit_error"

    objective_ids = tuple(objectives.keys())
    kpi_refs = _kpi_references(
        objectives=objectives,
        derived_metrics=derived_metrics,
        constraints=constraints,
        acceptance_rules=acceptance_rules,
    )
    return EvaluationContract(
        artifact_kind="evaluation_contract",
        schema_version=ARTIFACT_SCHEMA_V1,
        lineage_id=lineage_id,
        revision=revision,
        objective_ids=objective_ids,
        kpi_references=kpi_refs,
        derived_metrics=derived_metrics,
        objectives=objectives,
        constraints=constraints,
        acceptance_rules=acceptance_rules,
        redesign_policy=redesign_policy,
        primary_progress_metric=primary_metric,
        targets=targets,
        parameter_priors=parameter_priors,
        normalization_warnings=tuple(warnings),
        normalization_errors=tuple(errors),
        metadata={
            **dict(metadata or {}),
            "narrative_constraints": list(narrative_constraints),
            "policy_only_requirements": list(policy_only_requirements),
            "normalization_asset_hits": [
                dict(item) for item in normalization_asset_hits
            ],
        },
    )


def evaluation_contract_to_scoring_intent(
    evaluation_contract: EvaluationContract,
) -> dict[str, Any]:
    scoring_intent = {
        "objective_ids": list(evaluation_contract.objective_ids),
        "objectives": dict(evaluation_contract.objectives),
        "derived_metrics": [dict(item) for item in evaluation_contract.derived_metrics],
        "acceptance_rules": dict(evaluation_contract.acceptance_rules),
        "redesign_policy": dict(evaluation_contract.redesign_policy),
        "targets": dict(evaluation_contract.targets),
        "parameter_priors": dict(evaluation_contract.parameter_priors),
        "primary_progress_metric": str(evaluation_contract.primary_progress_metric),
        "normalization_warnings": list(evaluation_contract.normalization_warnings),
        "normalization_errors": list(evaluation_contract.normalization_errors),
        "normalization_asset_hits": list(
            dict(evaluation_contract.metadata).get("normalization_asset_hits", []) or []
        ),
    }
    narrative_constraints = list(
        dict(evaluation_contract.metadata).get("narrative_constraints", []) or []
    )
    if narrative_constraints:
        scoring_intent["narrative_constraints"] = narrative_constraints
    return scoring_intent


def evaluation_contract_to_scoring_spec(
    evaluation_contract: EvaluationContract,
    *,
    lineage_id: str | None = None,
    revision: int | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> ScoringSpec:
    return ScoringSpec(
        artifact_kind="scoring_spec",
        lineage_id=lineage_id or evaluation_contract.lineage_id,
        revision=int(
            revision if revision is not None else evaluation_contract.revision
        ),
        derived_metrics=tuple(
            dict(item) for item in evaluation_contract.derived_metrics
        ),
        objectives=dict(evaluation_contract.objectives),
        constraints=tuple(dict(item) for item in evaluation_contract.constraints),
        acceptance_rules=dict(evaluation_contract.acceptance_rules),
        primary_progress_metric=str(evaluation_contract.primary_progress_metric),
        redesign_policy=dict(evaluation_contract.redesign_policy),
        metadata={
            "targets": dict(evaluation_contract.targets),
            "parameter_priors": dict(evaluation_contract.parameter_priors),
            "normalization_warnings": list(evaluation_contract.normalization_warnings),
            "narrative_constraints": list(
                dict(evaluation_contract.metadata).get("narrative_constraints", [])
                or []
            ),
            "normalization_asset_hits": list(
                dict(evaluation_contract.metadata).get("normalization_asset_hits", [])
                or []
            ),
            **dict(metadata or {}),
        },
    )


def build_evaluation_gate_report(
    evaluation_contract: EvaluationContract,
    *,
    problem_formulation: ProblemFormulation | None = None,
    stage: str = "request_native",
    source: str = "compiler",
    raw_payload: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    report = {
        "artifact_kind": "evaluation_gate_report",
        "schema_version": ARTIFACT_SCHEMA_V1,
        "lineage_id": evaluation_contract.lineage_id,
        "revision": int(evaluation_contract.revision),
        "created_at_utc": utc_now_iso(),
        "stage": str(stage),
        "source": str(source),
        "status": (
            "error"
            if evaluation_contract.normalization_errors
            else ("warning" if evaluation_contract.normalization_warnings else "ok")
        ),
        "primary_progress_metric": str(evaluation_contract.primary_progress_metric),
        "objective_ids": list(evaluation_contract.objective_ids),
        "kpi_references": list(evaluation_contract.kpi_references),
        "problem_formulation_hash": (
            problem_formulation.to_dict().get("content_hash", "")
            if problem_formulation is not None
            else ""
        ),
        "evaluation_contract_hash": evaluation_contract.to_dict().get(
            "content_hash", ""
        ),
        "normalization_warnings": list(evaluation_contract.normalization_warnings),
        "normalization_errors": list(evaluation_contract.normalization_errors),
        "warnings": list(evaluation_contract.normalization_warnings),
        "errors": list(evaluation_contract.normalization_errors),
        "narrative_constraints": list(
            dict(evaluation_contract.metadata).get("narrative_constraints", []) or []
        ),
        "normalization_asset_hits": list(
            dict(evaluation_contract.metadata).get("normalization_asset_hits", []) or []
        ),
        "raw_payload": dict(raw_payload or {}),
    }
    report["content_hash"] = stable_content_hash(report)
    return report


def problem_formulation_to_design_brief(
    problem_formulation: ProblemFormulation,
    *,
    evaluation_contract: EvaluationContract,
    metadata: Mapping[str, Any] | None = None,
) -> DesignBrief:
    objective_weights = {
        str(name): float(
            value.get("weight", 1.0) if isinstance(value, Mapping) else value
        )
        for name, value in evaluation_contract.objectives.items()
    }
    scoring_intent = evaluation_contract_to_scoring_intent(evaluation_contract)
    return DesignBrief(
        artifact_kind="design_brief",
        schema_version=problem_formulation.schema_version,
        lineage_id=problem_formulation.lineage_id,
        revision=problem_formulation.revision,
        summary=problem_formulation.summary,
        chain_profile=problem_formulation.chain_profile,
        requested_capabilities=problem_formulation.requested_capabilities,
        enabled_modules=problem_formulation.enabled_modules,
        component_overrides=dict(problem_formulation.component_overrides),
        parameter_bounds=dict(problem_formulation.parameter_bounds),
        discrete_choices=tuple(
            dict(item) for item in problem_formulation.discrete_choices
        ),
        objectives=objective_weights,
        constraints=tuple(dict(item) for item in evaluation_contract.constraints),
        interaction_template=problem_formulation.interaction_template,
        assumptions=problem_formulation.assumptions,
        unresolved_gaps=problem_formulation.unresolved_gaps,
        evidence_confidence=float(problem_formulation.evidence_confidence),
        component_intents=tuple(
            dict(item) for item in problem_formulation.component_intents
        ),
        scoring_intent=scoring_intent,
        metadata={
            **dict(problem_formulation.metadata),
            **dict(metadata or {}),
            "problem_formulation_hash": problem_formulation.to_dict().get(
                "content_hash", ""
            ),
            "evaluation_contract_hash": evaluation_contract.to_dict().get(
                "content_hash", ""
            ),
            "evaluation_normalization_warnings": list(
                evaluation_contract.normalization_warnings
            ),
        },
    )


def problem_formulation_from_design_brief(
    design_brief: DesignBrief,
    *,
    metadata: Mapping[str, Any] | None = None,
) -> ProblemFormulation:
    return ProblemFormulation(
        artifact_kind="problem_formulation",
        schema_version=design_brief.schema_version,
        lineage_id=design_brief.lineage_id,
        revision=design_brief.revision,
        summary=design_brief.summary,
        chain_profile=design_brief.chain_profile,
        requested_capabilities=design_brief.requested_capabilities,
        enabled_modules=design_brief.enabled_modules,
        component_overrides=dict(design_brief.component_overrides),
        parameter_bounds=dict(design_brief.parameter_bounds),
        discrete_choices=tuple(dict(item) for item in design_brief.discrete_choices),
        interaction_template=design_brief.interaction_template,
        assumptions=design_brief.assumptions,
        unresolved_gaps=design_brief.unresolved_gaps,
        evidence_confidence=float(design_brief.evidence_confidence),
        component_intents=tuple(dict(item) for item in design_brief.component_intents),
        metadata={**dict(design_brief.metadata), **dict(metadata or {})},
    )


def evaluation_contract_from_design_brief(
    design_brief: DesignBrief,
    *,
    compatibility_lane: bool,
    metadata: Mapping[str, Any] | None = None,
) -> EvaluationContract:
    raw_payload = {
        "objectives": dict(design_brief.objectives),
        "constraints": [dict(item) for item in design_brief.constraints],
        "scoring_intent": dict(design_brief.scoring_intent),
    }
    return compile_evaluation_contract(
        lineage_id=design_brief.lineage_id,
        revision=design_brief.revision,
        raw_payload=raw_payload,
        compatibility_lane=compatibility_lane,
        metadata=metadata,
    )


__all__ = [
    "ARTIFACT_SCHEMA_V1",
    "build_evaluation_gate_report",
    "canonical_metric_name",
    "compile_evaluation_contract",
    "evaluation_contract_from_design_brief",
    "evaluation_contract_to_scoring_intent",
    "evaluation_contract_to_scoring_spec",
    "problem_formulation_from_design_brief",
    "problem_formulation_to_design_brief",
]
