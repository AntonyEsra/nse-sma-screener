"""Exploratory matched timing test. Never submit orders."""
from collections import Counter,defaultdict
from statistics import median
from . import service
from .phase2 import load
from .phase3 import ISIN
from .forward import RESEARCH
from .cross_section import assess,block_interval


def records(names,folders):
    dates = defaultdict(dict)
    for s in names:
        for folder in folders:
            for day,b in load(folder/(s+".csv"),Counter()).items():
                def opening(t):
                    return b[t][0] if b.get(t) else None
                dates[day][s] = dict(first=b.get(555),close=b[910][3] if b.get(910) else None,
                                     early=opening(565),late=opening(570),control=opening(590),
                                     later=opening(595),exit=opening(885))
    return sorted(dates.items())


def choose(today,past):
    candidates = []
    for s,b in today.items():
        if not b["first"] or not past[-1].get(s,{}).get("close"):
            continue
        hist = [d.get(s,{}).get("first") for d in past]
        if not all(hist):
            continue
        o,h,l,c,v = b["first"]
        gap = o/past[-1][s]["close"]-1
        rv = v/median(x[4] for x in hist)
        if .01<=abs(gap)<.1 and (c-o)*gap<0 and rv>=2:
            candidates.append((rv,s,1 if gap<0 else -1))
    return max(candidates) if candidates else None


def replay(dates):
    result = []
    for i,(d,day) in enumerate(dates):
        if i<20:
            continue
        winner = choose(day,[b for _,b in dates[i-20:i]])
        if not winner:
            continue
        rv,s,side = winner
        b = day[s]
        def ret(k):
            if b[k] and b["exit"]:
                return 10000*side*(b["exit"]/b[k]-1)
        result.append(dict(day=d,symbol=s,side=side,rv=rv,gross=ret("early"),late=ret("late"),
                           control=ret("control"),later=ret("later")))
    return result


def compare(rows):
    matched = [r for r in rows if r["gross"] is not None and r["control"] is not None]
    diff = [dict(day=r["day"],gross=14+r["gross"]-r["control"]) for r in matched]
    return dict(early=assess(rows),interval=block_interval(rows),
                control=assess([dict(r,gross=r["control"],late=r["later"]) for r in rows]),
                delta_interval=block_interval(diff))


def main():
    service.prepare()
    large = replay(records(ISIN,[service.HOME/"phase3"/str(y) for y in range(2022,2027)]))
    separate = replay(records(RESEARCH,[service.HOME/"upstox-2026"]))
    groups = {"development":[r for r in large if r["day"]<"2025"],
              "later":[r for r in large if r["day"]>="2025"],"separate":separate}
    result = {k:compare(v) for k,v in groups.items()}
    service.write("timing.json",dict(results=result,rows=groups))
    for k,v in result.items():
        print(k,v)


if __name__=="__main__":
    main()
