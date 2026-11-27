"""triview: compare Python's view, C's view, and kernel's view of the
same memmove-built fprog buffer.
  1. Python builds buffer via memmove, reads it back (Python view).
  2. C v_diag_install prints the 16 bytes as C sees them (C view),
     then installs (kernel view via return value + strace).
Run under strace to capture the kernel's decoded fprog.
"""
import ctypes
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, ctypes.c_long]
lib = ctypes.CDLL(os.path.join(HERE, "variant_install.so"))
lib.v_diag_install.restype = ctypes.c_int
lib.v_diag_install.argtypes = [ctypes.c_void_p]


def main():
    base = int(libc.mmap(None, 4096, 3, 0x22, -1, 0))
    INSN = bytes([0x00, 0x06, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])
    ctypes.memmove(base + 64, INSN, 8)
    ctypes.memmove(base + 0, (1).to_bytes(2, "little"), 2)
    ctypes.memmove(base + 4, (base + 64).to_bytes(8, "little"), 8)

    raw = ctypes.string_at(base, 16)
    py_view = {
        "base": hex(base),
        "fprog_16bytes": raw.hex(),
        "parsed_len": struct.unpack_from("<H", raw, 0)[0],
        "parsed_filter": hex(struct.unpack_from("<Q", raw, 4)[0]),
        "insn_8bytes": ctypes.string_at(base + 64, 8).hex(),
    }
    print(json.dumps({"py_view": py_view}), flush=True)

    r = lib.v_diag_install(base)
    e = ctypes.get_errno()
    nf = -1
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp_filters:"):
            nf = int(line.split()[-1])
    print(json.dumps({"install_ret": r, "errno": e, "nfilters": nf}),
          flush=True)


if __name__ == "__main__":
    main()
