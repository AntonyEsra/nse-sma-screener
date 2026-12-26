"""Read-only exchange data. One independent, manual Upstox sandbox probe."""
import json
import logging
import re
import socket
import ssl
import time
from datetime import datetime, timedelta
from http.client import HTTPSConnection
from urllib.parse import quote, urlencode

import certifi
from websockets.sync.client import connect

from screener import IST
from .engine import Blocked, paise, parse_day, require


class Authentication(Blocked):
    pass


def tls():
    return ssl.create_default_context(cafile=certifi.where())


def history_error(response):
    """Keep only a syntactically valid vendor code, never the response body."""
    reason = "API returned HTTP 400"
    try:
        data = json.loads(response.read(16384))
        code = data["errors"][0]["errorCode"]
        if isinstance(code, str) and re.fullmatch(r"UDAPI[0-9]{4,8}", code):
            return reason + " " + code
    except (ValueError, TypeError, KeyError, IndexError, RecursionError):
        pass
    return reason


def request(host, path, token, payload=None):
    # No redirects, no account access and no configurable order destinations.
    allowed = (host == "api.upstox.com" and path.startswith(("/v3/historical-candle/", "/v3/market-quote/quotes?"))
               or host == "api.indstocks.com" and path.startswith(("/market/historical/1day?", "/market/historical/5minute?")))
    sandbox = host == "api-sandbox.upstox.com" and path == "/v3/order/place"
    telegram = host == "api.telegram.org" and re.fullmatch(r"/bot[0-9]+:[\w-]+/sendMessage", path)
    require((allowed and payload is None) or ((sandbox or telegram) and payload is not None),
            "unsafe destination or verb")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if not telegram:
        require(re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", token or ""), "missing or invalid token")
        headers["Authorization"] = ("" if host == "api.indstocks.com" else "Bearer ") + token
    conn = HTTPSConnection(host, timeout=8, context=tls())
    try:
        conn.request("GET" if payload is None else "POST", path,
                     json.dumps(payload) if payload is not None else None, headers)
        response = conn.getresponse()
        if response.status in (401, 403):
            raise Authentication("authorization rejected")
        if response.status == 400 and host == "api.upstox.com" and path.startswith("/v3/historical-candle/"):
            raise Blocked(history_error(response))
        require(response.status == 200, "API returned HTTP " + str(response.status))
        data = response.read(4_000_001)
        require(len(data) <= 4_000_000, "response too large")
        return json.loads(data)
    finally:
        conn.close()


def millis(day):
    return int(datetime.combine(parse_day(day), datetime.min.time(), IST).timestamp() * 1000)


def history(broker, key, token, days):
    start, end = days[0], days[-1]
    require((parse_day(end) - parse_day(start)).days < 365, "split history into smaller windows")
    if broker == "upstox":
        path = f"/v3/historical-candle/{quote(key, safe='')}/days/1/{end}/{start}"
        data = request("api.upstox.com", path, token)
        require(data["status"] == "success", "history rejected")
        rows = []
        for bar in data["data"]["candles"]:
            dt = datetime.fromisoformat(bar[0])
            require(dt.tzinfo is not None, "no candle offset")
            rows.append((str(dt.astimezone(IST).date()), bar[1:5]))
    else:
        require(broker == "indmoney", "unknown broker")
        params = {"scrip-codes": key, "start_time": millis(start), "end_time": millis(end) + 86400000}
        data = request("api.indstocks.com", "/market/historical/1day?" + urlencode(params), token)
        require(data["success"] is True, "history rejected")
        rows = [(str(datetime.fromtimestamp(b["ts"], IST).date()),
                 [b["o"], b["h"], b["l"], b["c"]]) for b in data["data"][key]["candles"]]
    result = {}
    for day, values in rows:
        require(day not in result, "duplicate bar")
        o, h, low, close = map(paise, values)
        require(low <= min(o, close) <= max(o, close) <= h, "invalid OHLC")
        result[day] = [o, h, low, close]
    require(sorted(result) == list(days), "session gap or calendar mismatch")
    return result


def read_history(c, token, days):
    result = {}
    for key in c["instruments"]:
        result[key] = history(c["broker"], key, token, days)
        time.sleep(.55)
    return result


def upstox(keys, token):
    data = request("api.upstox.com", "/v3/market-quote/quotes?" +
                   urlencode({"instrument_key": ",".join(keys)}), token)
    require(data["status"] == "success", "quotes rejected")
    prices, stamps = {}, {}
    for row in data["data"].values():
        key = row["instrument_token"]
        require(key in keys and key not in prices, "bad instrument")
        prices[key] = paise(row["last_price"])
        stamps[key] = int(row["last_trade_time"])
    require(set(keys) == set(prices), "incomplete snapshot")
    return prices, stamps


class IndFeed:
    def __init__(self, keys, token):
        require(re.fullmatch(r"[a-zA-Z0-9._~+/=-]+", token or ""), "invalid token")
        self.keys = keys
        # No automatic redirect with an Authorization header.
        sock = socket.create_connection(("ws-prices.indstocks.com", 443), timeout=6)
        try:
            self.ws = connect("wss://ws-prices.indstocks.com/api/v1/ws/prices",
                              sock=sock, legacy=True, ssl=tls(), proxy=None,
                              additional_headers={"Authorization": token},
                              open_timeout=6, close_timeout=2, max_queue=32,
                              logger=logging.getLogger("paper.ind"))
            self.ws.send(json.dumps(dict(action="subscribe", mode="full",
                                         instruments=[k.replace("_", ":") for k in keys])))
        except Exception:
            sock.close()
            raise
        self.prices, self.stamps = {}, {}

    def snapshot(self):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            msg = json.loads(self.ws.recv(timeout=max(.01, deadline - time.monotonic())))
            require(msg.get("mode") == "full", "unexpected feed message")
            key = "NSE_" + str(msg["instrument"])
            require(key in self.keys, "instrument mismatch")
            self.prices[key] = paise(msg["data"]["ltp"])
            self.stamps[key] = msg["data"]["ltt"]
            if len(self.prices) == len(self.keys):
                return self.prices.copy(), self.stamps.copy()
        raise TimeoutError

    def close(self):
        self.ws.close()


def sandbox_probe(token, key, quantity, limit_paise, tag):
    require(re.fullmatch(r"NSE_EQ\|IN[A-Z0-9]{10}", key), "invalid sandbox key")
    require(type(quantity) is int and quantity > 0 and type(limit_paise) is int and limit_paise > 0,
            "invalid probe parameters")
    payload = dict(instrument_token=key, quantity=quantity, product="D", validity="DAY",
                   price=limit_paise / 100, tag=tag, order_type="LIMIT", transaction_type="BUY",
                   disclosed_quantity=0, trigger_price=0, is_amo=False, slice=False)
    r = request("api-sandbox.upstox.com", "/v3/order/place", token, payload)
    require(r.get("status") == "success" and r["data"]["order_ids"], "sandbox declined")


def telegram(token, chat, message):
    require(re.fullmatch(r"[1-9]\d+", chat), "private chat ID required")
    response = request("api.telegram.org", f"/bot{token}/sendMessage", None,
                       {"chat_id": chat, "text": message})
    require(response.get("ok") is True, "notification failed")

def intraday(c, token, day, completed_through):
    """Return the prefix of fully completed five-minute bars, never a forming close."""
    from .orb import minute, OPEN
    key = c["instruments"][0]
    if c["broker"] == "upstox":
        path = f"/v3/historical-candle/intraday/{quote(key, safe='')}/minutes/5"
        data = request("api.upstox.com", path, token)
        require(data["status"] == "success", "candles rejected")
        rows = [(datetime.fromisoformat(b[0]), b[1:6]) for b in data["data"]["candles"]]
    else:
        require(c["broker"] == "indmoney", "bad provider")
        params = {"scrip-codes":key, "start_time":millis(day) + OPEN * 60000,
                  "end_time":millis(day) + completed_through * 60000}
        data = request("api.indstocks.com", "/market/historical/5minute?" + urlencode(params), token)
        require(data["success"] is True, "candles rejected")
        rows = [(datetime.fromtimestamp(b["ts"], IST), [b[k] for k in ("o","h","l","c")]+[b.get("v")])
                for b in data["data"][key]["candles"]]
    from .volume import PROFILE, quantity
    with_volume = c.get("strategy") in (PROFILE, "gap_reversal_2x_v1")
    bars, volumes = {}, {}
    for dt, values in rows:
        require(dt.tzinfo is not None, "missing offset")
        dt = dt.astimezone(IST)
        m = minute(dt)
        if str(dt.date()) != day or not OPEN <= m < completed_through:
            continue
        require(m % 5 == dt.second == dt.microsecond == 0 and m not in bars, "invalid candle time")
        o,h,l,close = map(paise, values[:4])
        if with_volume:
            require(len(values) == 5, "missing signal volume")
            volumes[m] = quantity(values[4])
        require(l <= min(o,close) <= max(o,close) <= h, "bad candle")
        bars[m] = [o,h,l,close]
    require(sorted(bars) == list(range(OPEN, completed_through, 5)), "intraday history gap")
    return (bars, volumes) if with_volume else bars


def historical_five(broker, key, token, start, end):
    """Download past, completed dates only, in small nonoverlapping windows."""
    from .orb import OPEN, minute
    first, last = parse_day(start), parse_day(end)
    require(first <= last < datetime.now(IST).date(), "historical range only")
    pattern = {"upstox":r"NSE_EQ\|IN[A-Z0-9]{10}", "indmoney":r"NSE_[1-9]\d{0,9}"}
    require(broker in pattern and re.fullmatch(pattern[broker], key), "invalid instrument")
    output = {}
    while first <= last:
        stop = min(last, first + timedelta(days=4))
        if broker == "upstox":
            path = f"/v3/historical-candle/{quote(key, safe='')}/minutes/5/{stop}/{first}"
            data = request("api.upstox.com", path, token)
            require(data["status"] == "success", "candles rejected")
            rows = [(datetime.fromisoformat(b[0]), b[1:6]) for b in data["data"]["candles"]]
        else:
            params = {"scrip-codes":key, "start_time":millis(str(first)),
                      "end_time":millis(str(stop + timedelta(days=1)))}
            data = request("api.indstocks.com", "/market/historical/5minute?" + urlencode(params), token)
            require(data["success"] is True, "candles rejected")
            rows = [(datetime.fromtimestamp(b["ts"], IST), [b[k] for k in ("o","h","l","c","v")])
                    for b in data["data"][key]["candles"]]
        for dt, values in rows:
            require(dt.tzinfo is not None, "missing offset")
            dt = dt.astimezone(IST)
            if not OPEN <= minute(dt) < 930:
                continue
            require(first <= dt.date() <= stop and dt not in output, "duplicate or unrelated bar")
            require(len(values) == 5 and all(type(v) in (int,float) for v in values), "invalid OHLCV")
            output[dt] = [dt.isoformat(), key, *values]
        first = stop + timedelta(days=1)
        time.sleep(.55)
    require(output, "no data")
    return [output[t] for t in sorted(output)]
