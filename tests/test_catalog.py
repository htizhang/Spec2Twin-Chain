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
    assert "evaluation-three-axis" in names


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
        requested_outcomes=(
            "Produce a compiler-friendly RequestPack for a Bitcoin digital twin.",
        ),
        evaluation_signals=(
            "Execution-fidelity signal: state transition logic matches Bitcoin-like UTXO behavior via btc_block_v1.",
            "Observability-readiness signal: telemetry can emit Bitcoin-relevant metrics.",
        ),
    )

    bundle = catalog.bundle_for_candidate(request_pack, candidate_index=1)

    assert bundle[0].name == "family-bitcoin"
    assert any(seed.name == "evaluation-calibration" for seed in bundle)


def test_adversarial_seeds_do_not_outcompete_mev_pbs_for_non_adversarial_mev_requests() -> None:
    # Wave 9 regression: capability-adversarial-injection was at priority 9,
    # outcompeting capability-mev-pbs (priority 7) as the top-ranked capability
    # seed for non-adversarial MEV/PBS requests via alphabetical tie-breaking.
    # Fix: lowered adversarial priority to 6.  Convention: non-baseline
    # experiment-specific capability seeds must ship at priority <= 8 so they
    # never tie with or outrank baseline capability seeds on irrelevant requests.
    #
    # The test checks the PRIMARY bundle (index 0) — the bundle selected for
    # candidate_index=1.  select_seed_bundles() intentionally surfaces every
    # capability seed as an alternative bundle, so checking the union of all
    # bundles would always include every seed; what matters is which seed wins
    # the top_capability slot used by the primary bundle.
    catalog = _catalog()
    request_pack = RequestPack(
        normalized_problem=(
            "Design an EVM digital twin with MEV extraction and PBS validator-policy "
            "modeling. Include bundle selection, builder efficiency, and proposer "
            "separation."
        ),
        chain_family_candidates=("evm_pos",),
        evaluation_signals=("builder efficiency", "mev extraction rate"),
    )
    bundles = catalog.select_seed_bundles(request_pack)
    assert bundles, "at least one bundle must be selected"
    primary_capability_names = {
        seed.name for seed in bundles[0] if seed.kind == "capability"
    }
    assert "capability-mev-pbs" in primary_capability_names, (
        "capability-mev-pbs must be the top capability for a plain MEV/PBS request"
    )
    assert "capability-adversarial-injection" not in primary_capability_names, (
        "capability-adversarial-injection must NOT be the top capability for a "
        "request with no adversarial/attack/exploit tokens (Wave 9 priority regression)"
    )


def test_adversarial_seeds_DO_select_for_adversarial_requests() -> None:
    # Positive-match guard: lowering adversarial seed priority to 6 must not
    # break selection when the request explicitly contains adversarial tokens.
    # With token matches (+10 each) the adversarial seed scores well above any
    # zero-token-match competitor, so it should win the top_capability slot in
    # the primary bundle.
    catalog = _catalog()
    request_pack = RequestPack(
        normalized_problem=(
            "Model an adversarial attack on the mempool: injection, concealment, "
            "disruption, and detection evasion by a rational adversary."
        ),
        chain_family_candidates=("evm_pos",),
        evaluation_signals=("attack detection rate", "disruption magnitude"),
    )
    bundles = catalog.select_seed_bundles(request_pack)
    assert bundles, "at least one bundle must be selected"
    primary_capability_names = {
        seed.name for seed in bundles[0] if seed.kind == "capability"
    }
    assert "capability-adversarial-injection" in primary_capability_names, (
        "capability-adversarial-injection must be the top capability when the "
        "request contains adversarial/attack/injection tokens"
    )


def test_render_parameter_surface_includes_registry_discrete_choices() -> None:
    catalog = _catalog()

    summary = catalog.render_parameter_surface(("bitcoin",))

    assert "block_interval_sec" in summary
    assert "consensus_technique" in summary
