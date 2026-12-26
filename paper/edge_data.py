"""Optional, offline one-minute Parquet to five-minute OHLCV converter."""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path

from screener import IST
from .engine import require
from .orb import OPEN


def aggregate(rows):
    days = defaultdict(dict)
    bad = set()
    repeated = outside = 0
    for stamp, o, h, low, close, volume in rows:
        at = stamp.astimezone(IST) if stamp.tzinfo else stamp.replace(tzinfo=IST)
        day, m = at.date(), at.hour * 60 + at.minute
        if not OPEN <= m < 930:
            outside += 1
            continue
        bar = (o, h, low, close, volume)
        if (at.second or at.microsecond or not all(v is not None and math.isfinite(v) for v in bar)
                or not 0 < low <= min(o, close) <= max(o, close) <= h or volume < 0):
            bad.add(day)
            continue
        if m in days[day]:
            if days[day][m] == bar:
                repeated += 1
            else:
                bad.add(day)
        days[day][m] = bar
    output = []
    for day, group in sorted(days.items()):
        if day in bad:
            continue
        for m in range(OPEN, 930, 5):
            if not all(t in group for t in range(m, m+5)):
                continue
            block = [group[t] for t in range(m, m+5)]
            vol = sum(r[4] for r in block)
            if vol > 0:
                output.append((f"{day}T{m//60:02d}:{m%60:02d}:00+05:30",
                               block[0][0], max(r[1] for r in block), min(r[2] for r in block),
                               block[-1][3], vol))
    return output, dict(duplicates=repeated, outside=outside, rejected_dates=sorted(map(str, bad)),
                        bars=len(output))


def convert(path, folder):
    import pyarrow.parquet as pq
    columns = ["Date", "Open", "High", "Low", "Close", "Volume"]
    data = pq.read_table(path, columns=columns)
    bars, report = aggregate(zip(*(data[c].to_pylist() for c in columns)))
    require(bars, "no usable bars")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder/(path.stem + ".csv")).open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["date", "open", "high", "low", "close", "volume"])
        writer.writerows(bars)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps({p.stem:convert(p, args.output) for p in args.files}, indent=2))
