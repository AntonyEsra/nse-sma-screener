"""Offline tests with synthetic API responses only."""
import contextlib
import io
import json
import socket
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from paper import brokers, service, upstox_data as u, upstox_review as review
from paper.engine import Blocked

KEY = "NSE_EQ|INE002A01018"
ROW = ["2026-09-24T09:15:00+05:30", 101, 110, 90, 102, 500]


class UpstoxReadOnly(unittest.TestCase):
    def test_listing_must_match_security(self):
        data = [dict(instrument_key="NSE_EQ|"+isin, trading_symbol=s, instrument_type="EQ",
                     segment="NSE_EQ", isin=isin) for s,isin in u.HISTORICAL.items()]
        keys, missing = u.resolve(data)
        self.assertEqual(len(keys), 22)
        self.assertFalse(missing)
        self.assertEqual(u.resolve(data+data)[0], keys)
        with self.assertRaises(Blocked):
            u.resolve(data[:-1])
        with self.assertRaises(u.ListingConflict):
            u.resolve([dict(data[0], instrument_key=KEY)], allow_snapshot=True)
        with patch.object(u, "instrument_map", side_effect=Blocked("listing HTTP 403")), \
                contextlib.redirect_stdout(io.StringIO()):
            fallback, missing = u.study_keys()
        self.assertEqual(fallback, keys)
        self.assertEqual(sorted(missing), sorted(u.RESEARCH))

    def test_nonoverlapping_schedule(self):
        windows = list(u.windows())
        self.assertEqual(len(windows), 12)
        self.assertEqual(windows[0][0], "2026-01-01")
        self.assertEqual(windows[-1][1], u.END)
        for (_, a), (b, _) in zip(windows, windows[1:]):
            self.assertEqual(date.fromisoformat(a)+timedelta(days=1), date.fromisoformat(b))

    def test_read_only_and_validated(self):
        with patch.object(service, "secret", return_value="synthetic"), patch.object(brokers, "request") as api:
            api.return_value = {"status":"success","data":{"candles":[ROW+[0]]}}
            self.assertEqual(u.fetch(KEY, u.PROBE, u.PROBE), [ROW])
            api.assert_called_once_with("api.upstox.com",
                "/v3/historical-candle/NSE_EQ%7CINE002A01018/minutes/5/2026-09-24/2026-09-24", "synthetic")
            with self.assertRaises(Blocked):
                u.fetch(KEY + "/invalid", u.PROBE, u.PROBE)
        for rows in [[ROW, ROW], [ROW[:-1]+[-1]], [ROW[:-1]+[float("inf")]],
                     [["2026-09-24T09:16:00+05:30", *ROW[1:]]], [], [ROW[:2]]]:
            with self.assertRaises(Blocked):
                u.validate_rows(rows, u.PROBE, u.PROBE)

    def test_retry_does_not_retry_auth(self):
        with patch.object(u.time,"sleep") as sleep:
            def refused():
                raise brokers.Authentication("rejected")
            with self.assertRaises(brokers.Authentication):
                u.retry(refused)
            sleep.assert_not_called()
            with patch.object(u,"instrument_map",side_effect=u.ListingConflict("wrong listing")):
                with self.assertRaises(u.ListingConflict):
                    u.study_keys()
            with patch.object(u,"fetch",side_effect=[TimeoutError, [ROW]]):
                self.assertEqual(u.retry(u.fetch), [ROW])
            sleep.assert_called_once()

    def test_resume_and_isolation(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(service,"HOME",Path(folder)), \
                patch.object(u,"study_keys",return_value=u.resolve([],True)), \
                patch.object(u,"windows", return_value=[(u.PROBE,u.PROBE)]), \
                patch.object(u.time,"sleep"), patch.object(u,"fetch",return_value=[ROW]) as fetch, \
                contextlib.redirect_stdout(io.StringIO()):
            root = u.download()
            self.assertEqual(fetch.call_count, 1+len(u.RESEARCH))
            self.assertEqual(len(list(root.glob("*.csv"))),22)
            u.download()
            self.assertEqual(fetch.call_count, 2+len(u.RESEARCH))
            self.assertFalse((Path(folder)/"paper.sqlite").exists())
            self.assertFalse((Path(folder)/"plan.json").exists())
            self.assertEqual(service.read("upstox-check.json")["state"], "download complete")
            self.assertEqual(review.compare_bars([root/"IREDA.csv"],root)["totals"]["matching_open_volume"],1)

    def test_failure_logs_never_include_raw_response(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(service,"HOME",Path(folder)), \
                patch.object(service, "prepare"), patch.object(u,"download",
                    side_effect=socket.gaierror("synthetic-private-test")):
            with self.assertRaises(SystemExit) as caught:
                u.main()
            content = json.dumps(service.read("upstox-check.json")) + str(caught.exception)
            self.assertNotIn("synthetic-private-test", content)
