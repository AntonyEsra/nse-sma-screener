"""Offline comparison of broker candles against the fixed 2026 public study."""
from statistics import median

from . import forward, service
from .engine import require
from .orb_test import read_csv
from .edge_benchmark import benchmark, unrestricted

SPLIT = "2026-09-25"


def compare_bars(broker_paths, public_root):
    """Compare exact same time slots. Never insert a value for a missing bar."""
    per_name = {}
    for path in broker_paths:
        ref = public_root / path.name
        if not ref.is_file():
            continue
        key = "NSE:" + path.stem
        a, _, _, av = read_csv(path, key, with_volumes=True, retain_partial=True)
        b, _, _, bv = read_csv(ref, key, with_volumes=True, retain_partial=True)
        count = closes = volume = starts = matching_open_volume = 0
        differences = []
        for day in sorted(a.keys() & b.keys()):
            if day >= SPLIT:
                continue
            for t in a[day].keys() & b[day].keys():
                count += 1
                closes += a[day][t][3] == b[day][t][3]
                volume += av[day][t] == bv[day][t]
                if t == 555:
                    starts += 1
                    matching_open_volume += av[day][t] == bv[day][t]
                    differences.append(abs(av[day][t]-bv[day][t]) * 100 / av[day][t])
        per_name[path.stem] = dict(bars=count, matching_close=closes, matching_volume=volume,
                                   openings=starts, matching_open_volume=matching_open_volume,
                                   median_opening_difference_pct=median(differences) if differences else None)
    fields = ("bars","matching_close","matching_volume","openings","matching_open_volume")
    return dict(stocks=per_name, totals={k:sum(v[k] for v in per_name.values()) for k in fields})


def print_period(title, study):
    print(title, flush=True)
    for label, stats in [("All required instruments", study["strict"]),
                         ("Available instruments only", study["relaxed"]["rules"]["reversal"]["base"])]:
        print(label, " | trades", stats["trades"], "| wins", stats["wins"],
              "| average net bp", stats["mean_bps"] if stats["trades"] else "unavailable", flush=True)


def review():
    service.prepare()
    record = service.read("upstox-check.json")
    require(record.get("state") == "download complete" and not record.get("error")
            and set(record["instruments"]) == set(forward.RESEARCH), "incomplete data download")
    folder = service.HOME / "upstox-2026"
    paths = [folder/(s+".csv") for s in forward.RESEARCH]
    require(all(f.is_file() and not f.is_symlink() for f in paths), "missing candle data")
    print("Checking coverage, dates and the fixed 2x rule. This may take a minute.", flush=True)
    public_root = service.ROOT.parent / "work" / "forward26"
    audit = compare_bars(paths, public_root)
    totals = audit["totals"]
    print("Comparable public bars", totals["bars"], "| exact volume matches", totals["matching_volume"],
          "| opening volume matches", totals["matching_open_volume"], "of", totals["openings"], flush=True)
    full, rows = forward.evaluate(paths, "2026-01-01")
    unseen, _ = forward.evaluate(paths, SPLIT)
    print_period("2026 including earlier research dates", full)
    print_period("Later dates from " + SPLIT, unseen)
    names = full["audit"]
    usable = [f for f in paths if names["NSE:"+f.stem]["usable"]]
    report = dict(source="Upstox historical candles", fetched=record["at"], comparison=audit,
                  full=full, unseen=unseen, screened_breakout=benchmark(usable, SPLIT),
                  independent_breakouts=unrestricted(paths, SPLIT))
    service.write("upstox-trades.json", rows)
    service.write("upstox-report.json", report)
    print("Review complete. Private report saved in .paper/upstox-report.json.", flush=True)
    return report


if __name__ == "__main__":
    review()
