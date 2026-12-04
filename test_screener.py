from datetime import date,datetime,timedelta
import tempfile,os,unittest
from pathlib import Path
from screener import calculate,normalize,completed_through,demo_rows,dashboard,IST
from nse_public import parse_members, parse_report
from io import BytesIO
from zipfile import ZipFile

D=date(2026,1,1)
def daily(xs): return [(D+timedelta(days=i),x) for i,x in enumerate(xs)]
class TestScreener(unittest.TestCase):
    def test_flat_and_insufficient(self):
        self.assertIsNone(calculate(daily([100]*40))["recent"])
        self.assertIsNone(calculate(daily([100]*29+[110]))["recent"])
    def test_manual_cross_up_and_down(self):
        for a,b,signal in [(100,112,"Bullish"),(112,100,"Bearish")]:
            out=calculate(daily([a]*30+[b]))
            self.assertEqual(out["recent"]["kind"],signal)
            self.assertEqual(out["recent"]["date"],D+timedelta(days=30))
            self.assertAlmostEqual(out["points"][-1][2],(a*5+b)/6)
            self.assertAlmostEqual(out["points"][-1][3],(a*29+b)/30)
    def test_sessions_since(self):
        self.assertEqual(calculate(daily([100]*30+[112]*5))["recent"]["sessions_ago"],4)
    def test_normalize(self):
        got=normalize([("2026-01-02",1),("2026-01-01",8),("2026-01-02",2),("2026-01-03",3),("bad",1),("2026-01-01",float("nan"))],date(2026,1,2))
        self.assertEqual(got,[(date(2026,1,1),8),(date(2026,1,2),2)])
    def test_completed(self):
        self.assertEqual(completed_through(datetime(2026,1,2,15,59,tzinfo=IST)),date(2026,1,1))
        self.assertEqual(completed_through(datetime(2026,1,2,16,0,tzinfo=IST)),date(2026,1,2))
    def test_demo_html_and_chart(self):
        r=demo_rows();html=dashboard(r,[],4,"demo","Sample time","Bullish","DEMO-UP")
        self.assertIn("SYNTHETIC DEMO",html);self.assertIn("<svg",html)
        self.assertIn("DEMO-UP",html);self.assertNotIn("DEMO-DOWN",html)
    def test_official_members_format(self):
        data=("Company Name,Symbol,Series\n"+"".join(f"Firm {i},SYM{i},EQ\n" for i in range(100))).encode()
        self.assertEqual(len(parse_members(data)),100)
    def test_public_zip_filters_date_and_series(self):
        file=BytesIO()
        data=("TradDt,TckrSymb,SctySrs,ClsPric\n"+"".join(f"2026-01-01,SYM{i},EQ,123.45\n" for i in range(500)))
        data+="2026-01-02,WRONGDAY,EQ,50\n2026-01-01,WRONGSERIES,BE,10\n"
        with ZipFile(file,"w") as z: z.writestr("fake.csv",data)
        got=parse_report(file.getvalue(),D)
        self.assertEqual(len(got),500)
        self.assertEqual(got["SYM0"],123.45)
    def test_ampersand_symbol_link(self):
        r=demo_rows()[0];r["symbol"]="M&M"
        body=dashboard([r],[],1,"demo","Example","Bullish","M&M")
        self.assertIn("symbol=M%26M",body);self.assertIn(">M&amp;M<",body)
        self.assertIn("<svg",body)
if __name__=="__main__": unittest.main()
