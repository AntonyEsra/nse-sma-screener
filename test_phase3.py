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
                    patch.object(p,"request_month",return_value=batch) as fetch, \
                    patch.object(p.time,"sleep"), patch("builtins.print"):
                p.download(root)
                p.download(root)
                self.assertEqual(fetch.call_count,31)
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

    def test_duplicate_and_bad_slots(self):
        start,end = "2024-06-01","2024-06-30"
        rows = [[f"2024-06-{d:02d}T{m//60:02d}:{m%60:02d}:00+05:30",100,101,99,100,1]
                for d in range(3,9) for m in range(555,930,5)]
        extra = [rows[0],rows[1][:-1]+[2],rows[1],rows[2][:2]+[0,99,100,1]]
        audit = []
        clean = p.clean_month(rows+extra,start,end,audit)
        self.assertEqual(clean,[rows[0]]+rows[3:])
        self.assertEqual(len(audit),3)
        with self.assertRaises(p.Blocked):
            p.clean_month(rows[:3]+extra,start,end,[])
        with self.assertRaises(p.Blocked):
            p.clean_month(rows+[["2024-07-01T09:15:00+05:30",100,101,99,100,1]],start,end,[])

    def test_http_backoff_and_redaction(self):
        row = ["2024-06-03T09:15:00+05:30",100,101,99,100,1]
        key = "NSE_EQ|"+p.ISIN["HDFCBANK"]
        with patch.object(p.service,"secret",return_value="dummy"), patch.object(
                p.brokers,"request") as api, patch.object(p.time,"sleep") as sleep, patch("builtins.print"):
            api.side_effect = [p.Blocked("API returned HTTP 429"),{"status":"success","data":{"candles":[row]}}]
            self.assertEqual(p.request_month(key,"2024-06-01","2024-06-30",[]),[row])
            sleep.assert_called_once_with(65)
            self.assertIn("NSE_EQ%7CINE040A01034/minutes/5/2024-06-30/2024-06-01",api.call_args.args[1])
            api.side_effect = p.brokers.Authentication("dummy")
            with self.assertRaises(p.brokers.Authentication):
                p.retry(p.request_month,key,"2024-06-01","2024-06-30",[])
            self.assertEqual(api.call_count,3)
        self.assertEqual(p.safe_reason(p.Blocked("dummy")),"Blocked")
        self.assertEqual(p.safe_reason(p.Blocked("API returned HTTP 400")),"API returned HTTP 400")

    def test_kotak_current_key_and_safe_400(self):
        with patch.object(p.service,"secret",return_value="dummy"), patch.object(
                p.brokers,"request",return_value={"status":"success","data":{"candles":[
                ["2022-01-03T09:15:00+05:30",100,101,99,100,1]]}}) as api:
            p.request_month("NSE_EQ|"+p.ISIN["KOTAKBANK"],"2022-01-01","2022-01-31",[])
            self.assertEqual(api.call_args.args[1],
                "/v3/historical-candle/NSE_EQ%7CINE237A01036/minutes/5/2022-01-31/2022-01-01")
        from io import BytesIO
        response = BytesIO(b'{"errors":[{"errorCode":"UDAPI100011","message":"private"}]}')
        self.assertEqual(p.safe_reason(p.Blocked(p.brokers.history_error(response))),
                         "API returned HTTP 400 UDAPI100011")
        for data in (b'{"errors":[{"errorCode":"private"}]}',b'bad',b'{"errors":[]}'):
            self.assertEqual(p.brokers.history_error(BytesIO(data)),"API returned HTTP 400")

    def test_deferred_symbol_blocks_incomplete_replay(self):
        def read(cache,symbol,*args):
            if symbol=="KOTAKBANK":
                raise p.Blocked("API returned HTTP 400 UDAPI100011")
            return []
        with tempfile.TemporaryDirectory() as tmp, patch.object(p,"month_batch",side_effect=read) as batch, \
                patch.object(p,"months",return_value=[("2022-01-01","2022-01-31")]),patch("builtins.print"):
            with self.assertRaisesRegex(p.Blocked,"incomplete basket"):
                p.download(Path(tmp))
            self.assertEqual(batch.call_count,31)
            batch.side_effect=p.brokers.Authentication("rejected")
            with self.assertRaises(p.brokers.Authentication):
                p.download(Path(tmp))
            self.assertEqual(batch.call_count,32)
