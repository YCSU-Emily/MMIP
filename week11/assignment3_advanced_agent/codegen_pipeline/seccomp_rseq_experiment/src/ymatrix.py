"""Y-matrix: same diagnostic matrix as xmatrix.c, in Python (group Y1..Y6)."""
import ctypes
import json
import os
import sys


def main(case):
    class sf(ctypes.Structure):
        _fields_ = [("code", ctypes.c_uint16), ("jt", ctypes.c_uint8),
                    ("jf", ctypes.c_uint8), ("k", ctypes.c_uint32)]

    class fpg(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort),
                    ("filter", ctypes.POINTER(sf))]

    arr = (sf * 2)()
    for i in range(2):
        arr[i] = sf(code=0x0006, jt=0, jf=0, k=0x7fff0000)

    valid_ptr = ctypes.cast(ctypes.pointer(arr), ctypes.POINTER(sf))
    junk_ptr = ctypes.cast(ctypes.c_void_p(0x1), ctypes.POINTER(sf))

    prog = fpg(len=0, filter=valid_ptr)
    flags = 0
    if case == "Y1":
        prog.len, prog.filter = 1, valid_ptr
    elif case == "Y2":
        prog.len, prog.filter = 1, junk_ptr
    elif case == "Y3":
        prog.len, prog.filter = 0, valid_ptr
    elif case == "Y4":
        prog.len, prog.filter = 5000, valid_ptr
    elif case == "Y5":
        prog.len, prog.filter = 1, valid_ptr
        flags = 0x80
    elif case == "Y6":
        prog.len, prog.filter = 2, valid_ptr
    else:
        raise SystemExit(2)

    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int]
    libc.prctl.restype = ctypes.c_int

    r0 = libc.prctl(38, 1, None, 0, 0)
    if r0 != 0:
        print(json.dumps({"case": case, "nnp": -1,
                          "errno": ctypes.get_errno()}))
        return
    libc.prctl(22, 2, ctypes.addressof(prog), flags, 0)
    e = ctypes.get_errno()
    print(json.dumps({"case": case, "result": -1 if e else 0,
                      "errno": e, "pid": os.getpid(),
                      "python": sys.version.split()[0]}))


if __name__ == "__main__":
    main(sys.argv[1])
