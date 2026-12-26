"""Offline swing study. No authentication, worker settings or orders."""
from collections import Counter
from statistics import mean, median

from . import service
from .phase2 import load
from .phase3 import GROUPS, ISIN
from .engine import require

QUALITY = {"HCLTECH","TCS","INFY","TECHM"}
RULES = ("strength","sector","hour","volume","flow","quality")
PEERS = {s:set(g)-{s} for g in GROUPS.values() for s in g}
SLOTS = tuple(range(555,915,5))
HOLD = 5


def session(bars):
    rows = [bars[t] for t in SLOTS if bars.get(t)]
    if not rows:
        return None
    if len(rows)!=len(SLOTS):
        return dict(open=rows[0][0],close=rows[-1][3],partial=True,
                    fill=bars[560][0] if bars.get(560) else None,
                    later=bars[575][0] if bars.get(575) else None)
    return dict(open=rows[0][0],close=rows[-1][3],high=max(x[1] for x in rows),
                volume=sum(x[4] for x in rows),hour=rows[-1][3]/rows[-12][0]-1,
                fill=rows[1][0],later=rows[4][0])


def dataset():
    series = {}
    audit = Counter()
    for s in ["NIFTY",*ISIN]:
        daily = {}
        for y in range(2022,2027):
            file = service.HOME/"phase3"/str(y)/(s+".csv")
            days = load(file,audit,s=="NIFTY")
            require(days and all(d[:4]==str(y) for d in days),"unexpected year")
            for d,b in days.items():
                daily[d] = session(b)
        series[s] = daily
    dates = sorted(set().union(*(set(a) for a in series.values())))
    return dates,{s:[a.get(d) for d in dates] for s,a in series.items()}


def gap(prev,cur):
    return abs(cur["open"]/prev["close"]-1)>.13


def clean(window):
    return all(x and not x.get("partial") for x in window) and not any(gap(a,b) for a,b in zip(window,window[1:]))


def flags(s,w,ret,day):
    last = w[-1]
    peer = ret[s]>median(ret[k] for k in PEERS[s])
    volume = [b["volume"] for b in w]
    contraction = mean(volume[-6:-1]) < mean(volume[-21:-6])
    expansion = volume[-1]>=1.5*median(volume[:-1])
    signed = sum((1 if b["close"]>a["close"] else -1 if b["close"]<a["close"] else 0)*b["volume"]
                 for a,b in zip(w[-11:],w[-10:]))
    return dict(strength=True,sector=peer and median(ret[k] for k in PEERS[s])>ret["NIFTY"],
                hour=peer and last["hour"]>0 and last["close"]>w[-2]["high"],
                volume=peer and contraction and expansion and last["close"]>w[-2]["close"],
                flow=peer and signed>0,
                quality=day>="2023-05-01" and s in QUALITY)


def signals(dates,series):
    result = []
    for i,d in enumerate(dates):
        if i<20:
            result.append({})
            continue
        windows = {s:v[i-20:i+1] for s,v in series.items()}
        ret = {s:w[-1]["close"]/w[0]["close"]-1 for s,w in windows.items() if clean(w)}
        winners = {}
        if "NIFTY" in ret and ret["NIFTY"]>0:
            for s in sorted(ISIN,key=lambda k:(-ret.get(k,-1),k)):
                if not (PEERS[s]|{s})<=ret.keys() or ret[s]<=ret["NIFTY"]:
                    continue
                for rule,ok in flags(s,windows[s],ret,d).items():
                    if ok:
                        winners.setdefault(rule,s)
        result.append(winners)
    return result


def simulate(rule,dates,series,choices):
    trades = []
    free = 0
    for i,c in enumerate(choices):
        if i<free or rule not in c:
            continue
        s = c[rule]
        start,end = i+1,i+1+HOLD
        if end>=len(dates):
            break
        free = end
        row = dict(signal=dates[i],entry=dates[start],exit=dates[end],symbol=s,
                   gross=None,delayed=None,benchmark=None)
        trades.append(row)
        def change(k,field):
            a = series[k]
            return 10000*(a[end][field]/a[start][field]-1)
        def valid(k):
            span = series[k][start:end+1]
            return (all(span) and span[0]["fill"] and span[-1]["fill"]
                    and not any(gap(a,b) for a,b in zip(span,span[1:])))
        if not all(valid(k) for k in (s,"NIFTY")):
            continue
        row.update(gross=change(s,"fill"),delayed=change(s,"later") if series[s][start]["later"] and series[s][end]["later"] else None,
                   benchmark=change("NIFTY","fill"))
    return trades


def summary(rows):
    completed = [r for r in rows if r["gross"] is not None]
    v = [r["gross"]-40 for r in completed]
    n = len(v)
    result = dict(n=n,unknown=len(rows)-n)
    if not n:
        return result
    losses = -sum(min(x,0) for x in v)
    delays = [x["delayed"] for x in completed if x["delayed"] is not None]
    result.update(win=100*sum(x>0 for x in v)/n,net=mean(v),double=mean(v)-40,
                  delayed=mean(delays)-40 if delays else None,delay_n=len(delays),
                  pf=sum(max(x,0) for x in v)/losses if losses else None,
                  excess=mean(v)-mean(x["benchmark"] for x in completed),
                  drop_two=mean(sorted(v)[:-2]) if n>2 else None)
    return {k:round(x,3) if isinstance(x,float) else x for k,x in result.items()}


def forward(book):
    folds = {}
    selected = []
    for year in range(2023,2027):
        scores = {}
        for name,rows in book.items():
            train = summary([r for r in rows if r["exit"]<str(year)])
            if train["n"]>=20 and train["net"]>0:
                scores[name] = train["net"]
        winner = max(scores,key=scores.get) if scores else None
        test = [r for r in book.get(winner,[]) if r["signal"][:4]==str(year)
                and r["exit"][:4]==str(year)]
        folds[year] = dict(rule=winner,training=scores,results=summary(test))
        selected.extend(test)
    return folds,selected


def main():
    service.prepare()
    dates,series = dataset()
    jumps = [(s,dates[i]) for s,v in series.items() for i in range(1,len(v))
             if v[i-1] and v[i] and gap(v[i-1],v[i])]
    choices = signals(dates,series)
    book = {rule:simulate(rule,dates,series,choices) for rule in RULES}
    folds,selected = forward(book)
    results = {k:summary(rows) for k,rows in book.items()}
    report = dict(dates=len(dates),gaps=jumps,results=results,folds=folds,
                  forward=summary(selected),trades=book,selected=selected)
    service.write("phase4.json",report)
    print(len(dates),jumps)
    for name,stats in results.items():
        print(name,stats)
    for year,r in folds.items():
        print(year,r["rule"],r["results"])
    print("Walk forward",report["forward"])


if __name__=="__main__":
    main()
