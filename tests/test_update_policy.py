from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import statistics
from pathlib import Path

import pytest

from spec2twin.cli import main
from spec2twin.tasks.inclusion import (
    PARAMETER_LIMITS,
    evaluate_inclusion,
    load_inclusion_scenarios,
)
from spec2twin.tasks.update_policy import (
    evaluate_llm_update_policy,
    evaluate_update_policies,
)

EXPERIMENT = Path(__file__).parents[1] / "experiments" / "part2_3_update_policy"
CONFIG = EXPERIMENT / "config.json"
TWIN = EXPERIMENT.parent / "part1_calibration" / "results" / "calibrated_twin.json"
NON_LLM_POLICIES = (
    "never_update",
    "rule_based_gsmp_selective",
    "always_update",
)
DEVELOPMENT_SEED = 1  # outside the reported seeds
TUNING_SEEDS = (11, 12, 13)  # development seeds of the rule hours and warm starts
# sha256 of the Part 2.2b fixtures; the Part 2.3 fixtures must leave them as they are.
INCLUSION_FIXTURES = {
    "inclusion_scenario_low_congestion.json": (
        "98be71eeccca8f845c2d884fc8a040925e7d8d4dc0afaa7b5e6c3f831ac6e67e"
    ),
    "inclusion_scenario_high_congestion.json": (
        "c9523fc67179cf3db3fce246ef36a4ea80e378fa22fd0552fd594bf7038b18b7"
    ),
    "inclusion_scenario_fee_spike.json": (
        "5209c68d3f26a58bc491c240ba7e259ae3488bb3c6d282259af3234db293939b"
    ),
    "inclusion_scenario_replacement.json": (
        "ecdca0a49eddd2fd700e700742467cecd95296d3db6c2b78d4d90afd126c00a9"
    ),
    "inclusion_scenario_target_horizon.json": (
        "9feb26fd86071447e21dea60803caeaa1fbd1ac1410642d8ee3f60a26991c633"
    ),
}


def _json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_config(directory: Path, config: dict[str, object]) -> Path:
    """Write config into directory with its inputs still read from EXPERIMENT."""

    relocated = {
        **config,
        "scenarios": [
            {**item, "path": os.path.relpath(EXPERIMENT / item["path"], directory)}
            for item in config["scenarios"]
        ],
        "path_file": os.path.relpath(EXPERIMENT / config["path_file"], directory),
    }
    path = directory / "config.json"
    path.write_text(json.dumps(relocated), encoding="utf-8")
    return path


def test_generate_rewrites_the_committed_fixtures_byte_for_byte(
    tmp_path: Path,
) -> None:
    experiment = tmp_path / "part2_3_update_policy"
    experiment.mkdir()
    shutil.copy(CONFIG, experiment)
    (tmp_path / "part1_calibration" / "results").mkdir(parents=True)
    shutil.copy(TWIN, tmp_path / "part1_calibration" / "results")
    committed = sorted((EXPERIMENT / "fixtures").iterdir())

    for _ in range(2):
        assert main(["generate", str(experiment)]) == 0
        generated = sorted((experiment / "fixtures").iterdir())
        assert [path.name for path in generated] == [path.name for path in committed]
        for new, old in zip(generated, committed, strict=True):
            assert new.read_bytes() == old.read_bytes(), old.name


def test_inclusion_fixtures_are_unchanged() -> None:
    directory = EXPERIMENT.parent / "part2_2b_inclusion" / "fixtures"

    for name, digest in INCLUSION_FIXTURES.items():
        assert hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest


def test_validity_bands_are_the_envelope_of_the_inclusion_fixtures() -> None:
    config = _json(CONFIG)
    fixtures = [_json(EXPERIMENT / item["path"]) for item in config["scenarios"]]

    for band, trace in (
        ("base_fee_mean_gwei", "base_fee_gwei_trace"),
        ("mempool_pressure_mean", "mempool_pressure_trace"),
    ):
        highest = max(statistics.fmean(fixture[trace]) for fixture in fixtures)
        lower, upper = config["validity_bands"][band]
        assert lower == 0.0
        assert highest <= upper < highest + 1e-4


def test_non_llm_arms_launch_never_sometimes_and_every_hour(tmp_path: Path) -> None:
    config = _json(CONFIG)
    config["seeds"] = [DEVELOPMENT_SEED]
    scores = evaluate_update_policies(_write_config(tmp_path, config)).policy_scores

    assert set(scores) == set(NON_LLM_POLICIES)
    assert scores["never_update"]["optimizer_launches_per_day"] == 0.0
    assert 0.0 < scores["rule_based_gsmp_selective"]["optimizer_launches_per_day"] < 24
    assert scores["always_update"]["optimizer_launches_per_day"] == 24.0


def test_tuning_seeds_rank_the_rule_first_and_never_last(tmp_path: Path) -> None:
    config = _json(CONFIG)
    assert not set(TUNING_SEEDS) & set(config["seeds"])
    config["seeds"] = list(TUNING_SEEDS)
    scores = evaluate_update_policies(_write_config(tmp_path, config)).policy_scores
    never, rule, always = (scores[name] for name in NON_LLM_POLICIES)

    assert rule["J_operational"] < always["J_operational"] < never["J_operational"]
    for never_seed, rule_seed, always_seed in zip(
        never["per_seed_J_operational"],
        rule["per_seed_J_operational"],
        always["per_seed_J_operational"],
        strict=True,
    ):
        assert rule_seed < always_seed < never_seed


def test_claude_configuration_differs_only_in_the_llm() -> None:
    codex = _json(CONFIG)
    claude = _json(EXPERIMENT / "claude.json")

    assert codex.pop("llm")["name"] == "codex"
    assert claude.pop("llm")["name"] == "claude"
    assert codex == claude


def test_static_policy_family_starts_as_adaptive_urgency_with_zero_gain(
    tmp_path: Path,
) -> None:
    config = _json(CONFIG)
    config["seeds"] = [DEVELOPMENT_SEED]
    vector = {name: config["starting_policy"][name] for name in PARAMETER_LIMITS}
    scenarios = load_inclusion_scenarios(
        tuple(EXPERIMENT / item["path"] for item in config["scenarios"])
    )
    zero_gain = {**vector, "inclusion_urgency_gain": 0.0}
    assert vector["inclusion_urgency_gain"] > 0.0
    assert (
        evaluate_inclusion(scenarios, "static_cost_balanced", vector).optimized_rows
        == evaluate_inclusion(scenarios, "adaptive_urgency", zero_gain).optimized_rows
    )

    (tmp_path / "static").mkdir()
    (tmp_path / "adaptive").mkdir()
    static = _write_config(
        tmp_path / "static", {**config, "policy_family": "static_cost_balanced"}
    )
    adaptive = _write_config(
        tmp_path / "adaptive",
        {
            **config,
            "policy_family": "adaptive_urgency",
            "starting_policy": {
                **config["starting_policy"],
                "inclusion_urgency_gain": 0.0,
            },
        },
    )
    assert (
        evaluate_update_policies(static).policy_scores
        == evaluate_update_policies(adaptive).policy_scores
    )

    unknown = _write_config(tmp_path, {**_json(CONFIG), "policy_family": "unknown"})
    with pytest.raises(ValueError, match="unknown policy family"):
        evaluate_update_policies(unknown)


def test_update_policy_inputs_exclude_uncommitted_controller_fields() -> None:
    config = _json(CONFIG)

    assert config["policies"] == list(NON_LLM_POLICIES)
    assert "llm_controller" not in config


@pytest.mark.parametrize(
    ("configuration", "reply"),
    (
        (
            "config.json",
            "pathlib.Path(args[args.index('-o') + 1]).write_text"
            '(\'{"action": "keep"}\')\n'
            "print(json.dumps({'type': 'turn.completed',"
            " 'usage': {'input_tokens': 3, 'output_tokens': 1}}))\n",
        ),
        (
            "claude.json",
            "print(json.dumps({'type': 'result', 'subtype': 'success',"
            " 'is_error': False, 'structured_output': {'action': 'keep'},"
            " 'usage': {'input_tokens': 3, 'cache_creation_input_tokens': 0,"
            " 'cache_read_input_tokens': 0, 'output_tokens': 1}}))\n",
        ),
    ),
)
def test_llm_arm_uses_the_configured_adapter_without_a_fallback(
    tmp_path: Path,
    configuration: str,
    reply: str,
) -> None:
    config = _json(EXPERIMENT / configuration)
    config["seeds"] = [DEVELOPMENT_SEED]
    for scenario in config["scenarios"]:
        scenario["path"] = os.path.relpath(EXPERIMENT / scenario["path"], tmp_path)
    path_data = _json(EXPERIMENT / "data" / "path.json")
    path_data["horizon_hours"] = 1
    path_data["periods"] = [
        {
            "start_hour": 1,
            "end_hour": 1,
            "label": "stable",
            "scenario_cycle": ["low_congestion"],
        }
    ]
    path_file = tmp_path / "path.json"
    path_file.write_text(json.dumps(path_data), encoding="utf-8")
    config["path_file"] = path_file.name
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(config), encoding="utf-8")
    executable = tmp_path / config["llm"]["name"]
    prompt_file = tmp_path / "prompt.json"
    executable.write_text(
        "#!/usr/bin/env python3\n"
        "import json, pathlib, sys\n"
        "args = sys.argv[1:]\n"
        f"pathlib.Path({str(prompt_file)!r}).write_text(sys.stdin.read())\n" + reply,
        encoding="utf-8",
    )
    executable.chmod(executable.stat().st_mode | stat.S_IXUSR)

    result = evaluate_llm_update_policy(
        config_file,
        executable=str(executable),
    )

    assert result.status == "completed"
    assert result.policy_score is not None
    assert len(result.calls) == 1
    assert result.calls[0].usage is not None
    # The worker sees the validity status, never the hidden regime label.
    assert set(_json(prompt_file)["episode"]) == {
        "hour",
        "review_clock",
        "validity_status",
        "outside_hours",
        "hours_since_update",
    }


def test_llm_arm_rejects_an_unknown_llm(tmp_path: Path) -> None:
    config = _json(CONFIG)
    config["llm"]["name"] = "other"

    with pytest.raises(ValueError, match="unknown llm: 'other'"):
        evaluate_llm_update_policy(_write_config(tmp_path, config))
