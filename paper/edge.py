"""Offline basket experiments. No worker configuration, credentials or order routing."""
import argparse
import csv
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median

from .engine import parse_day, require
from .orb import OPEN, FLAT, execution, fee
from .orb_test import SCENARIOS, costs, read_csv
from .volume_study import intervals, metrics

ENTRY = OPEN + 5
RULES = ("reversal", "no_floor", "high_volume", "impulse", "gap_only")


def opening(symbol, previous, candle, volume, prior):
    """Only the first completed candle and information available before today's open."""
    require(len(prior) == 20 and all(math.isfinite(v) and v > 0 for v in [*prior, volume]),
            "invalid volume history")
    o, h, low, close = candle
    require(previous > 0 and 0 < low <= min(o, close) <= max(o, close) <= h, "invalid opening prices")
    gap = o - previous
    body = close - o
    if not body or abs(gap) * 10 >= previous:
        return None
    return dict(symbol=symbol, side=1 if body > 0 else -1, stop=low if body > 0 else h,
                ratio=volume / median(prior), gap_bp=10000 * gap / previous,
                reversal=100 * abs(gap) > previous and gap * body < 0,
                impulse=100 * abs(body) >= o)


def choose(signals, rule):
    require(rule in RULES, "unknown study")
    floor = {"reversal": 2, "no_floor": 0, "high_volume": 4, "impulse": 4, "gap_only": 0}[rule]
    condition = "impulse" if rule == "impulse" else "reversal"
    valid = [s for s in signals if s and s[condition] and s["ratio"] >= floor]
    if rule == "gap_only":
        return min(valid, key=lambda s: (-abs(s["gap_bp"]), s["symbol"]), default=None)
    return min(valid, key=lambda s: (-s["ratio"], s["symbol"]), default=None)


def replay(signal, bars, case="base", delay=0):
    """Price stops at the first observable gap through them. No same-candle fills."""
    require(delay in (0, 5), "unsupported delay")
    require(signal["side"] in (-1, 1) and signal["stop"] > 0, "invalid reversal signal")
    c = costs(case)
    side, stop = signal["side"], signal["stop"]
    start = ENTRY + delay
    if start not in bars:
        return None
    entry = execution(bars[start][0], side, c)
    hole = False
    for minute in range(start, FLAT + 1, 5):
        if minute not in bars:
            hole = True
            continue
        o, high, low, _ = bars[minute]
        if minute == FLAT:
            price, reason = o, "time"
            break
        if (o - stop) * side <= 0:
            price, reason = o, "stop_open"
            break
        if (low <= stop if side == 1 else high >= stop):
            price, reason = stop, "stop"
            break
    else:
        return None
    out = execution(price, -side, c)
    pnl = side * (out - entry) - fee(entry, c) - fee(out, c)
    return dict(entry_paise=entry, exit_paise=out, entry_minute=start, exit_bar=minute, reason=reason,
                net_bps=pnl * 10000 / entry, pnl_paise=pnl, dual_touch=False, missing_path=hole)


def collect(paths):
    """Rank at 09:20. Do not drop an opening signal because bars later go missing."""
    files = {}
    signals = defaultdict(list)
    calendar, observed = set(), set()
    for path in sorted(paths):
        with path.open(encoding="utf-8-sig", newline="") as f:
            first = next(csv.DictReader(f), None)
        require(first is not None, "empty file")
        symbol = first.get("symbol", "NSE:" + path.stem)
        require(symbol and symbol not in files, "duplicate or missing symbol")
        bars, bad, off, vols = read_csv(path, symbol, with_volumes=True, retain_partial=True)
        invalid = set(bad)
        dates = sorted(set(bars) | invalid)
        require(len(bars) > 20 and len(set(bars) - invalid) >= 20, "insufficient history")
        observed.update(dates)
        files[symbol] = dict(first=dates[0], last=dates[-1], incomplete=len(invalid), outside_rows=off,
                             sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        prior = []
        for i, day in enumerate(dates):
            today = bars.get(day, {})
            if len(prior) >= 20:
                calendar.add(day)
                prev = bars.get(dates[i - 1], {})
                if OPEN in today and 925 in prev:
                    s = opening(symbol, prev[925][3], today[OPEN], vols[day][OPEN], prior[-20:])
                    if s:
                        signals[day].append(dict(**s, bars=today, prior_day=dates[i-1]))
            if day not in invalid:
                prior.append(vols[day][OPEN])
    # Avoid bridging a missing stock session that other securities observed.
    ordered = sorted(observed)
    previous = dict(zip(ordered[1:], ordered))
    for day in signals:
        signals[day] = [s for s in signals[day] if s["prior_day"] == previous.get(day)]
    return files, sorted(calendar), signals


def stats(rows, dates):
    out = metrics(rows, len(dates))
    if rows:
        peak = cumulative = drawdown = 0
        for row in rows:
            cumulative += row["net_bps"]
            peak = max(peak, cumulative)
            drawdown = max(drawdown, peak - cumulative)
        out.update(worst_bp=round(min(r["net_bps"] for r in rows), 2),
                   drawdown_bp=round(drawdown, 2), interrupted=sum(r["missing_path"] for r in rows))
    return out


def study(paths, split):
    parse_day(split)
    files, calendar, signals = collect(paths)
    log = []
    report = dict(files=files, periods={})
    for label, dates in [("early", [d for d in calendar if d < split]),
                         ("later", [d for d in calendar if d >= split])]:
        if not dates:
            continue
        period = dict(first=dates[0], last=dates[-1], sessions=len(dates), rules={})
        report["periods"][label] = period
        for rule in RULES:
            entries = []
            unresolved = []
            for day in dates:
                signal = choose(signals.get(day, []), rule)
                if signal is None:
                    continue
                for case in (*SCENARIOS, "delayed"):
                    row = (replay(signal, signal["bars"], "base", 5) if case == "delayed"
                           else replay(signal, signal["bars"], case))
                    if row is None:
                        unresolved.append([day, signal["symbol"], case])
                        continue
                    entries.append(dict(day=day, rule=rule, case=case,
                                        **{k:v for k,v in signal.items() if k != "bars"}, **row))
            log.extend(entries)
            detail = {case:stats([r for r in entries if r["case"] == case], dates)
                      for case in (*SCENARIOS, "delayed")}
            base = [r for r in entries if r["case"] == "base"]
            detail.update(unresolved=unresolved, block_95=intervals(dates, base),
                          uninterrupted=stats([r for r in base if not r["missing_path"]], dates))
            detail["years"] = {y:stats([r for r in base if r["day"][:4] == y],
                                       [d for d in dates if d[:4] == y]) for y in sorted({d[:4] for d in dates})}
            detail["stocks"] = {s:stats([r for r in base if r["symbol"] == s], dates) for s in files}
            detail["sides"] = {k:stats([r for r in base if r["side"] == side], dates)
                               for k,side in [("long",1),("short",-1)]}
            detail["trim_best_5"] = stats(sorted(sorted(base,key=lambda r:r["net_bps"])[:-5],
                                                 key=lambda r:r["day"]), dates)
            # Never replace missing fills with zero returns in the trade log.
            missed = sum(case == "base" for _, _, case in unresolved)
            detail["missing_base"] = missed
            count = len(base) + missed
            detail["missing_loss_500_bp"] = (
                round((sum(r["net_bps"] for r in base) - 500 * missed) / count, 3) if count else None)
            detail["exclude_one_stock"] = {
                symbol:stats([r for r in base if r["symbol"] != symbol], dates)["mean_bps"]
                for symbol in files}
            period["rules"][rule] = detail
    return report, log


def compare(discovery, replication, split, confirmation=None, recent=None,
            recent_split="2023-01-01", holdout=None):
    result = {"split": split, "recent_split": recent_split}
    rows = []
    seen = set()
    for name, files, start in (("discovery", discovery, split), ("replication", replication, split),
                               ("confirmation", confirmation, split), ("recent", recent, recent_split),
                               ("holdout", holdout, recent_split)):
        if files is None:
            continue
        require(files, "empty basket")
        group, trades = study(files, start)
        require(seen.isdisjoint(group["files"]), "overlapping stock baskets")
        seen.update(group["files"])
        result[name] = group
        rows.extend(dict(basket=name, **r) for r in trades)
    return result, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--discovery", type=Path, nargs="+", required=True)
    parser.add_argument("--replication", type=Path, nargs="+", required=True)
    parser.add_argument("--confirmation", type=Path, nargs="+")
    parser.add_argument("--recent", type=Path, nargs="+")
    parser.add_argument("--holdout", type=Path, nargs="+")
    parser.add_argument("--recent-split", default="2023-01-01")
    parser.add_argument("--split", required=True)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    result, trades = compare(args.discovery, args.replication, args.split, args.confirmation,
                              args.recent, args.recent_split, args.holdout)
    if args.save:
        from .service import prepare, write
        prepare()
        write("edge-trades.json", trades)
        write("edge-report.json", result)
    print(json.dumps(result, indent=2))
