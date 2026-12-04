import unittest
from datetime import date,timedelta
from lab import candidate_step, simulate, evaluate
class LabTest(unittest.TestCase):
    def test_new_breakout_in_broad_uptrend(self):
        data={str(j):[100+i*.4 for i in range(40)] for j in range(20)}
        now,events,breadth=candidate_step(data,35,{})
        self.assertEqual(len(now),5);self.assertEqual(len(events),5);self.assertEqual(breadth,1)
    def test_weak_breadth_exits(self):
        data={str(j):[100-i*.1 for i in range(40)] for j in range(20)}
        now,events,breadth=candidate_step(data,35,{"1":100})
        self.assertEqual(now,{});self.assertEqual(events,[("1","EXIT REVIEW","breadth below 45%")])
    def test_gap_quarantined(self):
        data={str(j):[100+i*.4 for i in range(40)] for j in range(20)}
        data["0"][35]=180
        now,_,_=candidate_step(data,35,{})
        self.assertNotIn("0",now)
    def test_fill_prevents_same_bar_profit(self):
        prices={"X":[100,200,210]}
        target={0:{"X":1},1:{"X":1}}
        self.assertAlmostEqual(simulate(prices,target,0,2,0)["return"],.05)
        self.assertLess(simulate(prices,target,0,2,25)["return"],.05)
    def test_chronological_benchmark(self):
        dates=[date(2026,1,1)+timedelta(days=i) for i in range(60)]
        values={str(j):[100+i*.2 for i in range(60)] for j in range(20)}
        a,b=evaluate(dates,values)
        self.assertLess(a[2],b[1]);self.assertEqual(len(b[3]),9)
if __name__=="__main__": unittest.main()
