from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO_ROOT = Path(__file__).resolve().parents[2]

try:  # pragma: no cover
    from .part1_v3_request_builder import DEFAULT_RESULTS_ROOT
    from .part1_matrix import write_json
except ImportError:  # pragma: no cover
    from part1_v3_request_builder import DEFAULT_RESULTS_ROOT
    from part1_matrix import write_json


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _aggregate_by_tier(rows: list[dict[str, str]]) -> tuple[list[str], list[float]]:
    grouped: dict[str, list[float]] = {}
    for row in rows:
        try:
            value = float(row["mean_blocksim_fit_error"])
        except (KeyError, TypeError, ValueError):
            continue
        grouped.setdefault(str(row["tier"]), []).append(value)
    labels = sorted(grouped.keys())
    values = [sum(grouped[label]) / float(len(grouped[label])) for label in labels]
    return labels, values


def plot_results(results_root: str | Path = DEFAULT_RESULTS_ROOT) -> dict[str, Any]:
    root = Path(results_root).resolve()
    figures_root = root / "figures"
    figures_root.mkdir(parents=True, exist_ok=True)

    exploratory_rows = [row for row in _read_csv(root / "tables" / "summary_by_tier.csv") if str(row.get("phase", "")) == "exploratory"]
    confirmatory_rows = _read_csv(root / "tables" / "summary_confirmatory.csv")
    exploratory_labels, exploratory_values = _aggregate_by_tier(exploratory_rows)
    confirmatory_labels, confirmatory_values = _aggregate_by_tier(confirmatory_rows)

    write_json(
        figures_root / "ablation_tier_fit_data.json",
        {"labels": exploratory_labels, "mean_blocksim_fit_error": exploratory_values},
    )
    plt.figure(figsize=(8, 4))
    plt.bar(exploratory_labels, exploratory_values)
    plt.ylabel("mean blocksim_fit_error")
    plt.title("Part 1 v3 exploratory tier fit")
    plt.tight_layout()
    plt.savefig(figures_root / "ablation_tier_fit.png")
    plt.close()

    write_json(
        figures_root / "confirmatory_fit_data.json",
        {"labels": confirmatory_labels, "mean_blocksim_fit_error": confirmatory_values},
    )
    plt.figure(figsize=(8, 4))
    plt.bar(confirmatory_labels, confirmatory_values)
    plt.ylabel("mean blocksim_fit_error")
    plt.title("Part 1 v3 confirmatory fit")
    plt.tight_layout()
    plt.savefig(figures_root / "confirmatory_fit.png")
    plt.close()

    return {
        "results_root": str(root),
        "figure_count": 2,
        "figures": [
            str((figures_root / "ablation_tier_fit.png").resolve()),
            str((figures_root / "confirmatory_fit.png").resolve()),
        ],
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Plot Part 1 v3 extracted results.")
    parser.add_argument("--results-root", default=str(DEFAULT_RESULTS_ROOT))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    result = plot_results(args.results_root)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
