from __future__ import annotations

import json
from pathlib import Path

from dt_builder_backend.catalog.spec.dt_contract import DTContract
from dt_builder_backend.catalog.spec.schema import SchemaValidator


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = (
    PROJECT_ROOT / "src" / "dt_builder_backend" / "catalog" / "spec" / "schema.json"
)


def test_validate_chain_profile_reads_schema_enum_from_properties(
    tmp_path: Path,
) -> None:
    payload = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    payload["properties"]["chain_profile"]["enum"] = ["custom-chain"]

    schema_path = tmp_path / "schema.json"
    schema_path.write_text(json.dumps(payload), encoding="utf-8")

    validator = SchemaValidator(schema_path=schema_path)
    is_valid, errors = validator.validate_chain_profile("custom-chain")

    assert is_valid is True
    assert errors == []


def test_validate_chain_profile_accepts_known_aliases() -> None:
    validator = SchemaValidator()

    for profile in (
        "evm-pos",
        "evm_pos",
        "evm-pow",
        "evm_pow",
        "bitcoin-reference",
        "bitcoin_reference",
    ):
        is_valid, errors = validator.validate_chain_profile(profile)
        assert is_valid is True, (profile, errors)
        assert errors == []


def test_validate_chain_profile_rejects_unknown_profile() -> None:
    validator = SchemaValidator()

    is_valid, errors = validator.validate_chain_profile("mystery-chain")

    assert is_valid is False
    assert errors
    assert "Invalid chain profile: mystery-chain." in errors[0]


def test_dt_contract_validate_config_allows_extra_component_parameters_under_components() -> (
    None
):
    contract = DTContract()
    config = contract.create_config("evm-pos")

    config["components"]["consensus"]["unexpected_knob"] = 123

    contract.validate_config(config)


def test_dt_contract_validate_config_accepts_part1_network_latency_range() -> None:
    contract = DTContract()
    config = contract.create_config("evm-pow")

    config["components"]["network"]["network_latency_ms"] = 7095.44310780877

    contract.validate_config(config)

