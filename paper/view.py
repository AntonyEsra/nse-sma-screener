"""Static, self-refreshing, local-only dashboard with no server or remote assets."""
from html import escape
from datetime import datetime
from screener import IST


def cash(n):
    return "—" if n is None else f"₹{n / 100:,.2f}"


def table(headers, rows, empty):
    header = "".join(f"<th>{escape(x)}</th>" for x in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(x))}</td>" for x in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>" if body else f"<p>{empty}</p>"


def activity(a):
    if not a:
        return ""
    rows = a["counts"]
    up, down = [sum(r[i] for r in rows) for i in (1, 2)]
    peak = max(1, max(max(r[1:]) for r in rows))
    chart = "".join(f'<div title="{escape(d)} · {u} bullish / {v} bearish">'
                    f'<i style="height:{u*48/peak}%"></i><b style="height:{v*48/peak}%"></b></div>'
                    for d, u, v in rows)
    return f"""<section><h2>Historical SMA crossovers <small>6 / 30 sessions</small></h2>
    <p>{a['complete']} complete instruments · {a['sessions']} cached sessions · {a['excluded']} excluded</p>
    <strong class="up">{up} bullish</strong> &nbsp; <strong class="down">{down} bearish</strong>
    <div class="chart">{chart}</div><footer><span>{rows[0][0]}</span>{rows[-1][0]}</footer>
    <p>Counts per session after warmup. No simulated fills from this study.</p></section>"""


def orb_report(r):
    if not r:
        return ""
    base = r["scenarios"]["base"]["holdout"]
    rows = [[label.capitalize(), f'{case["before"]["net_rupees"]:+.2f}',
             f'{case["holdout"]["net_rupees"]:+.2f}'] for label, case in r["scenarios"].items()]
    report = table(["Cost case", "Earlier ₹", "Holdout ₹"], rows, "")
    return f"""<section><h2>Opening range breakout <small>Historical test · {escape(r['symbol'])}</small></h2>
    <p>{r['first']} to {r['last']} · Holdout from {r['split']} · One hypothetical share per trade</p>
    {report}<p>Base holdout · {base['wins']} wins in {base['trades']} trades over {base['days']} sessions.
    Costs are illustrative. No operating capital or sizing is inferred.</p></section>"""


def render(data, audit, report=None):
    b = data["book"]
    nav = data["equity"]
    metrics = [("Paper equity", nav), ("Cash available", b["cash"]),
               ("Session P&L", None if nav is None else nav - b["baseline"]),
               ("Realized P&L", b["realized"] if nav is not None else None)]
    cards = "".join(f"<article>{label}<strong>{cash(v)}</strong></article>" for label, v in metrics)
    rows = [[k, p["qty"]*p.get("side", 1), cash(p["entry"]), cash(b["marks"][k]), cash(p["stop"]),
             cash(b["marks"][k]*p["qty"]*p.get("side", 1) - p["cost"]),
             datetime.fromtimestamp(b["stamps"][k]/1000, IST).strftime("%d %b %H:%M:%S")]
            for k, p in b["positions"].items()]
    pos = table(["Instrument", "Shares", "Entry", "Mark", "Stop", "Open P&L", "Last trade IST"],
                rows, "No open paper positions.")
    fills = table(["Order reference", "Shares", "Fill", "Fees", "Reason"],
                  [[r["id"], r["qty"], cash(r["price"]), cash(r["fee"]), r["reason"]]
                   for r in data["recent"]], "No simulated orders recorded.")
    brokers = "".join(f"<p>{label} <em>{'Token present' if data['tokens'][k] else 'No token'}</em></p>"
                      for label, k in [("Upstox", "upstox"), ("INDmoney", "indmoney")])
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<meta http-equiv="refresh" content="12"><title>Range · Paper desk</title><style>
*{{box-sizing:border-box}}body{{margin:0 auto;max-width:1160px;background:#0b131e;color:#ecf3fa;
font:15px -apple-system,system-ui,sans-serif;padding:4vw;font-variant-numeric:tabular-nums}}
header,footer,.bar,h2{{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}}
h1{{letter-spacing:-1.4px;font-size:32px;margin:0}}h2{{font-size:18px;margin:0 0 16px}}
header span,.up{{color:#58dbbb}}.down{{color:#ff987e}}.bar{{margin:24px 0;color:#ffcf84}}
p,small,footer,article,.bar span,th{{font-size:14px;color:#a9bbcc;font-weight:400}}
section,article{{border:1px solid #28394d;border-radius:14px;background:#111e2d;padding:22px;overflow:auto}}
section{{margin-bottom:16px}}article strong{{display:block;color:#fff;font-size:24px;margin-top:12px}}
.grid,.split{{display:grid;gap:16px;grid-template-columns:repeat(4,1fr);margin-bottom:16px}}
.split{{grid-template-columns:2fr 1fr;margin:0}}p{{line-height:1.5}}em{{float:right;font-style:normal;color:#ebf5ff}}
.chart{{display:flex;height:152px;background:linear-gradient(transparent 49.5%,#435567 50%,transparent 50.5%)}}
.chart div{{position:relative;flex:1}}i,b{{position:absolute;width:77%;border-radius:1px;bottom:50%;background:#58dbbb}}
b{{top:50%;background:#ff987e}}table{{width:100%;text-align:left;white-space:nowrap;border-collapse:collapse}}
th,td{{padding:10px;border-bottom:1px solid #293b50}}code{{color:#d2e6ff}}.warn{{color:#ff957e}}
@media(max-width:760px){{.grid{{grid-template-columns:1fr 1fr}}.split{{display:block}}article{{padding:14px}}}}
</style><header><h1>Range / Paper desk</h1><span>Live orders disabled</span></header>
<div class="bar"><strong id="state">{escape(data['status'])}</strong>
<span>Worker heartbeat · {data['at'][:19].replace('T',' ')} IST</span></div>
<div class="grid">{cards}</div><div class="split">{orb_report(report) or activity(audit)}
<section><h2>Connections</h2>{brokers}<p>Telegram <em>{'Configured' if data['telegram'] else 'Off'}</em></p>
<p>Alerts queued <em>{data['pending']}</em></p>
<p>Emergency stop from the repository folder</p><code>.venv/bin/python -m paper kill</code></section></div>
<section><h2>Positions</h2>{pos}</section><section><h2>Recent paper fills</h2>{fills}</section>{activity(audit) if report else ""}
<script>function check(){{let age=Date.now()-Date.parse("{data['at']}");if(age>45000||age< -5000){{
let s=document.getElementById("state");s.textContent="Worker heartbeat stale · last saved snapshot";s.className="warn"}}}}
check();setInterval(check,3000)</script></html>"""
