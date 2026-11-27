#!/usr/bin/env bash
# run_experiments.sh — rseq differential experiment A/B/C/D
# Every group runs in a FRESH process, 3 repetitions each.
# One strace capture per group documents the real syscall sequence.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/src"
LOG="$HERE/logs"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT="$LOG/${STAMP}"
mkdir -p "$OUT"

CC="$(gcc --version | head -1)"
PY314="$(command -v python3)"
PY312="/usr/bin/python3"

{
  echo "# rseq differential experiment — $STAMP"
  echo "compiler: $CC"
  echo "python3 (hermes): $PY314 ($( $PY314 -V 2>&1 ))"
  echo "python3.12: $PY312 ($( $PY312 -V 2>&1 ))"
  echo "kernel: $(uname -r)"
  echo "sha256 cprobe.c:  $(sha256sum $SRC/cprobe.c | cut -d' ' -f1)"
  echo "sha256 dprobe.py: $(sha256sum $SRC/dprobe.py | cut -d' ' -f1)"
  echo
} > "$OUT/summary.txt"

gcc -O2 -Wall -Wextra -o "$SRC/cprobe" "$SRC/cprobe.c" || exit 1
echo "sha256 cprobe bin: $(sha256sum $SRC/cprobe | cut -d' ' -f1)" >> "$OUT/summary.txt"

run_group() {  # $1=group $2=command...
  local g="$1"; shift
  echo "== group $g: $*" >> "$OUT/summary.txt"
  for i in 1 2 3; do
    echo "-- rep $i" >> "$OUT/summary.txt"
    "$@" 2>>"$OUT/stderr_${g}_rep$i.txt" | tee -a "$OUT/summary.txt"
  done
  echo >> "$OUT/summary.txt"
}

# A: C, no rseq
run_group A "$SRC/cprobe" A
# B: C, rseq then install
run_group B "$SRC/cprobe" B
# C: C, rseq, unregister, install
run_group C "$SRC/cprobe" C
# D: Python (both interpreters)
run_group D "$PY314" "$SRC/dprobe.py"
run_group D312 "$PY312" "$SRC/dprobe.py"

# strace: one capture per group (syscall sequence proof)
for g in A B C; do
  strace -f -e trace=rseq,prctl,execve,clone,clone3,rt_sigaction,mmap \
    "$SRC/cprobe" "$g" > "$OUT/strace_${g}.txt" 2>&1
  echo "== strace group $g:" >> "$OUT/summary.txt"
  grep -E "rseq|PR_SET|execve" "$OUT/strace_${g}.txt" | head -20 >> "$OUT/summary.txt"
  echo >> "$OUT/summary.txt"
done
strace -f -e trace=rseq,prctl,execve,clone,clone3,rt_sigaction,mmap \
  "$PY314" "$SRC/dprobe.py" > "$OUT/strace_D.txt" 2>&1
echo "== strace group D (hermes python3.14):" >> "$OUT/summary.txt"
grep -E "rseq|PR_SET|execve" "$OUT/strace_D.txt" | head -30 >> "$OUT/summary.txt"
echo >> "$OUT/summary.txt"
strace -f -e trace=rseq,prctl,execve,clone,clone3,rt_sigaction,mmap \
  "$PY312" "$SRC/dprobe.py" > "$OUT/strace_D312.txt" 2>&1
echo "== strace group D312 (python3.12):" >> "$OUT/summary.txt"
grep -E "rseq|PR_SET|execve" "$OUT/strace_D312.txt" | head -30 >> "$OUT/summary.txt"

echo "DONE -> $OUT"
