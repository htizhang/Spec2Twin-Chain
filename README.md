# Spec2Twin-Chain

Spec2Twin-Chain is a small research package for constructing blockchain
digital-twin architectures and calibrating their parameters with bi-level
optimization. It also contains deterministic evaluators for congestion,
adversarial stress, block construction, transaction inclusion, and inclusion
policy updates.

## Layout

- `src/spec2twin/` contains the package.
- `experiments/` contains complete run configurations, evaluator inputs, and
  preserved result artifacts.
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

## Tests

Install the package and its development dependencies, then run:

```bash
python -m pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest -q
```

The tests read expected numerical values from the committed result files.

## Run an experiment

The command accepts one configuration and a new output directory:

```bash
spec2twin run experiments/part1_calibration/config.json output/calibration
```

The output directory must not already exist. The command writes `run.json`
once. Configuration paths are resolved relative to the configuration file.
Every key is required, and unknown keys are rejected.

An LLM-backed run makes new architecture decisions. Its numerical results are
therefore expected to differ from the preserved results.

## Experiment folders

- `part1_calibration` contains calibration evidence, the main configuration,
  two feedback configurations, and preserved calibration results.
- `part2_1a_congestion` contains ordered congestion scenarios, its
  configuration, and preserved evaluator results.
- `part2_1b_adversarial` contains ordered stress scenarios, its configuration,
  and preserved evaluator results.
- `part2_2a_mev` contains the block-construction scenario, its configuration,
  and preserved evaluator results.
- `part2_2b_inclusion` contains ordered inclusion scenarios, its configuration,
  and preserved evaluator results.
- `part2_3_update_policy` contains the exogenous path definition, its
  configuration, and preserved policy-evaluation results.

Each configuration names every input file in evaluation order. Result files
are inputs to the numerical reproduction tests; they are not overwritten by a
new run.
