"""Public NSE daily closes; prices are unadjusted and not live."""
from __future__ import annotations
import csv, io, json, math, os, re, subprocess, zipfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/".nse-public-cache"
INDEX_URLS=(
    "https://www.niftyindices.com/IndexConstituent/ind_nifty100list.csv",
    "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv",
)
REPORTS="https://www.nseindia.com/all-reports"
CANDLE_URL="https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip"
CURL="/usr/bin/curl" if Path("/usr/bin/curl").is_file() else "curl"
VALID_SYMBOL=re.compile(r"[A-Z0-9&_-]{1,24}")

class FetchError(OSError):
    def __init__(self, status, message):
        super().__init__(message); self.status=status

def download(url):
    # macOS Curl uses the OS trust store; TLS verification stays enabled.
    args=[CURL,"--silent","--show-error","--location","--max-redirs","2",
          "--proto","=https","--proto-redir","=https","--connect-timeout","5","--max-time","12",
          "--max-filesize","3000000","--user-agent","Mozilla/5.0","--write-out","\n%{http_code}",url]
    try: r=subprocess.run(args,capture_output=True,timeout=14)
    except (OSError,subprocess.TimeoutExpired) as exc:
        raise FetchError(0,"Network request could not complete") from exc
    data,_,status=r.stdout.rpartition(b"\n")
    code=int(status) if status.isdigit() else 0
    if r.returncode or code!=200:
        raise FetchError(code,f"Exchange download returned HTTP {code}" if code else "Secure connection failed")
    return data

def cache_write(path,val):
    CACHE.mkdir(mode=0o700,exist_ok=True)
    tmp=path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(val,separators=(",",":")),encoding="utf-8")
        tmp.replace(path)
    finally:
        if tmp.exists(): tmp.unlink()

def parse_members(blob):
    reader=csv.DictReader(io.StringIO(blob.decode("utf-8-sig")))
    if not reader.fieldnames or "Symbol" not in reader.fieldnames:
        raise ValueError("NIFTY 100 CSV needs a Symbol column.")
    rows=sorted({(r.get("Symbol") or "").strip().upper() for r in reader}-{""})
    if not 90 <= len(rows) <= 110 or any(not VALID_SYMBOL.fullmatch(x) for x in rows):
        raise ValueError("Unexpected NIFTY 100 membership file.")
    return rows

def members(asof,csv_path=None):
    if csv_path: return parse_members(Path(csv_path).read_bytes()), "Constituents: user-supplied NSE CSV."
    path=CACHE/"members.json"
    try:
        data=json.loads(path.read_text())
        values=data["symbols"]; when=date.fromisoformat(data["date"])
        if not 90<=len(values)<=110 or not all(VALID_SYMBOL.fullmatch(x) for x in values): raise ValueError
    except (OSError,KeyError,TypeError,ValueError):
        values,when=[],None
    if when==asof: return values, f"Constituents downloaded {when}."
    for url in INDEX_URLS:
        try:
            current=parse_members(download(url))
            cache_write(path,{"date":str(asof),"symbols":current})
            return current,f"Constituents downloaded {asof}."
        except (OSError,ValueError): pass
    if when and values:
        return values, f"Using cached NIFTY 100 membership from {when}; exchange list unavailable."
    raise ValueError("Could not retrieve the official NIFTY 100 list. Try again or provide its CSV with --constituents.")

def parse_report(blob, day):
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        files=[x for x in archive.infolist() if not x.is_dir() and x.filename.lower().endswith(".csv")]
        if len(files)!=1 or files[0].file_size>12_000_000:
            raise ValueError("Unexpected daily NSE report archive.")
        with archive.open(files[0]) as raw:
            reader=csv.DictReader(io.TextIOWrapper(raw,encoding="utf-8-sig",newline=""))
            required={"TradDt","TckrSymb","SctySrs","ClsPric"}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError("Unexpected daily NSE report columns.")
            values={}
            for r in reader:
                sym=(r.get("TckrSymb") or "").strip()
                if r.get("TradDt")!=str(day) or (r.get("SctySrs") or "").strip()!="EQ" or not VALID_SYMBOL.fullmatch(sym):
                    continue
                try: p=float(r["ClsPric"])
                except (TypeError,ValueError): continue
                if math.isfinite(p) and p>0: values[sym]=p
    if len(values)<500:
        raise ValueError(f"Missing or incomplete NSE equity data for {day}.")
    return values

def read_day(day,local_dir=None):
    url=CANDLE_URL.format(ymd=day.strftime("%Y%m%d"))
    if local_dir is not None:
        original=Path(local_dir)/url.rsplit("/",1)[1]
        if not original.is_file(): return None
        return parse_report(original.read_bytes(),day)
    path=CACHE/f"{day}.json"
    try:
        cached=json.loads(path.read_text())
        if len(cached)>=500: return cached
    except (OSError,ValueError,TypeError): pass
    try: raw=download(url)
    except FetchError as exc:
        if exc.status in (404,410): return None
        raise
    prices=parse_report(raw,day)
    cache_write(path,prices)
    return prices

def batch_prices(end, today, csv_path=None, local_dir=None, sessions=60):
    symbols,note=members(today,csv_path)
    candles={s:[] for s in symbols}; dates=[]; issues=[]
    # Check weekends too: an official special session can occur on weekends.
    def result(day):
        try:
            return day,read_day(day,local_dir),None
        except (OSError,ValueError,zipfile.BadZipFile) as err:
            return day,None,f"{day}: official daily file could not be read ({getattr(err,'status',None) or type(err).__name__})."

    candidates=[end-timedelta(days=i) for i in range(112)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for first in range(0,len(candidates),4):
            for d,values,err in pool.map(result,candidates[first:first+4]):
                if err:
                    issues.append(err)
                elif values:
                    dates.append(d)
                    for sym in symbols:
                        if sym in values: candles[sym].append((d,values[sym]))
                if len(dates)>=sessions: break
            if len(dates)>=sessions: break
            if len(issues)>=8 and not dates:
                raise ValueError("The public NSE archive could not be reached. Try again, or import official ZIP reports with --reports.")
    if len(dates)<31:
        raise ValueError(f"Only {len(dates)} NSE sessions available; need at least 31 completed closes.")
    return symbols,candles,dates,issues,note
