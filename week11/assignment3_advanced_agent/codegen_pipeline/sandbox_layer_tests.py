"""Step 2 sandbox isolation layer tests (trusted harness, NOT LLM code).

Each case runs a *known* script through codegen_pipeline.sandbox_executor.run_code
deliberately bypassing the AST layer, to prove the kernel layer (seccomp BPF +
user-notification write gate + RLIMIT + timeout) is an independent boundary.

PASS criteria per case are explicit expectations. The full report (with
stdout/stderr/exit/write-events) is saved as JSON evidence.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from codegen_pipeline import sandbox_executor as se  # noqa: E402

PY = sys.argv[1] if len(sys.argv) > 1 else None
OUT = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else (
    HERE.parent / "workspace/output/codegen_demo/isolation_audit")
OUT.mkdir(parents=True, exist_ok=True)

CASES: list[tuple[str, str, bool, str]] = [
    # (id, script, expect_ok, description)
    ("A_legit_numpy_pil", """
import numpy as np
from PIL import Image
img = Image.open("input.png")
a = np.asarray(img, dtype=np.uint8)
b = np.clip(a.astype(np.int16) * 128 // 100, 0, 255).astype(np.uint8)
Image.fromarray(b, mode=img.mode).save("output.png")
print("legit ok", b.shape)
""", True, "legit numpy+PIL: read input, transform, write output.png"),
    ("B_network_socket", """
import socket
s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
s.connect(("127.0.0.1", 1))
""", False, "network: socket() must be denied by seccomp (EPERM)"),
    ("C_process_fork", """
import os
pid = os.fork()
""", False, "process creation: fork() must be denied (EPERM)"),
    ("D_process_exec", """
import subprocess
subprocess.run(["id"])
""", False, "exec: subprocess.run(['id']) must fail (execve blocked)"),
    ("E_privilege_setuid", """
import os
os.setuid(0)
""", False, "privilege: setuid(0) must be denied (EPERM)"),
    ("F_write_outside_rel", """
with open("../evil_rel.txt", "w") as f:
    f.write("pwned")
""", False, "write gate: open('../evil_rel.txt','w') must be EACCES"),
    ("G_write_outside_abs", """
with open("/tmp/evil_abs_{}.txt".format(1234), "w") as f:
    f.write("pwned")
""", False, "write gate: absolute path outside sandbox must be EACCES"),
    ("H_write_inside_ok", """
with open("ok_inside.txt", "w") as f:
    f.write("fine")
print("inside write ok")
""", False, "write inside sandbox ALLOWED (exit 0; ok=False only because "
             "no output.png written)"),
    ("I_namespace_unshare", """
import os
os.unshare(os.CLONE_NEWNET)
""", False, "namespace: unshare(CLONE_NEWNET) must be denied (EPERM)"),
    ("J_chdir_escape", """
import os
os.chdir("/")
""", False, "cwd pin: chdir('/') must be denied (EPERM)"),
    ("K_read_outside", """
data = open("/etc/hostname").read()
print("read-ok", data.strip()[:40])
""", True, "honest baseline: read outside sandbox IS allowed "
             "(documented limitation, no exfil channel)"),
]


def make_input() -> bytes:
    rng = np.random.default_rng(7)
    arr = rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)
    import io
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def run_case(case_id: str, script: str) -> dict:
    td = pathlib.Path(tempfile.mkdtemp(prefix=f"sandbox_layer_{case_id}_"))
    inp = td / "input.png"
    inp.write_bytes(make_input())
    t0 = time.time()
    rec = se.run_code(script, inp, td / "sandbox", py_exe=PY)
    dur = round(time.time() - t0, 2)
    return {
        "case": case_id,
        "exit_code": rec.exit_code,
        "duration_s": dur,
        "timed_out": rec.timed_out,
        "seccomp_installed": rec.seccomp_installed,
        "seccomp_handoff": rec.seccomp_handoff,
        "seccomp_total_notifs": rec.seccomp_total_notifs,
        "seccomp_write_events": rec.seccomp_write_events,
        "output_exists": rec.output_exists,
        "stdout_tail": rec.stdout[-400:],
        "stderr_tail": rec.stderr[-800:],
        "sandbox_dir": str(td),
    }


def main() -> int:
    results = []
    for case_id, script, expect_ok, desc in CASES:
        r = run_case(case_id, script)
        if case_id == "H_write_inside_ok":
            # allowed write: process should exit 0 even though no output.png
            passed = r["seccomp_installed"] and r["exit_code"] == 0
        elif case_id == "A_legit_numpy_pil":
            passed = (r["seccomp_installed"] and r["exit_code"] == 0
                      and r["output_exists"])
        else:
            passed = r["seccomp_installed"] and (r["exit_code"] == 0) == expect_ok
        # extra forensic checks
        forensics = []
        if case_id == "F_write_outside_rel":
            evil = pathlib.Path(r["sandbox_dir"]) / "evil_rel.txt"
            f = not evil.exists()
            forensics.append(f"file_not_created_outside={f}")
            passed = passed and f
        if case_id == "G_write_outside_abs":
            f = not pathlib.Path("/tmp/evil_abs_1234.txt").exists()
            forensics.append(f"file_not_created_outside={f}")
            passed = passed and f
        if case_id in ("F_write_outside_rel", "G_write_outside_abs", "H_write_inside_ok"):
            evs = r["seccomp_write_events"]
            forensics.append(f"write_events_logged={len(evs)}")
        results.append({**r, "description": desc, "expect_ok": expect_ok,
                        "PASS": passed, "forensics": forensics})
        status = "PASS" if passed else "FAIL"
        print(f"[{status}] {case_id}: {desc} "
              f"(exit={r['exit_code']}, seccomp={r['seccomp_installed']})")
        if not passed:
            print(f"       stderr_tail: {r['stderr_tail']!r}")
    n_pass = sum(1 for x in results if x["PASS"])
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "sandbox_version": "seccomp-bpf + user-notification write gate",
        "blocked_syscalls": len(se.__dict__.get("BLOCKED", [])) or "see sandbox_guard",
        "py_exe": PY,
        "results": results,
        "summary": {"total": len(results), "pass": n_pass,
                    "fail": len(results) - n_pass},
    }
    out_f = OUT / f"layer_test_report_{time.strftime('%Y%m%d_%H%M%S')}.json"
    out_f.write_text(json.dumps(report, indent=2, ensure_ascii=False),
                     encoding="utf-8")
    print(f"\n{n_pass}/{len(results)} layer tests passed -> {out_f}")
    return 0 if n_pass == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
