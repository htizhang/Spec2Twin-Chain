from __future__ import annotations

import argparse
import csv
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RESULTS_ROOT = REPO_ROOT / "paper_experiments" / "results" / "part1_v3"
DEFAULT_DRAFT_PATH = REPO_ROOT / "paper_experiments" / "paper_drafts" / "part1_v3.md"


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_part1_v3_results_draft(
    results_root: str | Path = DEFAULT_RESULTS_ROOT,
    output_path: str | Path = DEFAULT_DRAFT_PATH,
) -> Path:
    root = Path(results_root).resolve()
    exploratory_rows = _read_csv(root / "tables" / "summary_by_tier.csv")
    confirmatory_rows = _read_csv(root / "tables" / "summary_confirmatory.csv")
    prompt_audit_rows = _read_csv(root / "tables" / "prompt_audit.csv")
    lines = [
        "# Part 1 v3 Results Draft",
        "",
        "## Current scaffold status",
        "",
        f"- Exploratory summary rows: {len(exploratory_rows)}",
        f"- Confirmatory summary rows: {len(confirmatory_rows)}",
        f"- Prompt-audit rows: {len(prompt_audit_rows)}",
        "- Main-study harness keeps Stage 2 redesign disabled unless an appendix run explicitly re-enables it.",
        "- All claims in the final paper draft must remain traceable to persisted artifacts under `paper_experiments/results/part1_v3/`.",
        "",
        "## Fidelity boundary",
        "",
        "- The baseline evidence remains PoW-era BlockSim output.",
        "- Do not claim post-Merge, PBS, or MEV-boost fidelity from this Part 1 slice.",
        "",
        "## Follow-up before paper-ready use",
        "",
        "- Replace the current scaffold confirmatory tiers (`T4` / `T6`) in the sweep matrix once Phase A winners are known.",
        "- Add KPI-progression and authored-vs-compiled delta tables when the corresponding core artifacts are available.",
        "- Audit every narrative claim against the run manifests, selected seeds, and extracted tables.",
    ]
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Write a scaffold draft for Part 1 v3 results.")
    parser.add_argument("--results-root", default=str(DEFAULT_RESULTS_ROOT))
    parser.add_argument("--output", default=str(DEFAULT_DRAFT_PATH))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output_path = write_part1_v3_results_draft(args.results_root, args.output)
    print(output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
