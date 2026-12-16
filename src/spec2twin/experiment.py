"""Strict experiment loading, dispatch, and one-time record writing."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, is_dataclass
from functools import partial
from pathlib import Path
from typing import cast

from spec2twin.bilevel import run_bilevel
from spec2twin.llm import LlmConfig, run_claude, run_codex
from spec2twin.proposers import (
    ExpertProposer,
    LlmProposer,
    Proposer,
    RandomProposer,
)
from spec2twin.spec import NumericRange
from spec2twin.tasks.adversarial import (
    AdversarialTask,
    load_adversarial_scenarios,
)
from spec2twin.tasks.calibration import CalibrationTask, GuidedCalibrationTask
from spec2twin.tasks.congestion import CongestionTask, load_congestion_scenarios
from spec2twin.tasks.inclusion import InclusionTask, load_inclusion_scenarios
from spec2twin.tasks.interface import JsonValue, Task
from spec2twin.tasks.mev import MevTask, load_mev_scenarios
from spec2twin.tasks.update_policy import (
    evaluate_llm_update_policy,
    evaluate_update_policies,
)


def _object(
    value: JsonValue,
    keys: frozenset[str],
    label: str,
) -> dict[str, JsonValue]:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    if set(value) != keys:
        raise ValueError(f"{label} keys do not match the contract")
    return value


def _relative_path(root: Path, value: JsonValue, label: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty relative path")
    path = Path(value)
    if path.is_absolute():
        raise ValueError(f"{label} must be relative to the configuration")
    return root / path


def _ranges(
    value: JsonValue,
    label: str = "experiment_ranges",
) -> dict[str, tuple[float, float]]:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{label} must be a non-empty object")
    ranges: dict[str, tuple[float, float]] = {}
    for name, endpoints in value.items():
        if (
            not isinstance(endpoints, list)
            or len(endpoints) != 2
            or isinstance(endpoints[0], bool)
            or isinstance(endpoints[1], bool)
            or not isinstance(endpoints[0], (int, float))
            or not isinstance(endpoints[1], (int, float))
        ):
            raise ValueError(f"experiment range {name} must have numeric endpoints")
        ranges[name] = (float(endpoints[0]), float(endpoints[1]))
    return ranges


def _scenario_paths(
    root: Path,
    value: JsonValue,
) -> tuple[Path, ...]:
    if not isinstance(value, list) or not value:
        raise ValueError("scenarios must be a non-empty array")
    return tuple(
        _relative_path(root, item, f"scenarios[{index}]")
        for index, item in enumerate(value)
    )


def _task(config: JsonValue, root: Path) -> Task:
    if not isinstance(config, dict):
        raise ValueError("task must be an object")
    name = config.get("name")
    if name == "calibration":
        keys = {"name", "evidence", "horizon", "seed", "experiment_ranges"}
        if "guided_experiment_ranges" in config or "guided_from_iteration" in config:
            # The optional switch to guided ranges needs both of its keys.
            keys |= {"guided_experiment_ranges", "guided_from_iteration"}
        values = _object(config, frozenset(keys), "task")
        evidence_path = _relative_path(root, values["evidence"], "task.evidence")
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        if not isinstance(evidence, dict) or not isinstance(evidence.get("kpis"), dict):
            raise ValueError("calibration evidence must contain a KPI object")
        horizon = values["horizon"]
        seed = values["seed"]
        if not isinstance(horizon, int) or isinstance(horizon, bool):
            raise ValueError("task.horizon must be an integer")
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("task.seed must be an integer")
        kpis = cast(Mapping[str, int | float], evidence["kpis"])

        def ranges(key: str) -> dict[str, NumericRange]:
            pairs = _ranges(values[key], key).items()
            return {parameter: NumericRange(*pair) for parameter, pair in pairs}

        if "guided_from_iteration" not in values:
            return CalibrationTask(
                kpis, ranges("experiment_ranges"), horizon=horizon, seed=seed
            )
        return GuidedCalibrationTask(
            kpis,
            ranges("experiment_ranges"),
            ranges("guided_experiment_ranges"),
            cast(int, values["guided_from_iteration"]),
            horizon=horizon,
            seed=seed,
        )
    values = _object(
        config,
        frozenset({"name", "scenarios", "experiment_ranges"}),
        "task",
    )
    paths = _scenario_paths(root, values["scenarios"])
    ranges = _ranges(values["experiment_ranges"])
    if name == "congestion":
        return CongestionTask(load_congestion_scenarios(paths), ranges)
    if name == "adversarial":
        return AdversarialTask(load_adversarial_scenarios(paths), ranges)
    if name == "mev":
        return MevTask(load_mev_scenarios(paths), ranges)
    if name == "inclusion":
        return InclusionTask(load_inclusion_scenarios(paths), ranges)
    raise ValueError(f"unknown task: {name!r}")


def _proposer(config: JsonValue, task: Task) -> Proposer:
    if not isinstance(config, dict):
        raise ValueError("proposer must be an object")
    name = config.get("name")
    if name == "expert":
        values = _object(config, frozenset({"name", "batches"}), "proposer")
        batches = values["batches"]
        if not isinstance(batches, list) or any(
            not isinstance(batch, list) for batch in batches
        ):
            raise ValueError("proposer.batches must be an array of arrays")
        return ExpertProposer(cast(Sequence[Sequence[JsonValue]], batches))
    if name == "random":
        values = _object(config, frozenset({"name", "seed"}), "proposer")
        seed = values["seed"]
        if not isinstance(seed, int) or isinstance(seed, bool):
            raise ValueError("proposer.seed must be an integer")
        # shortcut: samples task.experiment_ranges only and ignores a guided switch;
        # give it the space of each iteration if a random baseline needs the switch.
        return RandomProposer(task.finite_space(), seed=seed)
    if name in ("codex", "claude"):
        values = _object(
            config,
            frozenset({"name", "model", "reasoning_effort", "timeout_seconds"}),
            "proposer",
        )
        llm = LlmConfig(
            model=cast(str, values["model"]),
            reasoning_effort=cast(str, values["reasoning_effort"]),
            timeout_seconds=cast(float, values["timeout_seconds"]),
        )
        run = run_codex if name == "codex" else run_claude
        # The executable is the command of the same name on PATH.
        return LlmProposer(
            partial(run, config=llm, executable=name), task.candidate_schema
        )
    raise ValueError(f"unknown proposer: {name!r}")


def _jsonable(value: object) -> JsonValue:
    if is_dataclass(value) and not isinstance(value, type):
        return _jsonable(asdict(value))
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise TypeError(f"cannot serialize {type(value).__name__}")


def run_config(config_path: Path, output_directory: Path) -> None:
    if output_directory.exists():
        raise FileExistsError(f"output directory already exists: {output_directory}")
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    kind = raw.get("kind") if isinstance(raw, dict) else None
    if kind == "bilevel":
        config = _object(
            raw, frozenset({"kind", "task", "proposer", "bilevel"}), "configuration"
        )
        task = _task(config["task"], config_path.parent)
        proposer = _proposer(config["proposer"], task)
        if not isinstance(config["bilevel"], dict):
            raise ValueError("bilevel must be an object")
        output_directory.mkdir(parents=True)  # claim it before the run starts
        record = _jsonable(
            run_bilevel(task, proposer, cast(dict[str, JsonValue], config["bilevel"]))
        )
        if not isinstance(record, dict):
            raise TypeError("bi-level run record must be an object")
        at_iteration = getattr(task, "at_iteration", None)
        if at_iteration is not None:  # the ranges change, so show them per proposal
            for proposal in cast(list[dict[str, JsonValue]], record["proposals"]):
                space = at_iteration(proposal["iteration"]).space_description
                proposal["experiment_ranges"] = space["experiment_ranges"]
        record["configuration"] = config
        payload: JsonValue = record
    elif kind == "update_policy":
        # The update-policy loader checks the exact configuration keys.
        output_directory.mkdir(parents=True)  # claim it before the run starts
        payload = {
            "configuration": raw,
            "non_llm": _jsonable(evaluate_update_policies(config_path)),
            "llm": _jsonable(evaluate_llm_update_policy(config_path)),
        }
    else:
        raise ValueError(f"unknown experiment kind: {kind!r}")
    text = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    with (output_directory / "run.json").open("x", encoding="utf-8") as output:
        output.write(text)


__all__ = ["run_config"]
