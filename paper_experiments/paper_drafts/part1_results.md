# Part 1 Results

## Experimental setup

- Locked sweep runs: 18
- Modes reported: replay and author
- Optimized metric: `blocksim_fit_error`
- Additional metrics are analysis-only and derived from persisted artifacts.

## Aggregated results

| Config | Mode | N | Mean fit | Std fit | Mean SMAPE | Mean wall clock (s) |
|---|---:|---:|---:|---:|---:|---:|
| baseline | author | 1 | 0.6317958538524199 | 0.0 | 1.133999946260778 | 430.0428493000072 |
| baseline | replay | 5 | 0.611714980633489 | 0.051958805177950575 | 1.134983091632931 | 198.5017781600007 |
| long_interval | author | 1 | 0.6488845923326657 | 0.0 | 1.169163218487005 | 515.4850030999951 |
| long_interval | replay | 5 | 0.660284516412852 | 0.01825499034677487 | 1.1857236281640915 | 205.2463476999983 |
| low_latency | author | 1 | 0.7015349815752174 | 0.0 | 1.2790152086021955 | 388.9047963000048 |
| low_latency | replay | 5 | 0.6422719452709866 | 0.007258546262416746 | 1.157521809573586 | 234.49124857999269 |

## Interpretation

- This first results pass is grounded in the implemented two-mode Part 1 harness.
- Best replay configuration by mean fit: baseline with mean `blocksim_fit_error=0.611714980633489`.
- Author mode improved over replay only for: long_interval.
- Replay determinism check on baseline seed 0: identical=True with rerun fit `0.6317958538524199`.
- The results should be read as BlockSim-grounded Ethereum mempool calibration outcomes, not PBS / MEV-boost fidelity claims.
- An author-mode win is not assumed; a null or negative result remains publishable if reported honestly.

## Fidelity boundary

- The underlying BlockSim checkout is PoW-era.
- This Part 1 slice does not claim post-Merge, PBS, or MEV-boost parity.
