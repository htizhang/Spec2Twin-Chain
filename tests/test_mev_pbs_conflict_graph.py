from __future__ import annotations

from dt_builder_backend.mev_pbs import (
    build_conflict_graph,
    load_fixture_pack,
    selection_is_conflict_free,
)


def test_conflicting_bundles_cannot_both_be_selected() -> None:
    fixture = load_fixture_pack().fixtures[0]
    graph = build_conflict_graph(fixture)

    assert "bundle_gamma" in graph["bundle_alpha"]
    assert "bundle_alpha" in graph["bundle_gamma"]
    assert selection_is_conflict_free(("bundle_alpha", "bundle_gamma"), graph) is False


def test_non_conflicting_high_value_bundles_are_retained() -> None:
    fixture = load_fixture_pack().fixtures[0]
    graph = build_conflict_graph(fixture)

    assert "bundle_beta" not in graph["bundle_alpha"]
    assert selection_is_conflict_free(("bundle_alpha", "bundle_beta"), graph) is True
