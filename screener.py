#!/usr/bin/env python3
"""Local NIFTY 100 6/30-day crossover screener. Defaults to public NSE data."""
from __future__ import annotations
import argparse, math, sys, threading, webbrowser
from datetime import date, datetime, timedelta, time as daytime
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
IST = ZoneInfo("Asia/Kolkata")
HOST = "127.0.0.1"
DEMO = {"DEMO-UP": ([110]*24+[100]*20+[122]*8), "DEMO-DOWN": ([100]*24+[112]*20+[88]*8),
        "DEMO-FLAT": [100]*52, "DEMO-TREND": [95+i*.35 for i in range(52)]}

def ist_today():
    return datetime.now(IST).date()

def completed_through(now=None):
    now = now or datetime.now(IST)
    return now.date() - timedelta(days=int(now.time() < daytime(16)))

def normalize(candles, through=None):
    # Keep one finite, positive close per date; never include unfinished candles.
    days = {}
    for day, close in candles:
        try:
            d = day.astimezone(IST).date() if isinstance(day, datetime) and day.tzinfo else date.fromisoformat(str(day)[:10])
            c = float(close)
        except (TypeError, ValueError):
            continue
        if math.isfinite(c) and c > 0 and (through is None or d <= through):
            days[d] = c
    return sorted(days.items())

def calculate(candles, fast_window=6, slow_window=30):
    if not 0 < fast_window < slow_window:
        raise ValueError("Require 0 < fast < slow")
    points, events = [], []
    prefix = [0.0]
    prev = None
    for i, (day, close) in enumerate(candles, 1):
        prefix.append(prefix[-1] + close)
        fast = (prefix[i]-prefix[i-fast_window])/fast_window if i>=fast_window else None
        slow = (prefix[i]-prefix[i-slow_window])/slow_window if i>=slow_window else None
        points.append((day, close, fast, slow))
        if slow is None:
            continue
        diff = fast-slow
        sign = 0 if math.isclose(fast, slow, rel_tol=1e-12) else (1 if diff > 0 else -1)
        if prev is not None and sign and ((sign>0 and prev<=0) or (sign<0 and prev>=0)):
            events.append({"date":day, "kind":"Bullish" if sign>0 else "Bearish", "index":i-1})
        prev = sign
    recent = events[-1].copy() if events else None
    if recent:
        recent["sessions_ago"] = len(points)-1-recent["index"]
    return {"points": points, "recent": recent}

def public_rows(csv_path=None, reports=None):
    from nse_public import batch_prices
    through=completed_through()
    symbols,candles,dates,issues,note=batch_prices(through,ist_today(),csv_path,reports)
    rows,errors=[],[]
    for sym in symbols:
        clean=normalize(candles[sym],through)
        if len(clean)<31:
            errors.append(f"{sym}: fewer than 31 completed NSE closes.")
        elif clean[-1][0]!=dates[0]:
            errors.append(f"{sym}: latest NSE close missing.")
        else:
            rows.append(row_from(sym,clean))
    if not rows:
        raise ValueError("No NIFTY 100 symbols had enough usable NSE equity closes.")
    meta={"first":str(dates[-1]),"last":str(dates[0]),"sessions":len(dates),
          "note":note,"sources":issues,"stale":(through-dates[0]).days>4}
    return rows,errors,len(symbols),meta

def row_from(symbol, candles):
    if len(candles) < 31:
        raise ValueError("fewer than 31 completed candles")
    return {"symbol": symbol, **calculate(candles)}

def demo_rows():
    end = ist_today() - timedelta(days=1)
    days = []
    while len(days) < 52:
        if end.weekday() < 5:
            days.append(end)
        end -= timedelta(days=1)
    return [row_from(sym, list(zip(reversed(days), closes))) for sym,closes in DEMO.items()]

STYLE="""*{box-sizing:border-box}body{font:15px system-ui;background:#0e1623;color:#e8f0fa;margin:0}
main{max-width:1120px;margin:auto;padding:45px 25px}h1{font-size:clamp(2rem,5vw,3.2rem);margin:8px 0;letter-spacing:-.05em}h2{margin:20px 0 8px}p{color:#acbfd4;line-height:1.6}strong{color:#fff}a{color:#7bd7ed;text-decoration:none}a:hover{text-decoration:underline}
.badge,.tag{font-size:.8rem;border:1px solid #35516c;border-radius:99px;padding:5px 11px;display:inline-block;text-transform:uppercase;letter-spacing:.07em}.warning{color:#fcd287}.bull{color:#77e6ae}.bear{color:#ffaba7}
header,section{background:#142134;border:1px solid #263a51;border-radius:17px;padding:25px;margin-bottom:18px}.metrics{display:flex;gap:12px;flex-wrap:wrap}.metric{min-width:110px;padding:12px;border:1px solid #30465e;border-radius:9px}.metric strong{font-size:1.5em;display:block}
table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap}th,td{padding:11px 12px;border-bottom:1px solid #2b3d53}th{font-size:.78rem;color:#abc0d3;text-transform:uppercase}.scroll{overflow:auto}summary{cursor:pointer}.button{display:inline-block;border:1px solid #436781;padding:8px 14px;border-radius:8px;margin:3px}svg{width:100%;background:#0e1827;border-radius:9px}small{color:#acbfd4}"""
def shell(title, inner):
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style><main>{inner}</main></html>')

def chart(row):
    pts=row["points"][-42:]; lo=min(x for p in pts for x in p[1:] if x is not None)
    hi=max(x for p in pts for x in p[1:] if x is not None)
    span=max(hi-lo,.01)
    def coords(j):
        return " ".join(f"{30+i*900/(len(pts)-1):.1f},{185-(p[j]-lo)/span*150:.1f}" for i,p in enumerate(pts) if p[j] is not None)
    content=''.join(f'<polyline points="{coords(j)}" fill="none" stroke="{color}" stroke-width="2.5"/>' for j,color in [(1,"#e8eef9"),(2,"#6ee2bb"),(3,"#ffb86f")])
    return (f'<svg role="img" aria-label="Price and moving-average chart" viewBox="0 0 960 220">{content}'
            f'<text fill="#acbfd4" x="30" y="211" font-size="13">{pts[0][0]}</text>'
            f'<text fill="#acbfd4" x="850" y="211" font-size="13">{pts[-1][0]}</text></svg>'
            '<p>White: close · Green: 6-day SMA · Orange: 30-day SMA</p>')

def dashboard(rows, errors, total, mode, asof, direction, sym, meta=None):
    data=[r for r in rows if r["recent"]]
    data.sort(key=lambda r:(-r["recent"]["date"].toordinal(),r["symbol"]))
    bulls=sum(r["recent"]["kind"]=="Bullish" for r in data); bears=len(data)-bulls
    shown=[r for r in data if direction not in ("Bullish","Bearish") or r["recent"]["kind"]==direction]
    banner={"demo":"SYNTHETIC DEMO · NOT MARKET DATA",
            "public":"PUBLIC NSE END-OF-DAY DATA · NIFTY 100"}[mode]
    provenance=""
    if meta:
        provenance=(f'<p><strong>Latest NSE close: {escape(meta["last"])}</strong> · '
                    f'{int(meta["sessions"])} exchange sessions from {escape(meta["first"])}. '
                    f'{escape(meta["note"])} '
                    '<a href="https://www.nseindia.com/all-reports">NSE daily reports</a> · '
                    '<a href="https://www.niftyindices.com/indices/equity/broad-based-indices/nifty-100">NIFTY 100 constituents</a>. '
                    'Not live. Raw closes are not adjusted for corporate actions.</p>')
        if meta["stale"]: provenance+='<p class="warning">Latest available file is more than four calendar days old. Check the current NSE report.</p>'
        if meta["sources"]:
            provenance+='<details><summary>Daily file warnings</summary><ul>'+''.join(f'<li>{escape(x)}</li>' for x in meta["sources"])+'</ul></details>'
    top=(f'<header><span class="badge warning">{banner}</span><h1>6 / 30 Crossover Screener</h1>'
         '<p>Find and inspect the most recent 6-day and 30-day simple moving-average crossovers. Analysis only. This app cannot place trades.</p>'
         f'<div class="metrics"><div class="metric"><strong>{len(rows)}/{total}</strong>Scanned</div>'
         f'<div class="metric"><strong>{bulls}</strong>Bullish</div><div class="metric"><strong>{bears}</strong>Bearish</div>'
         f'<div class="metric"><strong>{len(errors)}</strong>Skipped</div></div><p>Last scan: {escape(asof)}</p>{provenance}</header>')
    match=next((r for r in rows if r["symbol"]==sym),None)
    block=f'<section><h2>{escape(match["symbol"])}</h2>{chart(match)}</section>' if match else ""
    head='<section><h2>Most recent crossover per symbol</h2><p><a class="button" href="/">All</a> <a class="button" href="/?side=Bullish">Bullish</a> <a class="button" href="/?side=Bearish">Bearish</a> <a class="button" href="/refresh">Refresh scan</a></p>'
    body=""
    for r in shown:
        sig=r["recent"]; p=r["points"][-1]; s=escape(r["symbol"]); kind=sig["kind"]
        body+=(f'<tr><td><a href="/?symbol={quote(r["symbol"],safe="")}">{s}</a></td><td class="{"bull" if kind=="Bullish" else "bear"}">{kind}</td>'
               f'<td>{sig["date"]}</td><td>{sig["sessions_ago"]}</td><td>{p[0]}</td><td>{p[1]:.2f}</td><td>{p[2]:.2f}</td><td>{p[3]:.2f}</td></tr>')
    table=(head+'<div class="scroll"><table><thead><tr><th>Symbol / Chart</th><th>Direction</th><th>Signal date</th><th>Sessions ago</th><th>Latest candle</th><th>Close</th><th>SMA 6</th><th>SMA 30</th></tr></thead><tbody>'
           +(body or '<tr><td colspan="8">No crossovers in this window.</td></tr>')+'</tbody></table></div></section>')
    err=(f'<section><details><summary>Skipped symbols ({len(errors)})</summary><ul>'+''.join(f'<li>{escape(x)}</li>' for x in errors)+'</ul></details></section>') if errors else ""
    return shell("Varsity SMA Screener",top+block+table+err+'<p>Signal dates use completed daily candles. The latest one can be old: check “sessions ago”. Practice tool, not investment advice or evidence of profitability.</p>')

class Data:
    def __init__(self, mode, csv_path, reports=None):
        self.mode=mode; self.csv=csv_path; self.reports=reports; self.lock=threading.Lock()
        self.snapshot=None; self.error=None; self.loading=False
    def start(self):
        with self.lock:
            if self.loading: return
            self.loading=True; self.error=None
        threading.Thread(target=self.scan,daemon=True).start()
    def scan(self):
        try:
            if self.mode=="public":
                rows,err,total,meta=public_rows(self.csv,self.reports)
            else:
                rows,err,total=demo_rows(),[],len(DEMO)
                meta=None
            self.snapshot=(rows,err,total,datetime.now(IST).strftime("%d %b %Y %H:%M IST"),meta)
        except ValueError as e:
            self.error=str(e)
        except Exception as e:
            self.error=f"{type(e).__name__}: could not finish scan. No private credentials were logged."
        finally:
            with self.lock: self.loading=False

def serve(args):
    data=Data(args.mode,args.constituents,args.reports)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*ignored): pass # No query strings or credentials in HTTP logs.
        def do_GET(self):
            path=urlsplit(self.path); q=parse_qs(path.query)
            if self.headers.get("Host","") not in (f"{HOST}:{args.port}",f"localhost:{args.port}"):
                self.send_error(400); return
            if path.path=="/health":
                self.respond(200,"ok","text/plain"); return
            if path.path=="/refresh":
                data.start(); self.send_response(303);self.send_header("Location","/");self.end_headers();return
            if path.path!="/": self.send_error(404);return
            if data.error:
                msg=escape(data.error)
                self.respond(200,shell("Scan problem",f'<header><h1>Scan could not finish</h1><p>{msg}</p><a href="/refresh">Retry</a></header>'));return
            if data.loading or not data.snapshot:
                self.respond(200,shell("Scanning",'<meta http-equiv="refresh" content="3"><header><h1>Scanning daily closes…</h1><p>This page updates automatically. The first public scan downloads and caches official daily reports.</p></header>'));return
            r,e,n,ts,meta=data.snapshot
            self.respond(200,dashboard(r,e,n,args.mode,ts,q.get("side",[""])[0],q.get("symbol",[""])[0],meta))
        def respond(self,code,body,mime="text/html"):
            b=body.encode()
            self.send_response(code); self.send_header("Content-Type",mime+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
            self.send_header("Referrer-Policy","no-referrer");self.send_header("Content-Length",str(len(b)));self.end_headers(); self.wfile.write(b)
    server=ThreadingHTTPServer((HOST,args.port),Handler)
    data.start()
    url=f"http://{HOST}:{args.port}"
    print(f"{args.mode.upper()} dashboard: {url}",flush=True)
    if args.open: threading.Timer(.2,lambda: webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest="command",required=True)
    s=commands.add_parser("serve");s.add_argument("--mode",choices=("public","demo"),default="public")
    s.add_argument("--constituents",help="Optional downloaded official NIFTY 100 CSV")
    s.add_argument("--reports",help="Use downloaded official NSE ZIPs from this directory in public mode")
    s.add_argument("--port",type=int,default=8767);s.add_argument("--open",action="store_true")
    a=p.parse_args()
    try:
        serve(a)
    except (ValueError,RuntimeError,OSError,ImportError) as e:
        print(str(e),file=sys.stderr);return 1
    return 0
if __name__=="__main__":
    raise SystemExit(main())
