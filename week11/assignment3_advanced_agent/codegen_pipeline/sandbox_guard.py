"""Child-side seccomp guard (runs AS the sandbox child process).

Flow (all in-process; no execve, which is blocked):
  1. Build the seccomp-BPF filter:
       - network / process-creation / privilege / namespace / mount /
         ptrace / module-load / fs-mutation syscalls -> SECCOMP_RET_ERRNO(EPERM)
       - openat (257) -> SECCOMP_RET_USER_NOTIF  (supervisor gates writes)
       - everything else -> SECCOMP_RET_ALLOW
  2. Install it with SECCOMP_FILTER_FLAG_NEW_LISTENER -> returns a notify fd.
  3. Hand the notify fd to the parent supervisor over an inherited unix
     socket (SCM_RIGHTS).
  4. runpy the generated target in-process, under the active filter.

Fail-closed: if the filter cannot be installed, we exit non-zero and the
target is NEVER executed. We never run the target without the filter active.

Usage:  python -I sandbox_guard.py <target.py> <handoff_fd> [args...]
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import runpy
import socket
import sys

# --- seccomp constants ------------------------------------------------------
PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_FILTER_FLAG_NEW_LISTENER = 0x2

SECCOMP_RET_ALLOW = 0x7fff0000
SECCOMP_RET_USER_NOTIF = 0x7fc00000
SECCOMP_RET_ERRNO_EPERM = 0x00050000 | 0x00000001  # RET_ERRNO(EPERM=1)

OPENAT_NR = 257

# Syscalls to deny with EPERM. Authoritative name->nr mapping parsed from
# /usr/include/x86_64-linux-gnu/asm/unistd_64.h at audit time (deterministic,
# see scratch/gen_blocklist_v2.py). Categories:
#   network: socket, connect, bind, listen, accept, ...
#   process: clone, fork, vfork, execve, wait4, kill, pidfd_* ...
#   privilege: setuid/gid family, capset, prctl, setrlimit, adjtimex, ...
#   namespace/mount: unshare, setns, mount, umount2, pivot_root, chroot, ...
#   ptrace: ptrace, process_vm_readv/writev, kcmp, perf_event_open
#   modules: init_module, finit_module, delete_module, query_module
#   fs-mutation: creat, link, symlink, rename, unlink, chmod, chown,
#                xattr, chdir/fchdir (pins cwd), fallocate, ...
#   kernel objects: bpf, io_uring_*, memfd_create, userfaultfd, seccomp
#                   (child cannot stack another filter), kexec, keys, ...
#   IPC: shmget/semget/msgget families (inter-process objects)
# Deliberately NOT blocked (essential CPython/numpy/PIL runtime, verified):
#   read/write/close/mmap/brk/futex/epoll_*/clock_gettime/rt_sig*/tgkill/
#   arch_prctl/openat(257 -> USER_NOTIF)/pipe/getrandom/set_tid_address ...
# seteuid/setegid: not present on x86_64 (covered via setreuid/setresuid).
BLOCKED_BY_NAME = {
    "accept": 43, "accept4": 288, "acct": 163, "add_key": 248, "adjtimex": 159,
    "bind": 49, "bpf": 321, "capset": 126, "chdir": 80, "chmod": 90,
    "chown": 92, "chroot": 161, "clock_adjtime": 305, "clock_settime": 227,
    "clone": 56, "clone3": 435, "connect": 42, "creat": 85, "delete_module": 176,
    "execve": 59, "execveat": 322, "fallocate": 285, "fchdir": 81, "fchmod": 91,
    "fchmodat": 268, "fchown": 93, "fchownat": 260, "finit_module": 313,
    "fork": 57, "fremovexattr": 199, "fsetxattr": 190, "ftruncate": 77,
    "futimesat": 261, "getsid": 124, "getsockopt": 55, "init_module": 175,
    "io_uring_enter": 426, "io_uring_register": 427, "io_uring_setup": 425,
    "ioperm": 173, "iopl": 172, "kcmp": 312, "kexec_file_load": 320,
    "kexec_load": 246, "keyctl": 250, "kill": 62, "lchown": 94, "link": 86,
    "linkat": 265, "listen": 50, "lremovexattr": 198, "lsetxattr": 189,
    "mbind": 237, "memfd_create": 319, "migrate_pages": 256, "mkdir": 83,
    "mkdirat": 258, "mknod": 133, "mknodat": 259, "mount": 165,
    "mount_setattr": 442, "move_mount": 429, "move_pages": 279, "msgctl": 71,
    "msgget": 68, "msgrcv": 70, "msgsnd": 69, "name_to_handle_at": 303,
    "open": 2, "open_by_handle_at": 304, "open_tree": 428,
    "perf_event_open": 298, "personality": 135, "pidfd_getfd": 438,
    "pidfd_open": 434, "pidfd_send_signal": 424, "pivot_root": 155,
    "prctl": 157, "prlimit64": 302, "process_vm_readv": 310,
    "process_vm_writev": 311, "ptrace": 101, "query_module": 178,
    "quotactl": 179, "reboot": 169, "recvmmsg": 299, "recvmsg": 47,
    "removexattr": 197, "rename": 82, "renameat": 264, "renameat2": 316,
    "request_key": 249, "rmdir": 84, "seccomp": 317, "semctl": 66,
    "semget": 64, "semop": 65, "semtimedop": 220, "sendmmsg": 307,
    "sendmsg": 46, "sendto": 44, "set_mempolicy": 238, "setdomainname": 171,
    "setfsgid": 123, "setfsuid": 122, "setgid": 106, "setgroups": 116,
    "sethostname": 170, "setns": 308, "setpriority": 141, "setregid": 114,
    "setresgid": 119, "setresuid": 117, "setreuid": 113, "setrlimit": 160,
    "setsockopt": 54, "settimeofday": 164, "setuid": 105, "setxattr": 188,
    "shmat": 30, "shmctl": 31, "shmdt": 67, "shmget": 29, "shutdown": 48,
    "socket": 41, "socketpair": 53, "swapoff": 168, "swapon": 167,
    "symlink": 88, "symlinkat": 266, "truncate": 76, "umount2": 166,
    "unlink": 87, "unlinkat": 263, "unshare": 272, "userfaultfd": 323,
    "utime": 132, "utimensat": 280, "utimes": 235, "vfork": 58, "wait4": 61,
    "waitid": 247,
}
BLOCKED_NR = sorted(BLOCKED_BY_NAME.values())
assert len(BLOCKED_NR) == len(set(BLOCKED_NR)), "duplicate syscall numbers"
assert OPENAT_NR not in BLOCKED_NR, "openat must route to USER_NOTIF"

# --- BPF builder ------------------------------------------------------------
# NOTE (2026-11-27 encode fix): kernel struct sock_filter.code is __u8 and the
# code byte = class<<4 | size<<1 | reg. The previous values were class<<8 form
# (0x0600 etc.) packed into a c_uint16 field, producing bytes 00 06 00 00 ...
# which the kernel parses as LD, never RET -> prctl EINVAL (same bug class as
# the Phase-2 opcode investigation; root cause confirmed there). The policy
# (142 blocked syscalls, RET values, USER_NOTIF routing) is unchanged.
_BPF_LD_W_ABS = 0x20  # BPF_LD|BPF_W|BPF_ABS
_BPF_JEQ_K = 0x15     # BPF_JMP|BPF_JEQ|BPF_K (classic BPF; 0x50 = BPF_JA, rejected by seccomp)
_BPF_RET_K = 0x06     # BPF_RET|BPF_K


def build_filter() -> list:
    """Return list of (code, jt, jf, k) BPF instructions."""
    n = len(BLOCKED_NR)
    # layout:
    #   0        : LD nr
    #   1        : JEQ openat -> (2+n+1)
    #   2..2+n-1 : JEQ blocked_nr -> (2+n+2)
    #   2+n      : RET ALLOW
    #   2+n+1    : RET USER_NOTIF
    #   2+n+2    : RET ERRNO(EPERM)
    insns = []
    insns.append((_BPF_LD_W_ABS, 0, 0, 4))          # A = seccomp_data.nr (off 4)
    insns.append((_BPF_JEQ_K, (2 + n + 1) - 1 - 1, 0, OPENAT_NR))
    for nr in BLOCKED_NR:
        i = len(insns)
        insns.append((_BPF_JEQ_K, (2 + n + 2) - i - 1, 0, nr))
    insns.append((_BPF_RET_K, 0, 0, SECCOMP_RET_ALLOW))
    insns.append((_BPF_RET_K, 0, 0, SECCOMP_RET_USER_NOTIF))
    insns.append((_BPF_RET_K, 0, 0, SECCOMP_RET_ERRNO_EPERM))
    return insns


class _sock_filter(ctypes.Structure):
    _fields_ = [
        ("code", ctypes.c_uint8),
        ("jt", ctypes.c_uint8),
        ("jf", ctypes.c_uint8),
        ("k", ctypes.c_uint32),
    ]


class _sock_fprog(ctypes.Structure):
    _fields_ = [
        ("len", ctypes.c_ushort),
        ("filter", ctypes.POINTER(_sock_filter)),
    ]


_OPENED_LIBC = None  # module-level keepalive for ctypes objects (pyright-safe)


def install_filter() -> int:
    """Install the seccomp filter with a NEW_LISTENER; return the notify fd."""
    insns = build_filter()
    arr = (_sock_filter * len(insns))()
    for i, (code, jt, jf, k) in enumerate(insns):
        arr[i] = _sock_filter(code=code & 0xFF, jt=jt & 0xFF, jf=jf & 0xFF,
                              k=k & 0xFFFFFFFF)
    prog = _sock_fprog(len=len(insns), filter=ctypes.cast(ctypes.pointer(arr),
                                                          ctypes.POINTER(_sock_filter)))
    libc_name = ctypes.util.find_library("c") or "libc.so.6"
    libc = ctypes.CDLL(libc_name, use_errno=True)
    # keep references alive across the prctl call
    global _OPENED_LIBC
    _OPENED_LIBC = (arr, prog, libc)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                           ctypes.c_int, ctypes.c_int]
    libc.prctl.restype = ctypes.c_int
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, None, 0, 0) != 0:
        raise OSError(f"prctl(PR_SET_NO_NEW_PRIVS) failed: "
                      f"errno={ctypes.get_errno()}")
    fd = libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER,
                    ctypes.addressof(prog), SECCOMP_FILTER_FLAG_NEW_LISTENER, 0)
    if fd < 0:
        raise OSError(f"prctl(PR_SET_SECCOMP, NEW_LISTENER) failed: "
                      f"errno={ctypes.get_errno()}")
    return fd


def main() -> int:
    if len(sys.argv) < 3:
        sys.stderr.write("usage: sandbox_guard.py <target.py> <handoff_fd>\n")
        return 64
    target = sys.argv[1]
    try:
        handoff_fd = int(sys.argv[2])
    except ValueError:
        sys.stderr.write("bad handoff_fd\n")
        return 64

    # 1-2. install filter BEFORE running anything untrusted (fail-closed).
    try:
        notify_fd = install_filter()
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"SECCOMP GUARD: filter install failed: {e!r}\n")
        sys.stderr.write("SECCOMP GUARD: refusing to run target without filter\n")
        return 77

    # 3. hand the notify fd to the parent supervisor (SCM_RIGHTS).
    try:
        sock = socket.socket(fileno=handoff_fd)
        # CPython runtime accepts a list of ints (SCM_RIGHTS) as sendmsg
        # ancdata; typeshed stub is stricter than reality.
        sock.sendmsg([b"\x00"], 0, [notify_fd])  # type: ignore[arg-type]
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"SECCOMP GUARD: handoff failed: {e!r}; aborting\n")
        return 77
    finally:
        try:
            os.close(notify_fd)
        except OSError:
            pass

    # 4. run the target in-process under the active filter.
    sys.argv = [target] + sys.argv[3:]
    runpy.run_path(target, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
