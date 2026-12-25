"""Offline ORB fixtures. No real instrument, token or operating limit."""
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from screener import IST
from paper import brokers, orb, service as svc
from paper.engine import Blocked, equity, initial, fingerprint
from paper.orb_test import costs, trade

KEY = "NSE_EQ|INE000000000"
DAY = "2025-01-08"


def config(**changes):
    return dict(dict(strategy="orb", mode="paper", broker="upstox", instruments=[KEY],
                     sessions=[DAY], capital_paise=1000000, per_position_paise=200000,
                     max_shares=3, daily_loss_paise=20000, max_age_seconds=3, **costs("base")), **changes)


def dt(m):
    return datetime.fromtimestamp((brokers.millis(DAY) + m * 60000)/1000, IST)


def candles(short=False):
    b = {m:[10000, 10100, 9900, 10000] for m in range(555, 930, 5)}
    b[570] = [10000, 10100, 9800, 9850] if short else [10000, 10200, 9900, 10150]
    for m in range(575,930,5):
        b[m] = [9800, 9850, 9750, 9800] if short else [10200, 10250, 10150, 10200]
    return b


def tick(book, m, price, short=False, age=0, **limits):
    return orb.paper_tick(config(**limits), book, DAY, price, int(dt(m).timestamp()*1000)-age,
                          dt(m), orb.breakout(candles(short)))


class Candidate(unittest.TestCase):
    def test_strict_close(self):
        b = candles()
        for t in b:
            if t >= 570:
                b[t] = [10000, 10300, 9700, 10100]
        b[655][-1] = 10200
        self.assertIsNone(orb.breakout(b))
        b[650][-1] = 9800
        self.assertEqual(orb.breakout(b), dict(side=-1,end=655,hi=10100,lo=9900))

    def test_long_fill_target_dual(self):
        b = candles()
        b[580] = [10200, 10550, 10150, 10520]
        row = trade(b, costs("zero"))
        self.assertEqual((row["entry_paise"], row["exit_paise"], row["reason"]), (10200,10500,"target"))
        b[580][2] = 9899
        row = trade(b, costs("zero"))
        self.assertEqual(row["exit_paise"], 9900)
        self.assertTrue(row["dual_touch"])

    def test_short_stop_and_target(self):
        b = candles(True)
        b[575][2] = 9499
        self.assertEqual(trade(b, costs("zero"))["pnl_paise"], 300)
        b[575] = [9800, 10101, 9799, 9800]
        self.assertEqual(trade(b, costs("zero"))["pnl_paise"], -300)

    def test_time_exit(self):
        b = candles()
        b[915] = [10210, 10540, 9700, 10300]
        r = trade(b, costs("zero"))
        self.assertEqual((r["exit_bar"],r["exit_paise"],r["reason"]), (915,10210,"time"))

    def test_costs_and_intrabar_gap(self):
        b = candles()
        b[600] = [9800, 9910, 9760, 9800]
        r = trade(b, costs("base"))
        self.assertEqual((r["entry_paise"],r["exit_paise"],r["fee_paise"]), (10204,9797,9))
        self.assertEqual(r["pnl_paise"], -416)

    def test_missing_limits(self):
        for k in orb.FIELDS:
            with self.assertRaises((Blocked,TypeError)):
                fingerprint(config(**{k:None}))

    def test_no_stale_or_late_entry(self):
        b = initial()
        with self.assertRaises(Blocked):
            tick(b, 575, 10200, age=4000)
        self.assertFalse(tick(b,575,10200,age=1))
        self.assertFalse(tick(b,580,10200))
        self.assertFalse(tick(b,585,10200))

    def test_paper_short_pnl_and_lock(self):
        b = initial()
        entry = tick(b,575,9800,True)[0]
        self.assertEqual((entry["side"],entry["qty"],entry["price"]), ("SELL",3,9797))
        self.assertEqual(equity(b), 1000000 - 9 - 12)
        leave = tick(b,581,9400,True)[0]
        self.assertEqual((leave["side"],leave["reason"]), ("BUY","target"))
        self.assertEqual(b["cash"]-1000000, b["realized"])
        self.assertGreater(b["realized"],0)
        self.assertFalse(tick(b,585,9800,True))

    def test_paper_loss_and_time_exits(self):
        for m, p, reason in [(915,10200,"time"),(600,9900,"stop"),(585,1100,"daily loss")]:
            b = initial()
            self.assertTrue(tick(b,575,10200))
            self.assertEqual(tick(b,m,p)[0]["reason"],reason)
            self.assertEqual(b["locked"],reason=="daily loss")
            self.assertFalse(b["positions"])

    def test_intraday_brokers_filter_forming_bar(self):
        rows = list(candles().items())[:5]
        with patch.object(brokers,"request") as http:
            http.return_value = {"status":"success","data":{"candles":[
                [dt(t).isoformat(), *[a/100 for a in bar]] for t,bar in rows]}}
            b = brokers.intraday(config(), "dummy", DAY, 575)
            self.assertEqual(len(b),4)
            self.assertTrue(http.call_args.args[1].endswith("/minutes/5"))
            key = "NSE_42"
            data = [{"ts":int(dt(t).timestamp()), **dict(zip("ohlc",[a/100 for a in bar]))} for t,bar in rows]
            http.return_value = {"success":True,"data":{key:{"candles":data}}}
            c = config(broker="indmoney", instruments=[key])
            self.assertEqual(brokers.intraday(c,"dummy",DAY,575), b)
            self.assertIn("/5minute?",http.call_args.args[1])
            data.pop(1)
            with self.assertRaises(Blocked):
                brokers.intraday(c,"dummy",DAY,575)

    def test_worker_both_sides_with_restart(self):
        for short in (True, False):
            with tempfile.TemporaryDirectory() as tmp, patch.object(svc,"HOME",Path(tmp)), \
                    patch.object(svc,"now") as now, patch.object(brokers,"upstox") as quote, \
                    patch.object(brokers,"intraday",return_value=candles(short)):
                c = config()
                svc.write("plan.json", c)
                svc.write("approval", fingerprint(c))
                svc.write("upstox.token","dummy")
                ledger = svc.db()
                now.return_value = dt(575)
                quote.return_value = ({KEY:9800 if short else 10200}, {KEY:int(dt(575).timestamp()*1000)})
                svc.Worker(ledger).tick()
                ledger.db.close()
                ledger = svc.db()
                worker = svc.Worker(ledger)
                worker.tick()
                self.assertEqual(len(ledger.read()["positions"]),1)
                now.return_value = dt(915)
                quote.return_value = ({KEY:10000},{KEY:int(dt(915).timestamp()*1000)})
                worker.tick()
                self.assertEqual(ledger.db.execute("SELECT count(*) FROM fills").fetchone()[0],2)
                self.assertFalse(ledger.read()["positions"])
                ledger.db.close()

    @patch("paper.brokers.time.sleep")
    @patch("paper.brokers.request")
    def test_both_historical_adapters(self, request, sleep):
        t = dt(555)
        request.return_value = {"status":"success","data":{"candles":[[t.isoformat(),98,100,97,99,10,1]]}}
        up = brokers.historical_five("upstox",KEY,"dummy",DAY,DAY)
        self.assertIn("/minutes/5/",request.call_args.args[1])
        request.return_value = {"success":True,"data":{"NSE_1":{"candles":[
            dict(ts=int(t.timestamp()),o=98,h=100,l=97,c=99,v=10)]}}}
        ind = brokers.historical_five("indmoney","NSE_1","dummy",DAY,DAY)
        self.assertIn("/5minute?",request.call_args.args[1])
        self.assertEqual(up[0][2:],ind[0][2:])
        self.assertEqual(ind[0][0],t.isoformat())
