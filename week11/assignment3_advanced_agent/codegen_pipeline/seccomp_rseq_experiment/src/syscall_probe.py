"""S-syscall test: install seccomp filter via seccomp() syscall (nr 317),
bypassing prctl entirely.

S1: seccomp(SECCOMP_SET_MODE_FILTER=1, flags=0, &prog)   [RET ALLOW, 1 insn]
S2: seccomp(SECCOMP_GET_ACTION_AVAIL=3, 0, &action)      [probe, read-only]
S3: seccomp(SECCOMP_GET_NOTIF_SIZES=4, 0, &sizes)        [probe, read-only]
"""
import ctypes
import errno as E
import json
import os
import struct
import sys

libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.syscall.argtypes = [ctypes.c_long] * 6
libc.syscall.restype = ctypes.c_long
libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                       ctypes.c_int, ctypes.c_int]
libc.prctl.restype = ctypes.c_int

SECCOMP_SET_MODE_FILTER = 1
SECCOMP_GET_ACTION_AVAIL = 3
SECCOMP_GET_NOTIF_SIZES = 4


def s2_action_avail(action):
    buf = ctypes.create_string_buffer(4)
    ctypes.cast(buf, ctypes.POINTER(ctypes.c_uint32))[0] = action
    r = libc.syscall(317, SECCOMP_GET_ACTION_AVAIL, 0,
                     ctypes.addressof(buf), 0, 0)
    return int(r), ctypes.get_errno()


def main():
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

    out = {"pid": os.getpid(), "python": sys.version.split()[0],
           "prog_addr": hex(ctypes.addressof(prog))}

    # probes first (read-only, no state change)
    for name, act in [("ALLOW", 0x7fff0000), ("KILL", 0x80000000),
                      ("TRAP", 0x00030000), ("ERRNO", 0x00050000),
                      ("USER_NOTIF", 0x7fc00000)]:
        r, e = s2_action_avail(act)
        out[f"action_avail_{name}"] = {"ret": r, "errno": e}

    sizes = ctypes.create_string_buffer(16)
    r = libc.syscall(317, SECCOMP_GET_NOTIF_SIZES, 0,
                     ctypes.addressof(sizes), 0, 0)
    out["notif_sizes"] = {"ret": int(r), "errno": ctypes.get_errno()}

    libc.prctl(38, 1, None, 0, 0)  # no_new_privs
    r = libc.syscall(317, SECCOMP_SET_MODE_FILTER, 0,
                     ctypes.addressof(prog), 0, 0)
    e = ctypes.get_errno()
    out["S1_filter_install"] = {"ret": int(r), "errno": e,
                                "errname": E.errorcode.get(e, "ok")}
    st = {}
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith(("Seccomp:", "Seccomp_filters:")):
            st[line.split(":")[0]] = int(line.split()[-1])
    out["status_after"] = st
    print(json.dumps(out))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
