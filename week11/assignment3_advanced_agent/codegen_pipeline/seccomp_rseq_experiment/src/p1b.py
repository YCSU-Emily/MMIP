"""P1b: setsockopt SO_ATTACH_FILTER with a 1-insn RET ALLOW classic BPF
program, for strace decoding of the actual insns bytes at syscall time.
Run under: strace -f -e trace=setsockopt
"""
import ctypes
import socket
import sys

SO_ATTACH_FILTER = 26  # SOL_SOCKET=1, SO_ATTACH_FILTER=26


def main():
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
    libc.setsockopt.argtypes = [ctypes.c_int, ctypes.c_int,
                                ctypes.c_int, ctypes.c_void_p,
                                ctypes.c_uint32]
    libc.setsockopt.restype = ctypes.c_int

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

    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    r = libc.setsockopt(s.fileno(), socket.SOL_SOCKET, SO_ATTACH_FILTER,
                        ctypes.addressof(prog), ctypes.sizeof(prog))
    import errno as E
    print(f"P1b setsockopt ret={r} errno={ctypes.get_errno()} "
          f"errname={E.errorcode.get(ctypes.get_errno(), 'ok')} "
          f"prog_addr={ctypes.addressof(prog):#x} "
          f"insn_bytes={ctypes.string_at(ctypes.addressof(arr), 8).hex()}")
    s.close()


if __name__ == "__main__":
    main()
