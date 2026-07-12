# Part 2.3: GSMP-Conditioned Policy Updating

This experiment studies when the reported Part 2.2b sender-side inclusion policy should be updated as the calibrated blockchain twin receives new observations. Hourly and daily review clocks summarize observable event and duration information. At each review, a controller keeps the current policy, launches a fast update over short-timescale parameters, or launches a full update over both short- and long-timescale parameters.

The comparison includes four policies:

- `never_update`: retain the reported Part 2.2b policy;
- `always_update`: launch the optimizer at every hourly review;
- `rule_based_gsmp_selective`: use fixed event-clock persistence rules;
- `llm_gsmp_selective`: use a fresh Codex worker to propose the narrowest justified action from the allowed GSMP-conditioned actions.

The operational objective excludes update cost. Therefore, the reported comparison tests whether selective updating improves policy quality rather than merely reducing optimizer use. Under the locked paths and seeds, `llm_gsmp_selective` has the lowest mean operational loss among the four policies and launches substantially fewer updates than `always_update`. The claim is limited to this controlled Part 2.2b extension; it is not a universal optimality or live-deployment claim.

## Publication bundle

- `config/`: frozen dynamic path, controller, objective, and optimizer settings;
- `scripts/run_mempool_inclusion_policy_update.py`: exact experiment runner;
- `scripts/verify_mempool_inclusion_policy_update.py`: compact result verifier;
- `results/live_codex_locked/score_report.json`: policy scores, paired comparisons, and compact protocol evidence;
- `results/live_codex_locked/paper_table_mempool_inclusion_policy_update.json`: manuscript-facing table.

Raw worker transcripts, session identifiers, development runs, and local experiment notes are intentionally excluded.

## Verification

```bash
python paper_experiments/part2_3_gsmp_update/scripts/verify_mempool_inclusion_policy_update.py \
  paper_experiments/part2_3_gsmp_update/results/live_codex_locked
```

A new live run can be launched with the locked seeds as follows. It requires the repository runtime, the local Part 2 inclusion fixture pack referenced by `config/dynamic_path_spec.json`, and an available Codex worker. The fixture workspace is not part of this compact publication bundle.

```bash
python paper_experiments/part2_3_gsmp_update/scripts/run_mempool_inclusion_policy_update.py \
  --llm-mode codex \
  --seeds 307 311 313 317 331 337 347 349 \
  --output-dir /tmp/part2_3_live
```
