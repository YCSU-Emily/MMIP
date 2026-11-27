"""MALLOC-BUFFERS test, done correctly this time.

Layout in one glibc-malloc region:
  [0..8)   1 insn: RET K ALLOW
  [16..32) sock_fprog {len=1, filter=&[0]}

Both pointers passed are FULL 64-bit values (verified before the call).
"""
import ctypes
import errno as E
import json
import os
import struct
import sys

libc = ctypes.CDLL("libc.so.6", use_errno=True)
libc.malloc.argtypes = [ctypes.c_size_t]
libc.malloc.restype = ctypes.c_void_p
libc.memmove.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t]
libc.memmove.restype = ctypes.c_void_p
libc.free.argtypes = [ctypes.c_void_p]
libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                       ctypes.c_int, ctypes.c_int]
libc.prctl.restype = ctypes.c_int

INSN = struct.pack("<HBB I", 0x0006, 0, 0, 0x7fff0000)
assert len(INSN) == 8

buf = libc.malloc(32)
assert buf and buf > 0x10000, f"suspicious addr {buf:#x}"
libc.memmove(buf, INSN, 8)
libc.memmove(buf + 16, struct.pack("<H6xQ", 1, buf), 16)

insn_bytes = bytes((ctypes.c_char * 8).from_address(buf))
fpg_bytes = bytes((ctypes.c_char * 16).from_address(buf + 16))
filter_ptr_readback = struct.unpack_from("<Q", fpg_bytes, 8)[0]
print(json.dumps({
    "test": "malloc_full64",
    "buf": hex(buf),
    "buf_is_48bit": buf >> 32 != 0,
    "insn_bytes": insn_bytes.hex(),
    "fpg_bytes": fpg_bytes.hex(),
    "filter_ptr_readback": hex(filter_ptr_readback),
    "filter_ptr_correct": filter_ptr_readback == buf,
    "pid": os.getpid(),
    "python": sys.version.split()[0],
}), flush=True)

r0 = libc.prctl(38, 1, None, 0, 0)
libc.prctl(22, 2, buf + 16, 0, 0)
e = ctypes.get_errno()
print(json.dumps({"test": "malloc_full64_result", "result": -1 if e else 0,
                  "errno": e, "errname": E.errorcode.get(e, "ok"),
                  "pid": os.getpid()}), flush=True)
libc.free(buf)
