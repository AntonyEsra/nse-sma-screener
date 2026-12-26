"""Safety and chronology checks for the standalone opening study."""
import csv
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from paper import edge
from paper.engine import Blocked, validate
from paper.orb_test import read_csv


def signal(symbol="NSE:ABC", volume=200, short=False):
    candle = (10200, 10300, 10050, 10100) if short else (9800, 9950, 9700, 9900)
    return edge.opening(symbol, 10000, candle, volume, [100] * 20)


def candles():
    return {i: (9900, 9990, 9800, 9930) for i in range(560, 920, 5)}


def fixture(path, last=100, partial=False):
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow("date open high low close volume".split())
        for n in range(21):
            day = date(2024, 4, 1) + timedelta(days=n)
            for t in range(555, 930, 5):
                if partial and n == 20 and t == 915:
                    continue
                bar = [100, 101, 99, 100, 100]
                if n == 20:
                    bar = [98, 99.5, 97, 99, 200] if t == 555 else [last, last, last, last, 99999]
                w.writerow([f"{day} {t//60:02d}:{t%60:02d}:00+05:30", *bar])


class EdgeTests(unittest.TestCase):
    def test_volume_price_and_direction(self):
        for short in (True, False):
            s = signal(short=short)
            self.assertEqual(s["side"], -1 if short else 1)
            self.assertEqual(s["stop"], 10300 if short else 9700)
            self.assertEqual(edge.choose([s], "reversal"), s)
        for bar in [(9900, 10100, 9800, 10000), (9800, 9900, 9500, 9600),
                    (9000, 9900, 8950, 9500), (9800, 9900, 9700, 9800)]:
            self.assertIsNone(edge.choose([edge.opening("A", 10000, bar, 500, [100]*20)], "reversal"))
        with self.assertRaises(Blocked):
            edge.opening("A", 10000, (9800, 9900, 9700, 9900), 500, [100]*19)
        with self.assertRaises(Blocked):
            signal(volume=float("nan"))

    def test_rank_and_floor(self):
        a, b = signal("A", 199), signal("B", 400)
        self.assertIsNone(edge.choose([a], "reversal"))
        self.assertEqual(edge.choose([a], "no_floor"), a)
        self.assertEqual(edge.choose([a, b], "high_volume"), b)
        self.assertEqual(edge.choose([b, signal("A", 400)], "reversal")["symbol"], "A")
        self.assertEqual(edge.choose([a, b], "gap_only"), a)
        self.assertIsNone(edge.choose([None], "impulse"))

    def test_next_bar_costs_and_time(self):
        b = candles()
        b[560] = (9920, 9970, 9820, 9950)
        b[915] = (10200, 10300, 9500, 9900)
        trade = edge.replay(signal(), b, "zero")
        self.assertEqual((trade["entry_paise"], trade["exit_paise"], trade["reason"]), (9920, 10200, "time"))
        self.assertEqual(edge.replay(signal(), b, "zero", 5)["entry_paise"], 9900)
        self.assertLess(edge.replay(signal(), b, "stress")["net_bps"], edge.replay(signal(), b)["net_bps"])

    def test_gap_stop_and_path(self):
        b = candles()
        del b[565]
        b[570] = (9500, 9900, 9450, 9820)
        r = edge.replay(signal(), b, "zero")
        self.assertEqual((r["exit_paise"], r["reason"], r["missing_path"]), (9500, "stop_open", True))
        b[560] = (10100, 10300, 10000, 10200)
        self.assertEqual(edge.replay(signal(short=True), b, "zero")["exit_paise"], 10300)
        del b[560]
        self.assertIsNone(edge.replay(signal(), b))

    def test_prior_only_no_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            a = Path(folder)/"A.csv"
            b = Path(folder)/"B.csv"
            fixture(a, partial=True)
            fixture(b, last=110)
            self.assertEqual(len(read_csv(a, "NSE:A", with_volumes=True)[0]), 20)
            result, rows = edge.study([b, a], "2024-04-21")
            r = result["periods"]["later"]["rules"]["reversal"]
            self.assertEqual((r["missing_base"], r["base"]["trades"]), (1, 0))
            self.assertFalse(rows)
            fixture(a)
            rep, rows = edge.study([a, b], "2024-04-21")
            chosen = [row for row in rows if row["case"] == "base" and row["rule"] == "reversal"]
            self.assertEqual([(r["symbol"], r["ratio"]) for r in chosen], [("NSE:A", 2)])
            with self.assertRaises(Blocked):
                edge.compare([a], [a], "2024-04-21")

    def test_research_cannot_be_activated(self):
        for rule in edge.RULES:
            with self.assertRaises(Blocked):
                validate({"mode": "paper", "strategy":rule})


    def test_duplicate_and_incomplete_minutes(self):
        from datetime import datetime
        from paper.edge_data import aggregate
        t = datetime(2024, 9, 2, 9, 15)
        bars = [(t + timedelta(minutes=i), 99, 101, 98, 100, i + 1) for i in range(6)]
        out, counts = aggregate(bars + [bars[0]])
        self.assertEqual(out, [("2024-09-02T09:15:00+05:30", 99, 101, 98, 100, 15)])
        self.assertEqual(counts["duplicates"], 1)
        out, counts = aggregate(bars + [(t, 100, 101, 98, 100, 1)])
        self.assertEqual((out, counts["rejected_dates"]), ([], ["2024-09-02"]))
        self.assertFalse(aggregate(bars[1:])[0])

    def test_dashboard_and_empty_case(self):
        from paper.view import edge_panel
        with tempfile.TemporaryDirectory() as folder:
            a = Path(folder)/"A.csv"
            fixture(a)
            r, _ = edge.study([a], "2024-04-21")
            panel = edge_panel({"discovery": r})
            self.assertIn("Research only", panel)
            self.assertIn("4×", panel)
            self.assertIn("No evaluation dates", edge_panel({"discovery": {"files": {}, "periods": {}}}))
            self.assertEqual(edge_panel(None), "")


    def test_second_stage_requires_original_breakout(self):
        from paper.edge_benchmark import selected
        b = {t: (9900, 10000, 9800, 9900) for t in range(555, 930, 5)}
        b[555] = (9800, 9950, 9700, 9900)
        s = dict(**signal(), bars=b)
        dates = ["2024-04-22"]
        check = lambda: selected({dates[0]: [s]}, dates)
        self.assertEqual(check()["skipped"], {"no_breakout": 1})
        b[570] = (9900, 10120, 9900, 10100)
        from paper.view import benchmark_panel
        panel = benchmark_panel(dict(screened=check(), start=dates[0], stocks=1))
        self.assertIn("Breakout after", panel)
        self.assertEqual(check()["base"]["trades"], 1)
        from paper.orb_test import costs, trade
        delayed = trade(b, costs("base"), entry_delay=5)
        self.assertEqual(delayed["entry_minute"] - delayed["signal_close"], 5)
        self.assertLess(check()["stress"]["mean_bps"], check()["base"]["mean_bps"])
        del b[915]
        self.assertEqual(check()["skipped"], {"partial_selected": 1})
