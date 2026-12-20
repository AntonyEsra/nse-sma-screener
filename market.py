"""NSE end-of-day research. No orders."""
import csv, io, json, time, zipfile, zlib
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import numpy as np
from nse_public import download, FetchError, CANDLE_URL

CACHE = Path('.reports')
OUT = Path('docs/market.json')
SERIES = 'EQ BE BZ SM ST SZ'.split()


def parse(blob, day):
    rows = {}
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith('.csv')]
        if len(files) != 1 or files[0].file_size > 20000000:
            raise ValueError('Unexpected archive')
        for r in csv.DictReader(io.StringIO(archive.read(files[0]).decode('utf-8-sig'))):
            if r['TradDt'].strip() != str(day):
                raise ValueError('Wrong session')
            series = r['SctySrs'].strip()
            isin = r['ISIN'].strip()
            if series not in SERIES or not isin.startswith('INE'):
                continue
            key = (r['TckrSymb'].strip(), series, isin)
            if key in rows:
                raise ValueError('Duplicate security')
            try:
                o,h,l,c,v = [float(r[k]) for k in
                             ('OpnPric','HghPric','LwPric','ClsPric','TtlTradgVol')]
                if not (0 < l <= min(o,c) <= max(o,c) <= h < 1e8 and 0 < v < 1e13):
                    raise ValueError
                rows[key] = o,h,l,c,v
            except (ValueError,TypeError):
                rows[key] = None
    if sum(bool(x) for x in rows.values()) < 1400:
        raise ValueError('Incomplete report')
    return rows


def fetch(day):
    file = CACHE / str(day)
    if file.exists():
        try:
            return parse(file.read_bytes(), day)
        except (ValueError, zipfile.BadZipFile):
            file.unlink()

    # The archive can return a successful HTTP response with no usable ZIP.
    # Retry it, but never substitute an older close for an unverified session.
    url = CANDLE_URL.format(ymd=day.strftime('%Y%m%d'))
    backoff = (0.45, 2.5, 5.0, 10.0)
    last_error = None
    invalid_report = False
    for delay in backoff:
        time.sleep(delay)
        try:
            blob = download(url)
        except FetchError as exc:
            if exc.status == 404 and not invalid_report:
                return None
            last_error = exc
            continue
        try:
            rows = parse(blob, day)
        except (ValueError, zipfile.BadZipFile) as exc:
            invalid_report = True
            last_error = exc
            continue
        file.write_bytes(blob)
        return rows

    reason = f'{type(last_error).__name__}: {last_error}'
    raise RuntimeError(
        f'NSE report for {day} could not be validated after {len(backoff)} attempts '
        f'({reason}); retained the last published snapshot.'
    ) from last_error

def simulate(bars, seed, days, entry, stop, target):
    # Resample whole OHLC sessions relative to the previous close.
    factors = bars[1:,:4] / bars[:-1,3,None]
    if days == 1:
        factors = bars[:,:4] / bars[:,0,None]
    rng = np.random.default_rng(seed)
    prices = np.full(2000, float(entry))
    active = np.ones(2000, dtype=bool)
    wins = losses = 0
    for _ in range(days):
        o,h,l,c = (prices[:,None] * factors[rng.integers(len(factors),size=len(prices))]).T
        lost = active & (l <= stop) & (o < target)
        won = active & ~lost & (h >= target)
        wins += int(won.sum())
        losses += int(lost.sum())
        active &= ~(lost | won)
        prices = c
    return [round(n/20,1) for n in (wins, losses, int(active.sum()))]


def analyse(key, history):
    symbol, series, isin = key
    row = dict(s=symbol, board=series, close=history[-1][3] if history[-1] else None)
    if not all(history):
        return dict(row, reason='Missing trades or short history')
    bars = np.array(history, dtype=float)
    o,h,l,c,v = bars.T
    if np.max(abs(np.diff(c)/c[:-1])) > .25:
        return dict(row, reason='Large move • check corporate actions')
    atr = np.maximum(h[1:],c[:-1]) - np.minimum(l[1:],c[:-1])
    a = atr[-14:].mean()
    fast, slow = c[-6:].mean(), c[-30:].mean()
    up = fast > slow
    cross = up and c[-7:-1].mean() <= c[-31:-1].mean()
    volume = v[-1]/v[-21:-1].mean()
    breakout = c[-1] > h[-21:-1].max()
    narrow = (h-l)[-1] == (h-l)[-7:].min()
    row.update(atr=round(a,3), rv=round(volume,2), trend='New cross' if cross else 'Up' if up else 'Down / flat',
               setup='Breakout' if breakout else 'Narrow 7' if narrow else 'Trend' if up else 'Below trend')
    if series != 'EQ':
        return dict(row, reason='Review lot and settlement restrictions')
    if np.median((c*v)[-20:]) < 1e7 or a <= 0:
        return dict(row, reason='Thin trading or flat range')
    if not up or c[-1] <= fast:
        return dict(row, reason='Trend filter')
    seed = zlib.crc32(isin.encode())
    for mode, days in [('swing',10), ('day',1)]:
        width = 5 if days > 1 else 1
        entry = round(float(max(h[-width:]) + .05*a),2)
        risk = max(a*(1.2 if days>1 else .45), entry - min(l[-width:]))
        reach = max(h[-width:])-min(l[-width:])
        target = round(float(entry + min(2*reach, a*(4 if days>1 else 1.1))),2)
        stop = round(float(entry - risk),2)
        cost = .002*entry
        if not 0 < stop < entry < target or target-entry <= cost:
            continue
        rr = (target-entry-cost)/(entry-stop+cost)
        row[mode] = dict(entry=entry, stop=stop, target=target, rr=round(rr,2),
                         mc=simulate(bars,seed,days,entry,stop,target))
    return row


def build(today):
    CACHE.mkdir(exist_ok=True)
    reports = {}
    for offset in range(100):
        day = today - timedelta(days=offset)
        rows = fetch(day)
        if rows:
            reports[str(day)] = rows
        if len(reports) == 45:
            break
    if len(reports) != 45:
        raise RuntimeError('Insufficient sessions')
    latest = next(iter(reports))
    if (today - datetime.fromisoformat(latest).date()).days > 4:
        raise RuntimeError('No recent close')
    previous = json.loads(OUT.read_text()) if OUT.exists() else {}
    if previous.get('date','') > latest:
        raise RuntimeError('Refusing rollback')
    sessions = list(reversed(reports.values()))
    if len(sessions[-1]) < .9*np.median([len(x) for x in sessions]):
        raise RuntimeError('Coverage drop')
    rows = [analyse(k,[x.get(k) for x in sessions]) for k in sorted(sessions[-1])]
    if sum("trend" in r for r in rows) < 500:
        raise RuntimeError('Check coverage or market conditions')
    tmp = OUT.with_suffix('.tmp')
    tmp.write_text(json.dumps(dict(date=latest, sessions=list(reports), rows=rows),
                              allow_nan=False,separators=(',',':')))
    tmp.replace(OUT)
    for p in CACHE.glob('????-??-??'):
        if p.name < min(reports):
            p.unlink()


if __name__ == '__main__':
    build(datetime.now(ZoneInfo('Asia/Kolkata')).date())
