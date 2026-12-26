"""Post-hoc comparison of the original ORB with a 09:20 stock selection step."""
import argparse
import json
from collections import Counter
from pathlib import Path

from .edge import choose, collect, stats
from .engine import parse_day
from .orb_test import costs, read_csv, trade
from .volume_study import intervals, metrics


def selected(signals, dates):
    outcomes = {"base": [], "stress": [], "delayed": []}
    skipped = Counter()
    for day in dates:
        pick = choose(signals.get(day, []), "reversal")
        if not pick:
            skipped["no_selection"] += 1
            continue
        if len(pick["bars"]) != 75:
            skipped["partial_selected"] += 1
            continue
        for scenario in outcomes:
            row = (trade(pick["bars"], costs("base"), entry_delay=5) if scenario == "delayed"
                   else trade(pick["bars"], costs(scenario)))
            if row is None:
                skipped["no_breakout"] += 1
                break
            outcomes[scenario].append(dict(day=day, symbol=pick["symbol"], missing_path=False, **row))
    base = outcomes["base"]
    return dict(base=stats(base, dates), stress=stats(outcomes["stress"], dates),
                delayed=stats(outcomes["delayed"], dates),
                trim_best_5=metrics(sorted(base, key=lambda r:r["net_bps"])[:-5], len(dates)),
                interval=intervals(dates, base), skipped=dict(skipped),
                exits=dict(Counter(r["reason"] for r in base)),
                years={year:metrics([r for r in base if r["day"][:4] == year],
                                    sum(d[:4] == year for d in dates))
                       for year in sorted({d[:4] for d in dates})})


def benchmark(paths, start):
    parse_day(start)
    _, calendar, signals = collect(paths)
    dates = [d for d in calendar if d >= start]
    return selected(signals, dates)


def unrestricted(paths, start):
    """Separate per-stock replays. This row can have multiple trades per date."""
    parse_day(start)
    rows = []
    sessions = 0
    for path in paths:
        bars, _, _, _ = read_csv(path, "NSE:" + path.stem, with_volumes=True)
        for d in bars:
            if d >= start:
                sessions += 1
                row = trade(bars[d], costs("base"))
                if row:
                    rows.append(row)
    return dict(base=metrics(rows, sessions), exits=dict(Counter(r["reason"] for r in rows)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--start", required=True)
    parser.add_argument("--save", action="store_true", help="Save an offline comparison panel")
    parser.add_argument("--unrestricted", action="store_true", help="Also replay every stock independently")
    args = parser.parse_args()
    out = {"screened": benchmark(args.files, args.start), "start":args.start, "stocks":len(args.files)}
    if args.unrestricted:
        out["unrestricted"] = unrestricted(args.files, args.start)
    if args.save:
        from .service import prepare, write
        prepare()
        write("benchmark-report.json", out)
    print(json.dumps(out, indent=2))
