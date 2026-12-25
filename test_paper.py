"""Fictional fixtures only. These settings never reach the deployed worker."""
import copy
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from screener import IST, calculate
from paper import brokers as api, service as svc
from paper.engine import Blocked, Ledger, equity, fingerprint, initial, signal, simulate, validate
from paper.replay import replay

KEY = "NSE_EQ|INE000000000"
DAYS = ["2025-01-0" + str(i) for i in (1, 2, 3, 6, 7, 8, 9)]
DAY = DAYS[4]
NOW = api.millis(DAY) + 36000000


def plan(**changes):
    c = dict(mode="paper", broker="upstox", instruments=[KEY], sessions=DAYS, fast=2, slow=3,
             indicator="SMA", enter="Bullish", exit="Bearish", sizing="whole_shares_fixed_cash",
             fill_rule="first_fresh_batch_after_daily_close", daily_action="flatten_paper_and_lock",
             capital_paise=100000, per_position_paise=60000, max_positions=1, stop_bps=500,
             daily_loss_paise=5000, fee_bps=10, fixed_fee_paise=4, slippage_bps=20,
             max_age_seconds=5)
    return {**c, **changes}


def step(b, p=10000, side="Bullish", stamp=NOW, day=DAY, at=None, **kwargs):
    return simulate(plan(**kwargs), b, day, {KEY:p}, {KEY:side}, {KEY:stamp}, stamp if at is None else at)


def bars():
    return {KEY:{d:[10000, max(10000, p), min(p, 10000), p]
                 for d, p in zip(DAYS, [11000, 10000, 9000, 12000, 12000, 9000, 11000])}}


class Rules(unittest.TestCase):
    def test_missing_or_live(self):
        for key in plan():
            c = plan()
            del c[key]
            with self.assertRaises(Blocked):
                validate(c)
        for c in [plan(mode="live"), plan(fee_bps=-1), plan(fast=3), plan(max_positions=True),
                  plan(daily_loss_paise=0), plan(exit="Bullish"), plan(slippage_bps=10000),
                  plan(sessions=DAYS[::-1]), plan(instruments=["bad"]), plan(unknown_rule=True)]:
            with self.assertRaises(Blocked):
                validate(c)

    def test_indicator(self):
        series = list(enumerate([110, 100, 90, 120]))
        for method in ("SMA", "EMA"):
            self.assertEqual(signal(series, plan(indicator=method)), "Bullish")
            self.assertIsNone(signal(series + [(4, 140)], plan(indicator=method)))
        with self.assertRaises(Blocked):
            signal(series[:2], plan())
        with self.assertRaises(ValueError):
            calculate(series, 0, 3)

    def test_costs_and_cash(self):
        b = initial()
        f = step(b)[0]
        self.assertEqual((f["price"], f["qty"], f["fee"]), (10020, 5, 55))
        self.assertEqual(b["cash"], 49845)
        self.assertEqual(equity(b), 99845)
        self.assertEqual(step(b, 11000, "Bearish", NOW+1)[0]["price"], 10978)
        self.assertEqual(b["cash"], 104676)
        self.assertEqual(b["realized"], 4676)
        self.assertEqual(b["fees"], 114)

    def test_stop_gap_and_no_reentry(self):
        b = initial()
        step(b)
        f = step(b, 9400, stamp=NOW+10)[0]
        self.assertEqual((f["reason"], f["price"]), ("stop", 9381))
        self.assertFalse(b["locked"])
        self.assertFalse(step(b, 10000, stamp=NOW+11))

    def test_daily_marked_loss_and_reset(self):
        b = initial()
        step(b)
        self.assertEqual(step(b, 9000, stamp=NOW+20)[0]["reason"], "daily loss")
        self.assertTrue(b["locked"])
        self.assertFalse(step(b, stamp=NOW+21))
        self.assertTrue(step(b, day=DAYS[5], stamp=NOW+86400000))
        self.assertFalse(b["locked"])

    def test_too_little_capital_or_loss_budget(self):
        for settings in [dict(per_position_paise=99), dict(daily_loss_paise=50)]:
            b = initial()
            self.assertFalse(step(b, **settings))
            self.assertEqual(b["cash"], 100000)

    def test_stale_future_and_out_of_order(self):
        b = initial()
        step(b)
        before = copy.deepcopy(b)
        for ts, at in [(NOW, NOW+5001), (NOW+1, NOW), (NOW-1, NOW), (NOW, NOW)]:
            with self.assertRaises(Blocked):
                step(b, 9000, stamp=ts, at=at)
            self.assertEqual(before, b)
        with self.assertRaises(Blocked):
            step(b, stamp=NOW+1, stop_bps=200)

    def test_position_cap(self):
        other = "NSE_EQ|INE000000001"
        keys = [KEY, other]
        b = initial()
        args = [dict.fromkeys(keys, v) for v in (10000, "Bullish", NOW)]
        with self.assertRaises(Blocked):
            simulate(plan(instruments=keys), b, DAY, {KEY:10000}, *args[1:], NOW)
        fills = simulate(plan(instruments=keys), b, DAY, *args, NOW)
        self.assertEqual([f["instrument"] for f in fills], [KEY])

    def test_backtest_after_signal_only(self):
        data = bars()
        r = replay(plan(), data)
        self.assertEqual(r["fills"][0]["id"], f"{DAY}/{KEY}/BUY")
        self.assertEqual(r["fills"][0]["price"], 10020)
        self.assertEqual(r["fills"][1]["reason"], "daily loss")
        self.assertEqual((r["pnl_paise"], r["fees_paise"], r["max_drawdown_paise"]), (-309, 109, 10154))
        self.assertLess(r["pnl_paise"], 0)
        self.assertGreater(r["fees_paise"], 0)
        self.assertGreater(r["max_drawdown_paise"], 0)
        self.assertEqual(r, replay(plan(), data))
        del data[KEY][DAYS[2]]
        with self.assertRaises(Blocked):
            replay(plan(), data)


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(svc, "HOME", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.ledger = svc.db()
        self.addCleanup(self.ledger.db.close)
        self.worker = svc.Worker(self.ledger)
        self.t = datetime.fromtimestamp(NOW/1000, IST)
        t = patch.object(svc, "now", return_value=self.t)
        t.start()
        self.addCleanup(t.stop)
        svc.write("plan.json", plan())

    def enable_fixture(self, c=None):
        c = c or plan()
        svc.write("plan.json", c)
        svc.write("approval", fingerprint(c))
        svc.write(c["broker"] + ".token", "dummy")

    def test_no_auth_or_approval(self):
        with self.assertRaises(Blocked):
            self.worker.tick()
        svc.write("approval", fingerprint(plan()))
        with self.assertRaises(api.Authentication):
            self.worker.tick()
        self.enable_fixture()
        svc.write("plan.json", plan(stop_bps=300))
        with self.assertRaises(Blocked):
            self.worker.tick()
        self.assertIsNone(self.ledger.read()["profile"])

    @patch("paper.brokers.time.sleep")
    @patch("paper.brokers.request")
    def test_upstox_worker_database_recovery(self, http, wait):
        self.enable_fixture()
        candles = [[d+"T00:00:00+05:30", 100, 130, 80, p, 1, 0]
                   for d, p in zip(DAYS, [110, 100, 90, 120])]
        hist = {"status":"success", "data":{"candles":candles[::-1]}}
        quote = {"status":"success", "data":{"X":dict(instrument_token=KEY,
                  last_price=100, last_trade_time=str(NOW))}}
        http.side_effect = [hist, OSError(), hist, quote, quote, api.Authentication(), hist, quote]
        with self.assertRaises(OSError):
            self.worker.tick()
        self.assertFalse(self.ledger.read()["positions"])
        self.worker.disconnect()
        self.assertEqual(self.worker.tick(), "Paper running")
        self.worker.tick()
        before = self.ledger.read()
        with self.assertRaises(api.Authentication):
            self.worker.tick()
        self.assertEqual(before, self.ledger.read())
        new = svc.db()
        self.addCleanup(new.db.close)
        svc.Worker(new).tick()
        self.assertEqual(new.db.execute("SELECT COUNT(*) FROM fills").fetchone()[0], 1)
        self.assertEqual(new.read(), before)
        self.assertIn("NSE_EQ%7C", http.call_args_list[0].args[1])
        self.assertIn("/v3/market-quote/quotes?", http.call_args_list[3].args[1])

    @patch("paper.brokers.time.sleep")
    @patch("paper.brokers.socket.create_connection")
    @patch("paper.brokers.connect")
    @patch("paper.brokers.request")
    def test_indmoney_worker_exchange_timestamp(self, http, connect, sock, wait):
        key = "NSE_42"
        self.enable_fixture(plan(broker="indmoney", instruments=[key]))
        candles = [dict(ts=api.millis(d)//1000, o=100, h=130, l=80, c=p)
                   for d,p in zip(DAYS, [110, 100, 90, 120])]
        http.return_value = {"success":True, "data":{key:{"candles":candles}}}
        def msg(ts):
            return json.dumps(dict(instrument="42", mode="full", timestamp=NOW, data=dict(ltt=ts, ltp=100)))
        ws = connect.return_value
        ws.recv.side_effect = [msg(NOW-10000), msg(NOW)]
        with self.assertRaises(Blocked):
            self.worker.tick()
        self.assertFalse(self.ledger.read()["positions"])
        self.worker.tick()
        self.assertIn(key, self.ledger.read()["positions"])
        self.assertIn("NSE:42", ws.send.call_args.args[0])
        self.assertIn("end_time="+str(api.millis(DAY)), http.call_args.args[1])
        self.worker.disconnect()
        ws.close.assert_called_once()

    def test_transaction_rollback(self):
        self.ledger.db.execute("CREATE TRIGGER fault BEFORE INSERT ON fills BEGIN SELECT RAISE(ABORT, 'test'); END;")
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger.change(step)
        self.assertEqual(self.ledger.read(), initial())

    def test_stop_durable_and_dashboard(self):
        self.ledger.change(step)
        self.ledger.halt()
        new = svc.db()
        self.addCleanup(new.db.close)
        with self.assertRaises(Blocked):
            new.change(step)
        svc.publish(new, "Normal")
        self.assertEqual(svc.read("health.json")["status"], "Emergency stop")
        self.assertIn("Emergency stop", (svc.HOME/"dashboard.html").read_text())
        new.halt(False)
        self.assertFalse(new.change(step))

    def test_stop_during_request(self):
        self.enable_fixture()
        def stop(*args):
            self.ledger.halt()
            return {KEY:10000}, {KEY:NOW}
        with patch.object(api, "read_history", return_value=bars()), patch.object(api, "upstox", stop):
            with self.assertRaises(Blocked):
                self.worker.tick()
        self.assertFalse(self.ledger.read()["positions"])

    def test_bad_permissions(self):
        self.enable_fixture()
        (svc.HOME/"upstox.token").chmod(0o644)
        with self.assertRaises(Blocked):
            self.worker.tick()

    def test_session_gates(self):
        for dt in [self.t.replace(hour=8), self.t.replace(hour=16), self.t - timedelta(days=2)]:
            with self.assertRaises(Blocked):
                svc.check_session(plan(), dt)

    def test_no_production_order_transport(self):
        for host in ("api.indstocks.com", "api.upstox.com", "api-hft.upstox.com", "example.org"):
            with self.assertRaises(Blocked):
                api.request(host, "/v3/order/place", "dummy", {})
        with self.assertRaises(Blocked):
            api.request("api.upstox.com", "/v3/market-quote/quotes?", "dummy", {})

    @patch("paper.brokers.HTTPSConnection")
    def test_sandbox_telegram_and_auth_errors(self, conn):
        r = conn.return_value.getresponse.return_value
        r.status = 200
        r.read.return_value = b'{"status":"success","data":{"order_ids":["mock"]}}'
        api.sandbox_probe("dummy", KEY, 1, 100, "test")
        self.assertEqual(conn.call_args.args[0], "api-sandbox.upstox.com")
        self.assertEqual(conn.return_value.request.call_args.args[:2], ("POST", "/v3/order/place"))
        r.read.return_value = b'{"ok":true}'
        api.telegram("123:dummy", "123", "offline")
        self.assertEqual(conn.call_args.args[0], "api.telegram.org")
        r.status = 401
        with self.assertRaises(api.Authentication):
            api.upstox([KEY], "dummy")
        r.status = 302
        with self.assertRaises(Blocked):
            api.upstox([KEY], "dummy")


    def test_missing_ledger_fails_closed(self):
        (svc.HOME / "paper.sqlite").rename(svc.HOME / "saved")
        with self.assertRaises(Blocked):
            svc.db()
        self.assertFalse((svc.HOME / "paper.sqlite").exists())

    def test_failed_reauth_during_fetch(self):
        self.enable_fixture()
        def remove(*args):
            (svc.HOME / "upstox.token").unlink()
            return {KEY:10000}, {KEY:NOW}
        with patch.object(api, "read_history", return_value=bars()), patch.object(api, "upstox", remove):
            with self.assertRaises(api.Authentication):
                self.worker.tick()
        self.assertEqual(initial(), self.ledger.read())

    def test_indmoney_nonmatching_dates(self):
        with patch.object(api, "request", return_value={"success":True, "data":{"NSE_42":{"candles":[]}}}):
            with self.assertRaises(Blocked):
                api.history("indmoney", "NSE_42", "dummy", DAYS)

    def test_parallel_paper_requests(self):
        import concurrent.futures
        def purchase(_):
            db = svc.db()
            try:
                return len(db.change(step))
            finally:
                db.db.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(purchase, range(30))), 1)
        self.assertEqual(self.ledger.read()["cash"], 49845)

    def test_logging_excludes_auth(self):
        svc.write("upstox.token", "private-fixture-test")
        svc.publish(self.ledger, "No paper plan")
        for name in ("dashboard.html", "health.json"):
            self.assertNotIn("private-fixture-test", (svc.HOME / name).read_text())


class Paths(unittest.TestCase):
    def test_cash_conservation(self):
        import random
        rng = random.Random(2026)
        for _ in range(100):
            book = initial()
            seen = set()
            for i, d in enumerate(DAYS[4:]):
                for j in range(8):
                    stamp = api.millis(d) + 36000000 + j*1000
                    p = rng.randint(7500, 12000)
                    side = "Bullish" if i != 1 else "Bearish"
                    out = step(book, p, side, stamp, d)
                    for f in out:
                        self.assertNotIn(f["id"], seen)
                        seen.add(f["id"])
                    open_cost = sum(pos["cost"] for pos in book["positions"].values())
                    self.assertEqual(book["cash"] + open_cost, 100000 + book["realized"])
                    self.assertGreaterEqual(book["cash"], 0)
                    if book["locked"]:
                        self.assertFalse(book["positions"])
