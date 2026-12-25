"""Offline verification. Never touches the service ledger."""
import json
from pathlib import Path
from screener import calculate
from .engine import initial, validate, simulate, signal, equity, require, parse_day, paise
from .brokers import millis


def decisions(c, days, bars):
    require(len(days) > c["slow"], "indicator warmup incomplete")
    return {k: signal([(d, bars[k][d][3] / 100) for d in days], c) for k in c["instruments"]}


def replay(c, bars):
    validate(c)
    days = c["sessions"]
    keys = c["instruments"]
    require(set(bars) == set(keys), "instrument mismatch")
    for k in keys:
        require(sorted(bars[k]) == days, "missing or unexpected bar")
        for o, h, low, close in bars[k].values():
            require(all(type(v) is int for v in (o, h, low, close))
                    and 0 < low <= min(o, close) <= max(o, close) <= h, "invalid OHLC paise")
    book, fills, curve = initial(), [], []
    peak = c["capital_paise"]
    drawdown = 0
    for i in range(c["slow"] + 1, len(days)):
        day = days[i]
        signals = decisions(c, days[:i], bars)
        # Three synthetic observation times, not observed intraday timestamps.
        for minute, index in [(555, 0), (720, 2), (929, 3)]:
            now = millis(day) + minute * 60000
            prices = {k: bars[k][day][index] for k in keys}
            fills.extend(simulate(c, book, day, prices, signals, dict.fromkeys(keys, now),
                                  now, allow_entries=index == 0))
            value = equity(book)
            peak = max(peak, value)
            drawdown = max(drawdown, peak - value)
        curve.append([day, value])
    return dict(model="next open / simultaneous daily lows / close; time labels simulated",
                fills=fills, equity_curve=curve, end_positions=book["positions"],
                pnl_paise=equity(book) - c["capital_paise"], fees_paise=book["fees"],
                max_drawdown_paise=drawdown)


def audit(directory):
    """Read local NSE close caches only. Count signals without assigning trades."""
    dates, data = [], []
    for path in sorted(Path(directory).glob("????-??-??.json")):
        day = parse_day(path.stem)
        prices = json.loads(path.read_text())
        if "symbols" in prices:
            continue
        dates.append(day)
        data.append(prices)
    require(len(dates) >= 31, "insufficient local history")
    symbols = set.union(*(set(rows) for rows in data))
    counts = [[str(day), 0, 0] for day in dates[30:]]
    samples = {"Bullish": [], "Bearish": []}
    used = 0
    for key in sorted(symbols):
        rows = [r.get(key) for r in data]
        if None in rows:
            continue
        if isinstance(rows[0], list):
            if len({r[5] for r in rows}) != 1 or not rows[0][5]:
                continue
            rows = [r[2] for r in rows]
        values = [paise(v) / 100 for v in rows]
        used += 1
        series = list(zip(dates, values))
        for i in range(30, len(dates)):
            last = calculate(series[:i + 1])["recent"]
            if not last or last["sessions_ago"]:
                continue
            kind = last["kind"]
            counts[i - 30][1 if kind == "Bullish" else 2] += 1
            if i + 2 < len(dates):
                samples[kind].append((values[i + 2] / values[i + 1] - 1) * 10000)
    require(used, "no complete instruments")
    return dict(start=str(dates[0]), end=str(dates[-1]), sessions=len(dates),
                complete=used, excluded=len(symbols) - used, counts=counts,
                observations={k: dict(n=len(v), mean_price_change_bps=round(sum(v) / len(v), 4)
                                      if v else None) for k, v in samples.items()},
                description="Descriptive raw close t+1 to t+2 after 6/30 crossover. No orders or P&L.")
