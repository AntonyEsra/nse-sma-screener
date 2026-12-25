"""Chronological ORB comparisons across individual stocks, never a routed portfolio."""
import argparse
import csv
import hashlib
import json
import random
from pathlib import Path
from statistics import mean

from .engine import parse_day, require
from .orb_test import SCENARIOS, costs, read_csv, trade
from .volume import LOOKBACK, features, qualifies, payoff_room

RULES = ("original", "breakout_volume", "volume_only", "volume_trend", "small_target", "wide_small", "payoff_room", "micro_target")


def eligibility(f, opening_price):
    if not f:
        return ()
    out = ["original"]
    if f["breakout_ratio"] >= 1.5:
        out.append("breakout_volume")
    if f["opening_ratio"] >= 2 and f["breakout_ratio"] >= 1:
        out.append("volume_only")
    if qualifies(f):
        out.extend(("volume_trend", "small_target"))
        sig = f["signal"]
        if 1000 * (sig["hi"] - sig["lo"]) >= 15 * opening_price:
            out.extend(("wide_small", "micro_target"))
        if payoff_room(f):
            out.append("payoff_room")
    return out


def metrics(rows, opportunities):
    n = len(rows)
    wins = [r["net_bps"] for r in rows if r["pnl_paise"] > 0]
    losses = [-r["net_bps"] for r in rows if r["pnl_paise"] < 0]
    avg = lambda v: round(mean(v), 3) if v else None
    return dict(trades=n, wins=len(wins), sessions=opportunities,
                win_pct=round(100*len(wins)/n, 2) if n else None,
                mean_bps=avg([r["net_bps"] for r in rows]),
                bps_per_session=round(sum(r["net_bps"] for r in rows)/opportunities, 3) if opportunities else None,
                avg_win_bps=avg(wins), avg_loss_bps=avg(losses),
                profit_factor=round(sum(wins)/sum(losses), 3) if losses else None,
                dual_touch=sum(r["dual_touch"] for r in rows))


def intervals(calendar, trades):
    """Moving blocks of dates keep contemporaneous stocks together."""
    tally = {d:[0,0,0.] for d in sorted(calendar)}
    for row in trades:
        bucket = tally[row["day"]]
        bucket[0] += 1
        bucket[1] += row["pnl_paise"] > 0
        bucket[2] += row["net_bps"]
    n = len(tally)
    if n < 20 or len(trades) < 10:
        return None
    rng = random.Random(4201)
    dates = list(tally.values())
    win, net = [], []
    for _ in range(1000):
        sample = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(dates[j % n] for j in range(start, start+10))
        count, positive, pnl = map(sum, zip(*sample[:n]))
        if count:
            win.append(positive/count*100)
            net.append(pnl/count)
    def bounds(seq):
        seq = sorted(seq)
        return [round(seq[int((len(seq)-1)*p)], 2) for p in (.025, .975)]
    return dict(win_pct=bounds(win), mean_bps=bounds(net))


def evaluate(paths, split, omit=None, until=None):
    parse_day(split)
    if omit:
        require(parse_day(omit[0]) <= parse_day(omit[1]), "invalid exclusion period")
    if until:
        parse_day(until)
    all_rows, audit = [], {}
    eligible = {"earlier":[], "test":[]}
    for path in sorted(paths):
        with path.open(encoding="utf-8-sig", newline="") as f:
            first = next(csv.DictReader(f), None)
            require(first is not None, "empty OHLCV file")
            symbol = first.get("symbol", "NSE:" + path.stem)
        require(symbol and symbol not in audit, "duplicate symbol")
        bars, rejected, outside, vols = read_csv(path, symbol, with_volumes=True)
        days = [d for d in bars if not until or d <= until]
        require(len(days) > LOOKBACK, "insufficient history")
        audit[symbol] = dict(first=days[0], last=days[-1], complete=len(days), rejected=len(rejected),
                             outside_rows=outside, file_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        for i, d in enumerate(days):
            if i < LOOKBACK or (omit and omit[0] <= d <= omit[1]):
                continue
            part = "test" if d >= split else "earlier"
            eligible[part].append((d, symbol))
            f = features(bars[d], vols[d], [vols[x] for x in days[i-LOOKBACK:i]])
            if not f:
                continue
            rules = eligibility(f, bars[d][555][0])
            for case in SCENARIOS:
                original = trade(bars[d], costs(case))
                for rule in rules:
                    target = {"small_target":25, "wide_small":15, "micro_target":10}.get(rule)
                    row = trade(bars[d], costs(case), target_pct=target) if target else original
                    all_rows.append(dict(day=d, symbol=symbol, part=part, method=rule, cost=case,
                                         open_rvol=round(f["opening_ratio"],5),
                                         break_rvol=round(f["breakout_ratio"],5), **row))

    report = dict(files=audit, split=split, excluded_dates=omit, study={})
    for part, dates in eligible.items():
        selected = [row for row in all_rows if row["part"] == part]
        calendar = {d for d, _ in dates}
        stats = dict(sessions=len(dates), dates=len(calendar), methods={})
        report["study"][part] = stats
        for rule in RULES:
            candidates = [r for r in selected if r["method"] == rule]
            base = [r for r in candidates if r["cost"] == "base"]
            detail = {case:metrics([r for r in candidates if r["cost"] == case],len(dates)) for case in SCENARIOS}
            detail["stocks"] = {s:metrics([r for r in base if r["symbol"] == s],
                                         sum(k == s for _, k in dates)) for s in sorted(audit)}
            detail["years"] = {y:metrics([r for r in base if r["day"][:4] == y],
                                        sum(d[:4] == y for d, _ in dates)) for y in sorted({d[:4] for d in calendar})}
            if part == "test" and rule in ("original","volume_trend","small_target","wide_small","payoff_room","micro_target"):
                detail["block_95"] = intervals(calendar, base)
            stats["methods"][rule] = detail
    return report, all_rows


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("files", type=Path, nargs="+")
    p.add_argument("--split", required=True)
    p.add_argument("--omit", nargs=2, metavar=("FIRST", "LAST"))
    p.add_argument("--until")
    p.add_argument("--save", action="store_true", help="Replace only the local research panel and trade log")
    a = p.parse_args()
    report, rows = evaluate(a.files, a.split, a.omit, a.until)
    if a.save:
        from .service import prepare, write
        prepare()
        write("volume-trades.json", rows)
        write("volume-report.json", report)
    print(json.dumps(report, indent=2))
