"""Offline execution sensitivity. Order values are hypothetical, never worker inputs."""
import csv
from statistics import mean
from . import service
from .engine import require

# Published Choice forecasts and reported PAT, INR crore rounded.
SURPRISES = [
    ("TCS","2025-04-10",12689.5,12224),("INFY","2025-04-17",6585.8,7033),
    ("TECHM","2025-04-24",1108.3,1167),("HCLTECH","2025-04-22",4353.2,4307),
    ("WIPRO","2025-04-16",3046.3,3570),("TCS","2026-04-09",13610.7,13718),
    ("INFY","2026-04-23",7377,8501),("TECHM","2026-04-22",1363.1,1354),
    ("HCLTECH","2026-04-21",4495.8,4488),("WIPRO","2026-04-16",3260.8,3502)
]


def friction(buy,sell):
    require(min(buy,sell)>0,"bad notional")
    turnover = buy+sell
    brokerage = min(20,.001*buy)+min(20,.001*sell)
    taxable = brokerage+turnover*(.0000307+.01/1e7)
    return 1.18*taxable+.00025*sell+.00003*buy+turnover*1e-6


def quotes(symbol,year):
    out = {}
    with (service.HOME/"phase3"/year/(symbol+".csv")).open() as f:
        for r in csv.DictReader(f):
            day,t = r["date"][:10],r["date"][11:16]
            out.setdefault(day,{})
            if t in ("09:25","14:45") and float(r["volume"])>0:
                out[day][t] = float(r["open"])
    return out


def replay(rows,prices,size,impact=3):
    values = []
    equity = peak = drawdown = 0
    for r in sorted(rows,key=lambda x:x["day"]):
        side = r["side"]
        q = prices[r["symbol"],r["day"][:4]][r["day"]]
        start,end = q["09:25"],q["14:45"]
        require(abs(10000*side*(end/start-1)-r["gross"])<1e-5,"fill mismatch")
        entry = start*(1+side*impact/10000)
        exit_price = end*(1-side*impact/10000)
        shares = int(size/entry)
        if not shares:
            continue
        buy,sell = (entry,exit_price) if side==1 else (exit_price,entry)
        net = shares*(sell-buy)-friction(shares*buy,shares*sell)
        values.append(net)
        equity += net
        peak = max(equity,peak)
        drawdown = max(drawdown,peak-equity)
    if not values:
        return dict(n=0)
    losses = -sum(min(0,x) for x in values)
    return dict(n=len(values),wins=sum(v>0 for v in values),avg_inr=round(mean(values),2),
                avg_bp_on_budget=round(mean(values)*10000/size,3),total_inr=round(equity,2),
                worst_inr=round(min(values),2),max_drawdown_inr=round(drawdown,2),
                pf=round(sum(max(0,x) for x in values)/losses,3) if losses else None)


def main():
    service.prepare()
    events = service.read("events.json")["book"]
    cache = {}
    def get(s,y):
        if (s,y) not in cache:
            cache[s,y] = quotes(s,y)
        return cache[s,y]
    surprise = []
    for s,day,estimate,actual in SURPRISES:
        prices = get(s,day[:4])
        d = min(x for x in prices if x>day)
        q = prices[d]
        side = 1 if actual>estimate else -1
        surprise.append(dict(symbol=s,day=d,side=side,gross=side*10000*(q["14:45"]/q["09:25"]-1)))
    report = {}
    for k,rows in [("continuation",events["continuation"]),("reversal",events["reversal"]),
                   ("surprise",surprise)]:
        for r in rows:
            get(r["symbol"],r["day"][:4])
        report[k] = {}
        for size in (10000,50000,100000):
            base = replay(rows,cache,size)
            stress = replay(rows,cache,size,6)
            yearly = {y:replay([r for r in rows if r["day"].startswith(y)],cache,size)
                      for y in sorted({r["day"][:4] for r in rows})}
            report[k][size] = dict(base=base,stress=stress,yearly=yearly)
            print(k,size,base,stress.get("avg_inr"),[v.get("avg_inr") for v in yearly.values()])
    service.write("capital-check.json",dict(results=report,surprise=surprise))


if __name__=="__main__":
    main()
