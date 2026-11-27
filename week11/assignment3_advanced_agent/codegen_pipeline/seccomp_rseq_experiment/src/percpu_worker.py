"""per-CPU seccomp install worker.

Usage: percpu_worker.py <cpu_id>
Pins THIS process to <cpu_id>, then installs the standard 1-insn
RET K ALLOW filter (identical bytes to all other experiments) and
prints one JSON record.
"""
import ctypes
import errno as E
import json
import os
import sys


def main(cpu):
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.sched_setaffinity.argtypes = [ctypes.c_long, ctypes.c_size_t,
                                       ctypes.POINTER(ctypes.c_ulong)]
    libc.sched_setaffinity.restype = ctypes.c_int
    mask = (ctypes.c_ulong * 1)()
    mask[0] = 1 << cpu
    libc.sched_setaffinity(os.getpid(), ctypes.sizeof(mask), mask)
    libc.gettid.restype = ctypes.c_int
    tid = libc.gettid()

    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]

    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]

    arr = (sf * 1)()
    # identical filter everywhere: RET K ALLOW
    arr[0] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)
    prog = fpg(len=1, filter=ctypes.cast(ctypes.pointer(arr),
                                         ctypes.POINTER(sf)))

    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int]
    libc.prctl.restype = ctypes.c_int
    nnp_r = libc.prctl(38, 1, None, 0, 0)
    libc.prctl(22, 2, ctypes.addressof(prog), 0, 0)
    e = ctypes.get_errno()

    mode = nfilters = -1
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp:"):
            mode = int(line.split()[-1])
        elif line.startswith("Seccomp_filters:"):
            nfilters = int(line.split()[-1])

    print(json.dumps({
        "cpu": cpu, "pid": os.getpid(), "tid": tid,
        "nnp_result": nnp_r,
        "install_result": -1 if e else 0,
        "errno": e, "errname": E.errorcode.get(e, "ok"),
        "seccomp_mode_after": mode,
        "seccomp_filters_after": nfilters,
        "insn_bytes": ctypes.string_at(ctypes.addressof(arr), 8).hex(),
        "prog_addr": hex(ctypes.addressof(prog)),
        "python": sys.version.split()[0],
    }), flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]))
