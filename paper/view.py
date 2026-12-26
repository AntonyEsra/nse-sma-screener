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


def research_panel(report):
    """The panel can only describe simulations. It has no trading action."""
    if not report:
        return ""
    names = [("original", "Original breakout"),
             ("breakout_volume", "Breakout volume only"),
             ("volume_only", "Opening + breakout volume"),
             ("volume_trend", "Volume + direction"),
             ("payoff_room", "Payoff filter"),
             ("small_target", "¼ range target"),
             ("wide_small", "Wide range · 15% target"),
             ("micro_target", "Wide range · 10% target")]
    test = report["study"]["test"]
    rules = test["methods"]

    def fmt(number, percent=False):
        if number is None:
            return "—"
        return f"{number:.2f}%" if percent else f"{number:+.2f}"

    rows = []
    for key, name in names:
        r = rules[key]["base"]
        rows.append([name, f'{r["wins"]} / {r["trades"]}', fmt(r["win_pct"], True),
                     fmt(r["avg_win_bps"]), fmt(-r["avg_loss_bps"] if r["avg_loss_bps"] else None),
                     fmt(r["mean_bps"]), fmt(rules[key]["stress"]["mean_bps"])])
    stats = table(["Test", "Wins / trades", "Win rate", "Avg win", "Avg loss", "Mean net", "Stress net"],
                  rows, "No eligible trades")
    high = rules["micro_target"]["base"]
    updated = rules["volume_trend"]["base"]
    if not test["dates"]:
        return "<section><h2>Volume study</h2><p>No evaluation dates supplied.</p></section>"
    dates = escape(str(report["split"]))
    end = escape(max(str(f["last"]) for f in report["files"].values()))
    skip = report.get("excluded_dates")
    period = f" · Excludes {escape(str(skip[0]))} to {escape(str(skip[1]))}" if skip else ""
    color = "down" if (high["mean_bps"] or 0) < 0 else "up"
    return f"""<section><h2>Volume study <small>Historical simulations · no trading approval</small></h2>
    <p>{len(report['files'])} stocks · {test['dates']} dates · {dates} to {end}{period}</p>
    <p><strong class="{color}">10% target · {fmt(high['win_pct'],True)} wins · {fmt(high['mean_bps'])} bp per trade</strong>
    &nbsp; / &nbsp; Volume + direction · {fmt(updated['mean_bps'])} bp per trade</p>
    {stats}<p>Returns in basis points per trade, after 7 bp per side. Stress assumes 14 bp per side.
    Each stock is tested independently. Smaller targets use a fraction of the opening range.</p></section>"""


def forward_panel(report):
    if not report:
        return ""
    study = report["relaxed"]
    strict = report["strict"]
    dates = report["complete_basket_dates"]
    count = len(report["eligible_symbols"])
    stocks = len(report["audit"])

    def fmt(x):
        return "—" if x is None else f"{x:+.2f}"

    rows = []
    for key, label in [("reversal", "2× reversal"), ("high_volume", "4× reversal"),
                       ("gap_only", "Price only"), ("no_floor", "Volume rank only"),
                       ("impulse", "4× momentum")]:
        stats = study["rules"][key]
        b = stats["base"]
        bounds = stats["block_95"]
        ci = " to ".join(fmt(x) for x in bounds["mean_bps"]) if bounds else "—"
        rows.append([label, b["trades"], b["wins"], fmt(b["mean_bps"]), ci,
                     fmt(stats["stress"]["mean_bps"]), fmt(stats["delayed"]["mean_bps"]),
                     stats["missing_base"]])
    body = table(["Available stocks only", "Trades", "Wins", "Net bp", "95% interval", "Stress bp",
                  "Delayed bp", "Missing"], rows, "No signals in period.")
    return f"""<section><h2>New historical sample <small>Research only · no broker fills</small></h2>
    <p>{escape(str(study['first']))} – {escape(str(study['last']))} · {stocks} stocks · {count} evaluation dates</p>
    <p><strong>Complete basket</strong> · {int(dates)} eligible dates · {int(strict["trades"])} trades ·
    {fmt(strict["mean_bps"])} bp per trade. The paper worker requires all approved names and 20 consecutive
    valid reference sessions per stock.</p>
    <p class="warn">Diagnostic only. The table below allows a changing subset and skips unavailable histories.
    Its returns cannot be attributed to the complete basket.</p>
    {body}<p>Assumed 7 bp per side. Stress doubles costs. Delayed entries wait five minutes.
    Missing outcomes are excluded. Positive results can be sensitive to incomplete prices.</p></section>"""



def benchmark_panel(report):
    if not report:
        return ""
    sample = report["screened"]
    rows = []
    cases = [(sample["base"], "After screen"), (sample["stress"], "Doubled costs"),
             (sample["delayed"], "5 minutes late")]
    if "unrestricted" in report:
        cases.insert(0, (report["unrestricted"]["base"], "Every stock independently"))
    for b, label in cases:
        if b["trades"]:
            rows.append([label, b["wins"], b["trades"], f'{b["win_pct"]:.2f}%', f'{b["mean_bps"]:+.2f}'])
    stats = table(["Simulated breakout", "Wins", "Trades", "Win rate", "Net bp per trade"], rows,
                  "No simulated trades.")
    interval = sample["interval"]
    bounds = " to ".join(f"{x:+.2f}" for x in interval["mean_bps"]) if interval else "unavailable"
    return f"""<section><h2>Breakout after the 2× volume screen <small>Exploratory · historical only</small></h2>
    <p>{escape(str(report['stocks']))} stocks from {escape(str(report['start']))}. The screened version picks
    at most one stock, then waits for the original opening range breakout. The independent comparison can
    trade several stocks in a day.</p>{stats}<p>Screened mean · 95% interval in bp · {bounds}.
    This comparison used previously examined data. Performance varies across baskets.</p></section>"""



def edge_panel(report):
    if not report:
        return ""

    def bp(v):
        return "—" if v is None else f"{v:+.2f}"

    rows = []
    for basket in ("discovery", "replication", "confirmation", "recent", "holdout"):
        if basket not in report:
            continue
        data = report[basket]
        later = data["periods"].get("later")
        if not later:
            continue
        group = f"{basket.capitalize()} · {len(data['files'])} stocks"
        dates = f"{later['first']} – {later['last']}"
        for key, title in (("reversal", "2×"), ("high_volume", "4×")):
            r = later["rules"][key]
            b = r["base"]
            interval = r["block_95"]
            bounds = " to ".join(bp(x) for x in interval["mean_bps"]) if interval else "—"
            win = "—" if b["win_pct"] is None else f"{b['win_pct']:.2f}%"
            rows.append([group, title, b["trades"], win, bp(b["mean_bps"]), bounds,
                         bp(r["stress"]["mean_bps"]), bp(r["delayed"]["mean_bps"]), r["missing_base"], dates])
    stats = table(["Basket", "Volume", "Trades", "Win rate", "Net bp", "95% interval", "Stress bp",
                   "Late bp", "Missing", "Evaluation dates"], rows, "No evaluation dates supplied.")
    return f"""<section><h2>Opening gap reversal <small>Research only · no orders</small></h2>
    <p>One simulated trade per basket per day at most. The first five minutes must move against
    a gap larger than 1% and smaller than 10%. Rank by volume relative to the prior 20 openings.</p>
    {stats}<p>Average basis points per trade after hypothetical costs of 7 bp per side.
    Stress doubles costs. Late entries wait five minutes. Missing outcomes are excluded.
    The interval estimates uncertainty in the mean. Baskets can share dates.</p></section>"""



def render(data, audit, report=None, volume_report=None, edge_report=None, benchmark=None, fresh=None):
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
<div class="grid">{cards}</div>{forward_panel(fresh)}{edge_panel(edge_report)}{benchmark_panel(benchmark)}{research_panel(volume_report)}<div class="split">{orb_report(report) or activity(audit)}
<section><h2>Connections</h2>{brokers}<p>Telegram <em>{'Configured' if data['telegram'] else 'Off'}</em></p>
<p>Alerts queued <em>{data['pending']}</em></p>
<p>Emergency stop from the repository folder</p><code>.venv/bin/python -m paper kill</code></section></div>
<section><h2>Positions</h2>{pos}</section><section><h2>Recent paper fills</h2>{fills}</section>{activity(audit) if report else ""}
<script>function check(){{let age=Date.now()-Date.parse("{data['at']}");if(age>45000||age< -5000){{
let s=document.getElementById("state");s.textContent="Worker heartbeat stale · last saved snapshot";s.className="warn"}}}}
check();setInterval(check,3000)</script></html>"""
