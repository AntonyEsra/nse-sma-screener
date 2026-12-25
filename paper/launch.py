"""Set up or stop a per-user macOS LaunchAgent without requesting root."""
import fcntl
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

from .service import HOME, ROOT, prepare, read

LABEL = "local.range.paperdesk"
DOMAIN = f"gui/{os.getuid()}"
AGENTS = Path.home() / "Library/LaunchAgents"


def setup(directory):
    directory.mkdir(mode=0o700, exist_ok=True, parents=True)
    dest = directory / (LABEL + ".plist")
    opts = dict(Label=LABEL, ProgramArguments=[sys.executable, "-B", "-m", "paper.watch"],
                WorkingDirectory=str(ROOT), RunAtLoad=True, KeepAlive=True, ThrottleInterval=10,
                ProcessType="Background", Umask=0o077, StandardErrorPath=str(HOME / "startup.log"))
    if dest.exists():
        if dest.is_symlink() or plistlib.loads(dest.read_bytes()) != opts:
            raise SystemExit("Previous launch settings differ. Inspect before replacing.")
    else:
        with dest.open("xb") as f:
            plistlib.dump(opts, f)
    return dest


def running():
    with (HOME / "supervisor.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def launch(action):
    prepare()
    agent = DOMAIN + "/" + LABEL
    if action == "stop":
        subprocess.run(["/bin/launchctl", "bootout", agent], check=True)
        return
    dest = setup(AGENTS if action == "install" else HOME)
    exists = subprocess.run(["/bin/launchctl", "print", agent], capture_output=True).returncode == 0
    if not exists:
        # A failed bootstrap leaves a running workspace supervisor alone.
        subprocess.run(["/bin/launchctl", "bootstrap", DOMAIN, str(dest)], check=True)
        if running():
            info = subprocess.check_output(["/bin/launchctl", "print", agent], text=True)
            pid = (HOME / "supervisor.pid").read_text().strip()
            if f"pid = {pid}\n" not in info:
                (HOME / "stop-supervisor").touch()
    for _ in range(45):
        info = subprocess.run(["/bin/launchctl", "print", agent], text=True, capture_output=True).stdout
        try:
            pid = (HOME / "supervisor.pid").read_text().strip()
            if (f"pid = {pid}\n" in info and running() and read("health.json")["live"] is False
                    and time.time() - (HOME / "health.json").stat().st_mtime < 15):
                print("Supervised local paper service running", LABEL)
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(1)
    raise SystemExit("Startup unverified. Check .paper/startup.log and macOS permissions.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("install", "session", "stop"):
        raise SystemExit("Use install, session or stop")
    try:
        launch(sys.argv[1])
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit("macOS did not permit this launch operation. Check user and folder access.")
