# Part 1 calibration

This is the canonical paper-facing surface for Part 1. It keeps the subsection simple: Part 1 validates that the packaged methodology runtime can build and calibrate a BlockSim-grounded Ethereum-PoW mempool digital twin.

## Paper subsection role

Part 1 is the methodology-validation experiment. The input is a natural-language request plus BlockSim-derived evidence: simulator configuration, trace summaries, and baseline KPIs. Codex authors the DT skeleton/package; NSGA-II calibrates continuous parameters; the packaged methodology runtime owns the invariant Algorithm-2 outer-loop mechanics.

## Canonical claim

The expected paper claim is intentionally narrow:

> With sufficient BlockSim evidence, the builder recovers a calibrated DT with `blocksim_fit_error < 0.05` over 10 comparable KPIs.

This validates controlled simulator-level calibration. It is not a post-Merge Ethereum, PBS, MEV-Boost, or byte-for-byte BlockSim equivalence claim.

## Canonical command

The current canonical runner is still stored under `paper_experiments/scripts/`; this folder is the clean paper-facing index over that implementation surface.

```bash
python paper_experiments/scripts/run_part1_methodology_runtime_one_run.py \
  --config paper_experiments/config/part1/adapter_config.json \
  --output-dir paper_experiments/results/part1_autoresearch_goal/<run-name> \
  --mode author \
  --algorithm-iterations 3 \
  --stage2-max-iterations 20 \
  --optimizer-population-size 160 \
  --optimizer-generations 80
```

For a local deterministic/replay check, replace `--mode author` with `--mode replay`.

## Expected result

The expected result is summarized in [`expected_results.json`](./expected_results.json). The paper table should report one compact result row plus a KPI comparison, not the historical sweep matrix.

Recommended subsection takeaway:

> Part 1 shows that the LLM-authored architecture plus NSGA-II lower-level calibration can match BlockSim evidence below the 5% aggregate KPI-error target; residual error is concentrated mostly in timing KPIs.

## Where old material went

Historical scripts, sweeps, v2/v3 refreshes, and local live reruns remain outside this clean index for provenance. See [`legacy_inventory.md`](./legacy_inventory.md) before treating an older Part 1 path as canonical.
