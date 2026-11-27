"""triview2: with CORRECT ABI layout (filter at offset 8).
  1. Python builds fprog via ctypes struct (auto-padded), reads back.
  2. Python builds fprog via memmove at filter@8, reads back.
  3. C v_diag_install dumps 24 bytes as C sees them + installs.
Each in fresh child processes (install is sticky).
"""
import ctypes
import json
import os
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

WORKER = r'''
import ctypes, json, os, sys, struct
libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, ctypes.c_long]
lib = ctypes.CDLL("__SO__")
lib.v_diag_install.restype = ctypes.c_int
lib.v_diag_install.argtypes = [ctypes.c_void_p]

def readback(a, n):
    return ctypes.string_at(a, n)

def nf():
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp_filters:"):
            return int(line.split()[-1])
    return -1

case = "__CASE__"
if case == "struct":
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
    pa = ctypes.addressof(prog)
    ia = ctypes.addressof(arr)
    raw = readback(pa, 16)
    py = {"fprog_addr": hex(pa), "insn_addr": hex(ia),
          "sizeof_fpg": ctypes.sizeof(fpg),
          "fprog_16bytes": raw.hex(),
          "insn_8bytes": readback(ia, 8).hex(),
          "u64_at_offset_4": hex(struct.unpack_from("<Q", raw, 4)[0]),
          "u64_at_offset_8": hex(struct.unpack_from("<Q", raw, 8)[0])}
    r = lib.v_diag_install(pa)
else:
    base = int(libc.mmap(None, 4096, 3, 0x22, -1, 0))
    INSN = bytes([0x00, 0x06, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])
    ctypes.memmove(base + 64, INSN, 8)
    ctypes.memmove(base + 0, (1).to_bytes(2, "little"), 2)
    ctypes.memmove(base + 8, (base + 64).to_bytes(8, "little"), 8)
    raw = readback(base, 16)
    py = {"base": hex(base), "fprog_16bytes": raw.hex(),
          "insn_8bytes": readback(base + 64, 8).hex(),
          "parsed_filter": hex(struct.unpack_from("<Q", raw, 8)[0])}
    r = lib.v_diag_install(base)

e = ctypes.get_errno()
out = {"case": case, "py_view": py, "install_ret": r, "errno": e,
       "nfilters": nf(), "pid": os.getpid(),
       "python": sys.version.split()[0]}
print(json.dumps(out))
'''


def run(case, py=sys.executable):
    code = WORKER.replace("__SO__", os.path.join(HERE, "variant_install.so"))
    code = code.replace("__CASE__", case)
    p = subprocess.run([py, "-c", code], capture_output=True, text=True,
                       timeout=30)
    out = (p.stdout + p.stderr).strip()
    try:
        return json.loads(out.splitlines()[-1])
    except Exception:
        return {"case": case, "raw": out[:400], "rc": p.returncode}


def main():
    for py, tag in [(sys.executable, "py314"), ("/usr/bin/python3", "py312")]:
        for case in ["struct", "memmove8"]:
            print(f"--- {tag} {case} ---", flush=True)
            print(json.dumps(run(case, py)), flush=True)


if __name__ == "__main__":
    main()
