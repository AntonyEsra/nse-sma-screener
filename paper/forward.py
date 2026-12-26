"""Unchanged reversal rules on a fresh period. Never enables the worker."""
import argparse
import csv
import io
import json
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .edge import study
from .edge_data import aggregate
from .engine import parse_day, require
from .orb_test import read_csv
from .volume_study import intervals, metrics

# These research symbols are not a trading watchlist or execution settings.
RESEARCH = ("AADHARHFC ACI BHARTIHEXA BIKAJI CELLO CONCORDBIO DOMS EMCURE FIVESTAR "
            "GODIGIT HONASA INOXINDIA IREDA JIOFIN JSWINFRA KFINTECH MANKIND MEDANTA "
            "NETWEB RRKABEL SBFC TATATECH").split()


def archive(path):
    """Read one daily archive in memory. Never extract files or run downloaded code."""
    require(re.fullmatch(r"[0-9]{8}", path.stem), "expected DDMMYYYY.zip")
    day = datetime.strptime(path.stem, "%d%m%Y")
    data = defaultdict(list)
    with zipfile.ZipFile(path) as z:
        members = z.infolist()
        require(len(members) == 1 and members[0].filename.lower().endswith(".csv")
                and members[0].file_size <= 75_000_000, "unexpected archive")
        with z.open(members[0]) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            require(next(reader)[:8] == "Ticker Date Time Open High Low Close Volume".split(),
                    "unknown columns")
            watch = {name+".NSE":name for name in RESEARCH}
            for row in reader:
                if not row or row[0] not in watch:
                    continue
                require(row[1] == day.strftime("%d/%m/%Y") and row[2].endswith(":59"),
                        "unexpected session or timestamp")
                stamp = datetime.strptime(row[1]+" "+row[2], "%d/%m/%Y %H:%M:%S").replace(second=0)
                data[watch[row[0]]].append((stamp, *map(float, row[3:8])))
    for symbol, rows in data.items():
        five, audit = aggregate(rows)
        require(not audit["duplicates"] and not audit["rejected_dates"], "bad minute candles")
        for bar in five:
            yield symbol, bar


def convert(paths, output):
    require(len({p.stem for p in paths}) == len(paths), "duplicate session file")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    files = []
    try:
        writers = {}
        for key in RESEARCH:
            f = (output/(key+".csv")).open("x", newline="")
            files.append(f)
            writers[key] = csv.writer(f)
            writers[key].writerow(["date","open","high","low","close","volume"])
        for path in sorted(paths, key=lambda p:datetime.strptime(p.stem, "%d%m%Y")):
            for key, bar in archive(path):
                writers[key].writerow(bar)
    finally:
        for f in files:
            f.close()


def quality(paths):
    dates, audit, opens, complete, usable = set(), {}, {}, {}, []
    for p in sorted(paths):
        with p.open(encoding="utf-8-sig", newline="") as f:
            row = next(csv.DictReader(f), None)
        symbol = row.get("symbol", "NSE:"+p.stem) if row else "NSE:"+p.stem
        require(symbol and symbol not in audit, "duplicate instrument")
        bars, invalid, _, _ = read_csv(p, symbol, with_volumes=True, retain_partial=True)
        dates.update(bars)
        dates.update(invalid)
        complete[symbol] = set(bars) - set(invalid)
        opens[symbol] = {d for d,b in bars.items() if 555 in b}
        ready = len(complete[symbol]) >= 20 and len(bars) > 20
        if ready:
            usable.append(p)
        audit[symbol] = dict(complete=len(complete[symbol]), openings=len(opens[symbol]),
                             partial_or_invalid=len(invalid), usable=ready)
    days = sorted(dates)
    coverage = {}
    for i,day in enumerate(days):
        if i < 20:
            continue
        eligible = [s for s in audit if day in opens[s] and set(days[i-20:i]) <= complete[s]]
        coverage[day] = len(eligible)
    return audit, coverage, usable


def evaluate(paths, start):
    parse_day(start)
    audit, coverage, usable = quality(paths)
    require(usable, "no instrument has enough history")
    coverage = {d:n for d,n in coverage.items() if d >= start}
    require(coverage, "no test dates after warmup")
    full_dates = sorted(d for d,n in coverage.items() if n == len(audit))
    all_data, rows = study(usable, start)
    require("later" in all_data["periods"], "no evaluation period")
    result = all_data["periods"]["later"]
    selected = [r for r in rows if r["rule"] == "reversal" and r["day"] in full_dates]
    strict = [r for r in selected if r["case"] == "base"]
    failures = [d for d,_,case in result["rules"]["reversal"]["unresolved"]
                if d in full_dates and case == "base"]
    report = dict(start=start, audit=audit, complete_basket_dates=len(full_dates),
                  eligible_symbols=coverage, strict=metrics(strict, len(full_dates)),
                  strict_stress=metrics([r for r in selected if r["case"] == "stress"], len(full_dates)),
                  strict_delayed=metrics([r for r in selected if r["case"] == "delayed"], len(full_dates)),
                  strict_interval=intervals(full_dates, strict), strict_incomplete_exits=failures,
                  relaxed=result, fingerprints=all_data["files"])
    return report, [r for r in rows if r["day"] >= start]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--start", required=True)
    parser.add_argument("--convert-to", type=Path, help="New private directory for daily zip conversion")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    source = args.files
    if args.convert_to:
        convert(source, args.convert_to)
        source = list(args.convert_to.glob("*.csv"))
    report, rows = evaluate(source, args.start)
    if args.save:
        from .service import prepare, write
        prepare()
        write("forward-trades.json", rows)
        write("forward-report.json", report)
    print(json.dumps(report, indent=2))
