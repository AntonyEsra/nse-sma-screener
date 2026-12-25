"""Optional relative-volume confirmation for the first 15-minute range break."""
from datetime import datetime
from math import isfinite
from statistics import median

from screener import IST
from .engine import require
from .orb import OPEN, breakout, minute

PROFILE = "orb_volume_v1"
LOOKBACK = 20
SLOTS = tuple(range(OPEN, 930, 5))
OPENING = SLOTS[:3]


def quantity(v):
    require(type(v) in (int, float) and isfinite(v) and v > 0, "invalid or absent volume")
    return v


def opening(v):
    return sum(quantity(v[t]) for t in OPENING)


def reference(days, rows):
    """Validate historical broker rows against the exact operator calendar."""
    require(len(days) == LOOKBACK and days == sorted(set(days)), "volume calendar incomplete")
    hist = {d: {} for d in days}
    for iso, _, o, h, low, close, volume in rows:
        dt = datetime.fromisoformat(iso)
        require(dt.tzinfo is not None, "volume time missing offset")
        dt = dt.astimezone(IST)
        d, t = str(dt.date()), minute(dt)
        require(d in hist and t in SLOTS and not dt.second and not dt.microsecond,
                "unexpected historical volume time")
        require(t not in hist[d] and all(type(x) in (int,float) and isfinite(x) for x in (o,h,low,close))
                and 0 < low <= min(o,close) <= max(o,close) <= h, "invalid reference bar")
        hist[d][t] = quantity(volume)
    require(all(len(day) == len(SLOTS) for day in hist.values()), "incomplete volume history")
    return list(hist.values())


def features(bars, volumes, history):
    """Read only the first breakout and earlier bars, never later candles."""
    require(len(history) == LOOKBACK, "need 20 prior sessions")
    sig = breakout(bars)
    if not sig:
        return None
    slot = sig["end"] - 5
    require(all(slot in v and set(OPENING) <= v.keys() for v in [*history, volumes]),
            "missing matched volume")
    opening_ratio = opening(volumes) / median(opening(v) for v in history)
    breakout_ratio = quantity(volumes[slot]) / median(quantity(v[slot]) for v in history)
    aligned = (bars[565][3] - bars[555][0]) * sig["side"] > 0
    return dict(signal=sig, close=bars[slot][3], opening_ratio=opening_ratio, breakout_ratio=breakout_ratio,
                aligned=aligned)


def qualifies(features):
    return bool(features and features["opening_ratio"] >= 2 and features["breakout_ratio"] >= 1
                and features["aligned"])


def confirmed(bars, volumes, history):
    f = features(bars, volumes, history)
    return f["signal"] if qualifies(f) else None


def payoff_room(f):
    """Research only. Test the reward-to-risk cushion at the signal close."""
    sig, close = f["signal"], f["close"]
    stop = sig["lo"] if sig["side"] > 0 else sig["hi"]
    twice_edge = 3 * (sig["hi"] - sig["lo"]) - 2 * abs(close - stop)
    return 10000 * twice_edge >= 56 * close
