"""Catalog alias definitions."""

from __future__ import annotations

from typing import Dict

CHAIN_PROFILE_ALIASES: Dict[str, str] = {
    "evm-pos": "evm-pos",
    "evm_pos": "evm-pos",
    "evm-pow": "evm-pow",
    "evm_pow": "evm-pow",
    "tendermint": "tendermint",
    "solana": "solana",
    "bitcoin": "bitcoin",
    "bitcoin-reference": "bitcoin-reference",
    "bitcoin_reference": "bitcoin-reference",
}


def canonicalize_chain_profile(profile_name: str) -> str:
    """Normalize a profile name to the catalog canonical value."""
    normalized = str(profile_name).strip().lower()
    if not normalized:
        return normalized
    return CHAIN_PROFILE_ALIASES.get(normalized, normalized.replace("_", "-"))
