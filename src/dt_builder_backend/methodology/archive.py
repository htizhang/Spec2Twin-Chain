"""Backend-owned archive helpers for the Algorithm-2 methodology runtime."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from typing import Any, Mapping, Sequence


ObjectiveSignature = tuple[tuple[str, str], ...]


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {
            item.name: _jsonable(getattr(value, item.name)) for item in fields(value)
        }
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _direction_text(value: Any, *, fallback: str = "max") -> str:
    text = str(value or fallback).strip().lower()
    return "min" if text == "min" else "max"


def archive_bucket_key(signature: ObjectiveSignature) -> str:
    return "|".join(f"{name}:{direction}" for name, direction in signature)


def objective_signature_from_payload(
    *,
    objective_weights: Mapping[str, Any] | None,
    objective_directions: Mapping[str, Any] | None,
    primary_progress_metric: str,
    primary_progress_direction: str,
) -> ObjectiveSignature:
    active: list[tuple[str, str]] = []
    weights = dict(objective_weights or {})
    directions = dict(objective_directions or {})
    for name, raw_weight in weights.items():
        weight = _to_float(raw_weight)
        if weight is None or weight == 0.0:
            continue
        label = str(name).strip()
        if not label:
            continue
        active.append(
            (
                label,
                _direction_text(
                    directions.get(label), fallback=primary_progress_direction
                ),
            )
        )
    if not active:
        return (
            (
                str(primary_progress_metric or "blocksim_fit_error").strip()
                or "blocksim_fit_error",
                _direction_text(primary_progress_direction, fallback="min"),
            ),
        )
    return tuple(sorted(active))


def _bucket_weights_from_member(member: "ArchiveMember") -> dict[str, float]:
    restricted: dict[str, float] = {}
    for objective_name, _direction in member.objective_signature:
        weight = _to_float(member.objective_weights.get(objective_name))
        if weight is None or weight <= 0.0:
            continue
        restricted[objective_name] = float(weight)
    total = sum(restricted.values())
    if total > 0.0:
        return {
            objective_name: float(weight) / total
            for objective_name, weight in sorted(restricted.items())
        }
    objective_names = [
        objective_name for objective_name, _direction in member.objective_signature
    ]
    if not objective_names:
        return {}
    equal_weight = 1.0 / float(len(objective_names))
    return {objective_name: equal_weight for objective_name in objective_names}


@dataclass(frozen=True)
class ArchiveMember:
    candidate_index: int
    source_iteration_index: int | None
    candidate_dir: str
    skeleton_id: str
    compiled_package_hash: str
    chain_profile: str
    enabled_modules: tuple[str, ...]
    configuration: dict[str, Any]
    objective_values: dict[str, Any]
    objective_weights: dict[str, float]
    objective_directions: dict[str, str]
    objective_signature: ObjectiveSignature
    constraints_satisfied: bool
    violations: tuple[Any, ...] = field(default_factory=tuple)
    constraint_ratio: float | None = None
    primary_progress_metric: str = "blocksim_fit_error"
    primary_progress_direction: str = "min"
    primary_progress_value: float | None = None
    source_paths: dict[str, str] = field(default_factory=dict)

    @property
    def bucket_key(self) -> str:
        return archive_bucket_key(self.objective_signature)

    def to_dict(self) -> dict[str, Any]:
        return _jsonable(self)


@dataclass(frozen=True)
class ArchiveBucket:
    objective_signature: ObjectiveSignature
    members: tuple[ArchiveMember, ...] = field(default_factory=tuple)
    objective_weights: dict[str, float] = field(default_factory=dict)

    @property
    def bucket_key(self) -> str:
        return archive_bucket_key(self.objective_signature)

    def to_dict(self) -> dict[str, Any]:
        return {
            "bucket_key": self.bucket_key,
            "objective_signature": _jsonable(self.objective_signature),
            "objective_weights": dict(self.objective_weights),
            "member_count": len(self.members),
            "members": [member.to_dict() for member in self.members],
        }


@dataclass(frozen=True)
class ArchiveState:
    enabled: bool = False
    strategy_requested: str = "legacy_rank"
    exemplars_enabled: bool = False
    exemplar_top_k: int = 0
    buckets: tuple[ArchiveBucket, ...] = field(default_factory=tuple)

    @property
    def bucket_count(self) -> int:
        return len(self.buckets)

    @property
    def member_count(self) -> int:
        return sum(len(bucket.members) for bucket in self.buckets)

    def to_dict(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.enabled),
            "strategy_requested": str(self.strategy_requested),
            "exemplars_enabled": bool(self.exemplars_enabled),
            "exemplar_top_k": int(self.exemplar_top_k),
            "bucket_count": int(self.bucket_count),
            "member_count": int(self.member_count),
            "buckets": [bucket.to_dict() for bucket in self.buckets],
        }


def new_archive_state(
    *,
    enabled: bool,
    strategy_requested: str,
    exemplars_enabled: bool,
    exemplar_top_k: int,
) -> ArchiveState:
    return ArchiveState(
        enabled=bool(enabled),
        strategy_requested=str(strategy_requested),
        exemplars_enabled=bool(exemplars_enabled),
        exemplar_top_k=int(exemplar_top_k),
    )


def extract_stage2_frontier(stage2: Any) -> tuple[list[dict[str, Any]], int | None]:
    def _frontier_from_record(record: Any | None) -> list[dict[str, Any]] | None:
        if record is None:
            return None
        optimization_output = getattr(record, "optimization_output", {})
        if not isinstance(optimization_output, Mapping):
            return None
        optimization_result = optimization_output.get("optimization_result", {})
        if not isinstance(optimization_result, Mapping):
            return None
        frontier = optimization_result.get("pareto_frontier")
        if not isinstance(frontier, list):
            return None
        return [dict(item) for item in frontier if isinstance(item, Mapping)]

    best_record = getattr(stage2, "best_record", None)
    best_frontier = _frontier_from_record(best_record)
    if best_frontier is not None:
        source_index = getattr(best_record, "index", None)
        if not isinstance(source_index, int):
            summary = dict(getattr(stage2, "summary", {}) or {})
            source_index = summary.get("best_iteration_index")
        return best_frontier, (
            int(source_index) if isinstance(source_index, int) else None
        )

    summary = dict(getattr(stage2, "summary", {}) or {})
    best_iteration_index = summary.get("best_iteration_index")
    records = list(getattr(stage2, "records", []) or [])
    for record in records:
        if getattr(record, "index", None) != best_iteration_index:
            continue
        frontier = _frontier_from_record(record)
        if frontier is not None:
            return frontier, (
                int(best_iteration_index)
                if isinstance(best_iteration_index, int)
                else None
            )
        break
    return [], (
        int(best_iteration_index) if isinstance(best_iteration_index, int) else None
    )


def local_frontier_payload(
    frontier: Sequence[Mapping[str, Any]],
    *,
    source_iteration_index: int | None,
) -> dict[str, Any]:
    return {
        "source_iteration_index": (
            int(source_iteration_index)
            if isinstance(source_iteration_index, int)
            else None
        ),
        "member_count": len(frontier),
        "members": [dict(item) for item in frontier if isinstance(item, Mapping)],
    }


def build_archive_members(
    *,
    frontier: Sequence[Mapping[str, Any]],
    source_iteration_index: int | None,
    candidate_index: int,
    candidate_dir: str,
    compiled_skeleton: Mapping[str, Any],
    compiled_scoring_plan: Mapping[str, Any] | None,
    source_paths: Mapping[str, str],
) -> tuple[ArchiveMember, ...]:
    compiled_payload = dict(compiled_skeleton or {})
    scoring_plan = dict(compiled_scoring_plan or {})
    enabled_modules = tuple(
        str(item) for item in compiled_payload.get("enabled_modules", []) or ()
    )
    compiled_package_hash = str(compiled_payload.get("compiled_package_hash", ""))
    chain_profile = str(compiled_payload.get("chain_profile", ""))
    skeleton_id = str(compiled_payload.get("skeleton_id", ""))
    evaluation_contract = dict(compiled_payload.get("evaluation_contract", {}) or {})
    primary_progress_metric = str(
        scoring_plan.get("primary_progress_metric")
        or evaluation_contract.get("primary_progress_metric")
        or "blocksim_fit_error"
    )
    primary_progress_direction = _direction_text(
        scoring_plan.get("primary_progress_direction")
        or evaluation_contract.get("primary_progress_direction")
        or "min",
        fallback="min",
    )
    fallback_weights = dict(scoring_plan.get("objective_weights", {}) or {})
    fallback_directions = dict(scoring_plan.get("objective_directions", {}) or {})

    members: list[ArchiveMember] = []
    for raw_point in frontier:
        if not isinstance(raw_point, Mapping):
            continue
        point = dict(raw_point)
        score_evaluation = dict(point.get("score_evaluation", {}) or {})
        objective_values = dict(point.get("objectives", {}) or {})
        objective_weights = {
            str(key): float(value)
            for key, value in dict(
                score_evaluation.get("objective_weights", {}) or fallback_weights
            ).items()
            if _to_float(value) is not None
        }
        objective_directions = {
            str(key): _direction_text(value, fallback="max")
            for key, value in dict(
                score_evaluation.get("objective_directions", {}) or fallback_directions
            ).items()
        }
        point_primary_metric = str(
            score_evaluation.get("primary_progress_metric")
            or primary_progress_metric
            or "blocksim_fit_error"
        )
        point_primary_direction = _direction_text(
            score_evaluation.get("primary_progress_direction")
            or primary_progress_direction
            or objective_directions.get(point_primary_metric)
            or "min",
            fallback="min",
        )
        point_primary_value = _to_float(
            score_evaluation.get("primary_progress_value")
            if isinstance(score_evaluation, Mapping)
            else None
        )
        if point_primary_value is None:
            point_primary_value = _to_float(objective_values.get(point_primary_metric))
        signature = objective_signature_from_payload(
            objective_weights=objective_weights,
            objective_directions=objective_directions,
            primary_progress_metric=point_primary_metric,
            primary_progress_direction=point_primary_direction,
        )
        members.append(
            ArchiveMember(
                candidate_index=int(candidate_index),
                source_iteration_index=(
                    int(source_iteration_index)
                    if isinstance(source_iteration_index, int)
                    else None
                ),
                candidate_dir=str(candidate_dir),
                skeleton_id=skeleton_id,
                compiled_package_hash=compiled_package_hash,
                chain_profile=chain_profile,
                enabled_modules=enabled_modules,
                configuration=dict(point.get("configuration", {}) or {}),
                objective_values=objective_values,
                objective_weights=objective_weights,
                objective_directions=objective_directions,
                objective_signature=signature,
                constraints_satisfied=bool(point.get("constraints_satisfied", True)),
                violations=tuple(point.get("violations", []) or ()),
                constraint_ratio=_to_float(point.get("constraint_ratio")),
                primary_progress_metric=point_primary_metric,
                primary_progress_direction=point_primary_direction,
                primary_progress_value=point_primary_value,
                source_paths={
                    str(key): str(value) for key, value in source_paths.items()
                },
            )
        )
    return tuple(members)


def _direction_adjusted_value(
    member: ArchiveMember, objective_name: str
) -> float | None:
    raw_value = _to_float(member.objective_values.get(objective_name))
    if raw_value is None:
        return None
    direction = _direction_text(
        member.objective_directions.get(objective_name),
        fallback="max",
    )
    return raw_value if direction == "max" else -raw_value


def _member_dominates(left: ArchiveMember, right: ArchiveMember) -> bool:
    if left.objective_signature != right.objective_signature:
        return False
    if left.constraints_satisfied and not right.constraints_satisfied:
        return True
    if not left.constraints_satisfied and right.constraints_satisfied:
        return False
    if not left.constraints_satisfied and not right.constraints_satisfied:
        left_ratio = (
            left.constraint_ratio
            if left.constraint_ratio is not None
            else float("-inf")
        )
        right_ratio = (
            right.constraint_ratio
            if right.constraint_ratio is not None
            else float("-inf")
        )
        return left_ratio > right_ratio

    at_least_as_good = True
    strictly_better = False
    for objective_name, _direction in left.objective_signature:
        left_value = _direction_adjusted_value(left, objective_name)
        right_value = _direction_adjusted_value(right, objective_name)
        if left_value is None or right_value is None:
            continue
        if left_value < right_value:
            at_least_as_good = False
            break
        if left_value > right_value:
            strictly_better = True
    return at_least_as_good and strictly_better


def _surviving_members(members: Sequence[ArchiveMember]) -> tuple[ArchiveMember, ...]:
    survivors: list[ArchiveMember] = []
    for candidate in members:
        dominated = False
        for other in members:
            if candidate is other:
                continue
            if _member_dominates(other, candidate):
                dominated = True
                break
        if not dominated:
            survivors.append(candidate)
    return tuple(
        sorted(
            survivors,
            key=lambda member: (
                int(member.candidate_index),
                int(member.source_iteration_index or -1),
                str(member.compiled_package_hash),
            ),
        )
    )


def merge_archive_state(
    state: ArchiveState,
    members: Sequence[ArchiveMember],
) -> ArchiveState:
    if not state.enabled:
        return state
    buckets: dict[ObjectiveSignature, ArchiveBucket] = {
        bucket.objective_signature: bucket for bucket in state.buckets
    }
    for member in members:
        existing = buckets.get(member.objective_signature)
        merged_members = tuple(existing.members) if existing is not None else tuple()
        survivors = _surviving_members((*merged_members, member))
        buckets[member.objective_signature] = ArchiveBucket(
            objective_signature=member.objective_signature,
            members=survivors,
            objective_weights=(
                dict(existing.objective_weights)
                if existing is not None and existing.objective_weights
                else _bucket_weights_from_member(member)
            ),
        )
    return ArchiveState(
        enabled=state.enabled,
        strategy_requested=state.strategy_requested,
        exemplars_enabled=state.exemplars_enabled,
        exemplar_top_k=state.exemplar_top_k,
        buckets=tuple(sorted(buckets.values(), key=lambda bucket: bucket.bucket_key)),
    )


def archive_member_utility(bucket: ArchiveBucket, member: ArchiveMember) -> float:
    if member.objective_signature != bucket.objective_signature:
        raise ValueError("archive_member_signature_mismatch")
    total = 0.0
    for objective_name, _direction in bucket.objective_signature:
        adjusted_values = [
            value
            for value in (
                _direction_adjusted_value(item, objective_name)
                for item in bucket.members
            )
            if value is not None
        ]
        current = _direction_adjusted_value(member, objective_name)
        if current is None:
            continue
        if not adjusted_values:
            normalized = 1.0
        else:
            maximum = max(adjusted_values)
            minimum = min(adjusted_values)
            if maximum > minimum:
                normalized = (current - minimum) / (maximum - minimum)
            else:
                normalized = 1.0
        total += float(bucket.objective_weights.get(objective_name, 0.0)) * normalized
    return total


def _adjusted_primary_progress(member: ArchiveMember) -> float:
    raw = member.primary_progress_value
    if raw is None:
        return float("-inf")
    return float(raw) if member.primary_progress_direction == "max" else -float(raw)


def rank_bucket_members(bucket: ArchiveBucket) -> tuple[ArchiveMember, ...]:
    return tuple(
        sorted(
            bucket.members,
            key=lambda member: (
                -archive_member_utility(bucket, member),
                -_adjusted_primary_progress(member),
                int(member.candidate_index),
                int(member.source_iteration_index or 0),
                str(member.compiled_package_hash),
            ),
        )
    )


def exemplar_payload(
    state: ArchiveState,
    *,
    top_k: int,
) -> dict[str, Any]:
    non_empty_buckets = [bucket for bucket in state.buckets if bucket.members]
    if not non_empty_buckets:
        return {
            "members": [],
            "selected_bucket_key": None,
            "selected_bucket_signature": None,
            "fallback_reason": "archive_empty",
            "top_k": int(top_k),
        }
    if len(non_empty_buckets) > 1:
        return {
            "members": [],
            "selected_bucket_key": None,
            "selected_bucket_signature": None,
            "fallback_reason": "multi_signature_archive_no_deterministic_target_bucket",
            "top_k": int(top_k),
        }
    bucket = non_empty_buckets[0]
    ranked = rank_bucket_members(bucket)
    return {
        "members": [member.to_dict() for member in ranked[: max(0, int(top_k))]],
        "selected_bucket_key": bucket.bucket_key,
        "selected_bucket_signature": _jsonable(bucket.objective_signature),
        "fallback_reason": None,
        "top_k": int(top_k),
    }


__all__ = [
    "ArchiveBucket",
    "ArchiveMember",
    "ArchiveState",
    "ObjectiveSignature",
    "archive_bucket_key",
    "archive_member_utility",
    "build_archive_members",
    "exemplar_payload",
    "extract_stage2_frontier",
    "local_frontier_payload",
    "merge_archive_state",
    "new_archive_state",
    "objective_signature_from_payload",
    "rank_bucket_members",
]
