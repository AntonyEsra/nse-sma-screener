"""Historical ORB study. No configuration or order-book writes."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean

from screener import IST
from .engine import paise, parse_day, require
from .orb import FLAT, OPEN, breakout, execution, fee, minute, position, trigger

# Each case is hypothetical and appears only in the offline research process.
SCENARIOS = {"zero": (0, 0, 0), "low": (2, 1, 1), "base": (4, 1, 2), "stress": (8, 2, 4)}


def costs(case):
    f, h, s = SCENARIOS[case]
    return dict(fee_bps=f, fixed_fee_paise=0, half_spread_bps=h, slippage_bps=s)


def read_csv(path, symbol, *, with_volumes=False, retain_partial=False):
    sessions, volumes = defaultdict(dict), defaultdict(dict)
    bad, off = set(), 0
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if with_volumes and "symbol" not in row:
                require(symbol == "NSE:" + path.stem, "file name must match symbol")
            else:
                require(row["symbol"] == symbol, "symbol mismatch")
            timestamp = row.get("datetime", row.get("date") if with_volumes else None)
            require(timestamp is not None, "missing candle time")
            dt = datetime.fromisoformat(timestamp)
            dt = dt.astimezone(IST) if dt.tzinfo else dt.replace(tzinfo=IST)
            day, m = str(dt.date()), minute(dt)
            if not OPEN <= m < 930:
                off += 1
                continue
            try:
                o, h, l, close = (paise(float(row[k])) for k in ["open", "high", "low", "close"])
                v = float(row["volume"])
                require(math.isfinite(v) and v > 0 and l <= min(o, close) <= max(o, close) <= h,
                        "bad OHLCV")
                require(m % 5 == dt.second == dt.microsecond == 0 and m not in sessions[day], "bad time")
                sessions[day][m] = (o, h, l, close)
                volumes[day][m] = v
            except (ValueError, TypeError, OverflowError):
                bad.add(day)
    corrupt = bad.copy()
    for d, bars in sessions.items():
        if sorted(bars) != list(range(OPEN, 930, 5)):
            bad.add(d)
    clean = {d: sessions[d] for d in sorted(sessions) if d not in (corrupt if retain_partial else bad)}
    if with_volumes:
        return clean, sorted(bad), off, {d: volumes[d] for d in clean}
    return clean, sorted(bad), off


def trade(bars, c, *, target_pct=150, entry_delay=0):
    sig = breakout(bars)
    if not sig:
        return None
    require(entry_delay in (0, 5), "unsupported entry delay")
    start = sig["end"] + entry_delay
    side = sig["side"]
    pos = position(sig, bars[start][0], 1, c)
    entry = pos["entry"]
    require(target_pct in (10, 15, 25, 50, 75, 100, 150), "invalid research target")
    if target_pct != 150:
        # Research-only targets. Round the trigger outward to the next paise.
        offset = ((sig["hi"] - sig["lo"]) * target_pct + 99) // 100
        pos["target2"] = 2 * (entry + side * offset)
    reason, ambiguous = None, False
    for t in range(start, FLAT + 1, 5):
        o, h, low, close = bars[t]
        raw = o
        reason = trigger(pos, o, t)
        if reason:
            break
        worse, better = (low, h) if side == 1 else (h, low)
        stop = trigger(pos, worse, t) == "stop"
        target = trigger(pos, better, t) == "target"
        if stop:
            raw, reason, ambiguous = pos["stop"], "stop", target
            break
        if target:
            # Round the trigger to the next attainable paise in trade direction.
            raw, reason = (pos["target2"] + int(side > 0)) // 2, "target"
            break
    require(reason, "missing exit")
    exit_px = execution(raw, -side, c)
    charges = fee(entry, c) + fee(exit_px, c)
    pnl = (exit_px - entry) * side - charges
    return dict(direction="long" if side == 1 else "short", signal_close=sig["end"],
                entry_minute=start, entry_paise=entry, exit_bar=t, exit_paise=exit_px,
                stop=pos["stop"], target_paise=pos["target2"]/2, reason=reason,
                dual_touch=ambiguous, pnl_paise=pnl, fee_paise=charges, net_bps=pnl/entry*10000)


def summary(rows):
    running = peak = worst = 0
    for r in rows:
        running += r["pnl_paise"]
        peak = max(peak, running)
        worst = max(worst, peak - running)
    return dict(trades=len(rows), longs=sum(r["direction"] == "long" for r in rows),
                wins=sum(r["pnl_paise"] > 0 for r in rows),
                exits=dict(Counter(r["reason"] for r in rows)),
                dual_touch=sum(r["dual_touch"] for r in rows),
                net_rupees=running/100, closed_drawdown_rupees=worst/100,
                mean_net_bps=round(mean(r["net_bps"] for r in rows), 3) if rows else None)


def study(path, symbol, split):
    parse_day(split)
    days, excluded, outside = read_csv(path, symbol)
    require(days and min(days) < split <= max(days), "invalid split")
    result = dict(symbol=symbol, first=min(days), last=max(days), split=split, sessions=len(days),
                  excluded=excluded, outside_rows=outside, assumptions="one share per signal, no compounding",
                  scenarios={})
    full = {}
    for case in SCENARIOS:
        c = costs(case)
        trades = {d: trade(bars, c) for d, bars in days.items()}
        full[case] = trades
        metrics = dict(per_side=c)
        for label in ["before", "holdout"]:
            sample = [r for d, r in trades.items() if (d < split) == (label == "before")]
            metrics[label] = dict(days=len(sample), **summary([r for r in sample if r]))
        result["scenarios"][case] = metrics
    return result, full


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv", type=Path)
    p.add_argument("symbol")
    p.add_argument("split")
    args = p.parse_args()
    from .service import prepare, write
    prepare()
    report, trades = study(args.csv, args.symbol, args.split)
    write("orb-trades.json", trades)
    write("orb-report.json", report)
    print(json.dumps(report, indent=2))
