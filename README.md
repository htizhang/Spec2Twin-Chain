# DT Builder Research

`dt_builder_research` is the isolated, app-server-first DT research builder.

It keeps the existing `dt_engine` backend for:
- package compilation
- evaluation/scoring normalization
- deterministic runtime execution
- Stage 2 optimization

It replaces the old front-half orchestration with a simpler agent-driven flow:
- one Codex control plane: `codex app-server`
- one persistent thread per run
- one intake artifact: `RequestPack`
- one outer loop over `SkeletonDraft` candidates
- one bounded compile-repair loop per candidate
- one inspectable run ledger

The implementation now follows the candidate-search architecture documented in [DESIGN.md](./DESIGN.md).

## Workflow

1. User provides raw request text plus optional attachments.
2. Codex authors a `RequestPack`.
3. The builder selects deterministic seed templates from `app_bundle/seeds/`.
4. Codex authors one `SkeletonDraft` candidate using the request pack, selected skills, selected seeds, and prior candidate feedback.
5. Python compiles that draft into the existing backend artifacts:
   - `DesignBrief`
   - `ProblemFormulation`
   - `EvaluationContract`
   - `SkeletonPackage`
   - `CompiledPackage`
6. If compilation fails, the compiler error is fed back to Codex for a bounded repair turn within that candidate only.
7. If compilation succeeds, the builder immediately runs the real Stage 2 on that candidate.
8. The builder archives the candidate, summarizes Stage 2 feedback, and moves to the next candidate until the outer-loop budget is exhausted.
9. The best candidate is mirrored back to the run root under `package/`, `optimize/`, and `deliverables/`.

## Commands

From the repo root:

```powershell
python .\projects\dt_builder_research\run_builder.py build --request "Design a Bitcoin digital twin"
python .\projects\dt_builder_research\run_builder.py skills list
python .\projects\dt_builder_research\run_builder.py skills show reference-family-evm-pos
python .\projects\dt_builder_research\run_builder.py inspect-run .\projects\dt_builder_research\runs\run_20260331_000000
```

Local prototype runs default to `--auth-mode chatgpt`, which uses the machine's existing Codex ChatGPT-managed login instead of forwarding an API key.

## Design Notes

- Built-in DT components are treated as reference templates and execution anchors.
- Seed templates live under `app_bundle/seeds/` and remain advisory authoring references, not executable truth.
- Arbitrary runtime code generation is out of scope in v1.
- The skill system is deterministic and explicit; it does not use fuzzy skill matching as the control plane.
- The live DT builder under `src/dt_engine` remains unchanged.
