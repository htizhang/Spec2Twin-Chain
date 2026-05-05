"""Compiled scoring DSL helpers for package-scoped Stage-2 evaluation.

This module is the authoritative enforcement boundary for the scoring DSL.
Upstream draft normalization in :mod:`dt_builder_research.pipeline_skeleton`
may rewrite convenience shorthand and reject obviously unsupported constructs,
but every compiled scoring expression is reparsed here, validated against the
allowed AST surface, and evaluated without ``eval`` / ``exec``.

That two-layer contract matters:

* the front-line sanitizer improves ergonomics and drops clearly invalid input
  earlier in the research pipeline;
* this module owns the final safety and semantics guarantees for package-scoped
  Stage-2 scoring, constraints, and acceptance evaluation.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
import re
from typing import Any, Callable, Dict, Mapping, Sequence

from dt_builder_backend.catalog.kpi_extractors import (
    kpi_support_level,
    supported_kpi_names,
)

from .contracts import ScoringSpec, stable_content_hash, utc_now_iso
from .evaluation import canonical_metric_name

_ALLOWED_ROOTS = {
    "baseline_kpis",
    "derived",
    "dt_kpis",
    "episode_kpis",
    "metadata",
    "objectives",
    "raw",
    "targets",
}
_SAFE_FUNCTIONS: Dict[str, Callable[..., float]] = {
    "abs": lambda value: abs(float(value)),
    "avg": lambda *values: (sum(float(item) for item in values) / max(1, len(values))),
    "average": lambda *values: (
        sum(float(item) for item in values) / max(1, len(values))
    ),
    "clamp": lambda value, low, high: max(min(float(value), float(high)), float(low)),
    "max": lambda *values: max(float(item) for item in values),
    "mean": lambda *values: (sum(float(item) for item in values) / max(1, len(values))),
    "min": lambda *values: min(float(item) for item in values),
    "round": lambda value, digits=0: float(round(float(value), int(float(digits)))),
    "sum": lambda *values: sum(float(item) for item in values),
}
_ALLOWED_BINOPS = (
    ast.Add,
    ast.Div,
    ast.Mod,
    ast.Mult,
    ast.Pow,
    ast.Sub,
)
_ALLOWED_UNARYOPS = (ast.UAdd, ast.USub)
_ALLOWED_BOOLOPS = (ast.And, ast.Or)
_ALLOWED_CMPOPS = (
    ast.Eq,
    ast.Gt,
    ast.GtE,
    ast.Lt,
    ast.LtE,
    ast.NotEq,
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


class ScoringDslError(ValueError):
    """Raised when authored scoring content cannot be compiled safely."""


@dataclass(frozen=True)
class ScoringEvaluation:
    derived_metrics: Dict[str, float]
    objective_values: Dict[str, float]
    objective_weights: Dict[str, float]
    objective_directions: Dict[str, str]
    constraints_satisfied: bool
    violations: list[Dict[str, Any]]
    constraint_ratio: float
    acceptance_passed: bool
    acceptance_active: bool
    acceptance_details: Dict[str, Any]
    primary_progress_metric: str
    primary_progress_value: float | None
    metric_values: Dict[str, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "derived_metrics": dict(self.derived_metrics),
            "objective_values": dict(self.objective_values),
            "objective_weights": dict(self.objective_weights),
            "objective_directions": dict(self.objective_directions),
            "constraints_satisfied": bool(self.constraints_satisfied),
            "violations": [dict(item) for item in self.violations],
            "constraint_ratio": float(self.constraint_ratio),
            "acceptance_passed": bool(self.acceptance_passed),
            "acceptance_active": bool(self.acceptance_active),
            "acceptance_details": dict(self.acceptance_details),
            "primary_progress_metric": self.primary_progress_metric,
            "primary_progress_value": self.primary_progress_value,
            "metric_values": dict(self.metric_values),
        }


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _to_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


def _safe_name(text: Any) -> str:
    name = str(text or "").strip()
    if not name:
        raise ScoringDslError("scoring_name_required")
    if not name.replace("_", "").replace(".", "").isalnum():
        raise ScoringDslError(f"invalid_scoring_name:{name}")
    return name


def _objective_direction(objective_name: str) -> str:
    normalized = str(objective_name).strip().lower()
    if normalized == "blocksim_fit_error" or normalized.endswith("_error"):
        return "min"
    return "max"


def _infer_metric_name(objective_name: str) -> str:
    normalized = str(objective_name).strip()
    if normalized.endswith("_error"):
        return normalized[: -len("_error")]
    return normalized


def _parse_expression(expression: str) -> ast.Expression:
    try:
        tree = ast.parse(str(expression), mode="eval")
    except SyntaxError as exc:
        raise ScoringDslError(f"invalid_scoring_expression:{expression}") from exc
    _validate_ast(tree)
    return tree


def _normalize_scoring_expression(
    expression: Any,
    *,
    derived_names: Mapping[str, str] | None = None,
    objective_names: Mapping[str, str] | None = None,
) -> str:
    text = str(expression or "").strip()
    if not text:
        return ""
    derived_lookup = {
        str(key).strip(): str(value).strip()
        for key, value in dict(derived_names or {}).items()
    }
    objective_lookup = {
        str(key).strip(): str(value).strip()
        for key, value in dict(objective_names or {}).items()
    }
    text = _EXPR_DT_KPI_PATTERN.sub(
        lambda match: f"dt_kpis.{canonical_metric_name(match.group(1))}",
        text,
    )
    text = _EXPR_TARGET_PATTERN.sub(
        lambda match: f"targets.{canonical_metric_name(match.group(1))}",
        text,
    )
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return text

    class _ExpressionNormalizer(ast.NodeTransformer):
        def visit_Name(self, node: ast.Name) -> ast.AST:
            if node.id in _ALLOWED_ROOTS or node.id in _SAFE_FUNCTIONS:
                return node
            candidate = canonical_metric_name(node.id)
            if candidate in _SUPPORTED_KPIS:
                return ast.copy_location(
                    ast.Attribute(
                        value=ast.Name(id="dt_kpis", ctx=ast.Load()),
                        attr=candidate,
                        ctx=ast.Load(),
                    ),
                    node,
                )
            derived_name = derived_lookup.get(node.id)
            if derived_name:
                return ast.copy_location(
                    ast.Attribute(
                        value=ast.Name(id="derived", ctx=ast.Load()),
                        attr=derived_name,
                        ctx=ast.Load(),
                    ),
                    node,
                )
            objective_name = objective_lookup.get(node.id)
            if objective_name:
                return ast.copy_location(
                    ast.Attribute(
                        value=ast.Name(id="objectives", ctx=ast.Load()),
                        attr=objective_name,
                        ctx=ast.Load(),
                    ),
                    node,
                )
            return node

        def visit_Attribute(self, node: ast.Attribute) -> ast.AST:
            node = self.generic_visit(node)
            if isinstance(node.value, ast.Name):
                root = node.value.id
                candidate = canonical_metric_name(node.attr)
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
    return rewritten or text


def _validate_ast(node: ast.AST) -> None:
    """Validate the compiled scoring AST against the canonical DSL surface.

    Keep this stricter compiler/evaluator gate intact even if upstream
    normalization gets more capable; authored expressions must still survive
    this whitelist before they are compiled or executed.
    """
    if isinstance(node, ast.Expression):
        _validate_ast(node.body)
        return
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool):
            return
        if not isinstance(node.value, (int, float)):
            raise ScoringDslError("only_numeric_constants_are_allowed")
        return
    if isinstance(node, ast.BinOp):
        if not isinstance(node.op, _ALLOWED_BINOPS):
            raise ScoringDslError("unsupported_binary_operator")
        _validate_ast(node.left)
        _validate_ast(node.right)
        return
    if isinstance(node, ast.UnaryOp):
        if not isinstance(node.op, _ALLOWED_UNARYOPS):
            raise ScoringDslError("unsupported_unary_operator")
        _validate_ast(node.operand)
        return
    if isinstance(node, ast.BoolOp):
        if not isinstance(node.op, _ALLOWED_BOOLOPS):
            raise ScoringDslError("unsupported_boolean_operator")
        for value in node.values:
            _validate_ast(value)
        return
    if isinstance(node, ast.Compare):
        _validate_ast(node.left)
        for op in node.ops:
            if not isinstance(op, _ALLOWED_CMPOPS):
                raise ScoringDslError("unsupported_comparison_operator")
        for comparator in node.comparators:
            _validate_ast(comparator)
        return
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_FUNCTIONS:
            raise ScoringDslError("unsupported_function_call")
        for arg in node.args:
            _validate_ast(arg)
        for keyword in node.keywords:
            if keyword.arg is None:
                raise ScoringDslError("variadic_keywords_not_allowed")
            _validate_ast(keyword.value)
        return
    if isinstance(node, ast.Name):
        if node.id not in _ALLOWED_ROOTS and node.id not in _SAFE_FUNCTIONS:
            raise ScoringDslError(f"unsupported_name:{node.id}")
        return
    if isinstance(node, ast.Attribute):
        root = node
        while isinstance(root, ast.Attribute):
            if not str(root.attr).replace("_", "").isalnum():
                raise ScoringDslError("invalid_attribute_name")
            root = root.value
        if not isinstance(root, ast.Name) or root.id not in _ALLOWED_ROOTS:
            raise ScoringDslError("unsupported_attribute_root")
        return
    raise ScoringDslError(f"unsupported_ast_node:{type(node).__name__}")


def _resolve_attribute(node: ast.Attribute, env: Mapping[str, Any]) -> Any:
    current: Any = _eval_node(node.value, env)
    if not isinstance(current, Mapping):
        raise ScoringDslError("attribute_resolution_requires_mapping")
    if node.attr not in current:
        raise ScoringDslError(f"unknown_attribute:{node.attr}")
    return current[node.attr]


def _eval_node(node: ast.AST, env: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _SAFE_FUNCTIONS:
            return _SAFE_FUNCTIONS[node.id]
        if node.id not in env:
            raise ScoringDslError(f"unknown_name:{node.id}")
        return env[node.id]
    if isinstance(node, ast.Attribute):
        return _resolve_attribute(node, env)
    if isinstance(node, ast.UnaryOp):
        value = _eval_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +float(value)
        if isinstance(node.op, ast.USub):
            return -float(value)
        raise ScoringDslError("unsupported_unary_operator")
    if isinstance(node, ast.BinOp):
        left = float(_eval_node(node.left, env))
        right = float(_eval_node(node.right, env))
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.Mod):
            return left % right
        if isinstance(node.op, ast.Pow):
            return left**right
        raise ScoringDslError("unsupported_binary_operator")
    if isinstance(node, ast.BoolOp):
        values = [_eval_node(item, env) for item in node.values]
        if isinstance(node.op, ast.And):
            return all(bool(item) for item in values)
        if isinstance(node.op, ast.Or):
            return any(bool(item) for item in values)
        raise ScoringDslError("unsupported_boolean_operator")
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        current = left
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, env)
            if isinstance(op, ast.Lt):
                ok = float(current) < float(right)
            elif isinstance(op, ast.LtE):
                ok = float(current) <= float(right)
            elif isinstance(op, ast.Gt):
                ok = float(current) > float(right)
            elif isinstance(op, ast.GtE):
                ok = float(current) >= float(right)
            elif isinstance(op, ast.Eq):
                ok = abs(float(current) - float(right)) <= 1e-9
            elif isinstance(op, ast.NotEq):
                ok = abs(float(current) - float(right)) > 1e-9
            else:
                raise ScoringDslError("unsupported_comparison_operator")
            if not ok:
                return False
            current = right
        return True
    if isinstance(node, ast.Call):
        func = _eval_node(node.func, env)
        args = [_eval_node(item, env) for item in node.args]
        kwargs = {str(item.arg): _eval_node(item.value, env) for item in node.keywords}
        return func(*args, **kwargs)
    raise ScoringDslError(f"unsupported_ast_node:{type(node).__name__}")


def _evaluate_expression(expression: str, env: Mapping[str, Any]) -> Any:
    tree = _parse_expression(expression)
    return _eval_node(tree, env)


def _referenced_dt_kpis(expression: str) -> set[str]:
    references: set[str] = set()
    tree = _parse_expression(expression)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id == "dt_kpis"
        ):
            references.add(str(node.attr))
    return references


def _coerce_numeric_mapping(payload: Mapping[str, Any] | None) -> Dict[str, float]:
    result: Dict[str, float] = {}
    if not isinstance(payload, Mapping):
        return result
    for key, value in payload.items():
        numeric = _to_float(value)
        if numeric is not None:
            result[str(key)] = numeric
    return result


def _raw_metric_map(simulation_result: Mapping[str, Any]) -> Dict[str, float]:
    metrics: Dict[str, float] = {}
    for key, value in simulation_result.items():
        if key in {"dt_kpis", "episode_kpis"}:
            continue
        numeric = _to_float(value)
        if numeric is not None:
            metrics[str(key)] = numeric
    final_telemetry = simulation_result.get("final_telemetry", {})
    if isinstance(final_telemetry, Mapping):
        backend_metrics = final_telemetry.get("backend_metrics", {})
        if isinstance(backend_metrics, Mapping):
            for key, value in backend_metrics.items():
                numeric = _to_float(value)
                if numeric is not None:
                    metrics.setdefault(str(key), numeric)
        tick_telemetry = final_telemetry.get("tick_telemetry", [])
        if isinstance(tick_telemetry, Sequence) and tick_telemetry:
            last_tick = tick_telemetry[-1]
            if isinstance(last_tick, Mapping):
                for key, value in last_tick.items():
                    numeric = _to_float(value)
                    if numeric is not None:
                        metrics.setdefault(str(key), numeric)
    return metrics


def _expression_or_default(
    *,
    objective_name: str,
    raw_value: Any,
) -> str:
    if isinstance(raw_value, Mapping):
        expression = raw_value.get("expression")
        if expression:
            return _normalize_scoring_expression(expression)
        metric_name = str(raw_value.get("metric", objective_name))
        if metric_name == "blocksim_fit_error":
            return "raw.blocksim_fit_error"
        target_name = raw_value.get("target")
        if target_name:
            return f"abs(dt_kpis.{metric_name} - targets.{target_name})"
        return f"dt_kpis.{metric_name}"

    normalized = str(objective_name)
    metric_name = _infer_metric_name(normalized)
    if normalized == "blocksim_fit_error":
        return "raw.blocksim_fit_error"
    if normalized.endswith("_error"):
        return f"abs(dt_kpis.{metric_name} - targets.{metric_name})"
    return f"dt_kpis.{metric_name}"


def _weight_or_default(raw_value: Any) -> float:
    if isinstance(raw_value, Mapping):
        return float(raw_value.get("weight", 1.0))
    return float(raw_value)


def _direction_or_default(name: str, raw_value: Any) -> str:
    if isinstance(raw_value, Mapping):
        direction = str(raw_value.get("direction", "")).strip().lower()
        if direction in {"min", "max"}:
            return direction
    return _objective_direction(name)


def _compile_condition(
    item: Mapping[str, Any],
    *,
    default_name: str,
    default_skip_on_error: bool,
    derived_names: Mapping[str, str] | None = None,
    objective_names: Mapping[str, str] | None = None,
) -> Dict[str, Any]:
    payload = dict(item)
    expression = payload.get("expression")
    if not expression:
        metric_name = str(payload.get("metric", "")).strip()
        if not metric_name:
            raise ScoringDslError(
                f"condition_requires_metric_or_expression:{default_name}"
            )
        expression = (
            f"objectives.{objective_names[metric_name]}"
            if objective_names and metric_name in objective_names
            else (
                f"derived.{derived_names[metric_name]}"
                if derived_names and metric_name in derived_names
                else (
                    "raw.blocksim_fit_error"
                    if metric_name == "blocksim_fit_error"
                    else f"dt_kpis.{metric_name}"
                )
            )
        )
    expression = _normalize_scoring_expression(
        expression,
        derived_names=derived_names,
        objective_names=objective_names,
    )
    operator = str(payload.get("operator", payload.get("op", "<="))).strip()
    threshold = _to_float(payload.get("threshold", payload.get("value")))
    if threshold is None and "threshold" not in payload and "value" not in payload:
        threshold = None
    compiled = {
        "name": _safe_name(payload.get("name", default_name)),
        "expression": str(expression),
        "operator": operator,
        "threshold": threshold,
        "skip_on_error": _to_bool(payload.get("skip_on_error"), default_skip_on_error),
        "severity": str(payload.get("severity", "hard")).strip().lower(),
    }
    _parse_expression(compiled["expression"])
    return compiled


def compile_scoring_spec(
    *,
    scoring_spec: ScoringSpec,
    baseline_kpis: Mapping[str, Any] | None = None,
    package_metadata: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    scoring_payload = scoring_spec.to_dict()
    package_meta = dict(package_metadata or {})
    effective_block_schema = str(
        package_meta.get("effective_block_schema", "core_block_v1")
    )
    compatibility_lane = bool(package_meta.get("compatibility_lane", False))
    request_native_lane = (
        bool(package_meta.get("request_native", False)) and not compatibility_lane
    )
    scoring_normalization_warnings: list[str] = []
    targets = _coerce_numeric_mapping(
        dict(scoring_payload.get("metadata", {}) or {}).get("targets")
    )
    for key, value in _coerce_numeric_mapping(baseline_kpis).items():
        targets.setdefault(key, value)

    raw_objectives = dict(scoring_payload.get("objectives", {}) or {})
    objective_aliases = {
        str(name).strip(): _safe_name(name) for name in raw_objectives.keys()
    }
    raw_derived_metrics = [
        item
        for item in scoring_payload.get("derived_metrics", []) or []
        if isinstance(item, Mapping)
    ]
    derived_aliases = {
        str(item.get("name", f"derived_metric_{idx + 1}")).strip(): _safe_name(
            item.get("name", f"derived_metric_{idx + 1}")
        )
        for idx, item in enumerate(raw_derived_metrics)
    }

    objective_specs = []
    objective_weights: Dict[str, float] = {}
    objective_directions: Dict[str, str] = {}
    for name, raw_value in raw_objectives.items():
        objective_name = _safe_name(name)
        weight = _weight_or_default(raw_value)
        direction = _direction_or_default(objective_name, raw_value)
        expression = _expression_or_default(
            objective_name=objective_name, raw_value=raw_value
        )
        expression = _normalize_scoring_expression(
            expression,
            derived_names=derived_aliases,
            objective_names=objective_aliases,
        )
        try:
            _parse_expression(expression)
        except ScoringDslError as exc:
            if request_native_lane and objective_name == "blocksim_fit_error":
                scoring_normalization_warnings.append(
                    f"objective_expression_fallback:{objective_name}:{exc}"
                )
                expression = "raw.blocksim_fit_error"
            else:
                raise
        fallback_value = (
            _to_float(raw_value.get("fallback_value"))
            if isinstance(raw_value, Mapping)
            else 0.0
        )
        objective_specs.append(
            {
                "name": objective_name,
                "expression": expression,
                "weight": weight,
                "direction": direction,
                "fallback_value": 0.0 if fallback_value is None else fallback_value,
            }
        )
        objective_weights[objective_name] = weight
        objective_directions[objective_name] = direction
    if not objective_specs:
        objective_specs = [
            {
                "name": "blocksim_fit_error",
                "expression": "raw.blocksim_fit_error",
                "weight": 1.0,
                "direction": "min",
                "fallback_value": 0.0,
            }
        ]
        objective_weights = {"blocksim_fit_error": 1.0}
        objective_directions = {"blocksim_fit_error": "min"}

    derived_metrics = []
    for idx, item in enumerate(raw_derived_metrics):
        name = _safe_name(item.get("name", f"derived_metric_{idx + 1}"))
        expression = str(item.get("expression") or "")
        if not expression:
            metric = str(item.get("metric", "")).strip()
            if not metric:
                raise ScoringDslError(f"derived_metric_requires_expression:{name}")
            expression = (
                "raw.blocksim_fit_error"
                if metric == "blocksim_fit_error"
                else f"dt_kpis.{metric}"
            )
        expression = _normalize_scoring_expression(
            expression,
            derived_names=derived_aliases,
            objective_names=objective_aliases,
        )
        try:
            _parse_expression(expression)
        except ScoringDslError as exc:
            if request_native_lane:
                scoring_normalization_warnings.append(
                    f"derived_metric_dropped:{name}:{exc}"
                )
                continue
            raise
        derived_metrics.append({"name": name, "expression": expression})

    compiled_constraints = []
    for idx, item in enumerate(scoring_payload.get("constraints", []) or []):
        if isinstance(item, Mapping):
            compiled_constraints.append(
                _compile_condition(
                    item,
                    default_name=f"constraint_{idx + 1}",
                    default_skip_on_error=True,
                    derived_names=derived_aliases,
                    objective_names=objective_aliases,
                )
            )

    acceptance_payload = dict(scoring_payload.get("acceptance_rules", {}) or {})
    acceptance_all = []
    for idx, item in enumerate(
        acceptance_payload.get("all_of", acceptance_payload.get("all", [])) or []
    ):
        if isinstance(item, Mapping):
            acceptance_all.append(
                _compile_condition(
                    item,
                    default_name=f"acceptance_all_{idx + 1}",
                    default_skip_on_error=False,
                    derived_names=derived_aliases,
                    objective_names=objective_aliases,
                )
            )
    acceptance_any = []
    for idx, item in enumerate(
        acceptance_payload.get("any_of", acceptance_payload.get("any", [])) or []
    ):
        if isinstance(item, Mapping):
            acceptance_any.append(
                _compile_condition(
                    item,
                    default_name=f"acceptance_any_{idx + 1}",
                    default_skip_on_error=False,
                    derived_names=derived_aliases,
                    objective_names=objective_aliases,
                )
            )
    primary_metric = str(
        scoring_payload.get("primary_progress_metric") or objective_specs[0]["name"]
    )
    primary_direction = objective_directions.get(
        primary_metric, _objective_direction(primary_metric)
    )
    acceptance_rules = {
        "require_constraints_satisfied": _to_bool(
            acceptance_payload.get("require_constraints_satisfied"),
            True,
        ),
        "all_of": acceptance_all,
        "any_of": acceptance_any,
    }
    if _to_float(acceptance_payload.get("primary_progress_threshold")) is not None:
        acceptance_rules["all_of"].append(
            {
                "name": "primary_progress_threshold",
                "expression": (
                    f"objectives.{primary_metric}"
                    if primary_metric in objective_weights
                    else (
                        f"derived.{primary_metric}"
                        if any(
                            item["name"] == primary_metric for item in derived_metrics
                        )
                        else (
                            "raw.blocksim_fit_error"
                            if primary_metric == "blocksim_fit_error"
                            else f"dt_kpis.{primary_metric}"
                        )
                    )
                ),
                "operator": str(
                    acceptance_payload.get(
                        "primary_progress_operator",
                        "<=" if primary_direction == "min" else ">=",
                    )
                ),
                "threshold": float(acceptance_payload["primary_progress_threshold"]),
                "skip_on_error": False,
                "severity": "hard",
            }
        )
    acceptance_active = bool(acceptance_rules["all_of"] or acceptance_rules["any_of"])

    redesign_payload = dict(scoring_payload.get("redesign_policy", {}) or {})
    redesign_policy: Dict[str, Any] = {}
    if (
        "enabled" in redesign_payload
        or "enable_structural_feedback_loop" in redesign_payload
    ):
        redesign_policy["enabled"] = _to_bool(
            redesign_payload.get(
                "enabled",
                redesign_payload.get("enable_structural_feedback_loop"),
            ),
            False,
        )
    if redesign_payload:
        redesign_policy["metric"] = str(redesign_payload.get("metric", primary_metric))
        redesign_policy["operator"] = str(
            redesign_payload.get(
                "operator",
                ">" if primary_direction == "min" else "<",
            )
        )
    if "threshold" in redesign_payload:
        redesign_policy["threshold"] = _to_float(redesign_payload.get("threshold"))
    if "patience" in redesign_payload:
        redesign_policy["patience"] = int(
            float(redesign_payload.get("patience", 1) or 1)
        )
    if "on_constraint_failure" in redesign_payload:
        redesign_policy["on_constraint_failure"] = _to_bool(
            redesign_payload.get("on_constraint_failure"),
            True,
        )
    if "minimum_iterations_before_redesign" in redesign_payload:
        redesign_policy["minimum_iterations_before_redesign"] = int(
            float(redesign_payload.get("minimum_iterations_before_redesign", 1) or 1)
        )
    if "max_redesigns" in redesign_payload:
        redesign_policy["max_redesigns"] = int(
            float(redesign_payload.get("max_redesigns", 0) or 0)
        )
    if "require_acceptance_failure" in redesign_payload:
        redesign_policy["require_acceptance_failure"] = _to_bool(
            redesign_payload.get("require_acceptance_failure"),
            False,
        )

    supported_kpis = supported_kpi_names(effective_block_schema)
    schema_warnings: list[str] = []
    schema_details: list[dict[str, str]] = []
    for section_name, entries in (
        ("objective", objective_specs),
        ("derived_metric", derived_metrics),
        ("constraint", compiled_constraints),
        ("acceptance_all", acceptance_rules.get("all_of", [])),
        ("acceptance_any", acceptance_rules.get("any_of", [])),
    ):
        for item in entries:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name", section_name)).strip() or section_name
            expression = str(item.get("expression", "")).strip()
            for kpi_name in sorted(_referenced_dt_kpis(expression)):
                support = (
                    "unsupported"
                    if kpi_name not in supported_kpis
                    else kpi_support_level(effective_block_schema, kpi_name)
                )
                if support == "exact":
                    continue
                schema_details.append(
                    {
                        "section": section_name,
                        "name": name,
                        "kpi": kpi_name,
                        "schema": effective_block_schema,
                        "support": support,
                    }
                )
                if support == "unsupported":
                    warning = f"schema_kpi_unsupported:{section_name}:{name}:{kpi_name}:{effective_block_schema}"
                    schema_warnings.append(warning)
                    if not compatibility_lane:
                        raise ScoringDslError(warning)
                elif support == "adapted":
                    schema_warnings.append(
                        f"schema_kpi_adapted:{section_name}:{name}:{kpi_name}:{effective_block_schema}"
                    )

    plan = {
        "artifact_kind": "compiled_scoring_plan",
        "schema_version": "1.0",
        "lineage_id": scoring_spec.lineage_id,
        "revision": int(scoring_spec.revision),
        "created_at_utc": utc_now_iso(),
        "compiler_version": "1.0",
        "compiled_from_hash": scoring_payload.get("content_hash", ""),
        "compiled_at_utc": utc_now_iso(),
        "derived_metrics": derived_metrics,
        "objective_specs": objective_specs,
        "schema_compatibility_warnings": schema_warnings,
        "schema_compatibility_details": schema_details,
        "objective_weights": objective_weights,
        "objective_directions": objective_directions,
        "constraints": compiled_constraints,
        "acceptance_rules": acceptance_rules,
        "acceptance_active": acceptance_active,
        "primary_progress_metric": primary_metric,
        "primary_progress_direction": primary_direction,
        "redesign_policy": redesign_policy,
        "targets": targets,
        "metadata": {
            **package_meta,
            **dict(scoring_payload.get("metadata", {}) or {}),
            "scoring_normalization_warnings": scoring_normalization_warnings,
        },
    }
    plan["fit_metric_requested"] = scoring_plan_requests_fit_metric(plan)
    plan["content_hash"] = stable_content_hash(plan)
    return plan


def _condition_result(
    condition: Mapping[str, Any],
    *,
    env: Mapping[str, Any],
) -> tuple[bool | None, Dict[str, Any]]:
    expression = str(condition.get("expression", ""))
    operator = str(condition.get("operator", "<=")).strip()
    threshold = _to_float(condition.get("threshold"))
    value: float | None = None
    try:
        result = _evaluate_expression(expression, env)
    except ScoringDslError as exc:
        if _to_bool(condition.get("skip_on_error"), False):
            return None, {
                "name": str(condition.get("name", "condition")),
                "status": "skipped",
                "reason": str(exc),
            }
        return False, {
            "name": str(condition.get("name", "condition")),
            "status": "error",
            "reason": str(exc),
        }

    if threshold is None:
        passed = bool(result)
        value = _to_float(result)
    else:
        value = _to_float(result)
        if value is None:
            if _to_bool(condition.get("skip_on_error"), False):
                return None, {
                    "name": str(condition.get("name", "condition")),
                    "status": "skipped",
                    "reason": "non_numeric_condition_value",
                }
            return False, {
                "name": str(condition.get("name", "condition")),
                "status": "error",
                "reason": "non_numeric_condition_value",
            }
        if operator == "<=":
            passed = value <= threshold
        elif operator == "<":
            passed = value < threshold
        elif operator == ">=":
            passed = value >= threshold
        elif operator == ">":
            passed = value > threshold
        elif operator == "==":
            passed = abs(value - threshold) <= 1e-9
        elif operator == "!=":
            passed = abs(value - threshold) > 1e-9
        else:
            raise ScoringDslError(f"unsupported_condition_operator:{operator}")

    return passed, {
        "name": str(condition.get("name", "condition")),
        "status": "ok",
        "expression": expression,
        "operator": operator,
        "threshold": threshold,
        "value": value,
        "passed": passed,
    }


def evaluate_scoring_plan(
    *,
    compiled_scoring_plan: Mapping[str, Any],
    simulation_result: Mapping[str, Any],
    baseline_kpis: Mapping[str, Any] | None = None,
) -> ScoringEvaluation:
    dt_kpis = _coerce_numeric_mapping(simulation_result.get("dt_kpis", {}))
    episode_kpis = _coerce_numeric_mapping(simulation_result.get("episode_kpis", {}))
    raw = _raw_metric_map(simulation_result)
    targets = _coerce_numeric_mapping(compiled_scoring_plan.get("targets", {}))
    for key, value in _coerce_numeric_mapping(baseline_kpis).items():
        targets.setdefault(key, value)
    metadata = _coerce_numeric_mapping(compiled_scoring_plan.get("metadata", {}))

    env: Dict[str, Any] = {
        "baseline_kpis": _coerce_numeric_mapping(baseline_kpis or {}),
        "derived": {},
        "dt_kpis": dt_kpis,
        "episode_kpis": episode_kpis,
        "metadata": metadata,
        "objectives": {},
        "raw": raw,
        "targets": targets,
    }

    derived_metrics: Dict[str, float] = {}
    for item in compiled_scoring_plan.get("derived_metrics", []) or []:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        fallback_value = _to_float(item.get("fallback_value"))
        try:
            value = _to_float(
                _evaluate_expression(str(item.get("expression", "")), env)
            )
        except ScoringDslError:
            value = fallback_value
        if value is None:
            value = 0.0 if fallback_value is None else fallback_value
        derived_metrics[name] = value
        env["derived"][name] = value

    objective_values: Dict[str, float] = {}
    objective_weights: Dict[str, float] = {}
    objective_directions: Dict[str, str] = {}
    for item in compiled_scoring_plan.get("objective_specs", []) or []:
        if not isinstance(item, Mapping):
            continue
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        fallback_value = _to_float(item.get("fallback_value"))
        try:
            value = _to_float(
                _evaluate_expression(str(item.get("expression", "")), env)
            )
        except ScoringDslError:
            value = fallback_value
        if value is None:
            value = 0.0 if fallback_value is None else fallback_value
        objective_values[name] = value
        objective_weights[name] = float(item.get("weight", 1.0))
        objective_directions[name] = str(
            item.get("direction", _objective_direction(name))
        )
        env["objectives"][name] = value
    env["objectives"] = dict(objective_values)

    violations: list[Dict[str, Any]] = []
    evaluated_constraints = 0
    satisfied_constraints = 0
    for item in compiled_scoring_plan.get("constraints", []) or []:
        if not isinstance(item, Mapping):
            continue
        result, detail = _condition_result(item, env=env)
        if result is None:
            continue
        evaluated_constraints += 1
        if result:
            satisfied_constraints += 1
            continue
        violations.append(detail)
    constraint_ratio = (
        1.0
        if evaluated_constraints <= 0
        else float(satisfied_constraints) / float(evaluated_constraints)
    )
    constraints_satisfied = len(violations) == 0

    acceptance_rules = dict(compiled_scoring_plan.get("acceptance_rules", {}) or {})
    acceptance_active = _to_bool(compiled_scoring_plan.get("acceptance_active"), False)
    acceptance_details: Dict[str, Any] = {
        "require_constraints_satisfied": _to_bool(
            acceptance_rules.get("require_constraints_satisfied"),
            True,
        ),
        "all_of": [],
        "any_of": [],
    }
    acceptance_passed = False
    if acceptance_active:
        acceptance_passed = True
        if (
            acceptance_details["require_constraints_satisfied"]
            and not constraints_satisfied
        ):
            acceptance_passed = False
        for item in acceptance_rules.get("all_of", []) or []:
            if not isinstance(item, Mapping):
                continue
            result, detail = _condition_result(item, env=env)
            acceptance_details["all_of"].append(detail)
            if result is False:
                acceptance_passed = False
        any_rules = [
            item
            for item in acceptance_rules.get("any_of", []) or []
            if isinstance(item, Mapping)
        ]
        if any_rules:
            any_results: list[bool] = []
            for item in any_rules:
                result, detail = _condition_result(item, env=env)
                acceptance_details["any_of"].append(detail)
                if result is not None:
                    any_results.append(bool(result))
            if any_results and not any(any_results):
                acceptance_passed = False

    primary_metric = str(
        compiled_scoring_plan.get("primary_progress_metric", "blocksim_fit_error")
    )
    primary_value = objective_values.get(primary_metric)
    if primary_value is None:
        primary_value = derived_metrics.get(primary_metric)
    if primary_value is None:
        primary_value = raw.get(primary_metric)
    if primary_value is None:
        primary_value = dt_kpis.get(primary_metric)

    metric_values = dict(raw)
    metric_values.update(dt_kpis)
    metric_values.update(derived_metrics)
    metric_values.update(objective_values)
    return ScoringEvaluation(
        derived_metrics=derived_metrics,
        objective_values=objective_values,
        objective_weights=objective_weights,
        objective_directions=objective_directions,
        constraints_satisfied=constraints_satisfied,
        violations=violations,
        constraint_ratio=constraint_ratio,
        acceptance_passed=acceptance_passed,
        acceptance_active=acceptance_active,
        acceptance_details=acceptance_details,
        primary_progress_metric=primary_metric,
        primary_progress_value=primary_value,
        metric_values=metric_values,
    )


def scoring_plan_requests_fit_metric(scoring_plan: Mapping[str, Any]) -> bool:
    primary_metric = str(scoring_plan.get("primary_progress_metric", "")).strip()
    if primary_metric == "blocksim_fit_error":
        return True
    serialized = str(dict(scoring_plan)).lower()
    return "blocksim_fit_error" in serialized


__all__ = [
    "ScoringDslError",
    "ScoringEvaluation",
    "compile_scoring_spec",
    "evaluate_scoring_plan",
    "scoring_plan_requests_fit_metric",
]
