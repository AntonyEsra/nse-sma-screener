import io
import unittest
import zipfile
import tempfile
from datetime import date
from pathlib import Path
from unittest.mock import patch

import market
from nse_public import FetchError
import numpy as np
from market import analyse, simulate

class Tests(unittest.TestCase):
    bars = [(i,i+1,i-1,i+.5,500000) for i in range(100,145)]
    key = ('ABC','EQ','INE123')

    def test_plans(self):
        r = analyse(self.key,self.bars)
        for k in ['swing','day']:
            p = r[k]
            self.assertLess(p['stop'],p['entry'])
            self.assertLess(p['entry'],p['target'])
            cost = .002*p['entry']
            self.assertAlmostEqual(p['rr'],(p['target']-p['entry']-cost)/(p['entry']-p['stop']+cost),2)
            self.assertAlmostEqual(sum(p['mc']),100,delta=.11)
        self.assertEqual(r,analyse(self.key,self.bars))

    def test_filters(self):
        for series in ['BE','SM','ST','SZ','BZ']:
            self.assertNotIn('day',analyse(('ABC',series,'INE'),self.bars))
        self.assertNotIn('swing',analyse(self.key,self.bars[:-1]+[None]))
        self.assertNotIn('day',analyse(self.key,self.bars[:-1]+[(10,11,9,10,500000)]))

    def test_tie(self):
        self.assertEqual(simulate(np.array([[100,110,90,100,1]]*45),1,1,100,95,105),[0,100,0])

class ReportFetchTests(unittest.TestCase):
    day = date(2026, 12, 19)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for target, value in [('CACHE', self.root / 'reports'), ('OUT', self.root / 'market.json')]:
            override = patch.object(market, target, value)
            override.start()
            self.addCleanup(override.stop)
        market.CACHE.mkdir()
        pause = patch.object(market.time, 'sleep')
        pause.start()
        self.addCleanup(pause.stop)

    def test_recovers_from_non_zip_response(self):
        # The real parser must reject the HTML and accept the subsequent CSV ZIP.
        archive = io.BytesIO()
        header = 'TradDt,TckrSymb,SctySrs,ISIN,OpnPric,HghPric,LwPric,ClsPric,TtlTradgVol'
        csv_rows = [header] + [
            f'{self.day},S{i},EQ,INE{i},100,101,99,100,10' for i in range(1400)
        ]
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as zipped:
            zipped.writestr('report.csv', '\n'.join(csv_rows))
        valid = archive.getvalue()
        with patch.object(market, 'download', side_effect=[b'<html>temporary error</html>', valid]) as dl:
            rows = market.fetch(self.day)
        self.assertEqual(len(rows), 1400)
        self.assertEqual(dl.call_count, 2)
        self.assertEqual((market.CACHE / str(self.day)).read_bytes(), valid)

    def test_invalid_response_does_not_overwrite_snapshot(self):
        market.OUT.write_bytes(b'{"date":"2026-12-18","rows":[]}')
        old = market.OUT.read_bytes()
        with patch.object(market, 'download', return_value=b'<html>not a ZIP</html>') as dl:
            with self.assertRaisesRegex(RuntimeError, r'2026-12-19.*4 attempts.*BadZipFile'):
                market.build(self.day)
        self.assertEqual(dl.call_count, 4)
        self.assertEqual(market.OUT.read_bytes(), old)
        self.assertFalse((market.CACHE / str(self.day)).exists())

    def test_clean_404_is_no_report(self):
        with patch.object(market, 'download', side_effect=FetchError(404, 'Not found')) as dl:
            self.assertIsNone(market.fetch(self.day))
        dl.assert_called_once()

    def test_404_does_not_mask_ambiguous_non_zip_response(self):
        failure = FetchError(404, 'Not found')
        with patch.object(market, 'download', side_effect=[b'invalid', failure, failure, failure]):
            with self.assertRaisesRegex(RuntimeError, 'could not be validated'):
                market.fetch(self.day)
