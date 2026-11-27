"""Probe variant paths for classic BPF install in Python.

P1: setsockopt(SO_ATTACH_FILTER) on a UDP socket — netfilter-style BPF path
    (bpf_prog_create_from_user, same verifier as seccomp minus seccomp rules).
P2: bpf(BPF_PROG_LOAD, BPF_PROG_TYPE_SECCOMP) — eBPF syscall path.
P3: prctl(PR_SET_SECCOMP) with flags=NEW_LISTENER — seccomp notify path.

Each prints one JSON line. All filters: single RET K ALLOW, identical bytes.
"""
import ctypes
import json
import os
import socket
import struct
import sys

INSN = struct.pack("<HBB I", 0x0006, 0, 0, 0x7fff0000)
assert len(INSN) == 8


def p1_setsockopt():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    SO_ATTACH_FILTER = 26  # Linux
    buf = ctypes.create_string_buffer(INSN + b"\x00" * 8)
    addr = ctypes.addressof(buf)
    fprog = struct.pack("<H6xQ", 1, addr)
    try:
        sock.setsockopt(socket.SOL_SOCKET, SO_ATTACH_FILTER, fprog)
        r, err = 0, 0
        detail = "attach ok"
    except OSError as e:
        r, err = -1, e.errno
        detail = str(e)
    sock.close()
    return {"probe": "P1_setsockopt", "result": r, "errno": err, "detail": detail}


def p2_bpf_prog_load():
    # bpf(BPF_PROG_LOAD) with eBPF (2 insns: mov64 r0, SECCOMP_RET_ALLOW; exit)
    # bpf_attr offsets (6.8, aligned(8)):
    #   0: cmd u32 | 4: size u32 | 8: type u32 | 12: prog_fd u32
    #   16: insns u32 (union w/ insns32 u64) | 20: license u32
    #   24: kern_version u32 | 28: prog_flags u32 | 32: prog_name[16]
    einsn = struct.pack("<HBBi", 0xB700, 0, 0, 0x7fff0000)  # mov64 r0, ALLOW
    einsn += struct.pack("<HBBi", 0x9500, 0, 0, 0)          # exit
    insns = ctypes.create_string_buffer(einsn)
    lic = ctypes.create_string_buffer(b"GPL\x00")
    SZ = 512  # >= kernel sizeof(union bpf_attr) in 6.8
    buf = ctypes.create_string_buffer(SZ)
    ctypes.memset(buf, 0, SZ)

    def put32(off, val):
        ctypes.cast(ctypes.c_void_p(ctypes.addressof(buf) + off),
                    ctypes.POINTER(ctypes.c_uint32))[0] = val

    BPF_PROG_LOAD = 5
    BPF_PROG_TYPE_SECCOMP = 4
    put32(0, BPF_PROG_LOAD)
    put32(4, SZ)
    put32(8, BPF_PROG_TYPE_SECCOMP)
    put32(16, ctypes.addressof(insns))
    put32(20, ctypes.addressof(lic))
    name = b"probe_p2\x00"
    ctypes.memmove(ctypes.addressof(buf) + 32, name, len(name))

    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.syscall.argtypes = [ctypes.c_long] * 6
    libc.syscall.restype = ctypes.c_long
    fd = libc.syscall(321, BPF_PROG_LOAD, ctypes.addressof(buf), SZ, 0, 0)
    errno_v = ctypes.get_errno()
    if fd >= 0:
        libc.close(fd)
    return {"probe": "P2_bpf_prog_load", "result": int(fd), "errno": errno_v,
            "detail": errno_name(errno_v)}


def errno_name(e):
    import errno as E
    return E.errorcode.get(e, str(e))


def p3_new_listener():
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
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int]
    libc.prctl.restype = ctypes.c_int
    libc.prctl(38, 1, None, 0, 0)
    SECCOMP_FILTER_FLAG_NEW_LISTENER = 2
    r = libc.prctl(22, 2, ctypes.addressof(prog), SECCOMP_FILTER_FLAG_NEW_LISTENER, 0)
    return {"probe": "P3_new_listener", "result": r,
            "errno": ctypes.get_errno(),
            "detail": errno_name(ctypes.get_errno())}


def main():
    recs = [p1_setsockopt(), p2_bpf_prog_load(), p3_new_listener()]
    for r in recs:
        r["pid"] = os.getpid()
        r["python"] = sys.version.split()[0]
        print(json.dumps(r))
        sys.stdout.flush()


if __name__ == "__main__":
    main()
