import unittest
from paper.capital_check import friction, replay


class CapitalCheck(unittest.TestCase):
    def test_brokerage_cap(self):
        for amount,fee in [(10000,20),(50000,40)]:
            other = amount*(2*(.0000307+.000000001)*1.18+.00025+.00003+.000002)
            self.assertAlmostEqual(friction(amount,amount),fee*1.18+other)

    def test_tax_sides(self):
        self.assertAlmostEqual(friction(10000,11000)-friction(11000,10000),.22)

    def test_drawdown_and_short(self):
        days = ["2025-01-02","2025-01-03"]
        cache = {("A","2025"):{d:{"09:25":100,"14:45":110} for d in days}}
        rows = [dict(day=d,symbol="A",side=s,gross=1000*s) for d,s in zip(days,[1,-1])]
        result = replay(rows,cache,1000,0)
        self.assertEqual(result["wins"],1)
        self.assertEqual(result["max_drawdown_inr"],round(100+friction(1100,1000),2))
        self.assertLess(result["total_inr"],0)
        self.assertEqual(replay(rows,cache,50)["n"],0)

    def test_inconsistent_fill_rejected(self):
        row = dict(day="2025-01-02",symbol="A",side=1,gross=99)
        prices = {("A","2025"):{row["day"]:{"09:25":100,"14:45":100}}}
        with self.assertRaises(ValueError):
            replay([row],prices,1000)
