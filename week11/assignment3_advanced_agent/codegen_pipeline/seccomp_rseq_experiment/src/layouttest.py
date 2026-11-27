"""layouttest: which fprog/insns layout in a fresh mmap region succeeds?
Each case runs in a FRESH process (argv[1] selects layout).
  L1: 4KB region, fprog@0,      insns@64
  L2: 4KB region, insns@0,      fprog@256   (the v_mmap layout - control)
  L3: 4MB region, insns@0,      fprog@256
  L4: 4KB region, fprog@0,      insns@8
  L5: 4KB region, fprog@1000,   insns@1100
  L6: ctypes struct buffer (dprobe-style) - control, expected fail
"""
import ctypes
import json
import os
import sys

libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, ctypes.c_long]

HERE = os.path.dirname(os.path.abspath(__file__))
lib = ctypes.CDLL(os.path.join(HERE, "variant_install.so"))
lib.v_userptr.restype = ctypes.c_int
lib.v_userptr.argtypes = [ctypes.c_void_p]

INSN = bytes([0x00, 0x06, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])


def nfilters():
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp_filters:"):
            return int(line.split()[-1])
    return -1


def do_mmap_case(size, fprog_off, insn_off):
    base = int(libc.mmap(None, size, 3, 0x22, -1, 0))
    ctypes.memmove(base + insn_off, INSN, 8)
    ctypes.memmove(base + fprog_off, (1).to_bytes(2, "little"), 2)
    ctypes.memmove(base + fprog_off + 4,
                   (base + insn_off).to_bytes(8, "little"), 8)
    nf0 = nfilters()
    r = lib.v_userptr(base + fprog_off)
    nf1 = nfilters()
    return {"ret": r, "nfilters": nf1, "delta": nf1 - nf0,
            "base": hex(base), "fprog_off": fprog_off,
            "insn_off": insn_off}


def do_ctypes_case():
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
    nf0 = nfilters()
    r = lib.v_userptr(ctypes.addressof(prog))
    nf1 = nfilters()
    return {"ret": r, "nfilters": nf1, "delta": nf1 - nf0,
            "case": "ctypes-struct"}


def main():
    case = sys.argv[1]
    layouts = {
        "L1": (4096, 0, 64),
        "L2": (4096, 256, 0),
        "L3": (4 << 20, 256, 0),
        "L4": (4096, 0, 8),
        "L5": (4096, 1000, 1100),
    }
    if case == "L6":
        out = do_ctypes_case()
    else:
        size, fo, io = layouts[case]
        out = do_mmap_case(size, fo, io)
    out["case"] = case
    out["pid"] = os.getpid()
    print(json.dumps(out))


if __name__ == "__main__":
    main()
