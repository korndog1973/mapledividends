import csv, io, math, os, sys, unittest
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'site'))
import market_risk as m
NOW = datetime(2026,12,28,8,tzinfo=timezone.utc)
def fixture(last=date(2026,12,23), n=40):
    out=io.StringIO()
    w=csv.DictWriter(out,fieldnames=['Date']+list(m.FIELDS)+list(m.REGIONS)); w.writeheader()
    for i in range(n):
        value=1 if i<20 else -1
        w.writerow({'Date':(last-timedelta(days=n-1-i)).isoformat(), **{f:(value if f in ('OFR FSI','Credit','United States') else 0) for f in m.FIELDS+m.REGIONS}})
    return out.getvalue()
class MarketRiskTest(unittest.TestCase):
    def test_valid(self):
        x=m.from_csv(fixture(),NOW)
        self.assertTrue(x['available']); self.assertEqual(x['stress40'],20); self.assertEqual(x['stress20'],0)
        self.assertEqual(x['value'],-1); self.assertEqual(len(x['history']),40)
        self.assertLessEqual(datetime.fromisoformat(x['expires'])-NOW,timedelta(hours=30))
    def test_stale(self): self.assertFalse(m.from_csv(fixture(date(2026,12,20)),NOW)['available'])
    def test_future(self):
        with self.assertRaises(ValueError): m.from_csv(fixture(date(2026,12,29)),NOW)
    def test_short(self):
        with self.assertRaises(ValueError): m.from_csv(fixture(n=39),NOW)
    def test_missing(self):
        with patch.dict(os.environ, {'SKIP_FETCH':'1'},clear=True): self.assertFalse(m.load(NOW)['available'])
    def test_invalid(self):
        with patch('market_risk.urlopen',side_effect=OSError('unreachable')),patch.dict(os.environ,{},clear=True): self.assertFalse(m.load(NOW)['available'])
    def test_fixture_production(self):
        with patch.dict(os.environ, {'RISK_MONITOR_CSV':'/tmp/something','REQUIRE_FRESH_DATA':'1'},clear=True): self.assertFalse(m.load(NOW)['available'])
if __name__=='__main__': unittest.main()
