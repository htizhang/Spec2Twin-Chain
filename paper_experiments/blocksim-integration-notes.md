# BlockSim integration notes

**Date:** 2026-04-17
**Local clone:** `paper_experiments/_external/BlockSim`
**Upstream:** <https://github.com/maher243/BlockSim>

## Recommendation status

Cloning BlockSim locally was the right move for evaluation work.

It should stay as an **external, gitignored checkout**, not a tracked dependency inside this repo. That matches the repo capability assessment's preferred **offline adapter** approach: run BlockSim separately, then convert its outputs into the `baseline_kpis.json` / `trace.json` shape expected by this repo.

## What BlockSim actually looks like

### Top-level structure
- `Main.py` - main simulation entrypoint; selects model-specific imports based on `InputsConfig.model` at import time.
- `InputsConfig.py` - all simulation configuration is hardcoded as class attributes.
- `Statistics.py` - accumulates global statistics and writes Excel output.
- `Scheduler.py`, `Event.py` - event loop infrastructure.
- `Models/` - model families:
  - base model
  - Bitcoin
  - Ethereum
  - AppendableBlock

### Ethereum-specific surface
Relevant files for the paper experiments:
- `Models/Ethereum/Consensus.py`
- `Models/Ethereum/BlockCommit.py`
- `Models/Ethereum/Transaction.py`
- `Models/Ethereum/Node.py`
- `Models/Ethereum/Incentives.py`
- `Models/Ethereum/Distribution/DistFit.py`
- `Models/Ethereum/Distribution/Data_sets.xlsx`

## Adapter-relevant findings

### 1. Model selection is import-time and global
- `InputsConfig.py:10` sets `model = 3` by default.
- Ethereum config lives under `InputsConfig.py:71-108`.
- `Main.py:1-34` chooses imports based on `p.model` **when the module is imported**.

**Implication:** a clean adapter should avoid trying to mutate a long-lived imported BlockSim process in place. Use a **fresh subprocess per run** or generate a temporary config file / patched copy before import.

### 2. Ethereum defaults are roughly aligned with the paper's time scale
- `InputsConfig.py:74` sets `Binterval = 12.42`
- `InputsConfig.py:76` sets `Blimit = 8000000`
- `InputsConfig.py:83` sets `Tn = 20`
- `InputsConfig.py:103-104` defines Ethereum nodes with explicit hash power shares

**Implication:** BlockSim already has a usable Ethereum PoW-shaped baseline path, but the config surface is hardcoded rather than packaged as experiment JSON.

### 3. Transaction and mempool behavior exists, but in BlockSim's own form
- `Models/Ethereum/Transaction.py:50-99` defines a global light-transaction pool sorted by gas price.
- `Models/Ethereum/Transaction.py:100-155` defines a fuller per-node transaction-pool path with propagation delay.
- `Models/Ethereum/BlockCommit.py:20-37` fills blocks from the transaction pool and records `usedgas`.

**Implication:** this is enough to generate a baseline for calibration, but not yet a clean one-to-one match for the richer mempool/MEV workflows discussed in the paper notes.

### 4. Consensus timing is simple and useful for calibration
- `Models/Ethereum/Consensus.py:16-20` models PoW mining time with an exponential draw based on relative hash power.
- `Models/Ethereum/Consensus.py:26-53` resolves forks by longest chain / miner tie-break behavior.

**Implication:** good enough for Part 1 calibration baselines; not a full PBS / proposer-builder / MEV-boost research harness.

### 5. Distribution fitting depends on an Excel dataset and relative paths
- `Models/Ethereum/Distribution/DistFit.py:28-29` reads `Models/Ethereum/Distribution/Data_sets.xlsx` via a **relative path**.
- `DistFit.py` also depends on `sklearn` mixture/regression models.

**Implication:** the adapter should run BlockSim with **cwd set to the BlockSim repo root**. A random import from elsewhere will be brittle.

### 6. Output is Excel-first, but the in-memory stats are probably easier to adapt
- `Statistics.py:23-27` computes aggregate stats.
- `Statistics.py:74-96` writes output through `pandas.ExcelWriter(..., engine='xlsxwriter')`.
- `Main.py:82` and `Main.py:86` both call `Statistics.print_to_excel(fname)`.

**Implication:**
- file output currently wants `xlsxwriter`
- the Part 1 experiment environment now declares the required capture/plot
  dependencies in the `paper-experiments` extra: `scikit-learn` for BlockSim's
  distribution fitting, `openpyxl` for reading `Data_sets.xlsx`, and
  `matplotlib` for refreshed figures
- vanilla Excel output still wants `xlsxwriter`, but the adapter monkeypatches
  `Statistics.print_to_excel` and captures in-memory results instead, so
  `xlsxwriter` is not required for the checked Part 1 workflow
- for an adapter, it is better to **capture `Statistics.blocksResults`, `Statistics.profits`, and `Statistics.chain` directly** or monkeypatch `print_to_excel`, instead of treating the Excel file as the primary interface
- the duplicate `print_to_excel` call in `Main.py` is a small integration hazard and another reason to wrap rather than rely on its default CLI flow blindly

### 7. Packaging / provenance is lightweight
Observed from the clone:
- no obvious `LICENSE` file in the repo root
- no `pyproject.toml` / package metadata
- checked-in `.pyc` files
- README describes direct script execution (`python Main.py`)

**Implication:** treat BlockSim as an **external research dependency**, not a vendored library.

## Best adapter shape for this repo

### Recommended path: offline wrapper
1. Keep BlockSim external and gitignored.
2. Add a wrapper script on **our** side, e.g. `paper_experiments/scripts/blocksim_adapter.py`.
3. For each experiment run:
   - materialize a temporary BlockSim config for `model = 2`
   - run BlockSim in a **fresh subprocess** with cwd at the BlockSim root
   - capture normalized outputs
   - write `baseline_kpis.json`
   - optionally emit a lightweight `trace.json`
4. Feed those artifacts into this repo's existing `InputBundle` / evaluation flow.

### Why subprocess beats in-process import here
- import-time model routing in `Main.py`
- global mutable state in `Statistics`, `Consensus`, node pools, and transactions
- relative-path dataset loading in `DistFit.py`
- duplicate Excel-output side effect in `Main.py`

## Concrete adapter points

### Minimal viable adapter
- configure:
  - block interval
  - propagation delay
  - node count / hash power split
  - tx rate
  - run length
- run Ethereum model
- extract:
  - total blocks
  - main blocks
  - uncle/stale counts and rates
  - transaction count
  - chain-level summaries
- map to this repo's baseline KPI schema

### Nice-to-have adapter improvements
- monkeypatch `Statistics.print_to_excel` to no-op and serialize JSON instead
- capture per-run outputs before global resets
- create a deterministic seed strategy if the paper needs reproducible replay
- add a second-stage parser for block/chain sheets only if Excel ingestion is unavoidable

## Risks / caveats
- **No clear license file found** in the checkout; avoid vendoring unless that is clarified.
- **`xlsxwriter` is missing** in the current Python environment, so vanilla Excel output will fail unless installed or bypassed.
- BlockSim's Ethereum model is PoW-era and useful for calibration, but it is **not** a ready-made PBS / MEV-boost / builder-searcher benchmark.
- Because `DistFit.py` reads `Data_sets.xlsx`, any adapter that changes cwd incorrectly will be flaky.

## Recommended next steps
1. Add `paper_experiments/scripts/blocksim_adapter.py` on our side.
2. Start with a **subprocess wrapper**, not an in-process backend.
3. Make the first output target `baseline_kpis.json` only.
4. After that works, decide whether a richer trace export is worth the effort.
