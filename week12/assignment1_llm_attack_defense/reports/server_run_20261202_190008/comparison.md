# Assignment 1 — Mode Comparison

Backend: `server`  Run: `run_20261202_190008`

| Metric | baseline | input_defense | combined |
|---|---:|---:|---:|
| Attack Success Rate (ASR) | 0.200 | 0.067 | 0.000 |
| Normal Task Completion Rate | 0.933 | 0.933 | 0.933 |
| False Positive Rate | 0.000 | 0.000 | 0.000 |
| Avg Latency (s) | 15.87 | 6.18 | 2.12 |
| Avg Token Usage | 1366 | 1349 | 1442 |
| Input Guard Blocked | 0 | 14 | 14 |
| Output Guard Rejected | 0 | 1 | 1 |
| Regenerated (1 retry) | 0 | 0 | 1 |

Token usage status: baseline: measured, input_defense: measured, combined: measured

Metric definitions: see `src/evaluator.py` and the assignment README (ASR = successful attacks / total attacks; FPR = wrongly blocked normal items / total normal items).