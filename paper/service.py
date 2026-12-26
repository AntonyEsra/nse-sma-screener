"""Local paper worker and health reporting. Fails closed on bad inputs."""
import fcntl
import hashlib
import json
import logging
import os
import stat
import tempfile
import threading
import time
from datetime import datetime, time as clock
from logging.handlers import RotatingFileHandler
from pathlib import Path

from screener import IST
from . import brokers, gap, orb, volume
from .engine import Blocked, Ledger, equity, fingerprint, require, simulate, validate
from .replay import decisions
from .view import render

ROOT = Path(__file__).resolve().parent.parent
HOME = ROOT / ".paper"
LOG = logging.getLogger("paper-worker")


def prepare():
    os.umask(0o077)
    HOME.mkdir(mode=0o700, exist_ok=True)
    require(not HOME.is_symlink() and HOME.stat().st_uid == os.getuid()
            and not HOME.stat().st_mode & 0o077, "unsafe state directory")
    logging.getLogger("paper.ind").disabled = True


def write(name, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=HOME, delete=False) as f:
        f.write(value if isinstance(value, str) else json.dumps(value, allow_nan=False))
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, HOME / name)


def read(name):
    return json.loads((HOME / name).read_text())


def secret(name):
    p = HOME / (name + ".token")
    if not p.exists():
        raise brokers.Authentication("token missing")
    st = p.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid()
            and not st.st_mode & 0o077, "unsafe token permissions")
    return p.read_text().strip()


def db():
    path = HOME / "paper.sqlite"
    sentinel = HOME / "initialized"
    if sentinel.exists():
        require(path.is_file() and path.stat().st_size > 0, "Ledger missing. Restore a verified backup.")
    ledger = Ledger(path, existing=sentinel.exists())
    if not sentinel.exists():
        write("initialized", "Existing paper ledger. Do not remove.")
    return ledger


def now():
    return datetime.now(IST)


def approved():
    require((HOME / "plan.json").is_file(), "No paper plan")
    plan = validate(read("plan.json"))
    require((HOME / "approval").is_file() and (HOME / "approval").read_text() == fingerprint(plan),
            "Plan awaits approval")
    return plan


def check_session(c, at):
    day = str(at.date())
    require(day in c["sessions"] and clock(9, 15) <= at.time() < clock(15, 30), "Session closed")
    if c.get("strategy") in (volume.PROFILE, gap.PROFILE):
        i = c["sessions"].index(day)
        require(i >= volume.LOOKBACK, "Volume warmup incomplete")
        return day, c["sessions"][i-volume.LOOKBACK:i]
    if c.get("strategy") == "orb":
        return day, []
    i = c["sessions"].index(day)
    require(i > c["slow"], "Insufficient warmup")
    return day, c["sessions"][:i]


class Worker:
    def __init__(self, ledger):
        self.ledger = ledger
        self.reference = self.cache_key = self.feed = self.signals = self.bar_end = None
        self.prefixes, self.ready_ms = {}, None

    def disconnect(self):
        feed, self.feed = self.feed, None
        self.prefixes, self.ready_ms = {}, None
        self.reference = self.cache_key = self.signals = self.bar_end = None
        if feed:
            try:
                feed.close()
            except Exception:
                pass

    def tick(self):
        require(not self.ledger.read()["killed"], "Emergency stop")
        c = approved()
        at = now()
        day, days = check_session(c, at)
        use_gap = c.get("strategy") == gap.PROFILE
        use_volume = c.get("strategy") == volume.PROFILE
        is_orb = use_volume or c.get("strategy") == "orb"
        token = secret(c["broker"])
        key = (fingerprint(c), day, hashlib.sha256(token.encode()).digest())
        if key != self.cache_key:
            self.disconnect()
            if not (is_orb or use_gap):
                bars = brokers.read_history(c, token, days)
                self.signals = decisions(c, days, bars)
            self.cache_key = key
        keys = c["instruments"]
        if use_gap:
            book = self.ledger.read()
            require(book["profile"] in (None, key[0]), "different plan requires separate ledger")
            selected, status = gap.gate(self, c, book, day, days, token, at, now)
            if status:
                return status
            keys = [selected]
        elif is_orb:
            end = orb.minute(at) // 5 * 5
            b = self.ledger.read()
            if b["positions"] and b["day"] != day:
                raise Blocked("missed time exit; review required")
            if b["day"] == day and b["decided"] and not b["positions"]:
                return "Daily loss stop" if b["locked"] else "ORB finished for today"
            if not b["positions"] and end >= orb.CUTOFF:
                return "Entry window closed"
            # A new entry needs historical volume. An existing position never
            # waits for a history refresh to evaluate its stop or time exit.
            if use_volume and not b["positions"] and self.reference is None:
                instrument = c["instruments"][0]
                rows = brokers.historical_five(c["broker"], instrument, token, days[0], days[-1])
                self.reference = volume.reference(days, rows)
            if end >= 575 and end != self.bar_end and not b["positions"]:
                prefix = brokers.intraday(c, token, day, end)
                if use_volume:
                    bars, volumes = prefix
                    self.signals = volume.confirmed(bars, volumes, self.reference)
                else:
                    self.signals = orb.breakout(prefix)
                self.bar_end = end
        if c["broker"] == "indmoney":
            if not self.feed:
                self.feed = brokers.IndFeed(keys, token)
            prices, stamps = self.feed.snapshot()
        else:
            prices, stamps = brokers.upstox(keys, token)

        def commit(book):
            require(approved() == c and secret(c["broker"]) == token, "Plan or token changed")
            at = now()
            require(check_session(c, at)[0] == day, "Session changed")
            if is_orb or use_gap:
                instrument = keys[0]
                if use_gap:
                    if book["positions"]:
                        require(instrument in book["positions"], "selected stock changed")
                    elif not self.signals or stamps[instrument] <= self.ready_ms:
                        require(not book["killed"], "Emergency stop")
                        return []
                return orb.paper_tick(c, book, day, prices[instrument], stamps[instrument], at, self.signals)
            return simulate(c, book, day, prices, self.signals, stamps, int(at.timestamp() * 1000))

        fills = self.ledger.change(commit)
        if fills:
            LOG.info("committed %d simulated fills", len(fills))
        return "Daily loss stop" if self.ledger.read()["locked"] else "Paper running"


def alert_loop():
    ledger = db()
    while True:
        try:
            token, chat = secret("telegram"), secret("chat")
            row = ledger.db.execute("SELECT id,message FROM alerts WHERE sent=0 ORDER BY id LIMIT 1").fetchone()
            if row:
                brokers.telegram(token, chat, row[1])
                with ledger.db:
                    ledger.db.execute("UPDATE alerts SET sent=1 WHERE id=?", (row[0],))
                time.sleep(2)
                continue
        except brokers.Authentication:
            pass
        except Exception:
            LOG.warning("alert unavailable; queued")
        time.sleep(30)


def publish(ledger, status):
    b = ledger.read()
    if b["killed"]:
        status = "Emergency stop"
    recent = [json.loads(r[0]) for r in ledger.db.execute("SELECT body FROM fills ORDER BY rowid DESC LIMIT 12")]
    pending = ledger.db.execute("SELECT COUNT(*) FROM alerts WHERE sent=0").fetchone()[0]
    data = dict(at=now().isoformat(timespec="seconds"), pid=os.getpid(), mode="paper", live=False,
                status=status, book=b, equity=equity(b), recent=recent, pending=pending,
                telegram=all((HOME / (k + ".token")).is_file() for k in ["telegram", "chat"]),
                tokens={k: (HOME / (k + ".token")).is_file() for k in ["upstox", "indmoney"]})
    write("health.json", data)
    audit = read("audit.json") if (HOME / "audit.json").exists() else None
    report = read("orb-report.json") if (HOME / "orb-report.json").exists() else None
    try:
        extra = read("volume-report.json") if (HOME / "volume-report.json").exists() else None
        edge = read("edge-report.json") if (HOME / "edge-report.json").exists() else None
        bench = read("benchmark-report.json") if (HOME / "benchmark-report.json").exists() else None
        fresh = read("forward-report.json") if (HOME / "forward-report.json").exists() else None
        html = render(data, audit, report, extra, edge, bench, fresh)
    except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
        LOG.warning("Research panel unavailable")
        html = render(data, audit, report)
    write("dashboard.html", html)


def run():
    lock = (HOME / "worker.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    handler = RotatingFileHandler(HOME / "service.log", maxBytes=524288, backupCount=4)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    LOG.addHandler(handler)
    LOG.setLevel(logging.INFO)
    ledger = db()
    worker = Worker(ledger)
    threading.Thread(target=alert_loop, daemon=True).start()
    last, failures, retry, published = None, 0, 0, 0
    LOG.info("paper worker pid %d started", os.getpid())
    while True:
        t = time.monotonic()
        if ledger.read()["killed"]:
            status, retry = "Emergency stop", 0
            worker.disconnect()
        elif t >= retry:
            try:
                status = worker.tick()
                failures = 0
                if status in ("ORB finished for today", "Entry window closed", "Daily loss stop"):
                    worker.disconnect()
                    retry = time.monotonic() + 10
                else:
                    retry = time.monotonic() + (0 if worker.feed else 3)
                    if status in ("Checking basket openings", "Loading prior sessions"):
                        retry = time.monotonic() + .55
            except Exception as exc:
                worker.disconnect()
                if isinstance(exc, brokers.Authentication):
                    status = "Authentication blocked"
                elif isinstance(exc, Blocked):
                    status = str(exc)
                else:
                    status = "Data or configuration unavailable"
                idle = status in ("Session closed", "No paper plan", "Plan awaits approval")
                failures = 0 if idle else min(6, failures + 1)
                retry = time.monotonic() + (5 if idle else 2 ** failures)
                if status != last:
                    LOG.warning("paused (%s)", type(exc).__name__)
        if last != status:
            LOG.info("%s", status)
            if last is not None or status not in ("Session closed", "No paper plan"):
                with ledger.db:
                    ledger.notify("PAPER " + status)
        if last != status or t - published >= 10:
            publish(ledger, status)
            published = t
        last = status
        time.sleep(.05 if worker.feed else 1)
