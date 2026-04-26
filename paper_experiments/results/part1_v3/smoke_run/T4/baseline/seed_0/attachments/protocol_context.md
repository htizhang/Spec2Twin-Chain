# Protocol context for Part 1

This configuration is for the **Part 1 calibration experiment** only.

Key grounding points from the paper materials:
- The target is a digital twin of the **Ethereum mempool** calibrated against **BlockSim**.
- The builder process is split into:
  - an **LLM architect** for structural choices and protocol-aware design framing
  - an **NSGA-II calibrator** for parameter tuning
- The important evidence dimensions are transaction-lifecycle behavior, propagation timing, miner/hash-power distribution, gas usage, and economic competition.

Important scope guard:
- Do not claim this slice already implements PBS/searcher/builder/MEV-boost comparison logic.
- Those are downstream applications discussed later in the email thread, not the first runnable calibration lane.
