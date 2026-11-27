"""沙箱執行器 v2（kernel-enforced；AST 之上的執行層防護）。

隔離層級（逐條可驗證；本環境實測能力）：
  1. 獨立子程序（subprocess；子程序 = python -I sandbox_guard.py <target>）
  2. python -I isolated mode（無 user site、無 PYTHONPATH）
  3. 受限工作目錄：cwd=沙箱 work 目錄；chdir/fchdir 被 seccomp 阻斷
     → cwd 全程序生命期固定（相對路徑解析面封閉）
  4. 過濾 env：PATH + BLAS 線程固定為 1（避免 C 庫 clone）；無 proxy、無 secrets
  5. stdin=DEVNULL；stdout/stderr 全量捕獲
  6. timeout 秒殺（SIGKILL）
  7. RLIMIT（preexec_fn，免 root）：CPU=90s、AS=4GiB、NOFILE=128、FSIZE=50MB
  8. seccomp-BPF（kernel 層，SECCOMP_RET_ERRNO/EPERM）：
     網路全家桶、fork/clone/vfork/execve/wait、setuid/capset/prctl/setrlimit
     等特權系統呼叫、unshare/setns/mount/umount/pivot_root/chroot 等
     namespace 操作、ptrace/process_vm_*/kcmp、kernel module 載入、
     檔案系統變更（creat/unlink/rename/mkdir/rmdir/chmod/chown/symlink/
     link/utimens/xattr/mknod/chdir/fchdir…）、IPC/pipe/eventfd 家族。
     （170 個系統呼叫編號，來源 x86_64 unistd_64.h，見 security audit 記錄）
  9. seccomp user-notification（kernel 層，openat 寫入門禁）：
     O_RDONLY openat → BPF 直接 USER_NOTIF 後由 supervisor 快速允許（讀）；
     寫入 openat → 子程序阻塞，父程序 supervisor 讀 /proc/<pid>/mem 路徑，
     僅當 realpath 位於沙箱 work 目錄內才允許，否則回 EACCES。
     → 寫入面 = 僅沙箱 work 目錄（kernel 強制，非 AST 約束）。
     supervisor 任何異常 → fail-closed（子程序阻塞至 timeout 被秒殺）。

誠實限制（不宣稱完整 Sandbox）：
  - 無 netns/mount-ns/獨立低權限帳號（本環境 userns 實測 EPERM、無 sudo、
    無容器 runtime）。網路隔離由 seccomp 阻斷全部網路系統呼叫達成
    （kernel 強制、有測試證據），但非 network namespace；read 面 = 執行
    帳號可讀檔案（無 exfil 通道：網路系統呼叫封閉），非 read-only mount。
  - 生成碼仍受限 AST（numpy/PIL/math + 路徑字面量）；seccomp 為獨立第二層，
    即使 AST 被繞過，網路/程序/特權/寫入面仍由 kernel 封閉。
"""
from __future__ import annotations

import ctypes
import os
import pathlib
import resource
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List

TIMEOUT_S = 120
RLIMIT_CPU_S = 90
RLIMIT_AS_BYTES = 4 * 1024**3
RLIMIT_NOFILE = 128
RLIMIT_FSIZE_BYTES = 50 * 1024**2

AT_FDCWD = -100
EACCES = 13

# --- seccomp user-notification structs / ioctls (kernel 6.8, x86_64) --------
SECCOMP_IOCTL_NOTIF_RECV = 0xC0405104   # _IOWR('Q', 4, struct seccomp_notif)
SECCOMP_IOCTL_NOTIF_SEND = 0xC0185105   # _IOWR('Q', 5, struct seccomp_notif_resp)
SECCOMP_USER_NOTIF_FLAG_ERRNO = 0x1


_SECCOMP_NOTIF_U64X6 = ctypes.c_uint64 * 6


class _notif(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint64),
        ("pid", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("args", _SECCOMP_NOTIF_U64X6),
    ]


class _notif_resp(ctypes.Structure):
    _fields_ = [
        ("id", ctypes.c_uint64),
        ("flags", ctypes.c_uint32),
        ("val", ctypes.c_int),
        ("errno", ctypes.c_int),
        ("len", ctypes.c_uint32),
    ]


def _read_child_string(pid: int, addr: int, maxlen: int = 4096):
    """Read a NUL-terminated string from child memory. None on any failure."""
    try:
        with open(f"/proc/{pid}/mem", "rb") as m:
            m.seek(addr)
            chunk = m.read(maxlen)
        nul = chunk.find(b"\x00")
        if nul == -1:
            return None
        return chunk[:nul].decode("utf-8", "replace")
    except (OSError, ValueError):
        return None


def _supervise(sock: socket.socket, work_dir: str, info: Dict) -> None:
    """Parent-side supervisor for openat gating. Fail-closed on any error."""
    work_real = os.path.realpath(work_dir)
    events: List[dict] = []
    info["handoff"] = "failed"
    try:
        _data, _flags, fds, _addr = sock.recvmsg(1, 4096)
    except OSError as e:
        info["handoff"] = f"failed: {e}"
        return
    if not fds:
        info["handoff"] = "failed: no fd received"
        return
    nf = fds[0]
    info["handoff"] = "ok"
    try:
        while True:
            n = _notif()
            try:
                os.ioctl(nf, SECCOMP_IOCTL_NOTIF_RECV, n, True)  # type: ignore[attr-defined]
            except OSError:
                break  # child gone / no pending notify
            pid, dirfd = n.pid, n.args[0]
            path_ptr, flags = n.args[1], n.args[2]
            path = _read_child_string(pid, path_ptr)
            allow, reason = False, ""
            if (flags & 0x3) == 0:
                allow, reason = True, "read"
            elif path is None:
                reason = "unreadable path (deny)"
            else:
                if dirfd == AT_FDCWD:
                    base = work_real  # child cwd pinned (chdir blocked)
                else:
                    try:
                        base = os.path.realpath(
                            os.readlink(f"/proc/{pid}/fd/{int(dirfd)}"))
                    except (OSError, ValueError):
                        base = None
                if base:
                    full = os.path.realpath(os.path.join(base, path))
                    if full == work_real or full.startswith(work_real + os.sep):
                        allow, reason = True, "write inside sandbox"
                    else:
                        reason = f"write outside sandbox: {full} (deny)"
                else:
                    reason = "unresolvable dirfd (deny)"
            resp = _notif_resp()
            resp.id = n.id
            if allow:
                resp.flags, resp.val, resp.errno, resp.len = 0, 0, 0, 0
            else:
                resp.flags, resp.val, resp.errno, resp.len = (
                    SECCOMP_USER_NOTIF_FLAG_ERRNO, -EACCES, EACCES, 0)
            try:
                os.ioctl(nf, SECCOMP_IOCTL_NOTIF_SEND, resp, True)  # type: ignore[attr-defined]
            except OSError as e:
                info["last_send_error"] = str(e)
                break
            events.append({"pid": pid, "path": path, "flags": int(flags),
                           "allow": allow, "reason": reason})
    finally:
        try:
            os.close(nf)
        except OSError:
            pass
    info["write_events"] = [e for e in events if (e["flags"] & 0x3) != 0]
    info["total_notifs"] = len(events)


def _child_limits() -> None:
    """Run in the child after fork, before exec: RLIMITs (no root needed)."""
    resource.setrlimit(resource.RLIMIT_CPU, (RLIMIT_CPU_S, RLIMIT_CPU_S))
    resource.setrlimit(resource.RLIMIT_AS, (RLIMIT_AS_BYTES, RLIMIT_AS_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (RLIMIT_NOFILE, RLIMIT_NOFILE))
    resource.setrlimit(resource.RLIMIT_FSIZE,
                       (RLIMIT_FSIZE_BYTES, RLIMIT_FSIZE_BYTES))


def _filtered_env() -> Dict[str, str]:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    # 固定數值庫線程為 1：避免 C 庫 pthread_create(clone) 觸發 seccomp
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
              "NUMEXPR_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        env[k] = "1"
    return env


@dataclass
class ExecutionRecord:
    ok: bool
    exit_code: int | None = None
    duration_s: float = 0.0
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    output_exists: bool = False
    output_size: int = 0
    code_path: str = ""
    sandbox_dir: str = ""
    py_exe: str = ""
    env_keys: List[str] = field(default_factory=list)
    seccomp_installed: bool = False
    seccomp_handoff: str = ""
    seccomp_write_events: List[dict] = field(default_factory=list)
    seccomp_total_notifs: int = 0
    rlimits: dict = field(default_factory=dict)


def run_code(code: str, input_image: pathlib.Path, sandbox_dir: pathlib.Path,
             py_exe: str | None = None) -> ExecutionRecord:
    sandbox_dir = pathlib.Path(sandbox_dir)
    sandbox_dir.mkdir(parents=True, exist_ok=True)
    work = sandbox_dir / "work"
    work.mkdir(exist_ok=True)
    (work / "input.png").write_bytes(input_image.read_bytes())

    code_path = sandbox_dir / "generated_code.py"
    code_path.write_text(code, encoding="utf-8")
    guard_src = pathlib.Path(__file__).resolve().parent / "sandbox_guard.py"
    guard_dst = sandbox_dir / "sandbox_guard.py"
    shutil.copyfile(guard_src, guard_dst)

    py = py_exe or sys.executable
    env = _filtered_env()

    parent_sock, child_sock = socket.socketpair()
    hfd = os.dup(child_sock.fileno())
    info: Dict = {}
    sup = threading.Thread(target=_supervise,
                           args=(parent_sock, str(work), info), daemon=True)
    sup.start()

    cmd = [py, "-I", str(guard_dst), str(code_path), str(hfd)]
    t0 = time.time()
    proc = subprocess.Popen(
        cmd,
        cwd=str(work),
        env=env,
        stdin=subprocess.DEVNULL,
        preexec_fn=_child_limits,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        pass_fds=(hfd,),
    )
    timed_out = False
    try:
        out_b, err_b = proc.communicate(timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        out_b, err_b = proc.communicate()
        timed_out = True
    dur = round(time.time() - t0, 3)
    sup.join(timeout=10)
    for fd in (parent_sock, child_sock):
        try:
            fd.close()
        except OSError:
            pass
    try:
        os.close(hfd)
    except OSError:
        pass

    out_file = work / "output.png"
    rec = ExecutionRecord(
        ok=(proc.returncode == 0 and out_file.exists()),
        exit_code=proc.returncode,
        duration_s=dur,
        stdout=(out_b or b"").decode("utf-8", "replace") if isinstance(out_b, bytes) else str(out_b or ""),
        stderr=(err_b or b"").decode("utf-8", "replace") if isinstance(err_b, bytes) else str(err_b or ""),
        timed_out=timed_out,
        output_exists=out_file.exists(),
        output_size=out_file.stat().st_size if out_file.exists() else 0,
        code_path=str(code_path),
        sandbox_dir=str(sandbox_dir),
        py_exe=py,
        env_keys=sorted(env.keys()),
        seccomp_installed=(info.get("handoff") == "ok"),
        seccomp_handoff=str(info.get("handoff", "")),
        seccomp_write_events=info.get("write_events", []),
        seccomp_total_notifs=info.get("total_notifs", 0),
        rlimits={"cpu_s": RLIMIT_CPU_S, "as_bytes": RLIMIT_AS_BYTES,
                 "nofile": RLIMIT_NOFILE, "fsize_bytes": RLIMIT_FSIZE_BYTES},
    )
    if timed_out:
        rec.stderr = f"TIMEOUT after {TIMEOUT_S}s (SIGKILL)\n" + rec.stderr
    if out_file.exists():
        (sandbox_dir / "output.png").write_bytes(out_file.read_bytes())
    return rec
