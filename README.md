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

- Python 3.11 or later. The result tests compare floats exactly and expect
  Python 3.11, the version CI uses: from Python 3.12, `sum()` adds floats with
  compensation, which can change the last bit of a stored value.
- The tests and the expert example below need no LLM.
- An LLM proposer is one of two command-line tools, found on `PATH`:
  - `claude`: Claude Code (`claude -p`), model `claude-opus-5-5`, the main LLM
    of the paper. The `claude.json` and `*_claude.json` files use it.
  - `codex`: the Codex CLI (`codex exec`), model `gpt-5.6-sol`, the
    comparison. The `config.json` files and the Part 1
    `feedback_recovery.json` and `progressive_feedback.json` use it.

  Both run with high reasoning effort. Each call runs once in a new empty
  directory, ignores user configuration, and has no web search and no shell.
  Claude Code runs in bare mode with no tools, so it does not read a
  subscription login; give it an API key or other non-interactive credentials.
  The package does not read or forward credentials.
- BlockSim is not included. It is needed only to make new calibration
  evidence. `experiments/part1_calibration/evidence.json` holds the BlockSim
  KPI targets of the calibration experiment.

## Quick start without an LLM

```bash
python -m pip install -e ".[dev]"
spec2twin run experiments/part2_1a_congestion/expert.json output/expert
```

This run calibrates one fixed congestion architecture with at most 1,040
lower-level evaluations. The output directory must not already exist. The
command writes `output/expert/run.json` once.

## Experiments

`T x N` is iterations times candidates per iteration. A bi-level run makes one
proposer call per iteration. Each `claude.json` or `*_claude.json` file
differs from its Codex counterpart only in the LLM.

| Folder | What it evaluates | Configurations (`T x N`) | Result files | Tests |
|---|---|---|---|---|
| `part1_calibration` | Calibrate an EVM proof-of-work twin to ten BlockSim KPIs over 33 blocks | `config.json` and `claude.json` (3 x 1); `feedback_recovery.json` and `feedback_recovery_claude.json` (4 x 1, guided ranges from iteration 2); `progressive_feedback.json` and `progressive_feedback_claude.json` (6 x 1, guided ranges from iteration 5) | `runs.json`, `reported.json`, `calibrated_twin.json` | `test_results_part1.py`, `test_calibration.py`, `test_twin.py` |
| `part2_1a_congestion` | Congestion-control policy on three load scenarios | `config.json` and `claude.json` (8 x 4); `expert.json` (1 x 1, no LLM) | `runs.json`, `reported.json` | `test_results_part2_1.py`, `test_congestion.py`, `test_congestion_fixtures.py` |
| `part2_1b_adversarial` | Stress-response policy on five adversarial scenarios | `config.json` and `claude.json` (6 x 4) | `runs.json`, `reported.json` | `test_results_part2_1.py`, `test_adversarial.py`, `test_adversarial_fixtures.py` |
| `part2_2a_mev` | Bundle-selection policy for one slot built on the twin's last block, with a 4,942 ms budget | `config.json` and `claude.json` (6 x 4) | `runs.json`, `reported.json` | `test_results_part2_2.py`, `test_mev_fixtures.py` |
| `part2_2b_inclusion` | Transaction fee and resubmission policy on five inclusion scenarios | `config.json` and `claude.json` (6 x 4) | `runs.json`, `reported.json` | `test_results_part2_2.py`, `test_inclusion_fixtures.py` |
| `part2_3_update_policy` | Never, rule-based, always, and LLM-reviewed updates of the reported Claude Part 2.2b policy over a 48-hour path for 8 seeds: three 1-hour shocks between stable hours, a 20-hour persistent change, and a recovery | `config.json` and `claude.json` (one LLM review per hour and seed, 384 calls) | `runs.json`, `reported.json` | `test_results_part2_3_update_policy.py`, `test_update_policy.py` |

Part 1 searches evidence-guided ranges: `task.experiment_ranges` in
`config.json` and `claude.json`, for example network latency from 1,000 to
3,000 ms. The four feedback configurations start from static ranges, for
example latency from 3,000 to 9,000 ms, and switch to the evidence-guided
ranges in `task.guided_experiment_ranges` at iteration
`task.guided_from_iteration`. From that iteration on, the proposer sees the
guided ranges and each candidate is checked against them, so NSGA-II searches
only inside them.

`part1_calibration/results/calibrated_twin.json` is the twin selected in the
reported Part 1 run. Every Part 2 scenario is a what-if run of this twin:
`spec2twin generate experiments/<folder>` writes the folder's `fixtures/`.
Calibration minimizes `fit_error`. The Part 2.1 and 2.2 downstream tasks
minimize `J_fit`, `J_stab`, and `J_cost`.

Part 2.3 has its own stable and shock scenarios: every block full at
utilization 1.00, and a demand ramp from 1.4 to 2.6 times capacity. The
persistent change cycles through the Part 2.2b high-congestion,
target-horizon, and fee-spike fixtures. An update's random search scores its
candidates on the last 3 hours, one full cycle of the persistent change. The
rule-based arm launches a fast update after 2 consecutive hours outside the
validity bands, or a full update at the daily review after 4, and at most one
update per hour. The LLM arm sees the last 12 hours of observable evidence,
never the hidden period label.

## Results

The paper's main LLM is `claude-opus-5-5`; `gpt-5.6-sol` is the comparison.
`runs.json` keeps every run of both LLMs: its selected member (architecture,
`theta`, objectives, and key diagnostics) and its totals of LLM calls, failed
calls, invalid proposals, tokens, lower-level evaluations, and seconds.
Part 2.3 stores the hourly actions and scores of each seed instead.
`reported.json` keeps the reported Claude run in the detail the paper uses.
It is the Claude run with the lower-median headline metric, ties to the
lowest repeat: the fit error, or the fee in Part 2.2b. The Part 1 ablations
report repeat 1. Part 2.3 reports the mean and range over the Claude repeats,
and its median repeat is the reported run.

| Experiment | Claude | Codex | Reported Claude run |
|---|---|---|---|
| Part 1 main: runs with fit error below 0.05 (fit range) | 3 of 3 (0.0230 to 0.0232) | 1 of 3 (0.0236; 0.0961 and 0.3322) | Repeat 1, fit 0.02302: `calibrated_twin.json` |
| Part 1 feedback recovery | 10 of 10 (0.0230 to 0.0235) | 6 of 10 (0.0233 to 0.1757) | Repeat 1: 0.308 in iteration 1, 0.0235 in iteration 2 |
| Part 1 progressive feedback | 8 of 10 (0.0234 to 0.0959) | 7 of 10 (0.0227 to 0.2456) | Repeat 1: about 0.31 in iterations 1 to 4, 0.0235 in iteration 5 |
| 2.1a congestion: `J_fit` | At most 3.1e-6 in 6 of 6 | 0 in 5 of 6 (repeat 6: 6.2e-5) | Repeat 1: `J_fit` 0, breakdown threshold 10.388 TPS (as in every run), peak queue 26.24 transactions, peak latency 2,789.5 ms |
| 2.1b adversarial: `J_fit` | At most 1.5e-7 in 6 of 6 | 0.097 to 0.288 in 6 of 6 | Repeat 6: `J_fit` 3.4e-10, fingerprint match 0.6 and no violations (as in every run), `J_stab` 0.3018 |
| 2.2a MEV | 6 of 6 select bundles alpha and beta | 6 of 6, the same block | Repeat 1: 4.0575 ETH, 1.6575 ETH above the 2.4 ETH single-bundle baseline, in 4,165 of 4,942 ms |
| 2.2b inclusion: fee with every guardrail met | 6 of 6, 68.9 to 73.1 gwei | 6 of 6, 68.6 to 72.3 gwei | Repeat 6: 70.14 gwei, minimum inclusion 0.8002; conservative baseline 133.14 gwei, naive baseline 54.30 gwei at minimum inclusion 0.504 |
| 2.3 update policy: mean `J_op` over the 8 locked seeds, lower is better (never 0.0795, rule-based 0.0411, always 0.0448) | 0.0392 over 5 repeats (0.0384 to 0.0404) | 0.0415 over 3 repeats (0.0403 to 0.0430) | Repeat 2, the median: 0.0389 against 0.0411 for the rule-based arm; lower on 8 of 8 seeds |

## What the tests check

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

- Every file in a `results/` folder is byte-identical to its hash in
  `tests/data/result_hashes.json`.
- In Parts 1 to 2.2, the `test_results_*.py` files re-evaluate the selected
  member of every run with the task evaluator, and check the choice of the
  reported run. For the reported run they also recompute every iteration's
  best member and the KPI table (Part 1), the trajectories and breakdown
  thresholds (2.1a), the class profiles and fingerprints (2.1b), the block
  (2.2a), and the per-scenario rows of the policy and both baselines and the
  archive (2.2b). The reported Part 1 member is `calibrated_twin.json`.
- In Part 2.3 they recompute the never, rule-based, and always arms on the
  8 locked seeds, and replay the stored hourly actions of the reported Claude
  run through the evaluator.
- Tokens, seconds, and lower-level evaluation counts are copied from the run
  records; checking them would need a new search.
- The fixture tests regenerate every Part 2 fixture from
  `calibrated_twin.json` byte for byte. The twin is checked against reference
  cases in `tests/data/`. With a stand-in for the LLM, the tests check in
  which iterations each Part 1 configuration uses the static and the guided
  ranges.

The tests read expected values from the committed result files. An LLM-backed
run makes new architecture decisions, so its numbers are expected to differ
from the kept results. A new run never overwrites a kept result file.

## Run record

A bi-level `run.json` has these keys:

- `configuration`: the configuration as read.
- `proposals`: one row per candidate, with the raw candidate, its status
  (`evaluated`, `no_feasible_point`, `invalid`, or `failed`), its violations,
  its lower-level evaluation count, and its frontier. When the configuration
  switches ranges, each row also has the `experiment_ranges` active in its
  iteration.
- `calls`: one row per proposer call, with token usage, seconds, and any
  error.
- `archive`: the Pareto members, each with architecture, `theta`, objectives,
  violations, and diagnostics.
- `status` and `selection`: `selected` with the member of highest `U_R`, or
  `no_feasible_point` with no selection.
- `totals`: proposals, valid and invalid proposals, failed calls, LLM calls,
  input and output tokens, lower-level evaluations, and wall-clock seconds.

An update-policy `run.json` has the keys `configuration`, `non_llm`, and
`llm`.

## Layout

- `src/spec2twin/` contains the package.
- `experiments/` contains complete run configurations, evaluator inputs, and
  kept result files.
- `tests/` contains interface, numerical, and result-reproduction checks.
- `.github/workflows/ci.yml` runs the Python 3.11 checks.

## Modules

- `spec.py` defines the structural specification, architecture `d`, validity
  indicator `I_ct`, and parameter space `Theta(d)`.
- `twin.py` evaluates a supported architecture and parameter vector, traces
  it block by block, and loads the calibrated twin.
- `tasks/calibration.py` defines the calibration objective vector, the
  per-KPI diagnostics, and the switch to guided ranges.
- `tasks/congestion.py`, `tasks/adversarial.py`, `tasks/mev.py`, and
  `tasks/inclusion.py` define the downstream objective vectors and measured
  guardrails, and write their fixtures from the calibrated twin.
- `tasks/update_policy.py` evaluates the policy-update arms (never, rule-based,
  always, and LLM-reviewed updates) on seeded exogenous paths, with a bounded
  random search for each update.
- `tasks/interface.py` is the task seam used by the bi-level loop.
- `nsga2.py` is the mixed-variable lower-level solver.
- `proposers.py` contains the expert, random, and LLM upper-level proposers.
- `llm.py` invokes the Codex CLI or Claude Code once per call and records the
  output, failures, token usage, and seconds.
- `archive.py` implements the Pareto archive, utility `U_R`, and feedback
  `H_t`.
- `bilevel.py` implements the `T`-by-`N` loop and its run record with resource
  totals.
- `experiment.py` loads an explicit configuration and writes one run record.
- `cli.py` exposes `spec2twin run` and `spec2twin generate`.
- `values.py` contains shared input validation.
