import unittest
from unittest.mock import patch

from paper import phase2 as p


class PhaseTwo(unittest.TestCase):
    def setUp(self):
        self.b = {t:(100,101,99,100,10) for t in range(555,916,5)}
        self.b.update({t:(100,100.5,99.5,100,10) for t in range(585,916,5)})

    def test_no_future_volume(self):
        self.b[915] = None
        self.assertEqual(p.opening(self.b),60)
        self.assertIsNone(p.replay(self.b,1))
        self.b[570] = None
        self.assertIsNone(p.opening(self.b))

    def test_gap_stop(self):
        self.b[590] = (95,96,94,95,10)
        self.assertAlmostEqual(p.replay(self.b,1),-500)

    def test_both_touched_stop_first(self):
        self.b[585] = (100,104,96,100,20)
        for s in (-1,1):
            self.assertAlmostEqual(p.replay(self.b,s),-100)
            self.assertEqual(p.replay(self.b,s,5),0)

    def test_time_exit_open_only(self):
        self.b[915] = (100.5,104,95,99,1)
        self.assertAlmostEqual(p.replay(self.b,-1),-50)

    def test_cost_and_unknown(self):
        r = p.stats([dict(gross=20),dict(gross=None),dict(gross=4)])
        self.assertEqual((r["n"],r["unresolved"],r["wins"],r["mean_bp"]),(2,1,1,-2))

    def test_pullback(self):
        self.b[570] = (100,101,100,100.8,20)
        self.b[575] = (100.8,101,100,100.6,5)
        self.b[580] = (100.6,101,100,101,10)
        self.assertIn(("pullback",1),list(p.signals(p.features(self.b,60),40)))
        self.b[580] = (100.6,101,100,101,4)
        self.assertNotIn(("pullback",1),list(p.signals(p.features(self.b,60),40)))

    def test_index_read_only(self):
        with patch.object(p.service,"secret",return_value="synthetic"), patch.object(
                p.brokers,"request",return_value={"data":{"candles":[
                    ["2026-01-01T09:15:00+05:30",100,101,99,100,0]]}}) as request, patch.object(
                p,"windows",return_value=[("2026-01-01","2026-01-31")]), patch.object(p,"save_csv"):
            p.index_download()
            request.assert_called_once_with("api.upstox.com",
                "/v3/historical-candle/NSE_INDEX%7CNifty%2050/minutes/5/2026-01-31/2026-01-01","synthetic")
