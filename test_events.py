import unittest

from paper import events as e


class Events(unittest.TestCase):
    def test_strictly_later(self):
        days = ["2026-01-02","2026-01-05"]
        for meeting in ["2026-01-02","2026-01-03","2026-01-04"]:
            self.assertEqual(e.schedule({"INFY":{"dates":[meeting]}},days),{1:{"INFY"}})

    def test_ambiguous_quarter(self):
        with self.assertRaises(ValueError):
            e.schedule({"INFY":{"dates":["2026-01-02","2026-02-03"]}},[])

    def test_direction_and_volume(self):
        a = e.plan((98,99,97,97,20),100,[10]*20)
        self.assertEqual(a["continuation"],(2,-1))
        self.assertNotIn("reversal",a)
        b = e.plan((102,103,100,101,20),100,[10]*20)
        self.assertEqual(b["reversal"],(2,-1))
        self.assertNotIn("continuation",b)
        self.assertNotIn("continuation",e.plan((102,103,100,103,19),100,[10]*20))

    def test_missing_winner_never_replaced(self):
        data = [(f"2026-01-{i:02d}",{s:dict(close=100,first=(100,101,99,100,10))
                                      for s in ("INFY","TCS")}) for i in range(1,21)]
        data.append(("2026-01-21",{s:dict(first=(102,105,101,104,vol),early=px,late=103,exit=105)
                                  for s,vol,px in [("INFY",30,None),("TCS",20,103)]}))
        book,_ = e.replay(data,{s:dict(dates=["2026-01-20"]) for s in ("INFY","TCS")})
        self.assertEqual(len(book["continuation"]),1)
        self.assertIsNone(book["continuation"][0]["gross"])

    def test_break_even(self):
        rows = [dict(day="2025-02-03",gross=10,late=9)]
        self.assertEqual(e.report(rows)["mean_bp"],-4)
        self.assertEqual(e.report(rows)["break_even_bp"],10)
