"""Private historical pairs study. No broker connection or order interface."""
from collections import Counter
from math import log, sqrt
from statistics import median, mean
from . import service
from .phase2 import load, stats

PAIRS = [("HDFCBANK","ICICIBANK"),("TCS","INFY"),("ONGC","GAIL"),("TATASTEEL","JSWSTEEL")]
RULES = ("spread","cointegration","pattern","volume","trend","combined","forecast","confirmed")
WINDOW = 120
COST = 14


def dot(x,y):
    return sum(a*b for a,b in zip(x,y))


def fit(x,y):
    """Log B explains log A. Residual ADF with one lag and no constant."""
    n = len(x)
    mx,my = sum(x)/n,sum(y)/n
    u = [v-mx for v in x]
    if dot(u,u)<1e-12:
        return None
    beta = dot(u,[v-my for v in y])/dot(u,u)
    alpha = my-beta*mx
    e = [a-alpha-beta*b for a,b in zip(y,x)]
    spread_sd = sqrt(dot(e,e)/(n-2))
    if spread_sd<1e-9:
        return None
    d = [b-a for a,b in zip(e,e[1:])]
    h,k,t = e[1:-1],d[:-1],d[1:]
    hh,kk,hk = dot(h,h),dot(k,k),dot(h,k)
    det = hh*kk-hk*hk
    if det<=0:
        return None
    a = (dot(h,t)*kk-dot(k,t)*hk)/det
    b = (dot(k,t)*hh-dot(h,t)*hk)/det
    rss = sum((z-a*p-b*q)**2 for p,q,z in zip(h,k,t))
    if rss<=0:
        return None
    tau = a/sqrt(rss/(len(t)-2)*kk/det)
    cv = -3.33613-6.1101/(n-1)-6.823/(n-1)**2
    rho = dot(e[:-1],e[1:])/dot(e[:-1],e[:-1])
    return dict(alpha=alpha,beta=beta,sd=spread_sd,tau=tau,coin=tau<cv,
                half=log(.5)/log(rho) if 0<rho<1 else None)


def morning(bars):
    if not all(bars.get(t) for t in range(555,615,5)):
        return None
    a = [bars[t] for t in range(555,615,5)]
    c = a[-1][3]
    hi,lo = max(v[1] for v in a[:6]),min(v[2] for v in a[:6])
    return dict(price=c,vol=sum(v[4] for v in a),move=log(c/a[0][0]),
                fast=log(c/a[6][0]),breakout=int(c>hi)-int(c<lo),
                reclaim=int(min(v[2] for v in a[6:])<lo and c>lo),
                reject=int(max(v[1] for v in a[6:])>hi and c<hi))


def ridge(samples):
    """Standardized ridge with fixed penalty 20, unpenalized intercept."""
    cols = list(zip(*(x for x,y in samples)))
    mu = [sum(c)/len(c) for c in cols]
    sd = [sqrt(sum((v-m)**2 for v in c)/len(c)) or 1 for c,m in zip(cols,mu)]
    def scale(x):
        return [(a-m)/s for a,m,s in zip(x,mu,sd)]
    z = list(zip(*(scale(x) for x,y in samples)))
    target = [y for x,y in samples]
    center = mean(target)
    target = [y-center for y in target]
    mat = [[dot(a,b)+20*(i==j) for j,b in enumerate(z)]+[dot(a,target)]
           for i,a in enumerate(z)]
    for i,row in enumerate(mat):
        pivot = row[i]
        row[:] = [v/pivot for v in row]
        for j,other in enumerate(mat):
            if j!=i:
                other[:] = [v-other[i]*w for v,w in zip(other,row)]
    weights = [row[-1] for row in mat]
    return lambda x:center+dot(weights,scale(x))


def forecast_features(a,b,z,rv,trend):
    return [z,a["move"],b["move"],a["fast"],a["breakout"],a["reclaim"],
            a["reject"],log(rv),trend,log(rv)*a["move"]]


def filters(r):
    side = r["side"]
    long,short = (r["a"],r["b"]) if side>0 else (r["b"],r["a"])
    pattern = bool(long["reclaim"] or short["reject"])
    volume = max(r["rv"])>=1.5
    trend = side*(r["a"]["fast"]-r["beta"]*r["b"]["fast"])>0
    coin = r["coin"] and r["half"] is not None
    return dict(spread=True,cointegration=coin,pattern=pattern,volume=volume,trend=trend,
                combined=pattern and volume and trend,forecast=r["expected"]>COST,
                confirmed=coin and pattern and volume and trend and r["expected"]>COST)


def pair_rows(left,right):
    dates = sorted(left.keys()|right.keys())
    history,rows = [],[]
    samples = [[],[]]
    last = None
    for day in dates:
        bars = [left.get(day,{}),right.get(day,{})]
        a,b = [morning(v) for v in bars]
        if not a or not b:
            continue
        if len(history)<WINDOW:
            history.append((a,b))
            continue
        prev = history[-WINDOW:]
        history.append((a,b))
        model = fit([log(v["price"]) for u,v in prev],[log(u["price"]) for u,v in prev])
        if not model:
            continue
        beta = model["beta"]
        z = (log(a["price"])-beta*log(b["price"])-model["alpha"])/model["sd"]
        rv = [v["vol"]/median(h[j]["vol"] for h in prev[-20:]) for j,v in enumerate((a,b))]
        trend = [log(v["price"]/prev[-20][j]["price"]) for j,v in enumerate((a,b))]
        xs = [forecast_features(a,b,z,rv[0],trend[0]),forecast_features(b,a,-z,rv[1],trend[1])]
        if last!=day[:7]:
            models = [ridge(s[-252:]) if len(s)>=100 else None for s in samples]
            last = day[:7]
        targets = [10000*(v[885][0]/w["price"]-1) if v.get(885) else None
                   for v,w in zip(bars,(a,b))]
        if all(models) and day>="2023-01-01":
            forecasts = [f(x) for f,x in zip(models,xs)]
            side = 1 if z<0 else -1
            def pnl(t):
                if not all(v.get(t) and v.get(885) for v in bars) or beta<=0:
                    return None
                x,y = [v[885][0]/v[t][0]-1 for v in bars]
                return side*10000*(x-beta*y)/(1+beta)
            rows.append(dict(day=day,a=a,b=b,rv=rv,z=z,side=side,targets=targets,
                             forecasts=forecasts,gross=pnl(620),late=pnl(625),
                             expected=side*(forecasts[0]-beta*forecasts[1])/(1+beta)
                             if beta>0 else 0,**model))
        for sample,x,y in zip(samples,xs,targets):
            if y is not None:
                sample.append((x,y))
    return rows


def accuracy(rows):
    v = [(f,y) for r in rows for f,y in zip(r["forecasts"],r["targets"]) if y is not None]
    if not v:
        return dict(n=0)
    return dict(n=len(v),mae=round(mean(abs(f-y) for f,y in v),3),
                flat=round(mean(abs(y) for f,y in v),3),
                direction=round(100*mean(f*y>0 for f,y in v),2))


def select(rows,rule):
    # At most one pair per day, ranked without looking at fill availability.
    chosen = {}
    for r in rows:
        if r["beta"]<=0 or abs(r["z"])<2 or not filters(r)[rule]:
            continue
        day = r["day"]
        if day not in chosen or abs(r["z"])>abs(chosen[day]["z"]):
            chosen[day] = r
    return [chosen[d] for d in sorted(chosen)]


def score(rows):
    return dict(base=stats(rows,cost=COST),double=stats(rows,cost=2*COST),
                delayed=stats(rows,"late",COST),gross=stats(rows,cost=0))


def main():
    service.prepare()
    allrows = []
    pairs = {}
    for left,right in PAIRS:
        def read(symbol):
            out = {}
            for year in range(2022,2027):
                path = service.HOME/"phase3"/str(year)/(symbol+".csv")
                out.update(load(path,Counter()))
            return out
        rows = pair_rows(read(left),read(right))
        label = left+"/"+right
        for r in rows:
            r["pair"] = label
        allrows.extend(rows)
        recent = [r for r in rows if r["day"]>="2025"]
        halves = [r["half"] for r in recent if r["half"] is not None and r["coin"]]
        pairs[label] = dict(dates=len(recent),coin_days=sum(r["coin"] for r in recent),
                           median_half=median(halves) if halves else None,
                           price=accuracy(recent),base=stats(select(recent,"spread")))
        print(label,pairs[label],flush=True)
    results = {}
    for name,period in [("early",[r for r in allrows if r["day"]<"2025"]),
                        ("late",[r for r in allrows if r["day"]>="2025"])]:
        print(name,accuracy(period))
        results[name] = dict(price=accuracy(period),rules={})
        for rule in RULES:
            s = score(select(period,rule))
            results[name]["rules"][rule] = s
            print(rule,s["base"],s["double"]["mean_bp"],s["delayed"]["mean_bp"])
    service.write("pairs.json",dict(pairs=pairs,results=results,rows=allrows))


if __name__=="__main__":
    main()
