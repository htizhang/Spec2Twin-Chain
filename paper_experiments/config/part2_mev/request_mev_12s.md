Construct a validator-side MEV/PBS policy twin over the calibrated mempool substrate.

Requirements:
- operate on the attached deterministic slot fixture as the environment substrate
- keep the result compiler-friendly and bounded
- make the 12-second wall-clock budget explicit
- formulate fit / stability / cost objectives
- expose optimizer-visible parameters only through canonical parameters or bounded custom-runtime surfaces
- do not claim live relay / MEV-Boost integration

Desired outputs:
- policy architecture summary
- explicit parameter surface
- guardrail logic
- evaluation-ready package/report artifacts
