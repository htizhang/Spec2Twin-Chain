from __future__ import annotations

import pytest

from spec2twin.spec import (
    Architecture,
    NumericRange,
    check_architecture,
    check_experiment_ranges,
    enumerate_architectures,
    parameter_space,
)

PARAMETER_RANGES = {
    "block_interval_sec": NumericRange(1.0, 20.0),
    "base_tx_per_tick": NumericRange(10.0, 500.0),
    "mempool_max_size": NumericRange(1_000, 20_000),
    "block_gas_limit": NumericRange(5_000_000, 40_000_000),
    "gas_per_tx": NumericRange(21_000, 100_000),
    "network_latency_ms": NumericRange(10.0, 5_000.0),
    "block_size_bytes": NumericRange(100_000, 5_000_000),
    "bytes_per_tx": NumericRange(100, 1_000),
    "execution_tx_multiplier": NumericRange(0.5, 2.0),
    "execution_jitter": NumericRange(0.0, 0.2),
}


def _architecture(
    *,
    family: str = "evm_pow",
    bounds: dict[str, NumericRange] | None = None,
) -> Architecture:
    return next(
        enumerate_architectures(
            family,
            PARAMETER_RANGES if bounds is None else bounds,
        )
    )


def test_structural_space_contains_every_family_and_module_subset() -> None:
    expected_counts = {
        "bitcoin": 4,
        "evm_pos": 128,
        "evm_pow": 64,
        "solana": 4,
        "tendermint": 8,
    }

    spaces = {
        family: list(enumerate_architectures(family, PARAMETER_RANGES))
        for family in expected_counts
    }

    assert {family: len(items) for family, items in spaces.items()} == expected_counts
    assert sum(map(len, spaces.values())) == 208
    assert spaces["evm_pow"][0].modules == frozenset(
        {
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "telemetry",
        }
    )
    assert spaces["evm_pow"][-1].modules == frozenset(
        {
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "mining",
            "telemetry",
            "fee_market",
            "mev_pbs",
            "oracles",
            "bridges",
            "protocols",
            "agents",
        }
    )


def test_parameter_space_returns_the_proposed_ranges_unchanged() -> None:
    architecture = _architecture()

    theta = parameter_space(architecture)

    assert theta == PARAMETER_RANGES
    assert theta is not architecture.bounds


def test_validity_check_reports_structural_and_parameter_violations() -> None:
    bounds = dict(PARAMETER_RANGES)
    bounds.pop("gas_per_tx")
    bounds["unknown"] = NumericRange(0.0, 1.0)
    architecture = Architecture(
        family="evm_pow",
        modules=frozenset(
            {
                "network",
                "mempool",
                "consensus",
                "execution",
                "state",
                "telemetry",
                "staking",
            }
        ),
        bounds=bounds,
    )

    violations = check_architecture(architecture)

    assert [(item.code, item.path) for item in violations] == [
        ("missing_required_module", "modules.mining"),
        ("module_not_allowed", "modules.staking"),
        ("missing_parameter", "bounds.gas_per_tx"),
        ("unknown_parameter", "bounds.unknown"),
    ]


def test_proposed_ranges_outside_experiment_ranges_are_invalid_not_clipped() -> None:
    proposed = dict(PARAMETER_RANGES)
    proposed["network_latency_ms"] = NumericRange(1.0, 8_000.0)
    architecture = _architecture(bounds=proposed)

    violations = check_experiment_ranges(architecture, PARAMETER_RANGES)

    assert [(item.code, item.path) for item in violations] == [
        ("proposal_outside_experiment_range", "bounds.network_latency_ms")
    ]
    assert architecture.bounds["network_latency_ms"] == NumericRange(1.0, 8_000.0)
    assert parameter_space(architecture) == proposed


def test_experiment_range_check_requires_every_range() -> None:
    experiment_ranges = dict(PARAMETER_RANGES)
    experiment_ranges.pop("gas_per_tx")

    violations = check_experiment_ranges(_architecture(), experiment_ranges)

    assert [(item.code, item.path) for item in violations] == [
        ("missing_experiment_range", "experiment_ranges.gas_per_tx")
    ]


@pytest.mark.parametrize(
    ("parameter", "invalid_range", "expected_code"),
    [
        ("block_interval_sec", NumericRange(0.0, 20.0), "range_outside_hard_limits"),
        ("execution_jitter", NumericRange(0.2, 0.1), "range_order"),
        ("mempool_max_size", NumericRange(1_000.5, 2_000), "range_type"),
        ("base_tx_per_tick", NumericRange(float("nan"), 20.0), "range_finite"),
    ],
)
def test_hard_parameter_limits_are_explicit(
    parameter: str,
    invalid_range: NumericRange,
    expected_code: str,
) -> None:
    bounds = dict(PARAMETER_RANGES)
    bounds[parameter] = invalid_range

    violations = check_architecture(_architecture(bounds=bounds))

    assert [(item.code, item.path) for item in violations] == [
        (expected_code, f"bounds.{parameter}")
    ]


def test_unknown_family_is_rejected_without_a_fallback() -> None:
    architecture = Architecture(
        family="unknown",
        modules=frozenset(),
        bounds={},
    )

    violations = check_architecture(architecture)

    assert [(item.code, item.path) for item in violations] == [
        ("unknown_family", "family")
    ]
    with pytest.raises(ValueError, match="unknown_family:unknown"):
        list(enumerate_architectures("unknown", PARAMETER_RANGES))
