"""Conflict-graph helpers for deterministic synthetic MEV/PBS slots."""

from __future__ import annotations

from typing import Dict, Iterable, Set

from .bundle_model import effective_conflict_keys
from .slot_schema import SlotFixture


def build_conflict_graph(fixture: SlotFixture) -> dict[str, set[str]]:
    graph: Dict[str, Set[str]] = {
        bundle.bundle_id: set() for bundle in fixture.candidate_bundles
    }
    bundle_keys = {
        bundle.bundle_id: effective_conflict_keys(bundle, fixture.perturbations)
        for bundle in fixture.candidate_bundles
    }
    bundle_ids = list(graph)
    for left_id in bundle_ids:
        for right_id in bundle_ids:
            if left_id >= right_id:
                continue
            if bundle_keys[left_id] & bundle_keys[right_id]:
                graph[left_id].add(right_id)
                graph[right_id].add(left_id)
    return {key: set(value) for key, value in graph.items()}


def selection_is_conflict_free(
    selected_bundle_ids: Iterable[str],
    graph: dict[str, set[str]],
) -> bool:
    selected = [str(item) for item in selected_bundle_ids]
    for index, bundle_id in enumerate(selected):
        conflicts = graph.get(bundle_id, set())
        if any(other in conflicts for other in selected[index + 1 :]):
            return False
    return True


__all__ = ["build_conflict_graph", "selection_is_conflict_free"]
