"""decisive3: C-path vs C-buffer discrimination (Step 1 final ABI diagnosis).
Case A: v_diag_stack  — C-stack buffer + dump (control; = v_stack + dump)
Case B: v_diag_cbuf   — C-malloc buffer through the SAME v_diag_install path
Case C: v_diag_install(ctype buffer) — known EINVAL so far
Each case in a FRESH child (install is sticky), under strace.
"""
import ctypes
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SO = os.path.join(HERE, "variant_install.so")

WORKER = r'''
import ctypes, json, os, sys
libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, ctypes.c_long]
lib = ctypes.CDLL("__SO__")
for name in ("v_diag_stack", "v_diag_cbuf", "v_diag_install",
             "v_c_fprog_u_insns", "v_u_fprog_c_insns"):
    fn = getattr(lib, name)
    fn.restype = ctypes.c_int
if True:
    lib.v_diag_install.argtypes = [ctypes.c_void_p]
    lib.v_c_fprog_u_insns.argtypes = [ctypes.c_ulong]
    lib.v_u_fprog_c_insns.argtypes = [ctypes.c_ulong]

def nf():
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp_filters:"):
            return int(line.split()[-1])
    return -1

case = "__CASE__"
if case == "A_stack":
    r = lib.v_diag_stack()
    extra = None
elif case == "B_cbuf":
    r = lib.v_diag_cbuf()
    extra = None
elif case in ("D_c_fprog_u_insns", "E_u_fprog_c_insns"):
    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]
    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]
    arr = (sf * 1)()
    arr[0] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)
    prog = fpg(len=1, filter=ctypes.cast(ctypes.pointer(arr),
                                         ctypes.POINTER(sf)))
    pa, ia = ctypes.addressof(prog), ctypes.addressof(arr)
    if case == "D_c_fprog_u_insns":
        r = lib.v_c_fprog_u_insns(ia)
    else:
        r = lib.v_u_fprog_c_insns(pa)
    extra = {"fprog_addr": hex(pa), "insn_addr": hex(ia),
             "fprog_bytes": ctypes.string_at(pa, 16).hex(),
             "insn_bytes": ctypes.string_at(ia, 8).hex()}
elif case == "F_pybytes_insns":
    # insns in a Python bytearray (CPython allocator, NOT ctypes arena)
    b = bytearray(b"\x06\x00\x00\x00\x00\x00\xff\x7f")
    ptr = ctypes.addressof(ctypes.c_char.from_buffer(b))
    r = lib.v_c_fprog_u_insns(ptr)
    extra = {"insns_addr": hex(ptr), "insns_bytes": bytes(b).hex()}
else:
    assert case == "C_ctype", case
    # C_ctype: canonical ctypes struct (auto ABI layout, filter@8)
    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]
    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]
    arr = (sf * 1)()
    arr[0] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)
    prog = fpg(len=1, filter=ctypes.cast(ctypes.pointer(arr),
                                         ctypes.POINTER(sf)))
    pa, ia = ctypes.addressof(prog), ctypes.addressof(arr)
    r = lib.v_diag_install(pa)
    extra = {"fprog_addr": hex(pa), "insn_addr": hex(ia),
             "fprog_bytes": ctypes.string_at(pa, 16).hex(),
             "insn_bytes": ctypes.string_at(ia, 8).hex()}

out = {"case": case, "install_ret": r, "nfilters": nf(),
       "pid": os.getpid(), "extra": extra, "python": sys.version.split()[0]}
print(json.dumps(out))
'''


def run_case(case, tag):
    code = WORKER.replace("__SO__", SO).replace("__CASE__", case)
    log = os.path.join(HERE, "..", "logs", f"decisive3_{tag}.txt")
    p = subprocess.run(["strace", "-f", "-e", "trace=prctl,seccomp",
                        "-o", log, sys.executable, "-c", code],
                       capture_output=True, text=True, timeout=60)
    # Phase 2 spec 3.8: preserve the child's FULL stdout+stderr
    # (C-side INSN8/fprog16 dumps go to child stderr)
    raw = os.path.join(HERE, "..", "logs", f"decisive3_{tag}_raw.txt")
    with open(raw, "w") as fh:
        fh.write(f"# case {case}: full child stdout+stderr (Phase 2 rerun)\n")
        fh.write("## stdout:\n" + (p.stdout or "") + "\n## stderr:\n")
        fh.write(p.stderr or "")
    last = (p.stdout or p.stderr).strip().splitlines()
    try:
        j = json.loads(last[-1])
    except Exception:
        j = {"case": case, "raw": (p.stdout + p.stderr)[-400:]}
    j["strace_log"] = os.path.abspath(log)
    j["raw_log"] = os.path.abspath(raw)
    return j


def main():
    for case, tag in [("A_stack", "A_stack"), ("B_cbuf", "B_cbuf"),
                      ("C_ctype", "C_ctype"),
                      ("D_c_fprog_u_insns", "D_c_fprog_u_insns"),
                      ("E_u_fprog_c_insns", "E_u_fprog_c_insns"),
                      ("F_pybytes_insns", "F_pybytes_insns")]:
        r = run_case(case, tag)
        print(json.dumps(r), flush=True)
        try:
            with open(r["strace_log"]) as fh:
                for line in fh:
                    if "prctl" in line or "seccomp" in line or "exit" in line:
                        print("  STRACE:", line.rstrip()[:300], flush=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
