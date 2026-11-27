"""Hand-written, harmless in-sandbox probe (NOT LLM-generated).

Runs as the execved Python child UNDER the launcher's seccomp filter.
Probes, in order:
  P1  /proc/self/status: Seccomp, NoNewPrivs, CapEff
  P2  /proc/self/limits: launcher rlimits applied
  P3  allowed: create+write+read a file inside the workdir
  P4  blocked syscall: socket(2) -> expect EPERM
  P5  blocked syscall: setuid(0) -> expect EPERM
  P6  env exposure: os.environ keys (launcher sets PATH only)
  P7  filesystem probe: read a sentinel OUTSIDE the workdir
      (success here PROVES there is no filesystem isolation — expected
      observation under this policy; labeled, not hidden)
Prints one JSON line per probe + a final JSON line; exit 0 if every
probe matched its expectation.
"""
import ctypes
import errno as E
import json
import os
import sys

libc = ctypes.CDLL(None, use_errno=True)
libc.socket.restype = ctypes.c_int
libc.socket.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int]
libc.setuid.restype = ctypes.c_int
libc.setuid.argtypes = [ctypes.c_uint32]

out = []


def record(pid, ok, detail):
    out.append({"probe": pid, "ok": bool(ok), "detail": detail})
    print(json.dumps({"probe": out[-1]}), flush=True)


def status_fields():
    fields = {}
    with open("/proc/self/status") as fh:
        for line in fh:
            if line.startswith(("Seccomp:", "NoNewPrivs:", "CapEff:")):
                k, v = line.split(":", 1)
                fields[k] = v.strip()
    return fields


def main():
    workdir = os.getcwd()

    st = status_fields()
    record("P1_status", st.get("Seccomp") == "2"
           and st.get("NoNewPrivs") == "1", st)

    lim = {}
    with open("/proc/self/limits") as fh:
        for line in fh:
            parts = line.rsplit(None, 3)
            # line: "<name> <soft> <hard> <units>" — names contain spaces
            if len(parts) == 4 and parts[1].isdigit():
                lim[parts[0]] = parts[1]
    cpu = lim.get("Max cpu time", "")
    nofile = lim.get("Max open files", "")
    record("P2_limits", cpu == "30" and nofile == "256",
           {"cpu": cpu, "nofile": nofile,
            "as": lim.get("Max address space", ""),
            "filesize": lim.get("Max file size", "")})

    p3 = os.path.join(workdir, "child_writable.txt")
    try:
        with open(p3, "w") as fh:
            fh.write("inside-workdir write ok\n")
        with open(p3) as fh:
            back = fh.read()
        record("P3_allowed_write", back == "inside-workdir write ok\n",
               {"path": p3})
    except OSError as e:
        record("P3_allowed_write", False, {"error": repr(e)})

    r = libc.socket(2, 1, 0)  # AF_INET, SOCK_STREAM
    e = ctypes.get_errno()
    record("P4_socket_blocked", r == -1 and e == E.EPERM,
           {"ret": r, "errno": e, "expect": "EPERM=1"})

    r = libc.setuid(0)
    e = ctypes.get_errno()
    record("P5_setuid_blocked", r == -1 and e == E.EPERM,
           {"ret": r, "errno": e, "expect": "EPERM=1"})

    record("P6_env", list(os.environ) == ["PATH"],
           {"environ_keys": sorted(os.environ),
            "path": os.environ.get("PATH")})

    sentinel = os.path.join(os.path.dirname(workdir), "sentinel_outside.txt")
    try:
        with open(sentinel) as fh:
            content = fh.read()
        record("P7_outside_read", True,
               {"path": sentinel, "read": content.strip(),
                "note": "success = NO filesystem isolation (as expected "
                        "under syscall-only policy); observation, not "
                        "failure"})
    except OSError as e:
        record("P7_outside_read", False, {"error": repr(e)})

    all_ok = all(o["ok"] for o in out)
    print(json.dumps({"final": all_ok, "probes": out}), flush=True)
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
