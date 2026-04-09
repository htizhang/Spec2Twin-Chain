from __future__ import annotations

from pathlib import Path

from dt_builder_research.catalog import ReferenceCatalog
from dt_builder_research.contracts import RequestPack


def _catalog() -> ReferenceCatalog:
    root = Path(__file__).resolve().parents[1]
    return ReferenceCatalog(root)


def test_reference_catalog_loads_seed_templates() -> None:
    catalog = _catalog()
    names = {seed.name for seed in catalog.seed_templates}
    assert "family-bitcoin" in names
    assert "evaluation-calibration" in names


def test_reference_catalog_selects_seed_bundles_deterministically() -> None:
    catalog = _catalog()
    request_pack = RequestPack(
        normalized_problem="Design a blockchain twin with governance and calibration error minimization",
        chain_family_candidates=("bitcoin", "evm_pos"),
        evaluation_signals=("minimize calibration error",),
    )
    bundle_1 = catalog.bundle_for_candidate(request_pack, candidate_index=1)
    bundle_2 = catalog.bundle_for_candidate(request_pack, candidate_index=2)
    bundle_reuse = catalog.bundle_for_candidate(
        request_pack,
        candidate_index=len(catalog.select_seed_bundles(request_pack)) + 1,
    )
    assert bundle_1[0].name == "family-bitcoin"
    assert bundle_2[0].name == "family-evm-pos"
    assert bundle_reuse[0].name == "family-bitcoin"
    assert any(seed.name == "evaluation-calibration" for seed in bundle_1)


def test_reference_catalog_keeps_family_seeds_inside_explicit_request_family() -> None:
    catalog = _catalog()
    request_pack = RequestPack(
        normalized_problem="Design a Solana twin with calibration and throughput goals",
        chain_family_candidates=("solana",),
        evaluation_signals=("throughput", "calibration error"),
    )
    bundles = catalog.select_seed_bundles(request_pack)
    assert bundles
    assert all(bundle[0].name == "family-solana" for bundle in bundles)


def test_reference_catalog_prefers_calibration_seed_for_plain_bitcoin_request() -> None:
    catalog = _catalog()
    request_pack = RequestPack(
        normalized_problem="Design a bounded Bitcoin-family blockchain digital twin with canonical runtime surfaces.",
        chain_family_candidates=("bitcoin", "bitcoin-reference"),
        requested_outcomes=("Produce a compiler-friendly RequestPack for a Bitcoin digital twin.",),
        evaluation_signals=(
            "Execution-fidelity signal: state transition logic matches Bitcoin-like UTXO behavior via btc_block_v1.",
            "Observability-readiness signal: telemetry can emit Bitcoin-relevant metrics.",
        ),
    )

    bundle = catalog.bundle_for_candidate(request_pack, candidate_index=1)

    assert bundle[0].name == "family-bitcoin"
    assert any(seed.name == "evaluation-calibration" for seed in bundle)


def test_render_parameter_surface_includes_registry_discrete_choices() -> None:
    catalog = _catalog()

    summary = catalog.render_parameter_surface(("bitcoin",))

    assert "block_interval_sec" in summary
    assert "consensus_technique" in summary
