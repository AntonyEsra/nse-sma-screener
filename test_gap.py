"""No network, credentials or live orders. Test amounts are synthetic paise."""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from paper import brokers, gap, orb, service, volume
from paper.engine import Blocked, fingerprint, initial, validate
from test_orb import DAY, KEY, config, dt
from test_volume import dates


def plan(**changes):
    key2 = KEY[:-1] + "1"
    p = config(strategy=gap.PROFILE, sessions=dates(), instruments=[KEY, key2],
               symbols={KEY:"ZTEST", key2:"ATEST"})
    return dict(p, **changes)


def past(k):
    return [[(dt(m)-timedelta(days=n)).isoformat(), k, 100, 101, 99, 100, 100]
            for n in range(20, 0, -1) for m in volume.SLOTS]


def opening(short=False, qty=200):
    return ({555:(10200, 10300, 10050, 10100) if short else (9800, 9950, 9700, 9900)},
            {555:qty})


def choose(c, short=False):
    return gap.select(c, {k:(10000, [100]*20) for k in c["instruments"]},
                      {k:opening(short) for k in c["instruments"]})


def tick(c, b, t, px, signal):
    return orb.paper_tick(c, b, DAY, px, int(dt(t).timestamp()*1000), dt(t), signal)


class GapTests(unittest.TestCase):
    def test_configuration(self):
        validate(plan())
        for override in [dict(mode="live"), dict(symbols={KEY:"ONLY"}), dict(daily_loss_paise=None),
                         dict(symbols=dict.fromkeys(plan()["instruments"], "DUPLICATE")),
                         dict(sessions=dates()[1:]), dict(instruments=[KEY, KEY]),
                         dict(max_age_seconds=0), dict(strategy="orb"),dict(broker="indmoney")]:
            with self.subTest(override=override), self.assertRaises(Blocked):
                validate(plan(**override))

    def test_history_fails_closed(self):
        ref = past(KEY)
        self.assertEqual(gap.reference(KEY, dates()[:-1], ref[::-1]), (10000, [100]*20))
        for sample in (ref[:-1], ref+[ref[0]], ref[1:]+[ref[1]]):
            with self.assertRaises(Blocked):
                gap.reference(KEY, dates()[:-1], sample)
        with self.assertRaises(Blocked):
            gap.reference("wrong", dates()[:-1], ref)
        with self.assertRaises(Blocked):
            gap.select(plan(), {KEY:(10000,[100]*20)}, {KEY:opening()})

    def test_stop_and_daily_accounting(self):
        for short in (False, True):
            c, b = plan(), initial()
            sig = choose(c, short)
            key = c["instruments"][1]
            self.assertEqual(sig["instrument"], key)
            px = 10100 if short else 9900
            first = tick(c,b,560,px,sig)
            self.assertEqual(first[0]["side"], "SELL" if short else "BUY")
            self.assertIsNone(b["positions"][key]["target2"])
            self.assertFalse(tick(c,b,585,9000 if short else 11000,None))
            exit_fill = tick(c,b,600,10350 if short else 9550,None)
            self.assertEqual(exit_fill[0]["reason"], "stop")
            self.assertEqual(b["cash"] - b["baseline"], b["realized"])
            self.assertFalse(b["positions"])
            self.assertFalse(tick(c,b,601,px,sig))

    def test_no_late_or_crossed_entry(self):
        c = plan()
        self.assertFalse(tick(c, initial(), 565, 9900, choose(c)))
        self.assertFalse(tick(c, initial(), 560, 9600, choose(c)))
        b = initial()
        b["killed"] = True
        with self.assertRaises(Blocked):
            tick(c, b, 560, 9900, choose(c))
        with self.assertRaises(Blocked):
            orb.paper_tick(c, initial(), DAY, 9900, int(dt(560).timestamp()*1000), dt(561), choose(c))

    def test_size_caps_and_loss_lock(self):
        c, b = plan(daily_loss_paise=250), initial()
        self.assertEqual(tick(c,b,560,9900,choose(c))[0]["qty"], 1)
        self.assertEqual(tick(c,b,590,9500,None)[0]["reason"], "daily loss")
        self.assertTrue(b["locked"])
        self.assertFalse(tick(c,b,591,9900,choose(c)))
        tiny = plan(daily_loss_paise=100)
        self.assertFalse(tick(tiny, initial(), 560, 9900, choose(tiny)))
        small = plan(per_position_paise=10000)
        self.assertEqual(tick(small,initial(),560,9900,choose(small))[0]["qty"], 1)

    def test_worker_lifecycle(self):
        for provider in ("upstox", "indmoney"):
            with self.subTest(provider=provider), tempfile.TemporaryDirectory() as tmp, \
                    patch.object(service, "HOME", Path(tmp)), patch.object(service, "now") as now, \
                    patch.object(brokers, "upstox") as q, patch.object(brokers, "IndFeed") as feed, \
                    patch.object(brokers, "historical_five") as history, patch.object(brokers, "intraday") as prefix:
                c = plan()
                if provider == "indmoney":
                    c = plan(broker="indmoney", instruments=["NSE_1", "NSE_2"],
                             symbols={"NSE_1":"ZTEST", "NSE_2":"ATEST"})
                    q = feed.return_value.snapshot
                key = c["instruments"][-1]
                service.write("plan.json", c)
                service.write(provider+".token", "dummy")
                db = service.db()
                worker = service.Worker(db)
                now.return_value = dt(555)
                with self.assertRaises(Blocked):
                    worker.tick()
                service.write("approval", fingerprint(c))
                history.side_effect = lambda _,k,*args:past(k)
                prefix.return_value = opening()
                self.assertEqual(worker.tick(), "Loading prior sessions")
                self.assertEqual(worker.tick(), "Waiting for opening candle")
                now.return_value = dt(560)
                self.assertEqual(worker.tick(), "Checking basket openings")
                q.return_value = ({key:9900}, {key:int(dt(560).timestamp()*1000)})
                worker.tick()
                self.assertFalse(db.read()["positions"])
                now.return_value = dt(560)+timedelta(seconds=2)
                q.return_value = ({key:9900}, {key:int(dt(560).timestamp()*1000)+1000})
                worker.tick()
                self.assertEqual(set(db.read()["positions"]), {key})
                worker.disconnect()
                db.db.close()
                db = service.db()
                worker = service.Worker(db)
                history.side_effect = AssertionError("cannot wait for history on exit")
                q.side_effect = brokers.Authentication("expired")
                with self.assertRaises(brokers.Authentication):
                    worker.tick()
                worker.disconnect()
                q.side_effect = None
                now.return_value = dt(915)
                q.return_value = ({key:10100}, {key:int(dt(915).timestamp()*1000)})
                worker.tick()
                self.assertFalse(db.read()["positions"])
                self.assertEqual(worker.tick(), "Gap strategy finished for today")
                self.assertEqual(db.db.execute("SELECT count(*) FROM fills").fetchone()[0], 2)
                self.assertEqual(history.call_count, 2)
                db.db.close()

class ForwardTests(unittest.TestCase):
    def test_archive_timestamp_and_completeness(self):
        import zipfile
        from paper.forward import archive
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"05012026.zip"
            def sample(second):
                with zipfile.ZipFile(path, "w") as z:
                    z.writestr("candles.csv", "Ticker,Date,Time,Open,High,Low,Close,Volume,Open Interest\n"+
                               "".join(f"IREDA.NSE,05/01/2026,09:{m}:{second},10,13,9,11,5,0\n"
                                       for m in range(15,22)))
            sample("59")
            self.assertEqual(list(archive(path)), [("IREDA", ("2026-01-05T09:15:00+05:30",10,13,9,11,25))])
            sample("00")
            with self.assertRaises(Blocked):
                list(archive(path))

    def test_partial_universe_not_worker_performance(self):
        from test_edge import fixture
        from paper.forward import evaluate
        from paper.view import forward_panel
        with tempfile.TemporaryDirectory() as folder:
            a, b = [Path(folder)/(k+".csv") for k in ("A","B")]
            fixture(a)
            fixture(b)
            whole, _ = evaluate([a,b], "2024-04-21")
            self.assertEqual(whole["strict"]["trades"], 1)
            rows = b.read_text().splitlines()
            b.write_text("\n".join(rows[:1]+rows[2:])+"\n")
            report, _ = evaluate([a,b], "2024-04-21")
            self.assertEqual(report["strict"]["trades"], 0)
            self.assertEqual(report["relaxed"]["rules"]["reversal"]["base"]["trades"], 1)
            self.assertIn("0 eligible dates", forward_panel(report))
            self.assertEqual(forward_panel(None), "")

    def test_quotes_missing_or_bad_history_fail_closed(self):
        b = opening()
        c = plan()
        history = {key:(10000,[100]*20) for key in c["instruments"]}
        with self.assertRaises(Blocked):
            gap.select(c, history, {KEY:b})
        with self.assertRaises(Blocked):
            gap.select(c, history, {key:(b[0], {}) for key in history})
        c["mode"] = "live"
        with self.assertRaises(Blocked):
            fingerprint(c)
