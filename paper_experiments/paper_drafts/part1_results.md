# Part 1 Results

## Experimental setup

- Locked sweep runs: 18
- Modes reported: replay and author
- Outer-loop controls: `outer_iterations=2`, `top_k_exemplars=3`
- Optimized metric: `blocksim_fit_error`
- Additional metrics are analysis-only and derived from persisted artifacts.

## Aggregated results

| Config | Mode | N | Mean fit | Std fit | Mean SMAPE | Mean wall clock (s) |
|---|---:|---:|---:|---:|---:|---:|
| baseline | author | 1 | 1.4113186818311987 | 0.0 | 0.6746490400556218 | 141.58490637500654 |
| baseline | replay | 5 | 2.8646940624068042 | 2.3901996468476123 | 0.7701492592211338 | 58.1274252664065 |
| long_interval | author | 1 | 3.4758016406755106 | 0.0 | 0.7859778584380152 | 135.7976755000127 |
| long_interval | replay | 5 | 2.8164066514380623 | 1.07439965351506 | 0.8047475429251516 | 61.572567625006194 |
| low_latency | author | 1 | 2.251802970255794 | 0.0 | 0.7243816028519536 | 135.61802966700634 |
| low_latency | replay | 5 | 2.3695643285425616 | 0.6690281524716675 | 0.7518844137402512 | 60.0480912750063 |

## Interpretation

- This first results pass is grounded in the implemented two-mode Part 1 harness.
- Best replay configuration by mean fit: low_latency with mean `blocksim_fit_error=2.3695643285425616`.
- Author mode improved over replay only for: baseline, low_latency.
- Replay determinism check on baseline seed 0: identical=True with rerun fit `1.4186261437712626`.
- The results should be read as BlockSim-grounded Ethereum mempool calibration outcomes, not PBS / MEV-boost fidelity claims.
- An author-mode win is not assumed; a null or negative result remains publishable if reported honestly.

## Fidelity boundary

- The underlying BlockSim checkout is PoW-era.
- This Part 1 slice does not claim post-Merge, PBS, or MEV-boost parity.
