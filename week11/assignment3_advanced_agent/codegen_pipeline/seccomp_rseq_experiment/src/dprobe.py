"""Group D: Python probe — install identical RET-ALLOW filter.

Prints one structured JSON record (same schema as cprobe) plus interpreter
metadata. rseq registration state is confirmed externally via strace of the
same command (see run_experiments.sh).
"""
import ctypes
import errno as E
import json
import os
import sys


def seccomp_state():
    mode = nfilters = -1
    with open(f"/proc/{os.getpid()}/status") as f:
        for line in f:
            if line.startswith("Seccomp:"):
                mode = int(line.split()[-1])
            elif line.startswith("Seccomp_filters:"):
                nfilters = int(line.split()[-1])
    return mode, nfilters


def main():
    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]

    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]

    arr = (sf * 1)()
    # identical bytes to cprobe: RET K ALLOW
    arr[0] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)
    prog = fpg(len=1, filter=ctypes.cast(ctypes.pointer(arr),
                                         ctypes.POINTER(sf)))

    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.gettid.restype = ctypes.c_int
    tid = libc.gettid()
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int]
    libc.prctl.restype = ctypes.c_int

    nnp_r = libc.prctl(38, 1, None, 0, 0)
    install_r = libc.prctl(22, 2, ctypes.addressof(prog), 0, 0)
    install_errno = ctypes.get_errno()

    mode, nfilters = seccomp_state()
    rec = {
        "group": "D",
        "pid": os.getpid(),
        "tid": tid,
        "rseq_result": None,  # filled from strace; no userspace query exists
        "rseq_errno": None,
        "no_new_privs_result": nnp_r,
        "install_result": install_r,
        "install_errno": install_errno,
        "install_errname": E.errorcode.get(install_errno, "unknown"),
        "seccomp_mode_after": mode,
        "seccomp_filters_after": nfilters,
        "python": sys.version.split()[0],
        "executable": os.path.realpath(sys.executable),
        "prog_addr": hex(ctypes.addressof(prog)),
        "insn_bytes": ctypes.string_at(ctypes.addressof(arr), 8).hex(),
    }
    print(json.dumps(rec))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
