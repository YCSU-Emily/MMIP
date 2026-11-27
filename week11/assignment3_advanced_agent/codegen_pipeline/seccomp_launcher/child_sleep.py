"""Hand-written sleep target for the timeout test (NOT LLM-generated).
Ticks every second for 30 s; expects to be SIGKILLed by the runner's
timeout (timeout_s < 30)."""
import sys
import time

n = 0
while n < 30:
    print(f"tick {n}", flush=True)
    time.sleep(1)
    n += 1
print("slept full 30s (UNEXPECTED under 10s timeout)", flush=True)
sys.exit(0)
