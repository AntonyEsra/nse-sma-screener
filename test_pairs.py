import math
import random
import unittest

from paper import pairs as p


class PairStudy(unittest.TestCase):
    def test_hedge_and_stationary_residual(self):
        rng = random.Random(7)
        x,y = [],[]
        e = 0
        for i in range(120):
            e = .6*e+rng.gauss(0,.001)
            x.append(5+.01*i)
            y.append(1+1.4*x[-1]+e)
        m = p.fit(x,y)
        self.assertAlmostEqual(m["beta"],1.4,places=2)
        self.assertTrue(m["coin"])
        self.assertGreater(m["half"],0)
        self.assertIsNone(p.fit([1]*120,y))

    def test_ridge_shrinkage(self):
        fn = p.ridge([([-1,1],-11),([1,1],11)])
        self.assertAlmostEqual(fn([1,1]),1)
        self.assertAlmostEqual(fn([0,1]),0)

    def test_pattern_and_cutoff(self):
        data = {t:(100,102,98,100,10) for t in range(555,615,5)}
        data[600] = (100,101,95,99,20)
        data[615] = (99,110,90,110,20000)
        r = p.morning(data)
        self.assertEqual((r["reclaim"],r["reject"],r["vol"],r["price"]),(1,0,130,100))
        del data[560]
        self.assertIsNone(p.morning(data))

    def test_no_replacement_after_missing_fill(self):
        leg = dict(reclaim=1,reject=0,fast=.01)
        r = dict(a=leg,b=leg,beta=1,side=1,rv=[1,2],coin=True,half=2,
                 expected=22,day="2025-03-24",gross=100,z=-2.1)
        other = dict(r,z=-3,gross=None,late=None)
        rows = p.select([r,other],"forecast")
        self.assertEqual(rows,[other])
        self.assertEqual(p.score(rows)["base"]["unresolved"],1)

    def test_current_target_cannot_change_forecast(self):
        from datetime import date,timedelta
        def bars(offset):
            result = {}
            for i in range(260):
                d = str(date(2023,1,1)+timedelta(days=i))
                price = 100+i*.1+math.sin(i+offset)
                result[d] = {t:(price,price+1,price-1,price,10)
                             for t in range(555,890,5)}
            return result
        left,right = bars(0),bars(1)
        before = p.pair_rows(left,right)[-1]
        left[max(left)][885] = (150,151,149,150,20)
        after = p.pair_rows(left,right)[-1]
        self.assertEqual(before["forecasts"],after["forecasts"])
        self.assertNotEqual(before["targets"],after["targets"])
