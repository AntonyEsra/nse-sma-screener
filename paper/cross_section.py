"""Offline ranking across six groups. Uses no broker credentials or execution code."""
from collections import Counter, defaultdict
from itertools import combinations
from math import sqrt
from random import Random
from statistics import mean, median
from . import service
from .phase2 import load, stats
from .phase3 import GROUPS, ISIN

COST = 14
RULES = ("momentum","reversal","periodicity","gap_fade","pressure","regime",
         "pair_reversal","pair_trend","ensemble","ensemble_pair")
PEERS = {s:sorted(set(g)-{s}) for g in GROUPS.values() for s in g}


def snapshot(b):
    first = [b.get(t) for t in range(555,585,5)]
    if not all(first):
        return None
    o,c = first[0][0],first[-1][3]
    v = sum(r[4] for r in first)
    hi,lo = max(r[1] for r in first),min(r[2] for r in first)
    def price(t):
        return b[t][0] if b.get(t) else None
    def result(t):
        return 10000*(price(885)/price(t)-1) if price(t) and price(885) else None
    return dict(o=o,c=c,move=10000*(c/o-1),volume=v,value=c*v,
                location=(2*c-hi-lo)/(hi-lo) if hi>lo else 0,
                pressure=sum(r[4]*((r[3]>r[0])-(r[3]<r[0])) for r in first)/v if v else 0,
                breakout=int(c>max(x[1] for x in first[:3]))-int(c<min(x[2] for x in first[:3])),
                close=b[910][3] if b.get(910) else None,gross=result(590),late=result(595))


def data():
    by_day = defaultdict(dict)
    for s in ["NIFTY",*ISIN]:
        for year in range(2022,2027):
            days = load(service.HOME/"phase3"/str(year)/(s+".csv"),Counter(),s=="NIFTY")
            for d,b in days.items():
                by_day[d][s] = snapshot(b)
    return [dict(day=d,stocks=by_day[d]) for d in sorted(by_day)]


def sign(x):
    return (x>0)-(x<0)


def deviation(x):
    m = sum(x)/len(x)
    return sqrt(sum((a-m)**2 for a in x)/(len(x)-1))


def features(today,history):
    if not today.get("NIFTY"):
        return {}
    m = today["NIFTY"]["move"]
    raw = {}
    for s in ISIN:
        b = today.get(s)
        tail = [day.get(s) for day in history[-20:]]
        if not b or not all(tail) or not tail[-1]["close"]:
            continue
        gap = 10000*(b["o"]/tail[-1]["close"]-1)
        if abs(gap)>1000:
            continue
        sigma = max(10,deviation([r["move"] for r in tail]))
        rv = b["volume"]/median(r["volume"] for r in tail)
        liq = b["value"]/median(r["value"] for r in tail)
        past = [r["gross"] for r in tail if r["gross"] is not None]
        if len(past)<18:
            continue
        repeat = mean(past)/max(10,deviation(past))
        raw[s] = [b["move"]/sigma,gap/sigma,rv,b["pressure"],b["location"],
                  b["breakout"],repeat,m/50,liq]
    out = {}
    for s,x in raw.items():
        if all(k in raw for k in PEERS[s]):
            peer = median(today[k]["move"] for k in PEERS[s])
            out[s] = x+[(today[s]["move"]-peer)/50,peer/50]
    return out if len(out)>=20 else {}


def bucket(x):
    # Fixed nonlinear interactions, grouped before viewing outcomes.
    thresholds = (1,1,1.5,.5,.6,.5,.25,.6,1.5,1,.6)
    return tuple((1 if v>=t else -1 if v<=-t else 0) for t,v in zip(thresholds,x))


def train(samples):
    # Shrink each two-feature cell to the pooled mean by 50 observations.
    base = mean(y for x,y in samples)
    tables = [(i,j,defaultdict(lambda:[0,0])) for i,j in combinations(range(11),2)]
    for x,y in samples:
        z = bucket(x)
        for i,j,table in tables:
            v = table[z[i],z[j]]
            v[0]+=y-base
            v[1]+=1
    def predict(x):
        z = bucket(x)
        total = 0
        for i,j,table in tables:
            value,n = table.get((z[i],z[j]),(0,0))
            total += value/(n+50)
        return base+total/len(tables)
    return predict


def decide(x,model):
    pred = {s:model(v) for s,v in x.items()}
    winners = {}
    def best(name,scores):
        if scores:
            s = min(scores,key=lambda k:(-abs(scores[k]),k))
            if scores[s]:
                winners[name] = {s:sign(scores[s])}
    best("momentum",{s:v[0] for s,v in x.items()})
    best("reversal",{s:-v[0] for s,v in x.items()})
    best("periodicity",{s:v[6] for s,v in x.items()})
    best("gap_fade",{s:-v[1] for s,v in x.items() if v[1]*v[0]<0 and v[2]>=1.5})
    best("pressure",{s:v[3]*min(v[2],5) for s,v in x.items() if v[3]*v[0]>0})
    best("regime",{s:v[0] for s,v in x.items() if abs(v[7])>=.6 and v[0]*v[7]>0
                   and v[2]>=1.5 and v[5]*v[0]>0})
    best("ensemble",pred)
    for name,scores in [("pair_trend",{s:v[9] for s,v in x.items()}),("ensemble_pair",pred)]:
        pairs = [(scores[a]-scores[b],a,b) for group in GROUPS.values()
                 for a in group for b in group if a!=b and a in scores and b in scores]
        if pairs:
            diff,a,b = max(pairs)
            if diff>0:
                winners[name] = {a:.5,b:-.5}
                if name=="pair_trend":
                    winners["pair_reversal"] = {a:-.5,b:.5}
    return winners


def trade(d,today,weights):
    def calc(k):
        if all(today[s][k] is not None for s in weights):
            return sum(w*today[s][k] for s,w in weights.items())
    return dict(day=d,legs=weights,gross=calc("gross"),late=calc("late"))


def assess(rows):
    result = stats(rows)
    v = sorted(r["gross"]-COST for r in rows if r["gross"] is not None)
    result.update(double=stats(rows,cost=2*COST)["mean_bp"],delay=stats(rows,"late")["mean_bp"],
                  drop_two=round(mean(v[:-2]),3) if len(v)>2 else None)
    return result


def block_interval(rows):
    months = defaultdict(list)
    for r in rows:
        if r["gross"] is not None:
            months[r["day"][:7]].append(r["gross"]-COST)
    if len(months)<2:
        return None
    blocks = [(sum(v),len(v)) for v in months.values()]
    rng = Random(2022)
    values = []
    for _ in range(5000):
        sample = rng.choices(blocks,k=len(blocks))
        values.append(sum(a for a,n in sample)/sum(n for a,n in sample))
    values.sort()
    return [round(values[i],3) for i in (125,4874)]


def run(days):
    book = {k:[] for k in RULES}
    history,training = [],[]
    current,model = None,None
    for item in days:
        day,today = item["day"],item["stocks"]
        if day[:4]!=current:
            current = day[:4]
            model = train(training) if training else None
        x = features(today,history) if len(history)>=20 else {}
        if model and x:
            for name,w in decide(x,model).items():
                book[name].append(trade(day,today,w))
        for s,v in x.items():
            y = today[s]["gross"]
            if y is not None:
                training.append((v,max(-500,min(500,y))))
        history.append(today)
    report = {}
    for k,rows in book.items():
        early = [r for r in rows if r["day"]<"2025"]
        late = [r for r in rows if r["day"]>="2025"]
        report[k] = dict(early=assess(early),late=assess(late),interval=block_interval(late),
                         annual={y:assess([r for r in rows if r["day"].startswith(str(y))])
                                 for y in range(2023,2027)})
    eligible = [k for k in RULES if report[k]["early"]["n"]>=100]
    leader = max(eligible,key=lambda k:report[k]["early"]["mean_bp"]) if eligible else None
    return dict(results=report,leader=leader,book=book)


if __name__=="__main__":
    service.prepare()
    report = run(data())
    service.write("cross-section.json",report)
    print("Development leader",report["leader"])
    for k,v in report["results"].items():
        print(k,v["early"]["mean_bp"],v["late"],v["interval"])
