"""maptest: page-by-page success/failure map for filter installation
inside ONE Python process.

Allocates a fresh 4MB anonymous RW region, writes the identical
fprog+insns (RET ALLOW) at each 4KB page offset (fprog at page base,
insns at base+64), installs via C code (variant_install.so v_userptr,
properly typed), and records the Seccomp_filters delta per page.
Sticky installs are harmless (stacking RET-ALLOW); a failed install
leaves nfilters unchanged.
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


def nfilters():
    for line in open(f"/proc/{os.getpid()}/status"):
        if line.startswith("Seccomp_filters:"):
            return int(line.split()[-1])
    return -1


def main():
    region = libc.mmap(None, 4 << 20, 3, 0x22, -1, 0)
    base = int(region)
    if base in (0, ctypes.c_void_p(-1).value):
        print(json.dumps({"error": "mmap failed"}))
        return

    insn = bytes([0x00, 0x06, 0x00, 0x00, 0x00, 0x00, 0xFF, 0x7F])
    results = []
    for off in range(0, 4 << 20, 4096):
        # insns at base+off+64
        ctypes.memmove(base + off + 64, insn, 8)
        # fprog at base+off: u16 len=1, 2 pad, u64 filter=base+off+64
        ctypes.memmove(base + off, (1).to_bytes(2, "little"), 2)
        ctypes.memmove(base + off + 4, (base + off + 64).to_bytes(8, "little"), 8)
        nf0 = nfilters()
        r = lib.v_userptr(base + off)
        nf1 = nfilters()
        results.append({"page": off // 4096, "ret": r,
                        "delta": nf1 - nf0, "nfilters": nf1})
    ok = sum(1 for x in results if x["delta"] > 0)
    bad = sum(1 for x in results if x["delta"] == 0)
    out = {
        "pid": os.getpid(),
        "python": sys.version.split()[0],
        "region_base": hex(base),
        "pages_total": len(results),
        "pages_ok": ok,
        "pages_fail": bad,
        "fail_pages": [x["page"] for x in results if x["delta"] == 0],
        "ok_pages_first5": [x["page"] for x in results if x["delta"] > 0][:5],
    }
    print(json.dumps(out))
    with open(os.path.join(HERE, "..", "logs", "maptest_detail.json"), "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main()
