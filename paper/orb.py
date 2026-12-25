"""Opening range candidate. Local records only. Exchange time is Asia/Kolkata."""
import re
from datetime import datetime, time

from screener import IST
from .engine import ceil_bps, equity, fingerprint, parse_day, require

OPEN = 9 * 60 + 15
CUTOFF = 11 * 60
FLAT = 15 * 60 + 15
FIELDS = set("""mode strategy broker instruments sessions capital_paise per_position_paise
max_shares daily_loss_paise fee_bps fixed_fee_paise half_spread_bps slippage_bps max_age_seconds""".split())


def validate_orb(c):
    from .volume import LOOKBACK, PROFILE
    require(set(c) == FIELDS and c["mode"] == "paper" and c["strategy"] in ("orb", PROFILE),
            "invalid ORB fields")
    require(c["broker"] in ("upstox", "indmoney"), "broker missing")
    pattern = r"NSE_EQ\|IN[A-Z0-9]{10}" if c["broker"] == "upstox" else r"NSE_[1-9]\d{0,9}"
    keys = c["instruments"]
    require(isinstance(keys, list) and len(keys) == 1 and re.fullmatch(pattern, keys[0]),
            "one verified cash equity required")
    dates = c["sessions"]
    require(type(dates) is list and dates and sorted(set(dates)) == dates, "session dates missing")
    if c["strategy"] == PROFILE:
        require(len(dates) > LOOKBACK, "include 20 prior regular sessions")
    for d in dates:
        parse_day(d)
    for field in FIELDS - {"mode", "strategy", "broker", "instruments", "sessions"}:
        v = c[field]
        minimum = 0 if field.endswith("_bps") or field == "fixed_fee_paise" else 1
        require(type(v) is int and minimum <= v < 10**15, "unset or invalid " + field)
    require(c["max_age_seconds"] <= 60 and max(c["per_position_paise"], c["daily_loss_paise"])
            <= c["capital_paise"], "invalid limits")
    require(c["half_spread_bps"] + c["slippage_bps"] < 10000 and c["fee_bps"] < 10000, "invalid costs")
    return c


def minute(dt):
    return dt.hour * 60 + dt.minute


def breakout(bars):
    """Ordered complete five-minute OHLC bars indexed by start minute."""
    if len(bars) < 4:
        return None
    require(all(t in bars for t in (555, 560, 565)), "missing opening range")
    hi = max(bars[t][1] for t in (555, 560, 565))
    lo = min(bars[t][2] for t in (555, 560, 565))
    if hi == lo:
        return None
    for t in range(570, min(max(bars) + 1, CUTOFF - 5), 5):
        require(t in bars, "incomplete signal history")
        close = bars[t][3]
        if close > hi or close < lo:
            return dict(side=1 if close > hi else -1, end=t + 5, hi=hi, lo=lo)
    return None


def execution(px, side, costs):
    return max(1, px + side * ceil_bps(px, costs["slippage_bps"] + costs["half_spread_bps"]))


def fee(gross, c):
    return ceil_bps(gross, c["fee_bps"]) + c["fixed_fee_paise"]


def position(sig, raw, qty, c):
    side = sig["side"]
    entry = execution(raw, side, c)
    stop = sig["lo"] if side == 1 else sig["hi"]
    # Twice the target preserves an exact 1.5 multiple even for half paise.
    target2 = 2 * entry + side * 3 * (sig["hi"] - sig["lo"])
    return dict(side=side, qty=qty, entry=entry, stop=stop, target2=target2,
                cost=side * qty * entry + fee(qty * entry, c))


def trigger(pos, price, minute_of_day):
    if minute_of_day >= FLAT:
        return "time"
    if pos["side"] * (price - pos["stop"]) <= 0:
        return "stop"
    if pos["side"] * (2 * price - pos["target2"]) >= 0:
        return "target"
    return None


def paper_tick(c, b, day, price, stamp, now, sig):
    require(not b["killed"], "Emergency stop")
    digest = fingerprint(c)
    require(b["profile"] in (None, digest), "different plan requires separate ledger")
    key = c["instruments"][0]
    require(day in c["sessions"] and day >= (b["day"] or ""), "session blocked")
    require(type(price) is int and price > 0 and type(stamp) is int, "invalid tick")
    require(0 <= int(now.timestamp()*1000) - stamp <= c["max_age_seconds"]*1000, "stale or future quote")
    dt = datetime.fromtimestamp(stamp / 1000, IST)
    require(str(now.date()) == str(dt.date()) == day and OPEN <= minute(dt) <= minute(now) < 930,
            "outside session")
    previous = b["stamps"].get(key, 0)
    require(stamp > previous or (stamp == previous and b["marks"][key] == price), "old/conflicting tick")
    if not b["profile"]:
        b.update(profile=digest, cash=c["capital_paise"])
    if day != b["day"]:
        require(not b["positions"], "missed time exit; review required")
        b.update(day=day, decided=[], locked=False, baseline=b["cash"])
    b["marks"][key], b["stamps"][key] = price, stamp
    if b["locked"]:
        return []
    pos = b["positions"].get(key)
    side = None
    if pos:
        why = trigger(pos, price, minute(dt))
        if b["baseline"] - equity(b) >= c["daily_loss_paise"]:
            why = "daily loss"
        if not why:
            return []
        side, qty = -pos["side"], pos["qty"]
        px = execution(price, side, c)
        charge = fee(px * qty, c)
        b["cash"] -= side * qty * px + charge
        b["realized"] += b["cash"] - b["baseline"]
        b["positions"].clear()
        b["locked"] = b["baseline"] - b["cash"] >= c["daily_loss_paise"] or why == "daily loss"
    elif sig and not b["decided"]:
        # Never reconstruct a missed live fill from an old breakout.
        if minute(dt) < sig["end"]:
            return []
        b["decided"] = [key]
        if minute(now) >= min(CUTOFF, sig["end"] + 5):
            return []
        side = sig["side"]
        px = execution(price, side, c)
        budget = min(b["cash"], c["per_position_paise"])
        qty = min(c["max_shares"], (budget - c["fixed_fee_paise"]) * 10000 // (px * (10000 + c["fee_bps"])))
        if qty <= 0:
            return []
        pos = position(sig, price, qty, c)
        charge = fee(px * qty, c)
        if (charge + qty * abs(price - px) >= c["daily_loss_paise"]
                or trigger(pos, price, minute(dt))):
            return []
        why = "opening range"
        b["positions"][key] = pos
        b["cash"] -= pos["cost"]
    else:
        return []
    b["fees"] += charge
    action = "BUY" if side == 1 else "SELL"
    return [dict(id=f"{day}/{key}/{action}", at=stamp, instrument=key, side=action,
                 qty=qty, price=px, fee=charge, reason=why)]
