"""Schema and validation for relay-archive records consumed by Phase 10."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from jsonschema import Draft7Validator

RELAY_ARCHIVE_SCHEMA_VERSION = "1.0.0"

_KNOWN_RELAY_NAME_ALIASES: dict[str, str] = {
    "flashbots": "flashbots",
    "flashbots_relay": "flashbots",
    "boost-relay.flashbots.net": "flashbots",
    "bloxroute_max_profit": "bloxroute_max_profit",
    "bloxroute-max-profit": "bloxroute_max_profit",
    "bloxroute": "bloxroute_max_profit",
    "eden": "eden",
    "eden_network": "eden",
    "ultra_sound": "ultra_sound",
    "ultrasound": "ultra_sound",
    "aestus": "aestus",
    "agnostic_gnosis": "agnostic_gnosis",
}

_BUILDER_PUBKEY_PATTERN = "^0x[0-9a-fA-F]{96}$"
_PAYLOAD_HASH_PATTERN = "^0x[0-9a-fA-F]{64}$"


class HistoricalDataSchemaError(ValueError):
    """Raised when a relay-archive record fails schema validation.

    The message contains an actionable per-field diagnostic, distinguishing this
    error from a generic JSON decode failure.
    """


@dataclass(frozen=True, slots=True)
class RelayArchiveRecord:
    """A normalized relay-archive record.

    Field schema:

    ============   =====================================================================
    Field          Description
    ============   =====================================================================
    slot           Beacon-chain slot number (>= 0).
    block_number   Execution-layer block number.
    value_wei      Block proposer value in wei (non-negative integer).
    builder_pubkey 96-hex-character (with 0x prefix) BLS builder public key.
    relay_name     Canonical relay identifier (see ``_KNOWN_RELAY_NAME_ALIASES``).
    timestamp_ms   Slot timestamp in unix milliseconds.
    payload_hash   64-hex-character (with 0x prefix) execution payload hash.
    ============   =====================================================================
    """

    slot: int
    block_number: int
    value_wei: int
    builder_pubkey: str
    relay_name: str
    timestamp_ms: int
    payload_hash: str

    @property
    def value_eth(self) -> float:
        """Return ``value_wei`` rendered as ETH (1 ETH = 1e18 wei)."""
        return float(self.value_wei) / 1e18


def relay_archive_record_json_schema() -> dict[str, Any]:
    """Return the JSON Schema (Draft 7) for one relay-archive record."""
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "slot",
            "block_number",
            "value_wei",
            "builder_pubkey",
            "relay_name",
            "timestamp_ms",
            "payload_hash",
        ],
        "properties": {
            "slot": {"type": "integer", "minimum": 0},
            "block_number": {"type": "integer", "minimum": 0},
            "value_wei": {"type": "integer", "minimum": 0},
            "builder_pubkey": {
                "type": "string",
                "pattern": _BUILDER_PUBKEY_PATTERN,
            },
            "relay_name": {"type": "string", "minLength": 1},
            "timestamp_ms": {"type": "integer", "minimum": 0},
            "payload_hash": {
                "type": "string",
                "pattern": _PAYLOAD_HASH_PATTERN,
            },
        },
    }


def relay_archive_record_from_payload(
    payload: Mapping[str, Any],
    *,
    allow_unknown_fields: bool = False,
) -> RelayArchiveRecord:
    """Validate ``payload`` and return a :class:`RelayArchiveRecord`.

    Parameters
    ----------
    payload:
        The raw record dict, e.g. one entry from a JSONL relay archive file.
    allow_unknown_fields:
        When ``False`` (default), the record is validated against the strict
        ``additionalProperties: false`` schema; unknown fields raise
        :class:`HistoricalDataSchemaError`. Set ``True`` to drop unknown fields
        silently, which is sometimes appropriate for upstream API churn.
    """
    if not isinstance(payload, Mapping):
        raise HistoricalDataSchemaError(
            "relay archive record must be a JSON object, "
            f"got {type(payload).__name__}"
        )

    if allow_unknown_fields:
        known_keys = set(relay_archive_record_json_schema()["properties"].keys())
        filtered = {k: v for k, v in payload.items() if k in known_keys}
    else:
        filtered = dict(payload)

    schema = relay_archive_record_json_schema()
    validator = Draft7Validator(schema)
    errors = sorted(validator.iter_errors(filtered), key=lambda e: list(e.path))
    if errors:
        first = errors[0]
        path = ".".join(str(p) for p in first.absolute_path) or "<record>"
        raise HistoricalDataSchemaError(
            f"relay archive record invalid at '{path}': {first.message}"
        )

    relay_name_raw = str(filtered["relay_name"]).strip().lower()
    relay_name = _KNOWN_RELAY_NAME_ALIASES.get(relay_name_raw, relay_name_raw)

    return RelayArchiveRecord(
        slot=int(filtered["slot"]),
        block_number=int(filtered["block_number"]),
        value_wei=int(filtered["value_wei"]),
        builder_pubkey=str(filtered["builder_pubkey"]),
        relay_name=relay_name,
        timestamp_ms=int(filtered["timestamp_ms"]),
        payload_hash=str(filtered["payload_hash"]),
    )


__all__ = [
    "RELAY_ARCHIVE_SCHEMA_VERSION",
    "HistoricalDataSchemaError",
    "RelayArchiveRecord",
    "relay_archive_record_from_payload",
    "relay_archive_record_json_schema",
]
