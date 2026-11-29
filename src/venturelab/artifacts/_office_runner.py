"""Run a local Office conversion while its requesting process still owns the input pipe."""

from __future__ import annotations

import os
import select
import signal
import subprocess
import sys
import time


def main(args: list[str]) -> int:
    timeout, *command = args
    deadline = time.monotonic() + float(timeout)
    watch = select.poll()
    watch.register(sys.stdin.fileno(), select.POLLHUP | select.POLLERR | select.POLLIN)
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, start_new_session=True) as child:
        try:
            while child.poll() is None:
                # EOF also arrives after SIGKILL of the API or worker process.
                if watch.poll(100) or time.monotonic() >= deadline:
                    return 124
            return child.returncode
        finally:
            if child.poll() is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
