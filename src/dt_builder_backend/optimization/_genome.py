"""Genome/config conversion helpers for mixed NSGA-II."""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from dt_builder_backend.contracts.skeleton_contract import SkeletonContract
from dt_builder_backend.optimization._types import DiscreteChoice


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _set_path(target: Dict[str, Any], dotted_key: str, value: Any) -> None:
    path = dotted_key.replace("/", ".")
    parts = [part for part in path.split(".") if part]
    if not parts:
        return
    cursor = target
    for part in parts[:-1]:
        existing = cursor.get(part)
        if not isinstance(existing, dict):
            existing = {}
            cursor[part] = existing
        cursor = existing
    cursor[parts[-1]] = value


def _get_path(source: Mapping[str, Any], dotted_key: str) -> Any:
    path = dotted_key.replace("/", ".")
    parts = [part for part in path.split(".") if part]
    if not parts:
        return None
    cursor: Any = source
    for part in parts:
        if not isinstance(cursor, Mapping) or part not in cursor:
            return None
        cursor = cursor[part]
    return cursor


def _apply_parameter(target: Dict[str, Any], key: str, value: Any) -> None:
    _set_path(target, f"components.{key}", value)
    _set_path(target, key, value)
    if "." in key:
        _, tail = key.split(".", 1)
        _set_path(target, tail, value)


def _apply_discrete_choice(
    target: Dict[str, Any], choice: DiscreteChoice, option: Any
) -> None:
    _set_path(target, f"components.{choice.component}.{choice.parameter}", option)
    _set_path(target, f"{choice.component}.{choice.parameter}", option)
    _set_path(target, choice.parameter, option)


def _base_configuration(skeleton: SkeletonContract) -> Dict[str, Any]:
    config: Dict[str, Any] = {
        "chain_profile": skeleton.chain_profile,
        "enabled_modules": list(skeleton.enabled_modules),
        "modules": {name: {"enabled": True} for name in skeleton.enabled_modules},
    }
    if isinstance(skeleton.metadata.get("calibration_overrides"), dict):
        calibration = skeleton.metadata.get("calibration_overrides", {})
        if isinstance(calibration, dict):
            for key, value in calibration.items():
                if key not in config:
                    config[key] = value
    return config


def _bounds_from_mapping(
    bounds: Mapping[str, Tuple[float, float]] | Mapping[str, tuple[float, float]],
) -> Tuple[List[str], List[Tuple[float, float]]]:
    keys = sorted(str(key) for key in bounds.keys())
    ranges: List[Tuple[float, float]] = []
    for key in keys:
        value = bounds[key]
        low = float(value[0])
        high = float(value[1])
        if high < low:
            low, high = high, low
        ranges.append((low, high))
    return keys, ranges


def _vector_from_config(
    config: Mapping[str, Any],
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
) -> List[float]:
    vector: List[float] = []
    for key, (low, high) in zip(param_keys, ranges):
        value = _to_float(config.get(key))
        if value is None:
            value = _to_float((config.get("components") or {}).get(key))
        if value is None:
            value = (low + high) / 2.0
        vector.append(min(max(float(value), low), high))
    return vector


def _categorical_indices_from_config(
    config: Mapping[str, Any],
    discrete_choices: Sequence[DiscreteChoice],
) -> List[int]:
    indices: List[int] = []
    for choice in discrete_choices:
        raw_value = _get_path(
            config, f"components.{choice.component}.{choice.parameter}"
        )
        if raw_value is None:
            raw_value = _get_path(config, f"{choice.component}.{choice.parameter}")
        if raw_value is None:
            raw_value = config.get(choice.parameter)

        selected = 0
        for idx, option in enumerate(choice.options):
            if raw_value == option:
                selected = idx
                break
            if str(raw_value) == str(option):
                selected = idx
                break
        indices.append(selected)
    return indices


def _config_from_mixed_genome(
    base_config: Mapping[str, Any],
    param_keys: Sequence[str],
    ranges: Sequence[Tuple[float, float]],
    continuous_vector: Sequence[float],
    discrete_choices: Sequence[DiscreteChoice],
    categorical_indices: Sequence[int],
) -> Dict[str, Any]:
    config = copy.deepcopy(dict(base_config))
    for key, (low, high), value in zip(param_keys, ranges, continuous_vector):
        clamped = min(max(float(value), low), high)
        _apply_parameter(config, key, clamped)

    for choice, raw_idx in zip(discrete_choices, categorical_indices):
        if not choice.options:
            continue
        idx = int(raw_idx)
        if idx < 0:
            idx = 0
        if idx >= len(choice.options):
            idx = len(choice.options) - 1
        option = choice.options[idx]
        _apply_discrete_choice(config, choice, option)

    return config
