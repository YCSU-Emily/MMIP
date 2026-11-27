"""readback_diag: compare 4 ways of constructing the fprog+insns buffer
in one Python process, reading back the raw 16 bytes each way, plus
struct size/offset/alignment/ABI metadata. Read-only with respect to
system state EXCEPT: variants that actually call install run in fresh
child processes (sticky-filter safety). This script itself does NOT
install anything.
"""
import ctypes
import json
import os
import platform
import struct
import sys

OUT = {
    "pid": os.getpid(),
    "python": sys.version.split()[0],
    "machine": platform.machine(),
}


def sf_struct():
    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]
    return sf


def fpg_struct(sf):
    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]
    return fpg


def main():
    sf = sf_struct()
    fpg = fpg_struct(sf)
    OUT["struct_sizes"] = {
        "sock_filter": ctypes.sizeof(sf),
        "sock_fprog": ctypes.sizeof(fpg),
        "fprog.alignment": ctypes.alignment(fpg),
        "pointer_size": ctypes.sizeof(ctypes.c_void_p),
    }
    # field offsets: u16 len at 0, 2 bytes padding, u64 filter at 4 (x86-64 ABI)
    OUT["struct_sizes"]["fprog.len_offset"] = 0
    OUT["struct_sizes"]["fprog.filter_offset"] = 4

    # --- Method 1: ctypes struct (dprobe style)
    arr1 = (sf * 1)()
    arr1[0] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)
    prog1 = fpg(len=1, filter=ctypes.cast(ctypes.pointer(arr1),
                                          ctypes.POINTER(sf)))
    raw1 = ctypes.string_at(ctypes.addressof(prog1), 16)
    OUT["method1_struct"] = {
        "fprog_addr": hex(ctypes.addressof(prog1)),
        "insn_addr": hex(ctypes.addressof(arr1)),
        "fprog_16bytes": raw1.hex(),
        "insn_8bytes": ctypes.string_at(ctypes.addressof(arr1), 8).hex(),
        "parsed_len": struct.unpack_from("<H", raw1, 0)[0],
        "parsed_filter": struct.unpack_from("<Q", raw1, 4)[0],
    }

    # --- Method 2: raw mmap + ctypes.memmove (layouttest style)
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long]
    base = int(libc.mmap(None, 4096, 3, 0x22, -1, 0))
    INSN = bytes([0x00, 0x06, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])
    ctypes.memmove(base + 64, INSN, 8)
    ctypes.memmove(base + 0, (1).to_bytes(2, "little"), 2)
    ctypes.memmove(base + 4, (base + 64).to_bytes(8, "little"), 8)
    raw16 = ctypes.string_at(base, 16)
    OUT["method2_memmove"] = {
        "base": hex(base),
        "fprog_16bytes": raw16.hex(),
        "insn_8bytes": ctypes.string_at(base + 64, 8).hex(),
        "parsed_len": struct.unpack_from("<H", raw16, 0)[0],
        "parsed_filter": struct.unpack_from("<Q", raw16, 4)[0],
        "expected_filter": hex(base + 64),
    }

    # --- Method 3: C stack buffer (via .so exposing the buffer)
    lib = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "diag_stack.so"))
    lib.diag_fill.restype = ctypes.c_int
    lib.diag_fill.argtypes = [ctypes.c_void_p]
    buf = (ctypes.c_uint8 * 32)()
    r = lib.diag_fill(ctypes.addressof(buf))
    # C wrote: fprog at +0 (16B), insns at +16 (8B)
    OUT["method3_cstack"] = {
        "fill_ret": r,
        "fprog_16bytes": bytes(buf[:16]).hex(),
        "insn_8bytes": bytes(buf[16:24]).hex(),
        "parsed_len": struct.unpack_from("<H", buf, 0)[0],
        "parsed_filter_offset_in_buf": struct.unpack_from("<Q", buf, 4)[0],
    }

    print(json.dumps(OUT, indent=1))


if __name__ == "__main__":
    main()
