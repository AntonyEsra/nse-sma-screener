"""Offline short-term reversal study using the private Phase 3 cache."""
from random import Random
from statistics import mean, median, stdev

from . import service
from .phase4 import dataset, PEERS, gap, summary

RULES = ("rsi", "rsi_volume", "sector_z", "sector_z_volume")


def rsi2(prices):
    changes = [b-a for a,b in zip(prices,prices[1:])]
    if len(changes)<2:
        raise ValueError("need three closes")
    up = sum(max(d,0) for d in changes[:2])/2
    down = sum(max(-d,0) for d in changes[:2])/2
    for d in changes[2:]:
        up = (up+max(d,0))/2
        down = (down+max(-d,0))/2
    return 100*up/(up+down) if up+down else 50


def surprise(values):
    hist = values[:-1]
    sd = stdev(hist)
    return (values[-1]-mean(hist))/sd if sd else None


def choices(series):
    history = {s:[] for s in PEERS}
    residual = {s:[] for s in PEERS}
    result = []
    for i in range(len(series["NIFTY"])):
        returns = {}
        for s,h in history.items():
            bar = series[s][i]
            if not bar:
                h.clear()
                continue
            if h and gap(h[-1],bar):
                h.clear()
            if h:
                returns[s] = bar["close"]/h[-1]["close"]-1
            h.append(bar)
            del h[:-200]
        candidates = {k:[] for k in RULES}
        for s,h in history.items():
            z = None
            peers = PEERS[s]
            if (peers|{s})<=returns.keys():
                r = residual[s]
                r.append(returns[s]-median(returns[k] for k in peers))
                del r[:-61]
                if len(r)==61:
                    z = surprise(r)
            else:
                residual[s].clear()
            if len(h)<200 or any(b.get("partial") for b in h[-21:]):
                continue
            prices = [b["close"] for b in h]
            if prices[-1]<=mean(prices):
                continue
            rv = h[-1]["volume"]/median(b["volume"] for b in h[-21:-1])
            for rule,x,limit in (("rsi",rsi2(prices),5),("sector_z",z,-2)):
                if x is not None and x<=limit:
                    candidates[rule].append((x,s))
                    if rv>=1.5:
                        candidates[rule+"_volume"].append((x,s))
        result.append({k:min(v)[1] for k,v in candidates.items() if v})
    return result


def simulate(rule,dates,series,picks):
    rows = []
    free = 0
    for i,choice in enumerate(picks):
        if i<free or rule not in choice:
            continue
        s = choice[rule]
        a = series[s]
        start = i+1
        end = None
        for t in range(start,min(start+5,len(dates)-1)):
            trailing = a[t-4:t+1]
            if t==start+4 or (len(trailing)==5 and all(trailing)
                              and a[t]["close"]>mean(b["close"] for b in trailing)):
                end = t+1
                break
        if end is None:
            break
        free = end
        row = dict(symbol=s,signal=dates[i],entry=dates[start],exit=dates[end],
                   nights=end-start,gross=None,benchmark=None,delayed=None)
        rows.append(row)
        def ret(b,field):
            return 10000*(b[-1][field]/b[0][field]-1)
        stock = a[start:end+1]
        index = series["NIFTY"][start:end+1]
        if any(not all(v) or not v[0]["fill"] or not v[-1]["fill"] or
               any(gap(x,y) for x,y in zip(v,v[1:])) for v in (stock,index)):
            continue
        row.update(gross=ret(stock,"fill"),benchmark=ret(index,"fill"))
        if stock[0]["later"] and stock[-1]["later"]:
            row["delayed"] = ret(stock,"later")
    return rows


def metrics(rows):
    out = summary(rows)
    values = [x["gross"]-40 for x in rows if x["gross"] is not None]
    if values:
        rng = Random(101)
        n = len(values)
        samples = sorted(sum(rng.choices(values,k=n))/n for _ in range(10000))
        out.update(ci_bp=[round(samples[i],2) for i in (250,9749)],
                   worst_bp=round(min(values),2))
    return out


def main():
    service.prepare()
    dates,series = dataset()
    picks = choices(series)
    report = {}
    for k in RULES:
        rows = simulate(k,dates,series,picks)
        early = [r for r in rows if r["exit"]<"2025"]
        late = [r for r in rows if r["signal"]>="2025"]
        report[k] = dict(early=metrics(early),late=metrics(late),full=metrics(rows),rows=rows)
        print(k,report[k]["early"].get("net"),report[k]["late"],report[k]["full"].get("net"))
    service.write("reversion.json",report)


if __name__=="__main__":
    main()
