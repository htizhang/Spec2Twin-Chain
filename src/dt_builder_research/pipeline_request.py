"""Request-level helpers for the research builder pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from .contracts import AttachmentDescriptor, RequestPack


def _attachment_inventory(
    attachments: Sequence[str],
    *,
    existing_inventory: Sequence[AttachmentDescriptor] = (),
) -> tuple[AttachmentDescriptor, ...]:
    existing_by_path = {
        str(Path(item.path).resolve()): item
        for item in existing_inventory
        if str(item.path).strip()
    }
    inventory: list[AttachmentDescriptor] = []
    for item in attachments:
        path = Path(str(item)).resolve()
        existing = existing_by_path.get(str(path))
        inventory.append(
            AttachmentDescriptor(
                path=str(path),
                kind=(
                    str(existing.kind).strip()
                    if existing is not None and str(existing.kind).strip()
                    else (path.suffix.lower().lstrip(".") or "attachment")
                ),
                exists=path.exists(),
                notes=(
                    str(existing.notes)
                    if existing is not None and str(existing.notes).strip()
                    else ("" if path.exists() else "path_not_found")
                ),
            )
        )
    return tuple(inventory)


_CHAIN_PROFILE_ALIASES = {
    "bitcoin": "bitcoin",
    "bitcoin_reference": "bitcoin_reference",
    "bitcoin reference": "bitcoin_reference",
    "evm_pos": "evm_pos",
    "evm-pos": "evm_pos",
    "evm pos": "evm_pos",
    "ethereum": "evm_pos",
    "ethereum pos": "evm_pos",
    "proof of stake": "evm_pos",
    "evm_pow": "evm_pow",
    "evm-pow": "evm_pow",
    "evm pow": "evm_pow",
    "ethereum pow": "evm_pow",
    "proof of work": "evm_pow",
    "solana": "solana",
    "tendermint": "tendermint",
    "cosmos": "tendermint",
}


_MODULE_ALIASES = {
    "consensus_pos": "consensus",
    "consensus_pow": "consensus",
    "execution_evm": "execution",
    "execution_utxo": "execution",
    "execution_parallel": "execution",
    "state_storage": "state",
    "l2_rollups": "l2",
    "protocols_defi": "protocols",
    "program_runtime": "programs",
}


def _normalize_chain_profile(raw_value: str) -> str:
    key = str(raw_value).strip().lower().replace("-", " ").replace("_", " ")
    canonical = _CHAIN_PROFILE_ALIASES.get(key)
    if canonical:
        return canonical
    normalized = key.replace(" ", "_")
    if normalized in _CHAIN_PROFILE_ALIASES.values():
        return normalized
    return "evm_pos"


def _normalize_enabled_modules(values: Sequence[str]) -> tuple[str, ...]:
    selected: list[str] = []
    for value in values:
        text = str(value).strip()
        if not text:
            continue
        canonical = _MODULE_ALIASES.get(text.lower(), text.lower())
        if canonical not in selected:
            selected.append(canonical)
    if not selected:
        selected = [
            "network",
            "mempool",
            "consensus",
            "execution",
            "state",
            "telemetry",
        ]
    return tuple(selected)


def _normalize_request_pack(
    payload: Mapping[str, Any], attachments: Sequence[str]
) -> RequestPack:
    request_pack = RequestPack.from_dict(payload)
    return RequestPack(
        normalized_problem=request_pack.normalized_problem,
        evidence_summary=request_pack.evidence_summary,
        chain_family_candidates=request_pack.chain_family_candidates,
        requested_outcomes=request_pack.requested_outcomes,
        evaluation_signals=request_pack.evaluation_signals,
        assumptions=request_pack.assumptions,
        unresolved_gaps=request_pack.unresolved_gaps,
        attachment_inventory=_attachment_inventory(
            attachments,
            existing_inventory=request_pack.attachment_inventory,
        ),
        metadata=dict(request_pack.metadata),
    )
