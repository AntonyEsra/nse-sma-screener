"""Opt-in, one-position paper adapter for the frozen 2x five-minute reversal."""
import re
from datetime import datetime

from screener import IST
from . import brokers, volume
from .edge import ENTRY, choose, opening
from .engine import paise, require
from .orb import OPEN, minute

PROFILE = "gap_reversal_2x_v1"
DEADLINE = ENTRY + 5


def validate_names(c):
    names = c["symbols"]
    require(type(names) is dict and set(names) == set(c["instruments"]), "map each instrument to its NSE symbol")
    require(all(type(s) is str and re.fullmatch(r"[A-Z0-9&-]{1,28}", s) for s in names.values()),
            "invalid equity symbol")
    require(len(set(names.values())) == len(names), "duplicate NSE symbol")


def reference(key, days, rows):
    require(rows and all(r[1] == key for r in rows), "history instrument mismatch")
    hist = volume.reference(days, rows)
    closing = []
    for row in rows:
        dt = datetime.fromisoformat(row[0]).astimezone(IST)
        if str(dt.date()) == days[-1] and minute(dt) == 925:
            closing.append(paise(row[5]))
    require(len(closing) == 1, "missing last traded close")
    return closing[0], [h[OPEN] for h in hist]


def select(c, references, prefixes):
    keys = set(c["instruments"])
    require(set(references) == set(prefixes) == keys, "basket incomplete")
    choices = []
    for key in c["instruments"]:
        bars, volumes = prefixes[key]
        require(set(bars) == set(volumes) == {OPEN}, "need a single completed five-minute opener")
        previous, history = references[key]
        s = opening(c["symbols"][key], previous, bars[OPEN], volumes[OPEN], history)
        if s:
            choices.append(dict(**s, instrument=key, end=ENTRY))
    return choose(choices, "reversal")


def prepare_one(worker, c, days, token):
    """Fetch one instrument between heartbeats. Never wait for history on an exit."""
    if worker.reference is None:
        worker.reference = {}
    for key in c["instruments"]:
        if key not in worker.reference:
            rows = brokers.historical_five(c["broker"], key, token, days[0], days[-1])
            worker.reference[key] = reference(key, days, rows)
            return len(worker.reference) == len(c["instruments"])
    return True


def load_one(worker, c, day, token):
    for key in c["instruments"]:
        if key not in worker.prefixes:
            instrument_plan = dict(c, instruments=[key])
            worker.prefixes[key] = brokers.intraday(instrument_plan, token, day, ENTRY)
            return len(worker.prefixes) == len(c["instruments"])
    return True


def gate(worker, c, book, day, days, token, at, clock):
    """Return active instrument or a waiting state. An open position has priority."""
    if book["positions"]:
        require(book["day"] == day and len(book["positions"]) == 1, "missed time exit or invalid position")
        key = next(iter(book["positions"]))
        require(key in c["instruments"], "unrecognized held instrument")
        return key, None
    if book["day"] == day and (book["decided"] or book["locked"]):
        return None, "Daily loss stop" if book["locked"] else "Gap strategy finished for today"
    if minute(at) >= DEADLINE:
        return None, "Entry window closed"
    if not prepare_one(worker, c, days, token):
        return None, "Loading prior sessions"
    if minute(at) < ENTRY:
        return None, "Waiting for opening candle"
    if worker.bar_end is None:
        if not load_one(worker, c, day, token):
            return None, "Checking basket openings"
        worker.signals = select(c, worker.reference, worker.prefixes)
        worker.bar_end = ENTRY
        worker.ready_ms = int(clock().timestamp() * 1000)
    if not worker.signals:
        return None, "Gap strategy finished for today"
    return worker.signals["instrument"], None
