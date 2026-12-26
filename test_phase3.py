import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from paper import phase3 as p


def feature(ret, rv):
    return ret, rv, 100, 101, 99, [(100,101,99,100+ret/100,10)]*6


class Phase3(unittest.TestCase):
    def setUp(self):
        self.ready = {s:feature(45,1) for s in "ABCDE"}
        self.ready["A"] = feature(110,2)
        self.groups = {"sector":list(self.ready)}

    def test_long_first_selects_before_direction_veto(self):
        self.ready["B"] = feature(-80,3)
        result = p.picks(self.ready,40,self.groups)
        self.assertNotIn("both",result)
        self.assertNotIn("long_veto",result)
        self.assertEqual(result["long_first"],("A",1))
        self.assertEqual(result["sector"],("A",1))

    def test_sector_excludes_leader(self):
        for s in "BC":
            self.ready[s] = feature(30,1)
        self.assertNotIn("sector",p.picks(self.ready,40,self.groups))

    def test_volume_control_does_not_replace_winner(self):
        self.ready["B"] = feature(150,1.4)
        result = p.picks(self.ready,40,None)
        self.assertEqual(result["price_only"],("B",1))
        self.assertNotIn("price_volume",result)
        self.assertEqual(result["long_first"],("A",1))

    def test_flat_and_volatile_veto(self):
        self.assertFalse(p.picks(self.ready,29,None))
        self.assertFalse(p.picks(dict.fromkeys("ABC",feature(120,2)),40,None))

    def test_shorts_reference_only(self):
        self.ready["B"] = feature(-110,3)
        self.assertEqual(p.picks(self.ready,-40,None),{"both":("B",-1)})

    def test_scope(self):
        self.assertEqual(len(list(p.months())),60)
        self.assertEqual(list(p.months())[25][1],"2024-02-29")
        self.assertEqual(list(p.months())[-1][1],p.END)
        self.assertEqual(len(set(p.ISIN.values())),30)
        self.assertEqual(sorted(sum(p.GROUPS.values(),[])),sorted(p.ISIN))

    def test_month_resume(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(p.service,"HOME",Path(tmp)):
            root = p.safe_folder(Path(tmp)/"test")
            batch = [["2022-12-01T09:15:00+05:30",100,101,99,100,10]]
            with patch.object(p,"months",return_value=[("2022-12-01","2022-12-31")]), \
                    patch.object(p,"fetch",return_value=batch) as fetch, \
                    patch.object(p,"index_rows",return_value=batch) as index, \
                    patch.object(p.time,"sleep"), patch("builtins.print"):
                p.download(root)
                p.download(root)
                self.assertEqual(fetch.call_count,30)
                self.assertEqual(index.call_count,1)
                self.assertEqual(len(list((root/"2022").glob("*.csv"))),31)

    def test_prior_year_and_missing_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for y,n in [(2025,20),(2026,1)]:
                folder = root/str(y)
                folder.mkdir()
                for s in ("NIFTY","A","B","C"):
                    with (folder/(s+".csv")).open("w") as f:
                        w = csv.writer(f)
                        w.writerow(["date","open","high","low","close","volume"])
                        for d in range(1,n+1):
                            for m in range(555,585,5):
                                c = 101.1 if s=="A" else 100.4
                                w.writerow([f"{y}-12-{d:02d}T{m//60:02d}:{m%60:02d}:00+05:30",
                                            100,102,99,c,20 if y==2026 else 10])
            result = p.evaluate(root/"2026","ABC",2026,previous=root/"2025")
            self.assertEqual(result["audit"]["complete"],1)
            self.assertIsNone(result["rows"]["long_first"][0]["gross"])
