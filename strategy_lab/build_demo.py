"""Rebuild the static, synthetic-data-only display for GitHub Pages."""
from datetime import date, timedelta
from pathlib import Path
import math
from lab import render

def main():
    days=[]
    today=date(2025,1,2)
    while len(days)<100:
        if today.weekday()<5: days.append(today)
        today+=timedelta(days=1)
    sample={}
    for j in range(24):
        points=[]
        for i in range(len(days)):
            regime=.33*min(i,55)-.45*max(0,min(i-55,15))+.51*max(0,i-70)
            p=95+j*2+regime*(.6+(j%7)*.13)+2.2*math.sin(i*.41+j*.8)+.6*math.sin(i*.95+j)
            points.append(round(p,3))
        sample[f"DEMO-{j+1:02d}"]=points
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        draft=Path(t)/"demo.html"
        render(days,sample,"Synthetic prices only. No actual stocks, prices or performance results.",len(sample),"SYNTHETIC BROWSER DEMO",days[-1],draft)
        page=draft.read_text()
    page=page.replace('Historical review only. No live feed or automated orders.','Synthetic example — not real market data or a trading recommendation.')
    page=page.replace('<h1>NSE signal test</h1>','<h1>NSE Strategy Lab</h1>')
    page=page.replace('Raw closes can jump on splits, dividends and other actions.','When run on raw NSE closes, prices can jump on splits, dividends and other corporate actions.')
    menu='''<section aria-label="Demo controls"><h2>Try the cost scenarios</h2><label for="cost">Assumed cost per side</label>
<select id="cost"><option value="all">All scenarios</option><option value="10 bp">10 bp</option><option value="25 bp">25 bp</option><option value="50 bp">50 bp</option></select>
<p><a href="https://github.com/AntonyEsra/nse-sma-screener">View the Python source and local setup</a></p></section>'''
    page=page.replace('</header>','</header>'+menu,1)
    page=page.replace('</style>', 'a{color:#83dce9}select{font:inherit;margin-left:12px;padding:6px;border-radius:6px} @media(max-width:550px){section,header{padding:15px}td,th{font-size:12px;padding:4px}}</style>',1)
    page+='''<script>
const cost = document.querySelector('#cost');
cost.addEventListener('change', () => {
 for (const row of document.querySelectorAll('tbody tr')) {
  row.hidden = cost.value !== 'all' && row.cells[0].textContent !== cost.value;
 }
});
</script>'''
    out=Path(__file__).resolve().parent.parent/"docs"/"index.html"
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(page)
if __name__=="__main__": main()
