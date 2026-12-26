"""One cash-only virtual book. No broker order transport lives here."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import date, datetime, time
from decimal import Decimal, ROUND_HALF_UP

from screener import IST, calculate


class Blocked(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Blocked(reason)


def paise(value):
    require(type(value) in (int, float, Decimal) and 0 < value < 10**10, "invalid price")
    v = int((Decimal(str(value)) * 100).to_integral_value(rounding=ROUND_HALF_UP))
    require(v > 0, "sub-paise price")
    return v


def parse_day(s):
    day = date.fromisoformat(s)
    require(day.isoformat() == s, "invalid date")
    return day


FIELDS = set("""mode broker instruments sessions indicator fast slow enter exit sizing fill_rule daily_action
capital_paise per_position_paise max_positions stop_bps daily_loss_paise
fee_bps fixed_fee_paise slippage_bps max_age_seconds""".split())


def validate(c):
    if isinstance(c, dict) and c.get("strategy") in ("orb", "orb_volume_v1", "gap_reversal_2x_v1"):
        from .orb import validate_orb
        return validate_orb(c)
    require(type(c) is dict and set(c) == FIELDS, "missing or unsupported setting")
    require(c["mode"] == "paper", "paper only")
    require(c["broker"] in ("upstox", "indmoney"), "broker missing")
    require(c["indicator"] in ("SMA", "EMA"), "indicator missing")
    require((c["enter"], c["exit"]) in (("Bullish", "Bearish"), ("Bearish", "Bullish")),
            "explicit opposing crossover rules required")
    require(c["sizing"] == "whole_shares_fixed_cash", "sizing rule missing")
    require(c["fill_rule"] == "first_fresh_batch_after_daily_close", "fill rule missing")
    require(c["daily_action"] == "flatten_paper_and_lock", "daily action missing")
    for name in FIELDS - set("broker instruments sessions indicator mode enter exit sizing fill_rule daily_action".split()):
        v = c[name]
        zero_ok = name in ("fixed_fee_paise", "fee_bps", "slippage_bps")
        require(type(v) is int and (v >= 0 if zero_ok else v > 0) and v < 10**15,
                "invalid " + name)
    require(c["fast"] < c["slow"] <= 150, "invalid windows")
    require(max(c[k] for k in ("fee_bps", "slippage_bps", "stop_bps")) < 10000, "invalid bps")
    require(c["max_age_seconds"] <= 60, "quote freshness must be at most 60 seconds")
    require(max(c["per_position_paise"], c["daily_loss_paise"]) <= c["capital_paise"],
            "limit above capital")
    keys = c["instruments"]
    require(type(keys) is list and 0 < len(keys) <= 20 and len(set(keys)) == len(keys),
            "provide 1 to 20 distinct instruments")
    pattern = r"NSE_EQ\|IN[A-Z0-9]{10}" if c["broker"] == "upstox" else r"NSE_[1-9]\d{0,9}"
    require(all(re.fullmatch(pattern, key) for key in keys), "invalid instrument")
    days = c["sessions"]
    require(type(days) is list and len(days) >= c["slow"] + 2 and days == sorted(set(days)),
            "need ordered exchange sessions, including warmup")
    for day in days:
        parse_day(day)
    return c


def fingerprint(c):
    return hashlib.sha256(json.dumps(validate(c), sort_keys=True).encode()).hexdigest()


def signal(series, c):
    """Use only the latest completed crossover. Input is chronological."""
    f, s = c["fast"], c["slow"]
    require(len(series) >= s + 1, "history incomplete")
    if c["indicator"] == "SMA":
        recent = calculate(series, fast_window=f, slow_window=s)["recent"]
        return recent["kind"] if recent and recent["sessions_ago"] == 0 else None

    def ema(window):
        prices = [p for _, p in series]
        v = sum(prices[:window]) / window
        for price in prices[window:]:
            old = v
            v += 2 * (price - v) / (window + 1)
        return old, v

    a, b = ema(f)
    x, y = ema(s)
    if a <= x and b > y:
        return "Bullish"
    if a >= x and b < y:
        return "Bearish"
    return None


def initial():
    return dict(profile=None, cash=None, positions={}, baseline=None, day=None,
                locked=False, killed=False, decided=[], marks={}, stamps={}, realized=0, fees=0)


def equity(book):
    if book["cash"] is None:
        return None
    return book["cash"] + sum(pos["qty"] * pos.get("side", 1) * book["marks"][key]
                              for key, pos in book["positions"].items())


def ceil_bps(amount, rate):
    return (amount * rate + 9999) // 10000


def simulate(c, book, day, prices, signals, stamps, now_ms, *, allow_entries=True):
    """All money is integer paise. Caller owns the surrounding transaction."""
    require(not book["killed"], "emergency stop")
    digest = fingerprint(c)
    require(book["profile"] in (None, digest), "different plan requires separate ledger")
    keys = c["instruments"]
    require(day in c["sessions"] and (book["day"] or "") <= day, "session blocked")
    require(set(prices) == set(stamps) == set(signals) == set(keys), "partial batch")
    for key in keys:
        p, stamp = prices[key], stamps[key]
        require(type(p) is int and p > 0, "invalid mark")
        require(type(stamp) is int and 0 <= now_ms - stamp <= c["max_age_seconds"] * 1000,
                "stale or future quote")
        dt = datetime.fromtimestamp(stamp / 1000, IST)
        require(str(dt.date()) == day and time(9, 15) <= dt.time() < time(15, 30),
                "outside cash session")
        require(stamp >= book["stamps"].get(key, 0), "out of order")
        if stamp == book["stamps"].get(key):
            require(prices[key] == book["marks"][key], "conflicting duplicate")
        require(signals[key] in (None, "Bullish", "Bearish"), "unknown signal")
    if book["profile"] is None:
        book.update(profile=digest, cash=c["capital_paise"])
    if day != book["day"]:
        book.update(day=day, baseline=equity(book), locked=False, decided=[])
    book.update(marks=prices.copy(), stamps=stamps.copy())
    fills = []

    def breached():
        if book["baseline"] - equity(book) >= c["daily_loss_paise"]:
            book["locked"] = True
        return book["locked"]

    def fee(gross):
        return c["fixed_fee_paise"] + ceil_bps(gross, c["fee_bps"])

    def record(key, action, px, qty, charges, reason):
        book["fees"] += charges
        fills.append(dict(id=f"{day}/{key}/{action}", at=stamps[key], instrument=key,
                          side=action, qty=qty, price=px, fee=charges, reason=reason))

    def sell(key, reason):
        pos = book["positions"].pop(key)
        px = max(1, prices[key] - ceil_bps(prices[key], c["slippage_bps"]))
        gross = pos["qty"] * px
        net = gross - fee(gross)
        book["cash"] += net
        book["realized"] += net - pos["cost"]
        record(key, "SELL", px, pos["qty"], fee(gross), reason)
        if key not in book["decided"]:
            book["decided"].append(key)

    breached()
    for key, pos in list(book["positions"].items()):
        if breached():
            sell(key, "daily loss")
        elif prices[key] <= pos["stop"]:
            sell(key, "stop")
        elif signals[key] == c["exit"]:
            sell(key, "crossover")
    if not breached() and allow_entries:
        for key in keys:
            if key in book["decided"]:
                continue
            book["decided"].append(key)
            if (signals[key] != c["enter"] or key in book["positions"]
                    or len(book["positions"]) >= c["max_positions"]):
                continue
            px = prices[key] + ceil_bps(prices[key], c["slippage_bps"])
            budget = min(book["cash"], c["per_position_paise"])
            qty = ((budget - c["fixed_fee_paise"]) * 10000) // (px * (10000 + c["fee_bps"]))
            if qty <= 0:
                continue
            cost = qty * px + fee(qty * px)
            stop = ceil_bps(px, 10000 - c["stop_bps"])
            if stop >= prices[key] or book["baseline"] - equity(book) + cost - qty * prices[key] >= c["daily_loss_paise"]:
                continue
            book["cash"] -= cost
            book["positions"][key] = dict(qty=qty, cost=cost, stop=stop, entry=px)
            record(key, "BUY", px, qty, fee(qty * px), "crossover")
            if breached():
                break
    if breached():
        for key in list(book["positions"]):
            sell(key, "daily loss")
    return fills


class Ledger:
    def __init__(self, path, existing=False):
        self.db = sqlite3.connect(path, timeout=5)
        self.db.execute("PRAGMA synchronous=FULL")
        if existing:
            try:
                require(self.db.execute("PRAGMA quick_check").fetchone()[0] == "ok", "ledger corrupt")
                require(set(self.read()) == set(initial()), "ledger damaged")
                for name in ("fills", "alerts"):
                    self.db.execute(f"SELECT id FROM {name} LIMIT 1")
            except Exception:
                self.db.close()
                raise Blocked("Ledger integrity check failed") from None
            return
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS fills(id TEXT PRIMARY KEY, body TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY, message TEXT, sent INTEGER DEFAULT 0);
        """)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO state VALUES(1,?)", (json.dumps(initial()),))

    def read(self):
        return json.loads(self.db.execute("SELECT body FROM state WHERE id=1").fetchone()[0])

    def notify(self, message):
        self.db.execute("INSERT INTO alerts(message) VALUES(?)", (message,))

    def change(self, fn):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            book = self.read()
            fills = fn(book)
            for f in fills:
                self.db.execute("INSERT INTO fills VALUES(?,?)", (f["id"], json.dumps(f)))
                self.notify(f'PAPER {f["side"]} {f["instrument"]} x{f["qty"]} {f["reason"]}')
            self.db.execute("UPDATE state SET body=? WHERE id=1", (json.dumps(book),))
            return fills

    def halt(self, active=True):
        def change_flag(book):
            book["killed"] = active
            self.notify("PAPER emergency stop" if active else "PAPER stop cleared")
            return []
        self.change(change_flag)
