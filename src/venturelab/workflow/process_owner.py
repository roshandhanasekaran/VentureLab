"""Linux evidence for reclaiming a locally executed lease before its deadline."""

import errno
import os
import select
import sys
from pathlib import Path


def _scope() -> str | None:
    """Require the same kernel boot, PID namespace, and user with a matching procfs view."""
    if sys.platform != "linux":
        return None
    try:
        # On a procfs mounted in an ancestor namespace, /proc/self/status
        # lists multiple NSpid values, even if some PIDs happen to coincide.
        status = Path("/proc/self/status").read_bytes().splitlines()
        pids = next((line.split()[1:] for line in status if line.startswith(b"NSpid:")), [])
        if pids != [str(os.getpid()).encode()]:
            return None
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        ns = os.stat("/proc/self/ns/pid")
        return f"{boot}:{ns.st_dev}:{ns.st_ino}:{os.geteuid()}" if boot else None
    except (OSError, ValueError):
        return None


def _time_scope() -> str:
    # Kernel stat starttime is relative to the *reader's* time namespace.
    # Older kernels and restricted procfs mounts may not expose this link.
    try:
        ns = os.stat("/proc/self/ns/time")
        return f"{ns.st_dev}:{ns.st_ino}"
    except OSError:
        return "?"


def _start_ticks(pid: int) -> int:
    # stat field 2 is parenthesized and may contain spaces or ')' in the command.
    tail = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
    return int(tail[19])  # field 22; the first field in tail is field 3.


def current() -> str | None:
    scope = _scope()
    if scope is None:
        return None
    pid = os.getpid()
    try:
        return f"{scope}@{_time_scope()}:{pid}:{_start_ticks(pid)}"
    except (OSError, ValueError, IndexError):
        return None


def exited(owner: str | None) -> bool:
    """Return True only when the original process demonstrably exited on this host."""
    if not owner:
        return False
    try:
        scopes, pid_text, ticks_text = owner.rsplit(":", 2)
        recorded_scope, timing = scopes.split("@")
        pid, start = int(pid_text), int(ticks_text)
        if recorded_scope != _scope() or not 0 < pid < 2**31 or start < 0:
            return False
        fd = None
        if hasattr(os, "pidfd_open"):
            try:
                fd = os.pidfd_open(pid)
            except ProcessLookupError:
                return True
            except OSError as error:
                if error.errno != errno.ENOSYS:
                    raise
        if fd is None:
            try:
                os.kill(pid, 0)  # On older kernels zombies retain their lease until reaped.
            except ProcessLookupError:
                return True
        else:
            # A pidfd becomes readable when the *whole* process exits, including
            # an unreaped zombie. One zombie thread alone cannot prove termination.
            try:
                poller = select.poll()
                poller.register(fd, select.POLLIN)
                if any(flags & select.POLLIN for _, flags in poller.poll(0)):
                    return True
            finally:
                os.close(fd)
        return timing != "?" and timing == _time_scope() and _start_ticks(pid) != start
    except (OSError, ValueError, IndexError, AttributeError):
        # Inaccessible procfs, restricted permissions or malformed old metadata
        # cannot establish death. The ordinary lease deadline stays authoritative.
        return False
