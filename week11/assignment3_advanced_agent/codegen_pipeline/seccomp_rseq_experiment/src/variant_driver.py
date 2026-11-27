"""Driver for variant_install.so: run each C allocation variant in a
FRESH python process (install is sticky).

Variants:
  stack   - C builds filter on stack, installs
  malloc  - C builds filter via malloc, installs
  mmap    - C builds filter in a fresh mmap page, installs
  userptr - C installs from a fprog whose bytes were allocated by Python
            ctypes (crosses the C/Python memory boundary)
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SO = os.path.join(HERE, "variant_install.so")

WORKER = r'''
import ctypes, json, os, sys, errno as E
SO = "__SO__"
lib = ctypes.CDLL(SO)
variant = "__VARIANT__"

mode = -1; nf = -1
def read_status():
    m = n = -1
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp:"): m = int(line.split()[-1])
        elif line.startswith("Seccomp_filters:"): n = int(line.split()[-1])
    return m, n

if variant == "userptr":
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
    lib.v_userptr.restype = ctypes.c_int
    lib.v_userptr.argtypes = [ctypes.c_void_p]
    r = lib.v_userptr(ctypes.addressof(prog))
else:
    fn = getattr(lib, "v_" + variant)
    fn.restype = ctypes.c_int
    r = fn()

e = ctypes.get_errno()
m, n = read_status()
print(json.dumps({
    "variant": variant,
    "ret": r,
    "errno": e,
    "errname": E.errorcode.get(e, "ok"),
    "mode": m,
    "nfilters": n,
    "pid": os.getpid(),
    "python": sys.version.split()[0],
}))
'''


def run_variant(variant):
    code = WORKER.replace("__SO__", SO).replace("__VARIANT__", variant)
    p = subprocess.run([sys.executable, "-c", code],
                       capture_output=True, text=True, timeout=30)
    out = (p.stdout + p.stderr).strip()
    try:
        return json.loads(out.splitlines()[-1])
    except Exception:
        return {"variant": variant, "rc": p.returncode, "raw": out[:400]}


def main():
    for v in ["stack", "malloc", "mmap", "userptr"]:
        print(json.dumps(run_variant(v)), flush=True)


if __name__ == "__main__":
    main()
