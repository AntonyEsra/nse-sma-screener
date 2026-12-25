"""Optional local process supervisor. Never changes the emergency latch."""
import fcntl
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

from . import service as svc


def supervise():
    svc.prepare()
    lock = (svc.HOME / "supervisor.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stop = False

    def shutdown(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    svc.write("supervisor.pid", str(os.getpid()))
    stop_path = svc.HOME / "stop-supervisor"
    while not stop and not stop_path.exists():
        proc = subprocess.Popen([sys.executable, "-B", "-m", "paper", "run"],
                                cwd=svc.ROOT, stdin=subprocess.DEVNULL)
        last = time.monotonic()
        previous = None
        while not stop and proc.poll() is None:
            try:
                h = svc.read("health.json")
                if h["pid"] == proc.pid and h["at"] != previous:
                    previous, last = h["at"], time.monotonic()
            except (OSError, KeyError, ValueError):
                pass
            if stop_path.exists():
                stop = True
                break
            restart = svc.HOME / "restart-worker"
            if restart.exists():
                restart.unlink()
                break
            if time.monotonic() - last > 90:
                break
            time.sleep(1)
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if not stop:
            print(datetime.now().isoformat(), "Worker stopped. Restarting.", flush=True)
            time.sleep(5)
    stop_path.unlink(missing_ok=True)
    (svc.HOME / "supervisor.pid").unlink(missing_ok=True)


if __name__ == "__main__":
    supervise()
