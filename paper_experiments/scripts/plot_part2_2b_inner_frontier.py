#!/usr/bin/env python3
"""Plot the tracked Part 2.2b lower-level optimization frontier.

The input JSON is a compact, paper-facing extract from the local Part 2.2b
runtime archive. It records the run-scoped archive members used for the
manuscript's inner-optimization frontier figure without publishing the full
intermediate runtime tree.
"""
from __future__ import annotations

import argparse
import json
from collections import OrderedDict
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

DEFAULT_SOURCE = Path(
    "paper_experiments/part2_2b_inclusion/results/live_codex_high_budget/"
    "inner_optimization_frontier.json"
)
DEFAULT_OUTPUT_DIR = Path(
    "paper_experiments/part2_2b_inclusion/results/live_codex_high_budget"
)


def _unique_points(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: "OrderedDict[tuple[float, float, float], dict[str, Any]]" = OrderedDict()
    for member in members:
        objectives = member["objective_values"]
        key = (
            float(objectives["J_cost"]),
            float(objectives["J_fit"]),
            float(objectives["J_stab"]),
        )
        if key not in grouped:
            grouped[key] = {
                "objective_values": dict(objectives),
                "duplicate_count": 0,
                "source_iteration_indices": [],
            }
        grouped[key]["duplicate_count"] += 1
        iteration = member.get("source_iteration_index")
        if iteration not in grouped[key]["source_iteration_indices"]:
            grouped[key]["source_iteration_indices"].append(iteration)
    return list(grouped.values())


def plot_frontier(source: Path, output_dir: Path) -> None:
    payload = json.loads(source.read_text(encoding="utf-8"))
    members = payload["archive_members"]
    unique_points = payload.get("unique_objective_points") or _unique_points(members)
    reported = payload["reported_policy"]["objective_values"]
    optimizer = payload["optimizer"]

    costs = [point["objective_values"]["J_cost"] for point in unique_points]
    fits = [point["objective_values"]["J_fit"] * 1_000 for point in unique_points]
    stabs = [point["objective_values"]["J_stab"] * 1_000 for point in unique_points]
    sizes = [58 + 36 * max(0, int(point.get("duplicate_count", 1)) - 1) for point in unique_points]

    plt.rcParams.update({"font.size": 8.5, "axes.labelsize": 10, "legend.fontsize": 8.5})
    fig, ax = plt.subplots(figsize=(7.2, 4.05), constrained_layout=True)
    scatter = ax.scatter(
        costs,
        fits,
        c=stabs,
        s=sizes,
        cmap="viridis",
        edgecolors="white",
        linewidths=0.7,
        alpha=0.95,
        label="Archive objective point",
        zorder=2,
    )
    ax.scatter(
        [reported["J_cost"]],
        [reported["J_fit"] * 1_000],
        marker="*",
        s=280,
        color="#ff7f0e",
        edgecolors="black",
        linewidths=1.0,
        label="Reported policy",
        zorder=4,
    )
    ax.annotate(
        "reported policy",
        xy=(reported["J_cost"], reported["J_fit"] * 1_000),
        xytext=(reported["J_cost"] + 2.4, reported["J_fit"] * 1_000 + 0.0045),
        arrowprops={"arrowstyle": "->", "lw": 1.0, "color": "0.25"},
        color="0.25",
    )
    ax.text(
        0.98,
        0.06,
        f"NSGA-II: {optimizer['evaluations_used']} evaluations, "
        f"{optimizer['generations_completed']} generations",
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        color="0.30",
    )
    ax.set_xlabel(r"Cost objective $J_{\mathrm{cost}}$ (gwei)")
    ax.set_ylabel(r"Fit discrepancy $J_{\mathrm{fit}}$ ($\times 10^{-3}$)")
    ax.grid(True, color="0.88", linewidth=0.9)
    ax.legend(loc="upper right", frameon=True)
    cbar = fig.colorbar(scatter, ax=ax, pad=0.02)
    cbar.set_label(r"Stability penalty $J_{\mathrm{stab}}$ ($\times 10^{-3}$)")

    output_dir.mkdir(parents=True, exist_ok=True)
    stem = output_dir / "part22b_inner_optimization_frontier"
    fig.savefig(stem.with_suffix(".pdf"))
    fig.savefig(stem.with_suffix(".png"), dpi=300)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    plot_frontier(args.source, args.output_dir)


if __name__ == "__main__":
    main()
