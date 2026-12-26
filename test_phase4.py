import unittest

from paper import phase4 as p


def bar(price=100):
    return dict(open=price,close=price,fill=price,later=price,volume=10,high=price,hour=0)


class SwingResearch(unittest.TestCase):
    def test_session_end_and_hour(self):
        data = {t:(100,101,99,100,1) for t in p.SLOTS}
        data[855] = (99,100,98,100,1)
        data[915] = (900,900,900,900,1)
        row = p.session(data)
        self.assertEqual(row["volume"],72)
        self.assertAlmostEqual(row["hour"],100/99-1)
        del data[910]
        partial = p.session(data)
        self.assertFalse(p.clean([partial]))
        self.assertEqual(partial["fill"],100)

    def test_gap(self):
        self.assertFalse(p.clean([bar(),bar(160)]))
        self.assertFalse(p.clean([bar(),None]))

    def test_peer_confirmation_and_quality_date(self):
        w = [bar() for _ in range(21)]
        r = {k:.02 for k in p.PEERS["TCS"]}
        r.update(NIFTY=.03,TCS=.08)
        self.assertFalse(p.flags("TCS",w,r,"2023-04-30")["quality"])
        self.assertFalse(p.flags("TCS",w,r,"2023-05-01")["sector"])
        r["NIFTY"] = .01
        f = p.flags("TCS",w,r,"2023-05-01")
        self.assertTrue(f["sector"] and f["quality"])

    def test_volume(self):
        w = [bar() for _ in range(21)]
        for a in w[-6:-1]:
            a["volume"] = 5
        w[-1].update(volume=15,close=101)
        r = {k:.02 for k in p.PEERS["INFY"]}
        r.update(NIFTY=.01,INFY=.05)
        self.assertTrue(p.flags("INFY",w,r,"2025-01-01")["volume"])
        w[-1]["volume"] = 14
        self.assertFalse(p.flags("INFY",w,r,"2025-01-01")["volume"])

    def test_next_day_nonoverlap_and_gap(self):
        dates = list(range(13))
        data = {s:[bar() for i in dates] for s in ["TCS","NIFTY"]}
        data["TCS"][1]["fill"] = 99
        data["TCS"][6]["partial"] = True
        data["TCS"][8] = bar(60)
        rows = p.simulate("x",dates,data,[{"x":"TCS"}]*13)
        self.assertEqual([(r["entry"],r["exit"]) for r in rows],[(1,6),(7,12)])
        self.assertAlmostEqual(rows[0]["gross"],10000/99)
        self.assertIsNone(rows[1]["gross"])
        self.assertEqual(p.summary(rows)["unknown"],1)

    def test_training_uses_completed_prior_trades(self):
        def sample(year,bp):
            return dict(signal=year+"-01-03",exit=year+"-01-12",gross=bp,benchmark=0,delayed=bp)
        a = [sample("2022",100)]*20+[sample("2023",0)]
        b = [sample("2022",90)]*20+[sample("2023",10000)]
        folds,chosen = p.forward({"a":a,"b":b})
        self.assertEqual(folds[2023]["rule"],"a")
        self.assertEqual(chosen[0]["gross"],0)
        self.assertEqual(folds[2024]["rule"],"b")
