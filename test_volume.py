"""Tests for the independently approved volume profile and study."""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from paper import brokers, service, volume, volume_study
from paper.engine import Blocked, fingerprint, validate
from paper.orb_test import costs, trade
from test_orb import DAY, KEY, candles, config, dt


def example(short=False):
    bars = candles(short)
    bars[565][-1] = 9950 if short else 10050
    hist = [dict.fromkeys(volume.SLOTS, 100) for _ in range(20)]
    v = dict.fromkeys(volume.SLOTS, 100)
    v.update({t:200 for t in volume.OPENING})
    return bars, v, hist


def dates():
    return [str((dt(555)-timedelta(days=n)).date()) for n in range(20,-1,-1)]


def history():
    return [[(dt(m)-timedelta(days=n)).isoformat(), KEY, 100, 101, 99, 100, 100]
            for n in range(20,0,-1) for m in volume.SLOTS]


class RelativeVolume(unittest.TestCase):
    def test_thresholds_and_direction(self):
        for short in (False, True):
            b, v, h = example(short)
            self.assertEqual(volume.confirmed(b,v,h)["side"], -1 if short else 1)
            v[555] -= 1
            self.assertIsNone(volume.confirmed(b,v,h))
            v[555] += 1
            v[570] = 99
            self.assertIsNone(volume.confirmed(b,v,h))
            v[570] = 100
            b[565][-1] = 10000
            self.assertIsNone(volume.confirmed(b,v,h))

    def test_no_lookahead(self):
        b, v, h = example()
        b0, v0 = ({k:m for k,m in data.items() if k <= 570} for data in (b,v))
        v[575] = 1e12
        self.assertEqual(volume.features(b0,v0,h),volume.features(b,v,h))
        for session in h:
            session[575] = 1e9
        self.assertEqual(volume.features(b,v,h)["breakout_ratio"],1)
        h[0][570] = 100000
        self.assertTrue(volume.confirmed(b,v,h))

    def test_bad_baseline_and_signal(self):
        b, v, h = example()
        for value in [0, float("nan"), None, "42", -2, True]:
            v[570] = value
            with self.assertRaises(Blocked):
                volume.confirmed(b,v,h)
        with self.assertRaises(Blocked):
            volume.confirmed(*example()[:2], h[1:])
        del v[570]
        with self.assertRaises(Blocked):
            volume.confirmed(b,v,h)

    def test_reference_and_profile_isolation(self):
        days = dates()
        rows = history()
        self.assertEqual(volume.reference(days[:-1],rows)[0][555],100)
        for malformed in (rows[:-1], rows+[rows[0]]):
            with self.assertRaises(Blocked):
                volume.reference(days[:-1], malformed)
        c = config(strategy=volume.PROFILE, sessions=days)
        self.assertNotEqual(fingerprint(c),fingerprint(config(sessions=days)))
        with self.assertRaises(Blocked):
            validate(config(strategy=volume.PROFILE))
        with self.assertRaises(Blocked):
            service.check_session(c,dt(575)-timedelta(days=1))
        with self.assertRaises(Blocked):
            validate(config(strategy="micro_target",sessions=days))

    def test_original_and_experiment_separated(self):
        b,v,h = example()
        f = volume.features(b,v,h)
        f["close"] = 10180
        methods = volume_study.eligibility(f, 10000)
        self.assertIn("volume_trend",methods)
        self.assertIn("wide_small",methods)
        self.assertNotIn("payoff_room",methods)
        f["close"] = 10101
        self.assertTrue(volume.payoff_room(f))
        self.assertEqual(trade(b,costs("zero"))["reason"],"time")
        self.assertEqual(trade(b,costs("zero"),target_pct=10)["reason"],"target")

    def test_broker_volume_fields(self):
        bars,v,_ = example()
        rows = [[dt(t).isoformat(),*[p/100 for p in bars[t]], v[t]] for t in (555,560,565,570)]
        key = "NSE_100"
        c = config(strategy=volume.PROFILE, sessions=dates())
        with patch.object(brokers,"request") as request:
            request.return_value = dict(status="success",data={"candles":rows})
            b1,v1 = brokers.intraday(c,"dummy",DAY,575)
            self.assertEqual(v1[570],100)
            request.return_value = dict(success=True, data={key:{"candles":[
                dict(ts=int(dt(t).timestamp()),o=o,h=h,l=l,c=cl,v=vol)
                for t,(_,o,h,l,cl,vol) in zip([555,560,565,570],rows)]}})
            b2,v2 = brokers.intraday({**c,"broker":"indmoney","instruments":[key]},"dummy",DAY,575)
            self.assertEqual((b1,v1),(b2,v2))
            rows[0].pop()
            request.return_value = dict(status="success",data={"candles":rows})
            with self.assertRaises(Blocked):
                brokers.intraday(c,"dummy",DAY,575)

    def test_worker_exits_without_volume_reload(self):
        for short in (False, True):
            with tempfile.TemporaryDirectory() as tmp, patch.object(service,"HOME",Path(tmp)), \
                    patch.object(service,"now") as now, patch.object(brokers,"upstox") as quote, \
                    patch.object(brokers,"intraday") as barfeed, \
                    patch.object(brokers,"historical_five",return_value=history()) as past:
                c = config(strategy=volume.PROFILE, sessions=dates())
                service.write("plan.json",c)
                service.write("approval",fingerprint(c))
                service.write("upstox.token","dummy")
                db = service.db()
                b,v,_ = example(short)
                price = 9800 if short else 10200
                now.return_value = dt(575)
                quote.return_value = ({KEY:price},{KEY:int(dt(575).timestamp()*1000)})
                barfeed.return_value = b,v
                service.Worker(db).tick()
                self.assertEqual(db.read()["positions"][KEY]["side"],-1 if short else 1)
                past.side_effect = OSError("no historical data")
                now.return_value = dt(915)
                quote.return_value = ({KEY:10000},{KEY:int(dt(915).timestamp()*1000)})
                service.Worker(db).tick()
                self.assertFalse(db.read()["positions"])
                self.assertEqual(past.call_count,1)
                self.assertEqual(db.db.execute("SELECT count(*) FROM fills").fetchone()[0],2)
                db.db.close()

    def test_zero_trades_and_loss_accounting(self):
        self.assertIsNone(volume_study.metrics([],5)["win_pct"])
        a = [dict(net_bps=n,pnl_paise=n,dual_touch=False) for n in (5,-40,0,10)]
        stat = volume_study.metrics(a,5)
        self.assertEqual(stat["win_pct"],50)
        self.assertEqual(stat["profit_factor"],0.375)
        self.assertEqual(stat["bps_per_session"],-5)

    def test_study_replay_volume_calendar_and_panel(self):
        import csv
        from paper.view import research_panel
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"SAMPLE.csv"
            with path.open("w") as dest:
                writer = csv.writer(dest)
                writer.writerow(["date","open","high","low","close","volume"])
                for n in range(21,-1,-1):
                    b,v,h = example()
                    for m in volume.SLOTS:
                        writer.writerow([(dt(m)-timedelta(days=n)).isoformat(),
                                         *[p/100 for p in b[m]],100 if n else v[m]])
            audit, rows = volume_study.evaluate([path],DAY)
            self.assertEqual(audit["study"]["earlier"]["methods"]["volume_trend"]["base"]["trades"],0)
            self.assertEqual(audit["study"]["test"]["methods"]["volume_trend"]["base"]["trades"],1)
            self.assertIn("Volume + direction",research_panel(audit))
            self.assertTrue(all(r["symbol"]=="NSE:SAMPLE" for r in rows))
            audit, _ = volume_study.evaluate([path],DAY,[DAY, DAY])
            self.assertEqual(audit["study"]["test"]["sessions"],0)

    def test_target_comparison_uses_same_entry_and_stop(self):
        b, _, _ = example()
        rows = [trade(b,costs("base"),target_pct=target) for target in (10,15,25,150)]
        self.assertEqual(len({r["entry_paise"] for r in rows}),1)
        self.assertEqual(len({r["stop"] for r in rows}),1)
        self.assertEqual(rows[0]["target_paise"]-rows[0]["entry_paise"],20)
        self.assertEqual(rows[-1]["target_paise"]-rows[-1]["entry_paise"],300)
