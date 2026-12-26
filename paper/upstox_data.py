"""Private read-only Upstox candle download. Independent of the paper worker."""
import calendar
import csv
import fcntl
import gzip
import io
import json
import math
import os
import re
import socket
import ssl
import sys
import time
from datetime import datetime
from http.client import HTTPSConnection, HTTPException
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from screener import IST
from . import brokers, service
from .engine import Blocked, require
from .forward import RESEARCH
from .upstox_ids import HISTORICAL

YEAR = 2026
END = "2026-12-24"
PROBE = "2026-09-24"
LIMIT = 200_000_000


class ListingConflict(Blocked):
    pass


def instrument_map():
    # Download the exchange master separately. Never send credentials to the CDN.
    conn = HTTPSConnection("assets.upstox.com", timeout=35, context=brokers.tls())
    try:
        conn.request("GET", "/market-quote/instruments/exchange/NSE.json.gz")
        res = conn.getresponse()
        require(res.status == 200, f"listing HTTP {res.status}")
        raw = res.read(32_000_001)
        require(len(raw) <= 32_000_000, "instrument file too large")
    finally:
        conn.close()
    if raw.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw = stream.read(LIMIT + 1)
    require(len(raw) <= LIMIT, "instrument expansion too large")
    return resolve(json.loads(raw), allow_snapshot=True)


def resolve(items, allow_snapshot=False):
    require(set(HISTORICAL) == set(RESEARCH), "listing configuration")
    expected = {s:"NSE_EQ|" + HISTORICAL[s] for s in RESEARCH}
    require(len(set(expected.values())) == len(RESEARCH), "listing configuration")
    keys = {}
    for row in items:
        symbol = row.get("trading_symbol")
        if (symbol not in expected or row.get("segment") != "NSE_EQ"
                or row.get("instrument_type") != "EQ"):
            continue
        if (row.get("instrument_key") != expected[symbol]
                or row.get("isin", HISTORICAL[symbol]) != HISTORICAL[symbol]):
            raise ListingConflict("listing conflict for " + symbol)
        keys[symbol] = expected[symbol]
    missing = sorted(set(RESEARCH) - keys.keys())
    if missing and not allow_snapshot:
        raise Blocked("incomplete exchange mapping")
    return expected, missing


def study_keys():
    try:
        keys, missing = retry(instrument_map)
    except (ListingConflict, ssl.SSLError, brokers.Authentication):
        raise
    except (OSError, HTTPException, ValueError, EOFError, Blocked) as exc:
        # Only a public reference file can fall back to the fixed historical list.
        # Authenticated requests never switch hosts, providers or credentials.
        reason = str(exc) if type(exc) is Blocked and str(exc).startswith("listing HTTP ") else type(exc).__name__
        print(f"Public instrument file unavailable ({reason}). Using historical NSE identifiers.", flush=True)
        keys, missing = resolve([], allow_snapshot=True)
    print(f"Identifiers checked against current list: {len(keys)-len(missing)}. "
          f"Historical listing only: {len(missing)}.", flush=True)
    return keys, missing


def windows():
    for month in range(1, 13):
        first = f"{YEAR}-{month:02d}-01"
        last = f"{YEAR}-{month:02d}-{calendar.monthrange(YEAR, month)[1]}"
        yield first, min(last, END)


def validate_rows(rows, start, end):
    found = {}
    for bar in rows:
        dt = datetime.fromisoformat(bar[0])
        require(dt.tzinfo is not None, "missing time zone")
        dt = dt.astimezone(IST)
        require(start <= str(dt.date()) <= end, "out-of-window candle")
        if not 555 <= dt.hour*60 + dt.minute < 930:
            continue
        require(dt not in found and dt.minute % 5 == dt.second == dt.microsecond == 0,
                "invalid time or duplicate")
        values = bar[1:6]
        require(len(values) == 5 and all(type(x) in (float, int) and math.isfinite(x) for x in values),
                "invalid numeric data")
        o, h, low, close, volume = values
        require(0 < low <= min(o, close) <= max(o, close) <= h and volume >= 0, "bad OHLCV")
        found[dt] = [dt.isoformat(), *values]
    require(found, "no regular candles")
    return [found[t] for t in sorted(found)]


def fetch(key, start, end):
    require(re.fullmatch(r"NSE_EQ\|INE[A-Z0-9]{9}", key), "bad instrument")
    require(start <= end < str(datetime.now(IST).date()), "only completed historical dates")
    path = "/v3/historical-candle/" + quote(key, safe="") + f"/minutes/5/{end}/{start}"
    response = brokers.request("api.upstox.com", path, service.secret("upstox"))
    require(response.get("status") == "success", "history rejected")
    return validate_rows(response["data"]["candles"], start, end)


def retry(fn, *args):
    for attempt in range(3):
        try:
            return fn(*args)
        except (socket.gaierror, ssl.SSLError, brokers.Authentication):
            raise
        except (TimeoutError, ConnectionError, HTTPException, Blocked) as exc:
            if isinstance(exc, Blocked) and str(exc) not in (
                    "API returned HTTP 429", "API returned HTTP 500", "API returned HTTP 502",
                    "API returned HTTP 503", "API returned HTTP 504"):
                raise
            if attempt == 2:
                raise
            time.sleep((3, 12)[attempt])


def safe_folder(path):
    path.mkdir(mode=0o700, exist_ok=True)
    require(path.is_dir() and not path.is_symlink() and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077, "unsafe cache directory")
    return path


def save_csv(path, rows):
    with NamedTemporaryFile("w", dir=path.parent, delete=False, newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "open", "high", "low", "close", "volume"])
        w.writerows(rows)
    os.replace(f.name, path)


def download():
    print("Checking the Upstox historical data endpoint...", flush=True)
    bars = retry(fetch, "NSE_EQ|INE002A01018", PROBE, PROBE)
    print("Upstox returned", len(bars), "five-minute RELIANCE candles. Checking the NSE instrument list.", flush=True)
    service.write("upstox-check.json", dict(at=service.now().isoformat(), sample_bars=len(bars),
                                           state="history accepted"))
    keys, fallback = study_keys()
    root = safe_folder(service.HOME / "upstox-2026")
    cache = safe_folder(root / "months")
    for i, symbol in enumerate(RESEARCH, 1):
        key = keys[symbol]
        rows = []
        print(f"{i}/{len(keys)}  {symbol}", flush=True)
        service.write("upstox-check.json", dict(at=service.now().isoformat(), state="downloading",
                      sample_bars=len(bars), current=symbol, completed=i-1, historical_only=fallback))
        for start, end in windows():
            path = cache / f"{symbol}-{key[7:]}-{start}-{end}.json"
            if path.is_file() and not path.is_symlink():
                batch = validate_rows(json.loads(path.read_text()), start, end)
            else:
                time.sleep(.6)
                batch = retry(fetch, key, start, end)
                service.write(str(path.relative_to(service.HOME)), batch)
            rows.extend(batch)
        save_csv(root / (symbol+".csv"), rows)
    service.write("upstox-check.json", dict(at=service.now().isoformat(), state="download complete",
                                           sample_bars=len(bars), instruments=keys, historical_only=fallback))
    print("Candle download complete. No orders or account requests were made.", flush=True)
    return root


def main():
    service.prepare()
    with (service.HOME / "upstox-download.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        service.write("upstox-check.json", dict(at=service.now().isoformat(), state="starting"))
        try:
            download()
            from .upstox_review import review
            review()
        except Exception as exc:
            message = "Validation stopped (" + type(exc).__name__ + ")."
            if isinstance(exc, ListingConflict):
                message = str(exc)
            elif type(exc) is Blocked and (str(exc).startswith("API returned HTTP ") or str(exc) in
                    ("bad OHLCV", "missing time zone", "out-of-window candle", "invalid numeric data",
                     "no regular candles", "invalid time or duplicate", "history rejected",
                     "bad instrument", "missing or invalid token", "unsafe token permissions")):
                message = str(exc)
            if isinstance(exc, socket.gaierror):
                message = "DNS unavailable. Check the Mac network connection."
            elif isinstance(exc, brokers.Authentication):
                message = "Upstox denied access. Check the Analytics token in the local prompt."
            elif isinstance(exc, ssl.SSLError):
                message = "TLS verification failed. Check your clock and trust settings."
            elif isinstance(exc, (TimeoutError, HTTPException, ConnectionError)):
                message = "Network interrupted. Run again to resume."
            state = service.read("upstox-check.json")
            if state["state"] == "download complete":
                message = "Files downloaded. Offline report failed validation. Review data coverage."
                state.update(review_error=type(exc).__name__, message=message)
            else:
                state.update(error=type(exc).__name__, message=message)
            service.write("upstox-check.json", state)
            raise SystemExit(message) from None


if __name__ == "__main__":
    try:
        main()
    except BlockingIOError:
        sys.exit("Another Upstox download is running.")
    except Exception as error:
        sys.exit("Stopped safely (" + type(error).__name__ + ").")
