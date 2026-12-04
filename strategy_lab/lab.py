"""Research-only end-of-day signal comparison. Does not connect to a broker."""
from argparse import ArgumentParser
from datetime import date, datetime, time
from html import escape
from pathlib import Path
from statistics import mean
from urllib.parse import quote
from zoneinfo import ZoneInfo
import csv, json, math, re, webbrowser

ROOT=Path(__file__).resolve().parent
CACHE=ROOT.parent/".nse-public-cache"
IST=ZoneInfo("Asia/Kolkata")
SLOTS=5
COSTS=(10,25,50)    # Assumed basis points per side; not a broker fee quotation.
LOOKBACK=30
MIN_HISTORY=50
DOT=chr(8226)

def finite(x):
    y=float(x)
    if not math.isfinite(y) or y<=0: raise ValueError("Nonpositive or invalid close")
    return y

def load(cache,source_csv,asof):
    raw={}
    if source_csv:
        with Path(source_csv).open(newline="",encoding="utf-8-sig") as f:
            inp=csv.DictReader(f)
            if not {"date","symbol","close"}.issubset(inp.fieldnames or []):
                raise ValueError("CSV needs date,symbol,close columns. Use completed daily closes.")
            for r in inp:
                d=date.fromisoformat(r["date"])
                symbol=r["symbol"].strip().upper()
                if not re.fullmatch(r"[A-Z0-9&_-]{1,24}",symbol): raise ValueError("Invalid symbol")
                if d>asof: raise ValueError("CSV includes today's unfinished or a future candle")
                a=raw.setdefault(d,{})
                if symbol in a: raise ValueError(f"Duplicate {symbol} close on {d}")
                a[symbol]=finite(r["close"])
        universe=sorted(set().union(*(r.keys() for r in raw.values()))) if raw else []
        source="User-supplied daily close CSV; adjustment and membership are not independently verified."
    else:
        folder=Path(cache)
        universe=sorted(set(json.loads((folder/"members.json").read_text())["symbols"]))
        for p in sorted(folder.glob("????-??-??.json")):
            d=date.fromisoformat(p.stem)
            if d<=asof:
                raw[d]={s:finite(v) for s,v in json.loads(p.read_text()).items() if s in universe}
        raw=dict(sorted(raw.items())[-60:])
        source="NSE public final bhavcopy cache; current NIFTY 100 members and raw, unadjusted closes."
    if len(raw)<MIN_HISTORY: raise ValueError(f"Only {len(raw)} sessions; at least {MIN_HISTORY} are needed for a pilot.")
    ds=sorted(raw)
    complete=[s for s in universe if all(s in raw[d] for d in ds)]
    if len(complete)<20 or len(complete)<.9*len(universe):
        raise ValueError("Too many incomplete price histories. Refresh the source before screening.")
    return ds,{s:[raw[d][s] for d in ds] for s in complete},source,len(universe)

def risk_jump(cs,i):
    return any(abs(cs[j]/cs[j-1]-1) >= .18 for j in range(max(1,i-29),i+1))

def snapshot(series,i):
    ma={s:mean(c[i-29:i+1]) for s,c in series.items()}
    breadth=sum(c[i]>ma[s] for s,c in series.items())/len(series)
    return breadth,ma

def candidate_step(series,i,held):
    # held is state based only on signals dated no later than i-1.
    breadth,ma=snapshot(series,i)
    now={}; events=[]
    for s,peak in held.items():
        c=series[s]; p=c[i]; peak=max(peak,p)
        reason=("breadth below 45%" if breadth<.45 else
                "abnormal close gap; verify corporate action" if risk_jump(c,i) else
                "close 8% below peak" if p<=.92*peak else
                "close below prior 10-session low" if p<min(c[i-10:i]) else None)
        if reason: events.append((s,"EXIT REVIEW",reason))
        else: now[s]=peak
    if breadth>=.55:
        eligible=[]
        for s,c in series.items():
            if s in held: continue
            if c[i]>ma[s] and c[i]>max(c[i-20:i]) and not risk_jump(c,i):
                eligible.append((c[i]/c[i-20]-1,s))
        eligible.sort(key=lambda x:(-x[0],x[1]))
        for _,s in eligible[:SLOTS-len(now)]:
            now[s]=series[s][i]; events.append((s,"ENTRY REVIEW","20-session breakout in a broad uptrend"))
    return now,events,breadth

def baseline(series,i):
    ok=[(c[i]/c[i-20]-1,s) for s,c in series.items()
        if mean(c[i-5:i+1])>mean(c[i-29:i+1]) and not risk_jump(c,i)]
    return [s for _,s in sorted(ok,key=lambda x:(-x[0],x[1]))[:SLOTS]]

def make_targets(series,begin):
    held={}; candidate={}; comparator={}; journal=[]; last=[]
    for i in range(begin,len(next(iter(series.values())))):
        held,events,breadth=candidate_step(series,i,held)
        candidate[i]=dict.fromkeys(held,1/SLOTS)
        comparator[i]=dict.fromkeys(baseline(series,i),1/SLOTS)
        journal += [(i,*e) for e in events]
        last=events
    return candidate,comparator,journal,last,breadth

def simulate(series,targets,begin,end,side_bps,benchmark=False):
    # Signal close i -> hypothetical fill at close i+1. No signal-close fills.
    qty={}; cash=1.; peak=1.; dd=0.; turnover=0.; valuations=[1.]; account_fees=0.
    for i in range(begin+1,end+1):
        px={s:v[i] for s,v in series.items()}
        actual={s:q*px[s] for s,q in qty.items()}
        nav=cash+sum(actual.values())
        if not benchmark or i==begin+1:
            weights=(dict.fromkeys(series,1/len(series)) if benchmark else targets[i-1])
            fee_rate=side_bps/10000
            # Solve fees against post-cost target weights; no borrowed cash for fees.
            net=nav
            for _ in range(12):
                traded=sum(abs(net*weights.get(s,0)-actual.get(s,0)) for s in set(weights)|set(actual))
                net=nav-traded*fee_rate
            account_fees+=nav-net
            turnover+=traded
            qty={s:net*w/px[s] for s,w in weights.items()}
            cash=net*(1-sum(weights.values()))
            nav=net
        peak=max(peak,nav); dd=max(dd,1-nav/peak); valuations.append(nav)
    return {"return":valuations[-1]-1,"drawdown":dd,"turnover":turnover,"fee":account_fees}

def predict_sample(series,journal,begin,end):
    # Beyond the hypothetical fill, did price rise over the following five closes?
    r=[]
    for i,s,kind,_ in journal:
        if kind=="ENTRY REVIEW" and begin<=i and i+6<=end:
            r.append(series[s][i+6]/series[s][i+1]-1)
    return (len(r),sum(x>0 for x in r)) # overlapped outcomes are not independent.

def evaluate(ds,series):
    n=len(ds); cut=max(LOOKBACK,n-15)
    blocks=[]
    for begin,end,label in [(LOOKBACK,cut-1,"Earlier chronological slice"),(cut,n-1,"Most recent 15-session evaluation")]:
        a,b,j,_,_=make_targets(series,begin)
        hit=predict_sample(series,j,begin,end)
        rows=[]
        for cost in COSTS:
            for name,t,buyhold in [("Breadth + breakout",a,False),("6/30 trend baseline",b,False),("Equal-weight buy-and-hold",{},True)]:
                v=simulate(series,t,begin,end,cost,buyhold)
                rows.append((cost,name,v))
        blocks.append((label,ds[begin+1],ds[end],rows,hit))
    return blocks

def pct(x): return f"{x:+.2%}"

def render(ds,series,source,universe,mode,asof,dest):
    blocks=evaluate(ds,series)
    _,_,journal,last,breadth=make_targets(series,LOOKBACK)
    age=(asof-ds[-1]).days
    stale=age>4
    suspicious=sorted(s for s,c in series.items() if risk_jump(c,len(c)-1))
    recent=blocks[-1]; ref={name:results["return"] for cost,name,results in recent[3] if cost==25}
    lines=[]
    for label,start,end,rows,(n,hits) in blocks:
        body="".join(f"<tr><td>{cost} bp</td><td>{name}</td><td>{pct(r['return'])}</td><td>{r['drawdown']:.2%}</td></tr>" for cost,name,r in rows)
        rate=f"{hits}/{n} completed entry examples rose over the five closes after the modeled entry." if n else "No matured five-close entry outcomes in this slice."
        lines.append(f"<section><h2>{label}</h2><p>{start} to {end}. {rate} Outcomes can overlap.</p><table><thead><tr><th>One-way cost</th><th>Strategy</th><th>Net return</th><th>Max drawdown</th></tr></thead><tbody>{body}</tbody></table></section>")
    feed="STALE DATA — review triggers are suppressed." if stale else "Historical review only. No live feed or automated orders."
    triggers="<li>No entry/exit changes in the last completed session.</li>" if not last else "".join(
        f"<li><b>{escape(s)}: {escape(kind)}</b> — {escape(why)}</li>" for s,kind,why in last)
    if stale: triggers="<li>Suppressed until the latest completed data is refreshed.</li>"
    checks="; ".join(suspicious) if suspicious else "None on the chosen threshold"
    doc=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NSE Strategy Lab</title><style>
body{{font:16px system-ui;background:#101926;color:#edf3fb;margin:0}} main{{max-width:930px;margin:auto;padding:30px 20px}}
section,header{{background:#172538;padding:24px;border:1px solid #34506c;border-radius:14px;margin:15px 0}}h1{{font-size:clamp(2rem,5vw,3rem);margin:.35rem 0}}p,li{{color:#bacce0;line-height:1.5}}
small{{color:#79d9cd;font-weight:bold;letter-spacing:.09em}} table{{width:100%;border-collapse:collapse}} td,th{{border-bottom:1px solid #354b63;padding:7px;text-align:left}} td:nth-child(n+3){{text-align:right}}th:nth-child(n+3){{text-align:right}} .warn{{color:#ffdb91}}
</style><main><header><small>STRATEGY LAB / {escape(mode)}</small><h1>NSE signal test</h1><strong class="warn">{feed}</strong>
<p>{len(series)}/{universe} complete symbols across {len(ds)} sessions, {ds[0]} through {ds[-1]}. {escape(source)}</p></header>
<section><h2>What triggers a review?</h2><ul><li>Entry: close above the prior 20-session high and its 30-session average; at least 55% of tracked stocks above their own 30-session averages.</li>
<li>Exit: close below the prior 10-session low, 8% below its peak close, or market breadth below 45%. Gaps of 18% or more in the last 30 closes flag a possible data or corporate-action issue.</li>
<li>At most five simulated positions, no leverage or shorting. Review alerts don't send orders.</li></ul>
<p>Latest breadth: {breadth:.0%}. Recent abnormal gaps to check: {escape(checks)}.</p><ul>{triggers}</ul></section>
{''.join(lines)}
<section><h2>How to interpret this comparison</h2><p>It’s a short chronological pilot, not evidence of a predictive edge. Current constituents and complete-history filtering can bias results. Raw closes can jump on splits, dividends and other actions. Buy-and-hold uses the same complete stocks, not the official index. Trades are simulated at the next close with the indicated cost, without an intraday execution or tax model. The two slices start flat; there is no optimization on the recent slice.</p></section>
</main></html>"""
    dest.write_text(doc)
    with (dest.parent/"paper_trigger_history.csv").open("w",newline="") as f:
        w=csv.writer(f);w.writerow(["signal_date","symbol","review_trigger","reason","not_an_order"])
        for i,*e in journal:
            if stale and i==len(ds)-1: continue
            w.writerow([ds[i],*e,"yes"])
    print(f"{len(series)}/{universe} symbols, {len(ds)} closes; latest {ds[-1]}; comparison {recent[1]} to {recent[2]} (25 bp one-way).")
    for k,v in ref.items(): print(f"{k}: {pct(v)}")
    print(f"Last day: {len(last)} modeled review triggers; stale={stale}. Report: {dest.name}")
    return ref

def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("--cache",default=str(CACHE)); p.add_argument("--csv")
    p.add_argument("--as-of",help="Historical test cutoff as YYYY-MM-DD")
    p.add_argument("--open",action="store_true")
    a=p.parse_args()
    now=datetime.now(IST)
    from datetime import timedelta
    completed=now.date()-(timedelta(days=1) if now.time()<time(16) else timedelta(0))
    cutoff=date.fromisoformat(a.as_of) if a.as_of else completed
    if cutoff>completed: p.error("As-of date cannot include unfinished candles")
    ds,series,source,total=load(a.cache,a.csv,cutoff)
    dest=ROOT/"NSE Strategy Lab Report.html"
    render(ds,series,source,total,"PAPER / DAILY CLOSES",cutoff,dest)
    if a.open: webbrowser.open(dest.as_uri())
if __name__=="__main__": main()
