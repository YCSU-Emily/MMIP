#!/bin/bash
# Per-CPU seccomp install experiment.
# Runs percpu_worker.py on every online CPU, 3 fresh processes each.
# Records JSON per run + one strace capture per CPU.
set -u
cd "$(dirname "$0")"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT="logs/percpu_$STAMP"
mkdir -p "$OUT"
PY=python3
CPUS=$(python3 -c "import os;print(' '.join(map(str,sorted(os.sched_getaffinity(0)))))")
echo "cpus: $CPUS" | tee "$OUT/meta.txt"
$PY - <<'EOF' > "$OUT/per_worker_sha.txt" 2>&1 || true
import hashlib
print("worker_sha256", hashlib.sha256(open("src/percpu_worker.py","rb").read()).hexdigest())
EOF

> "$OUT/all_results.jsonl"
for cpu in $CPUS; do
  for rep in 1 2 3; do
    line=$($PY src/percpu_worker.py "$cpu" 2>"$OUT/err_cpu${cpu}_rep${rep}.txt")
    echo "$line" >> "$OUT/all_results.jsonl"
    rc=$?
    if [ $rc -ne 0 ]; then
      echo "cpu=$cpu rep=$rep EXIT=$rc stderr=$(cat "$OUT/err_cpu${cpu}_rep${rep}.txt" | tr '\n' ' ')" >> "$OUT/all_results.jsonl"
    fi
  done
  # one strace capture per cpu
  strace -f -e trace=prctl,sched_setaffinity,rseq,execve -o "$OUT/strace_cpu${cpu}.txt" \
    $PY src/percpu_worker.py "$cpu" > "$OUT/strace_cpu${cpu}.json" 2>&1 || true
done

# summary
python3 - "$OUT/all_results.jsonl" <<'EOF' | tee "$OUT/summary.txt"
import json, sys, collections
recs = []
for line in open(sys.argv[1]):
    line = line.strip()
    if not line or line.startswith("cpu="):
        print("NON-JSON:", line); continue
    recs.append(json.loads(line))
b = collections.Counter()
detail = collections.defaultdict(list)
for r in recs:
    key = (r.get("cpu"), r.get("install_result"), r.get("errname"))
    b[key] += 1
    detail[r.get("cpu")].append((r.get("install_result"), r.get("errname")))
print(f"total runs: {len(recs)}")
for cpu in sorted(detail):
    rs = detail[cpu]
    print(f"cpu {cpu}: {rs}")
EOF
echo "DONE -> $OUT"
