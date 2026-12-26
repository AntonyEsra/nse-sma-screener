import unittest
from paper import cross_section as p, gap_timing as g


class CrossSection(unittest.TestCase):
    def test_snapshot_and_delay(self):
        bars = {t:(100,102,98,101,30) for t in range(555,585,5)}
        bars[585] = (900,901,899,900,999)
        bars[590] = (100,101,99,100,1)
        bars[885] = (102,103,101,102,1)
        r = p.snapshot(bars)
        self.assertEqual(r["volume"],180)
        self.assertAlmostEqual(r["gross"],200)
        self.assertIsNone(r["late"])
        self.assertIsNone(p.snapshot({}))

    def test_pair_normalization_and_missing(self):
        stocks = {"A":dict(gross=100,late=None),"B":dict(gross=-100,late=-100)}
        row = p.trade("day",stocks,{"A":.5,"B":-.5})
        self.assertEqual(row["gross"],100)
        self.assertIsNone(row["late"])
        self.assertEqual(p.assess([row])["mean_bp"],86)

    def test_shrinkage(self):
        model = p.train([([2]*11,100),([-2]*11,-100)])
        self.assertAlmostEqual(model([2]*11),100/51)
        self.assertEqual(model([0]*11),0)

    def test_dynamic_pair_and_future_independence(self):
        features = {s:[1]*11 for s in p.ISIN}
        features["TCS"][9] = 4
        features["INFY"][9] = -4
        d = p.decide(features,lambda x:x[9])
        self.assertEqual(d["pair_trend"],{"TCS":.5,"INFY":-.5})
        self.assertEqual(d["pair_reversal"],{"TCS":-.5,"INFY":.5})

    def test_gap_trigger(self):
        past = [{"A":dict(first=(100,100,100,100,10),close=100)}]*20
        b = dict(first=(98,100,97,99,25),early=None,exit=50)
        self.assertEqual(g.choose({"A":b},past),(2.5,"A",1))
        b.update(first=(98,100,97,99,19))
        self.assertIsNone(g.choose({"A":b},past))

    def test_matched_control(self):
        past = [(str(i),{"A":dict(first=(100,100,100,100,10),close=100)}) for i in range(20)]
        past.append(("20",{"A":dict(first=(102,103,100,101,22),early=100,late=100,
                                    control=99,later=99,exit=99)}))
        rows = g.replay(past)
        self.assertAlmostEqual(rows[0]["gross"],100)
        self.assertEqual(rows[0]["control"],0)
