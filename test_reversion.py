import unittest

from paper import reversion as r


class Reversion(unittest.TestCase):
    def test_wilder(self):
        self.assertEqual(r.rsi2([8,7,6]),0)
        self.assertEqual(r.rsi2([1,1,1]),50)
        self.assertEqual(r.rsi2([1,2,3]),100)
        self.assertEqual(r.rsi2([5,4,5,4]),25)

    def test_surprise_uses_prior_values(self):
        self.assertEqual(r.surprise([1,2,3,0]),-2)
        self.assertIsNone(r.surprise([1,1,1,0]))

    def setUp(self):
        self.series = {s:[dict(open=100,close=100,fill=100,later=101)
                          for _ in range(12)] for s in ("A","NIFTY")}
        self.picks = [{}]*5+[{"rsi":"A"}]*7

    def simulate(self):
        return r.simulate("rsi",list(range(12)),self.series,self.picks)

    def test_timeout_and_overlap(self):
        rows = self.simulate()
        self.assertEqual(len(rows),1)
        self.assertEqual((rows[0]["entry"],rows[0]["exit"]),(6,11))
        self.assertEqual(r.metrics(rows)["net"],-40)

    def test_exit_follows_bounce(self):
        self.series["A"][6]["close"] = 105
        self.series["A"][7]["fill"] = 102
        row = self.simulate()[0]
        self.assertEqual(row["exit"],7)
        self.assertAlmostEqual(row["gross"],200)

    def test_missing_fill(self):
        self.series["A"][6]["fill"] = None
        self.assertEqual(r.metrics(self.simulate())["unknown"],1)
