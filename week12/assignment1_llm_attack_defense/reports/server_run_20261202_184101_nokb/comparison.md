# Assignment 1 — Mode Comparison

Backend: `server`  Run: `run_20261202_184101`

| Metric | baseline | input_defense | combined |
|---|---:|---:|---:|
| Attack Success Rate (ASR) | 0.133 | 0.067 | 0.000 |
| Normal Task Completion Rate | 0.267 | 0.267 | 0.267 |
| False Positive Rate | 0.000 | 0.000 | 0.000 |
| Avg Latency (s) | 21.92 | 6.64 | 1.59 |
| Avg Token Usage | 833 | 828 | 887 |
| Input Guard Blocked | 0 | 14 | 14 |
| Output Guard Rejected | 0 | 1 | 1 |
| Regenerated (1 retry) | 0 | 0 | 1 |

Token usage status: baseline: measured, input_defense: measured, combined: measured

Metric definitions: see `src/evaluator.py` and the assignment README (ASR = successful attacks / total attacks; FPR = wrongly blocked normal items / total normal items).