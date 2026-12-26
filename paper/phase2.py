"""Offline, fixed 09:45 research screen. No worker or execution integration."""
import argparse
import csv
import math
from collections import Counter, defaultdict
from datetime import datetime
from statistics import median, mean

from screener import IST
from . import brokers, service
from .engine import require
from .forward import RESEARCH
from .upstox_data import validate_rows, windows, retry, save_csv

RULES = ("vwap", "breakout", "failed", "relative", "pullback")
OPEN = tuple(range(555, 585, 5))


def index_download():
    rows = []
    for start, end in windows():
        path = f"/v3/historical-candle/NSE_INDEX%7CNifty%2050/minutes/5/{end}/{start}"
        data = retry(brokers.request, "api.upstox.com", path, service.secret("upstox"))
        rows.extend(validate_rows(data["data"]["candles"], start, end))
    save_csv(service.HOME / "phase2-nifty.csv", rows)


def load(path, audit, index=False, since=""):
    days = defaultdict(dict)
    with path.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("datetime") or r["date"])[:10] < since:
                continue
            require(r.get("symbol", "NSE:"+path.stem) == "NSE:"+path.stem, "identity")
            t = datetime.fromisoformat(r.get("datetime") or r["date"])
            require(t.tzinfo is not None, "timezone")
            t = t.astimezone(IST)
            day, m = str(t.date()), t.hour*60+t.minute
            if not 555 <= m < 930:
                continue
            bars = days[day]
            if m % 5 or t.second or t.microsecond or m in bars:
                audit["bad_time"] += 1
                bars[m] = None
                continue
            o,h,l,c,v = (float(r[k]) for k in ("open","high","low","close","volume"))
            if not (all(map(math.isfinite,(o,h,l,c,v))) and 0 < l <= min(o,c) <= max(o,c) <= h and v >= 0):
                audit["invalid"] += 1
                bars[m] = None
                continue
            if not index and not v:
                audit["zero"] += 1
                if m == 915:
                    audit["zero_exit_"+path.stem] += 1
                bars[m] = None
            else:
                bars[m] = (o,h,l,c,v)
    return days


def opening(bars):
    if all(bars.get(t) for t in OPEN):
        return sum(bars[t][4] for t in OPEN)


def features(bars, ref):
    a = [bars[t] for t in OPEN]
    total = sum(x[4] for x in a)
    vwap = sum(sum(x[1:4])/3*x[4] for x in a)/total
    o, p = a[0][0], a[-1][3]
    hi, lo = max(x[1] for x in a[:3]), min(x[2] for x in a[:3])
    return (p/o-1)*10000, total/ref, vwap, hi, lo, a


def signals(feat, market):
    ret, rv, vwap, hi, lo, a = feat
    p, v = a[-1][3:]
    for s in (1,-1):
        edge = hi if s == 1 else lo
        if s*(vwap/p-1) >= .005 and v < a[-2][4] < a[-3][4]:
            yield "vwap", s
        if rv >= 1.5 and s*(p-edge)>0 and s*(a[-2][3]-edge)<=0:
            yield "breakout", s
        if rv >= 1.5 and lo < p < hi and any(s*(x[3]-(lo if s==1 else hi))<0 for x in a[3:5]):
            yield "failed", s
        if rv >= 1.5 and s*ret > 0 and s*(ret-market) >= 50 and s*(p-vwap)>0:
            yield "relative", s
        if (s*(a[3][3]/a[0][0]-1) >= .005 and s*(a[4][3]-a[3][3])<0
                and a[4][4]<a[3][4] and v>a[4][4] and s*(p-a[3][3])>0):
            yield "pullback", s


def replay(bars, side, delay=0):
    entry = 585+delay
    if not bars.get(entry):
        return None
    price = bars[entry][0]
    width = max(bars[t][1] for t in OPEN[:3])-min(bars[t][2] for t in OPEN[:3])
    stop = min(bars[t][2] for t in OPEN[:3]) if side==1 else max(bars[t][1] for t in OPEN[:3])
    target = price+side*1.5*width
    for t in range(entry,916,5):
        if not bars.get(t):
            return None
        o,h,l,_,_ = bars[t]
        if t == 915 or side*(o-stop)<=0:
            exit_price = o
        elif side*(o-target)>=0:
            exit_price = target
        elif (l <= stop if side==1 else h >= stop):
            exit_price = stop
        elif (h >= target if side==1 else l <= target):
            exit_price = target
        else:
            continue
        return 10000*side*(exit_price/price-1)


def stats(rows, field="gross", cost=14):
    values = [r[field]-cost for r in rows if r[field] is not None]
    losses = -sum(min(x,0) for x in values)
    return dict(n=len(values), unresolved=len(rows)-len(values), wins=sum(x>0 for x in values),
                win_pct=round(100*sum(x>0 for x in values)/len(values),2) if values else None,
                mean_bp=round(mean(values),3) if values else None,
                pf=round(sum(max(x,0) for x in values)/losses,3) if losses else None)


def study(paths, start, index=None):
    audit = Counter()
    since = str(int(start[:4])-1)+"-11-01"
    stocks = {p.stem:load(p,audit,since=since) for p in paths}
    require(len(stocks)==len(paths) and len(paths)>=5,"basket")
    bench = load(index,audit,True) if index else None
    dates = sorted(set().union(*(set(x) for x in stocks.values())))
    volumes = {s:{d:opening(b) for d,b in days.items()} for s,days in stocks.items()}
    records = defaultdict(list)
    for i,day in enumerate(dates):
        if i<20 or day<start:
            continue
        audit["dates"] += 1
        ready = {}
        for s,days in stocks.items():
            vol = volumes[s]
            refs = [vol.get(d) for d in dates[i-20:i]]
            if vol.get(day) and all(refs):
                feat = features(days[day],median(refs))
                if feat[3]>feat[4]:
                    ready[s] = feat
        if len(ready)==len(stocks):
            audit["all_ready"] += 1
        if len(ready)<5:
            continue
        if bench is not None:
            b = bench.get(day,{})
            if opening(b) is None:
                audit["missing_index"] += 1
                continue
            market = (b[580][3]/b[555][0]-1)*10000
        else:
            market = median(x[0] for x in ready.values())
        regime = ("volatile" if median(abs(x[0]) for x in ready.values())>=100 else
                  "trend" if abs(market)>=30 else "range")
        audit[regime] += 1
        selected = set()
        for s in sorted(ready,key=lambda k:(-ready[k][1],k)):
            for rule,side in signals(ready[s],market):
                if rule in selected:
                    continue
                selected.add(rule)
                bars = stocks[s][day]
                gate = (regime=="range" if rule in ("vwap","failed") else
                        regime=="trend" and side*market>0)
                records[rule].append(dict(day=day,symbol=s,side=side,regime=regime,gate=gate,
                                          complete=len(ready)==len(stocks),
                                          gross=replay(bars,side),late=replay(bars,side,5)))
    report = {}
    for rule in RULES:
        rows = records[rule]
        report[rule] = {}
        for name,group in (("base",rows),("filtered",[r for r in rows if r["gate"]]),
                           ("full_filtered",[r for r in rows if r["gate"] and r["complete"]])):
            report[rule][name] = dict(net=stats(group),double=stats(group,cost=28),
                                      delayed=stats(group,"late"),gross=stats(group,cost=0))
    return dict(audit=audit,benchmark="Nifty 50" if index else "basket median",results=report,rows=records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch-nifty",action="store_true")
    parser.add_argument("--archives",action="store_true")
    args = parser.parse_args()
    service.prepare()
    if args.fetch_nifty:
        try:
            index_download()
        except Exception as exc:
            raise SystemExit("Index download failed ("+type(exc).__name__+"). No index study run.") from None
    folder = service.HOME/"upstox-2026"
    paths = [folder/(s+".csv") for s in RESEARCH]
    jobs = [("broker",paths,"2026-01-01",None)]
    if args.fetch_nifty:
        jobs.append(("nifty",paths,"2026-01-01",service.HOME/"phase2-nifty.csv"))
    if args.archives:
        work = service.ROOT.parent/"work"
        for label,dirs,start in [("older",["check","confirm"],"2019-01-01"),
                                 ("recent",["recent","holdout"],"2023-01-01")]:
            jobs.append((label,[p for d in dirs for p in (work/d).glob("*.csv")],start,None))
    for label,paths,start,index in jobs:
        result = study(paths,start,index)
        service.write("phase2-"+label+".json",result)
        print(label,dict(result["audit"]),flush=True)
        print("rule sample completed unresolved wins win% net_bp PF double_bp delayed_bp")
        for rule,cases in result["results"].items():
            for name,r in cases.items():
                print(rule,name,*r["net"].values(),r["double"]["mean_bp"],r["delayed"]["mean_bp"],flush=True)


if __name__ == "__main__":
    main()
