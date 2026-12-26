"""Fixed offline hypotheses and a resumable, market-history-only importer."""
import argparse
import calendar
import fcntl
import json
import re
import socket
import time
from collections import Counter
from datetime import date, datetime
from screener import IST
from statistics import median, mean
from urllib.parse import quote

from . import brokers, service
from .engine import Blocked, require
from .forward import RESEARCH
from .phase2 import load, opening, features, signals, replay, stats
from .upstox_data import END, retry, safe_folder, save_csv, validate_rows

# Historical EQ snapshot, same source revision as upstox_ids.py.
GROUPS = {
    "bank": "HDFCBANK ICICIBANK AXISBANK KOTAKBANK SBIN".split(),
    "it": "TCS INFY HCLTECH TECHM WIPRO".split(),
    "auto": "BAJAJ-AUTO MARUTI HEROMOTOCO EICHERMOT M&M".split(),
    "pharma": "SUNPHARMA DRREDDY DIVISLAB CIPLA LUPIN".split(),
    "metal": "TATASTEEL JSWSTEEL HINDALCO VEDL NMDC".split(),
    "energy": "RELIANCE BPCL IOC ONGC GAIL".split(),
}
ISIN = {
    "HDFCBANK": "INE040A01034",
    "ICICIBANK": "INE090A01021",
    "AXISBANK": "INE238A01034",
    "KOTAKBANK": "INE237A01036",  # NSE/CML/72216, effective 2026-01-14
    "SBIN": "INE062A01020",
    "TCS": "INE467B01029",
    "INFY": "INE009A01021",
    "HCLTECH": "INE860A01027",
    "TECHM": "INE669C01036",
    "WIPRO": "INE075A01022",
    "BAJAJ-AUTO": "INE917I01010",
    "MARUTI": "INE585B01010",
    "HEROMOTOCO": "INE158A01026",
    "EICHERMOT": "INE066A01021",
    "M&M": "INE101A01026",
    "SUNPHARMA": "INE044A01036",
    "DRREDDY": "INE089A01031",
    "DIVISLAB": "INE361B01024",
    "CIPLA": "INE059A01026",
    "LUPIN": "INE326A01037",
    "TATASTEEL": "INE081A01020",
    "JSWSTEEL": "INE019A01038",
    "HINDALCO": "INE038A01020",
    "VEDL": "INE205A01025",
    "NMDC": "INE584A01023",
    "RELIANCE": "INE002A01018",
    "BPCL": "INE029A01011",
    "IOC": "INE242A01010",
    "ONGC": "INE213A01029",
    "GAIL": "INE129A01019",
}
INDEX = "NSE_INDEX|Nifty 50"


def months():
    for y in range(2022, 2027):
        for m in range(1, 13):
            first = date(y, m, 1)
            yield str(first), min(END, str(first.replace(day=calendar.monthrange(y,m)[1])))


def clean_month(rows, start, end, audit):
    """Only isolate bad slots. Never guess a timestamp or reconstruct prices."""
    try:
        return validate_rows(rows,start,end)
    except Blocked:
        pass
    valid, ignored = {}, set()
    for row in rows:
        dt = datetime.fromisoformat(row[0])
        require(dt.tzinfo is not None, "missing time zone")
        dt = dt.astimezone(IST)
        require(start <= str(dt.date()) <= end, "out-of-window candle")
        if not 555 <= dt.hour*60+dt.minute < 930:
            continue
        slot = dt.replace(minute=dt.minute//5*5,second=0,microsecond=0).isoformat()
        if slot in ignored:
            continue
        try:
            bar = validate_rows([row],start,end)[0]
            if slot in valid:
                require(valid[slot]==bar, "conflicting duplicate")
                audit.append([slot,"identical duplicate removed"])
            valid[slot] = bar
        except Blocked as exc:
            ignored.add(slot)
            valid.pop(slot,None)
            audit.append([slot,str(exc)])
    require(len(ignored)*100 <= len(valid)+len(ignored), "excess invalid candles")
    return validate_rows(list(valid.values()),start,end)


def request_month(key,start,end,audit):
    require(key == INDEX or key in {"NSE_EQ|"+i for i in ISIN.values()}, "bad instrument")
    require(start <= end < str(service.now().date()), "incomplete dates")
    path = f"/v3/historical-candle/{quote(key,safe='')}/minutes/5/{end}/{start}"
    for attempt in range(3):
        try:
            data = brokers.request("api.upstox.com",path,service.secret("upstox"))
            break
        except Blocked as exc:
            if type(exc) is not Blocked or str(exc)!="API returned HTTP 429":
                raise
            if attempt==2:
                raise RateLimit() from None
            wait = (65,125)[attempt]
            print(f"Upstox rate limit. Waiting {wait} seconds.",flush=True)
            time.sleep(wait)
    require(data.get("status")=="success","history rejected")
    return clean_month(data["data"]["candles"],start,end,audit)


class RateLimit(RuntimeError):
    pass


def safe_reason(exc):
    if isinstance(exc, brokers.Authentication):
        return "authentication unavailable or rejected"
    if isinstance(exc,socket.gaierror):
        return "DNS lookup failed"
    if isinstance(exc,RateLimit):
        return "HTTP 429 after backoff"
    if type(exc) is Blocked and (re.fullmatch(r"API returned HTTP [0-9]{3}(?: UDAPI[0-9]{4,8})?",str(exc)) or
            str(exc) in {"missing time zone","out-of-window candle","invalid time or duplicate",
                         "invalid numeric data","bad OHLCV","no regular candles","excess invalid candles",
                         "history rejected","response too large","unsafe token permissions",
                         "missing or invalid token","incomplete dates","unexpected link","bad instrument"}):
        return str(exc)
    return type(exc).__name__


def month_batch(cache,symbol,key,start,end):
    name = f"{symbol}-{ISIN.get(symbol,'index')}-{start}-{end}.json"
    path = cache/name
    require(not path.is_symlink(), "unexpected link")
    if path.is_file():
        return validate_rows(json.loads(path.read_text()),start,end)
    time.sleep(.65)
    audit = []
    batch = retry(request_month,key,start,end,audit)
    if audit:
        service.write("phase3/quality-"+name,audit)
        print(symbol,start,"candle exceptions",len(audit),audit[0][1],flush=True)
    service.write(str(path.relative_to(service.HOME)),batch)
    return batch


def download(root):
    cache = safe_folder(root/"months")
    require(set(ISIN) == set(sum(GROUPS.values(), [])) and len(set(ISIN.values())) == 30,
            "instrument configuration")
    deferred = []
    for symbol in ["NIFTY", *ISIN]:
        key = INDEX if symbol == "NIFTY" else "NSE_EQ|"+ISIN[symbol]
        rows = []
        for start,end in months():
            try:
                batch = month_batch(cache,symbol,key,start,end)
            except Exception as exc:
                if (symbol != "NIFTY" and type(exc) is Blocked and
                        str(exc) in ("API returned HTTP 400 UDAPI100011", "no regular candles")):
                    print(f"Deferred {symbol} at {start} ({safe_reason(exc)}). Continuing other downloads.",flush=True)
                    deferred.append(symbol)
                    break
                print(f"Stopped at {symbol} {start} to {end} ({safe_reason(exc)})",flush=True)
                raise
            rows.extend(batch)
            if end[5:7] == "12":
                folder = safe_folder(root/end[:4])
                save_csv(folder/(symbol+".csv"),rows)
                print(symbol,end[:4],len(rows),"bars",flush=True)
                rows = []
    if deferred:
        print("Incomplete basket. No expanded study run. Check:", ", ".join(deferred),flush=True)
        raise Blocked("incomplete basket")


def picks(ready, market, groups):
    # Preserve the phase 2 winner-before-direction check for the reference.
    if abs(market)<30 or median(abs(x[0]) for x in ready.values())>=100:
        return {}
    candidates = {}
    control = {}
    for s,feat in ready.items():
        side = next((d for rule,d in signals(feat,market) if rule=="relative"),None)
        if side:
            candidates[s] = side
        ret,_,vwap,_,_,a = feat
        if market>0 and ret-market>=50 and a[-1][3]>vwap:
            control[s] = 1
    output = {}
    if candidates:
        best = min(candidates,key=lambda s:(-ready[s][1],s))
        if market*candidates[best]>0:
            output["both"] = (best,candidates[best])
            if market>0:
                output["long_veto"] = (best,1)
    if control:
        leader = min(control,key=lambda s:(-ready[s][0],s))
        output["price_only"] = (leader,1)
        if ready[leader][1]>=1.5:
            output["price_volume"] = (leader,1)
    if market>0:
        longs = [s for s in candidates if candidates[s]==1]
        if longs:
            s = min(longs,key=lambda k:(-ready[k][1],k))
            output["long_first"] = (s,1)
            if groups:
                peers = next(g for g in groups.values() if s in g)
                if median(ready[k][0] for k in peers if k!=s)>market:
                    output["sector"] = (s,1)
    return output


def evaluate(folder, symbols, year, groups=None, previous=None, index=None):
    audit = Counter()
    def read(s, is_index=False):
        prefix = load(previous/(s+".csv"),audit,is_index,str(year-1)+"-11-01") if previous else {}
        path = index if is_index and index else folder/(s+".csv")
        data = load(path,audit,is_index)
        require(data and all(d[:4]==str(year) for d in data),"year mismatch")
        return {**prefix,**data}
    bench = read("NIFTY",True)
    stocks = {s:read(s) for s in symbols}
    volumes = {s:{d:opening(b) for d,b in days.items()} for s,days in stocks.items()}
    dates = sorted(set(bench).union(*(set(x) for x in stocks.values())))
    rows = {k:[] for k in ("both","long_veto","long_first","price_only","price_volume")}
    if groups:
        rows["sector"] = []
    for i,d in enumerate(dates):
        if i<20 or d[:4]!=str(year):
            continue
        audit["dates"] += 1
        b = bench.get(d,{})
        if opening(b) is None:
            audit["missing_index"] += 1
            continue
        ready = {}
        for s,v in volumes.items():
            prior = [v.get(day) for day in dates[i-20:i]]
            if v.get(d) and all(prior):
                f = features(stocks[s][d],median(prior))
                if f[3]>f[4]:
                    ready[s] = f
        if len(ready)!=len(symbols):
            continue
        audit["complete"] += 1
        market = 10000*(b[580][3]/b[555][0]-1)
        for rule,(s,side) in picks(ready,market,groups).items():
            bars = stocks[s][d]
            rows[rule].append(dict(day=d,symbol=s,side=side,gross=replay(bars,side),
                                   late=replay(bars,side,5),rv=ready[s][1],market=market))
    return dict(audit=audit,rows=rows)


def summarize(rows):
    values = sorted(x["gross"]-14 for x in rows if x["gross"] is not None)
    return dict(net=stats(rows),double=stats(rows,cost=28),delay=stats(rows,"late"),
                drop_two=round(mean(values[:-2]),3) if len(values)>2 else None)


def report(label, studies):
    combined = {}
    print(label,"complete dates",[(y,r["audit"]["complete"]) for y,r in studies.items()])
    print("rule completed unknown win_pct net_bp PF doubled_bp delayed_bp without_best_two_bp")
    for k in next(iter(studies.values()))["rows"]:
        r = summarize([x for study in studies.values() for x in study["rows"][k]])
        combined[k] = r
        n = r["net"]
        print(k,n["n"],n["unresolved"],n["win_pct"],n["mean_bp"],n["pf"],
              r["double"]["mean_bp"],r["delay"]["mean_bp"],r["drop_two"])
    service.write("phase3-"+label+".json",dict(years=studies,combined=combined))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expanded",action="store_true")
    parser.add_argument("--download",action="store_true")
    args = parser.parse_args()
    service.prepare()
    if not (args.expanded or args.download):
        original = evaluate(service.HOME/"upstox-2026",RESEARCH,2026,
                            index=service.HOME/"phase2-nifty.csv")
        report("original",{2026:original})
        return
    root = safe_folder(service.HOME/"phase3")
    with (root/"research.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args.download:
            download(root)
        studies = {}
        for y in range(2022,2027):
            studies[y] = evaluate(root/str(y),ISIN,y,GROUPS,root/str(y-1) if y>2022 else None)
            report(str(y),{y:studies[y]})
        report("expanded",studies)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"Research stopped ({type(exc).__name__}). Check data access and cache. "
                         "Completed months retained. No orders sent.") from None
