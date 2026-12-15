# Spec2Twin-Chain

Spec2Twin-Chain is a small research package for constructing blockchain
digital-twin architectures and calibrating their parameters with bi-level
optimization. It also contains deterministic evaluators for congestion,
adversarial stress, block construction, transaction inclusion, and inclusion
policy updates.

## How it works

A run starts from a request `R`, a task, and an explicit configuration.

1. In each of `T` iterations, the upper-level proposer returns `N` candidate
   architectures `d`. A proposer is an LLM, a fixed expert list, or a seeded
   random sampler.
2. The validity check `I_ct` tests each candidate against the structural
   specification. The run records an invalid candidate with its violations and
   does not evaluate it.
3. For each valid `d`, mixed-variable NSGA-II searches the parameter space
   `Theta(d)` and minimizes the task objectives `J_R` under measured
   guardrails.
4. Every evaluated point enters a global Pareto archive. The utility `U_R`
   uses the weights from the configuration and selects one archive member.
5. Feedback `H_t` from the archive goes to the next proposer call. Its
   visibility is `none`, `score_only`, or `full`, and the configuration sets it
   for each iteration.

The run writes one record with every proposal, call, archive member, the
selection, and resource totals.

## Requirements

- Python 3.11 or later.
- The tests and the expert example below need no LLM.
- The `config.json` files and the two Part 1 feedback configurations use the
  Codex CLI (`codex exec`) as the LLM proposer, with model `gpt-5.4` and high
  reasoning effort. Install the Codex CLI and sign in before an LLM run. The
  package does not read or forward API keys.
- BlockSim is not included. It is needed only to make new calibration
  evidence. `experiments/part1_calibration/evidence.json` holds the BlockSim
  KPI targets of the calibration experiment.

## Quick start without an LLM

```bash
python -m pip install -e ".[dev]"
spec2twin run experiments/part2_1a_congestion/expert.json output/expert
```

This run calibrates one fixed congestion architecture with 1,040 lower-level
evaluations and finishes in about one second. The output directory must not
already exist. The command writes `output/expert/run.json` once.

## Experiments

`T x N` is iterations times candidates per iteration. A bi-level run makes one
proposer call per iteration.

| Folder | What it evaluates | Configurations | Main result files | Checked by |
|---|---|---|---|---|
| `part1_calibration` | Calibrate an EVM proof-of-work twin to ten BlockSim KPIs over 33 blocks | `config.json` (3 x 1); `feedback_recovery.json` (4 x 1); `progressive_feedback.json` (6 x 1) | `table_1_part1.*`, `expected_results.json`, `feedback_recovery_ablation.json`, `progressive_feedback_ablation.json` | `test_calibration.py`, `test_evidence.py`, `test_twin.py` |
| `part2_1a_congestion` | Congestion-control policy on three load scenarios | `config.json` (8 x 4); `expert.json` (1 x 1, no LLM) | `calibrated_parameters.json`, `score_report.json`, `breakdown_curve_table.json`, `paper_table_congestion.json` | `test_congestion.py` |
| `part2_1b_adversarial` | Stress-response policy on five adversarial scenarios | `config.json` (2 x 3) | `calibrated_parameters.json`, `score_report.json`, `attack_frontier_table.json`, `paper_table_adversarial.json` | `test_adversarial.py` |
| `part2_2a_mev` | Bundle-selection policy for one 12-second block slot | `config.json` (6 x 4) | `calibrated_parameters.json`, `score_report.json`, `mev_boost_comparison.json`, `paper_table_mev_12s.json` | `test_mev.py` |
| `part2_2b_inclusion` | Transaction fee and resubmission policy on five inclusion scenarios | `config.json` (6 x 4) | `calibrated_parameters.json`, `score_report.json`, `inner_optimization_frontier.json`, `paper_table_inclusion.json` | `test_inclusion.py` |
| `part2_3_update_policy` | Never, rule-based, always, and LLM-reviewed policy updates over a 48-hour path for 8 seeds | `config.json` (one LLM review per hour and seed, 384 calls) | `score_report.json`, `paper_table_mempool_inclusion_policy_update.json` | `test_update_policy.py` |

The Part 2.1 and 2.2 downstream tasks minimize `J_fit`, `J_stab`, and
`J_cost`. Calibration minimizes `fit_error`. Each Part 2.1 and 2.2 result folder also keeps
`candidate_architecture.json` and `optimizer_summary.json` for the selected
run. `experiments/part2_summary_results.*` is a summary of Part 2 that was made
with an earlier version of the code. Paths inside it refer to that version.

## What the tests check

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

- Every kept result file is byte-identical to its recorded hash.
- Parts 2.1a to 2.2b: the evaluators recompute the reported values from the
  stored selected parameters.
- Part 2.3: every stored score and table row of the never, rule-based, and
  always arms is recomputed exactly. The decisions of the LLM arm are not
  stored, so its values are not recomputed.
- Part 1: the fit error is recomputed from the stored KPI pairs, and the
  evidence file is checked against them. The stored results do not include
  the selected architecture and parameters of the Part 1 runs. The twin is
  checked separately against reference cases in `tests/data/`.

The tests read expected values from the committed result files. An LLM-backed
run makes new architecture decisions, so its numbers are expected to differ
from the kept results. A new run never overwrites a kept result file.

## Run record

A bi-level `run.json` has these keys:

- `configuration`: the configuration as read.
- `proposals`: one row per candidate, with the raw candidate, its status
  (`evaluated`, `no_feasible_point`, `invalid`, or `failed`), its violations,
  its lower-level evaluation count, and its frontier.
- `calls`: one row per proposer call, with token usage, seconds, and any
  error.
- `archive`: the Pareto members, each with architecture, `theta`, objectives,
  violations, and diagnostics.
- `status` and `selection`: `selected` with the member of highest `U_R`, or
  `no_feasible_point` with no selection.
- `totals`: proposals, valid and invalid proposals, failed calls, LLM calls,
  input and output tokens, lower-level evaluations, and wall-clock seconds.

An update-policy `run.json` has the keys `configuration`, `non_llm`, and
`codex`.

## Layout

- `src/spec2twin/` contains the package.
- `experiments/` contains complete run configurations, evaluator inputs, and
  kept result files.
- `tests/` contains interface, numerical, and result-reproduction checks.
- `.github/workflows/ci.yml` runs the Python 3.11 checks.

## Modules

- `spec.py` defines the structural specification, architecture `d`, validity
  indicator `I_ct`, and parameter space `Theta(d)`.
- `twin.py` evaluates a supported architecture and parameter vector.
- `tasks/calibration.py` defines the calibration objective vector and
  per-KPI diagnostics.
- `tasks/congestion.py`, `tasks/adversarial.py`, `tasks/mev.py`, and
  `tasks/inclusion.py` define the downstream objective vectors and measured
  guardrails.
- `tasks/update_policy.py` evaluates the policy-update arms (never, rule-based,
  always, and LLM-reviewed updates) on seeded exogenous paths, with a bounded
  random search for each update.
- `tasks/interface.py` is the task seam used by the bi-level loop.
- `nsga2.py` is the mixed-variable lower-level solver.
- `proposers.py` contains the expert, random, and LLM upper-level proposers.
- `codex.py` invokes the LLM command with a read-only sandbox and records call
  outcomes and token usage.
- `archive.py` implements the Pareto archive, utility `U_R`, and feedback
  `H_t`.
- `bilevel.py` implements the `T`-by-`N` loop and its run record with resource
  totals.
- `experiment.py` loads an explicit configuration and writes one run record.
- `cli.py` exposes the single command.
- `values.py` contains shared input validation.
