"""Retrospective results-meeting study. No broker or worker integration."""
from bisect import bisect_right
from collections import defaultdict
from datetime import date
from statistics import mean,median

from . import service
from .cross_section import assess,block_interval
from .engine import require
from .gap_timing import records
from .phase3 import ISIN
from .forward import RESEARCH

RULES = ("fade","follow","fade_volume","follow_volume","reversal","continuation")


def schedule(calendar,days):
    events = defaultdict(set)
    for s,info in calendar.items():
        require(s in ISIN or s in RESEARCH,"unknown symbol")
        seen = set()
        for day in info["dates"]:
            dt = date.fromisoformat(day)
            quarter = (dt.year,(dt.month-1)//3)
            require(quarter not in seen and day==dt.isoformat(),"ambiguous meeting")
            seen.add(quarter)
            i = bisect_right(days,day)
            if i<len(days):
                events[i].add(s)
    return events


def plan(candle,prev,volumes):
    o,h,l,c,v = candle
    gap = o/prev-1
    if not .01<=abs(gap)<.10:
        return {}
    rv = v/median(volumes)
    side = 1 if gap>0 else -1
    rules = {"fade":-side,"follow":side}
    if rv>=2:
        rules.update(fade_volume=-side,follow_volume=side)
        if (c-o)*side<0:
            rules["reversal"] = -side
        elif (c-o)*side>0:
            rules["continuation"] = side
    return {k:(rv,direction) for k,direction in rules.items()}


def replay(data,calendar):
    events = schedule(calendar,[d for d,b in data])
    book = {rule:[] for rule in RULES}
    audit = defaultdict(int)
    for i,stocks in sorted(events.items()):
        day,today = data[i]
        choices = defaultdict(list)
        for s in sorted(stocks):
            audit["mapped"] += 1
            b = today.get(s,{})
            prior = [p.get(s,{}).get("first") for _,p in data[max(0,i-20):i]]
            prev = data[i-1][1].get(s,{}).get("close") if i else None
            if len(prior)!=20 or not all(prior) or not b.get("first") or not prev:
                audit["missing_input"] += 1
                continue
            audit["available"] += 1
            for k,(rv,side) in plan(b["first"],prev,[x[4] for x in prior]).items():
                choices[k].append((rv,s,side))
        for k,candidates in choices.items():
            rv,s,side = max(candidates)
            b = today[s]
            def ret(t):
                if b[t] and b["exit"]:
                    return side*10000*(b["exit"]/b[t]-1)
            book[k].append(dict(day=day,symbol=s,side=side,rv=rv,
                                gross=ret("early"),late=ret("late")))
    return book,audit


def report(rows):
    result = assess(rows)
    values = [x["gross"] for x in rows if x["gross"] is not None]
    result["break_even_bp"] = round(mean(values),3) if values else None
    result["interval"] = block_interval(rows)
    return result


def main():
    service.prepare()
    calendar = service.read("results-calendar.json")
    data = records(calendar,[service.HOME/"phase3"/str(y) for y in range(2022,2027)])
    book,audit = replay(data,calendar)
    print(dict(audit))
    results = {}
    for k,rows in book.items():
        early = [x for x in rows if x["day"]<"2025"]
        late = [x for x in rows if x["day"]>="2025"]
        results[k] = dict(early=report(early),late=report(late),full=report(rows))
        print(k,results[k]["early"]["mean_bp"],results[k]["late"],results[k]["full"]["mean_bp"])
    output = dict(results=results,audit=audit,book=book)
    if (service.HOME/"extra-calendar.json").is_file():
        other = service.read("extra-calendar.json")
        require(set(other)<=set(RESEARCH) and not set(other)&set(calendar),"basket overlap")
        rows,counts = replay(records(other,[service.HOME/"upstox-2026"]),other)
        output["replication"] = dict(audit=counts,book=rows,results=report(rows["continuation"]))
        print("Replication",dict(counts),output["replication"]["results"])
    service.write("events.json",output)


if __name__=="__main__":
    main()
