import importlib.util
from pathlib import Path
import unittest
from datetime import date,timedelta
p=Path(__file__).resolve().parents[1]/"research"/"hps_event_returns.py"
s=importlib.util.spec_from_file_location("hps_event_returns",p)
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class TestEventReturns(unittest.TestCase):
    def setUp(self):
        self.days=[str(date(2023,1,1)+timedelta(days=i)) for i in range(600)]
        self.raw={sym:[{"date":d,"open":100.0,"close":100.0} for d in self.days] for sym in m.SYMBOLS}
        self.reg={"research_only":True,"records":[{"quarter":"Q","published":self.days[299],"backlog_yoy":122,"backlog_scope":"consolidated"},{"quarter":"U","published":self.days[350],"backlog_yoy":None,"backlog_scope":None}]}
    def test_next_day_and_horizon(self):
        r=m.study(self.reg,self.raw,self.days)
        x=r["events"][0]["horizons"]["20"]["label"]
        self.assertEqual(x["entry"],self.days[300])
        self.assertEqual(x["exit"],self.days[319])
        self.assertEqual(x["excess_return"],0)
    def test_unknown_not_nontrigger(self):
        r=m.study(self.reg,self.raw,self.days)
        self.assertEqual(r["summary"]["20"]["known_nontrigger"]["observed"],0)
        self.assertEqual(r["summary"]["20"]["unknown"]["observed"],1)
    def test_missing_session_blocks(self):
        self.raw[m.SYMBOLS[0]].pop(305)
        r=m.study(self.reg,self.raw,self.days)
        self.assertEqual(r["events"][0]["horizons"]["20"]["status"],"MISSING_SESSIONS")
    def test_unmatured(self):
        r=m.study(self.reg,self.raw,self.days[:310])
        self.assertEqual(r["events"][0]["horizons"]["20"]["status"],"UNMATURED")
    def test_prior_controls(self):
        a,b=(m.prices_for(self.raw[x]) for x in m.SYMBOLS)
        r=m.matched(self.days,a,b,300,20,[100,300])
        self.assertGreater(len(r),0)
        self.assertTrue(all(x["exit"]<self.days[300] for x in r))
        self.assertTrue(all(not x["entry"]<=self.days[100]<=x["exit"] for x in r))
        self.assertTrue(all(x["exit"]<y["entry"] or y["exit"]<x["entry"] for i,x in enumerate(r) for y in r[i+1:]))
    def test_future_price_mutation_not_match(self):
        a,b=(m.prices_for(self.raw[x]) for x in m.SYMBOLS)
        before=m.matched(self.days,a,b,300,20,[300])
        a[self.days[300]]["close"]=999
        self.assertEqual(before,m.matched(self.days,a,b,300,20,[300]))
    def test_no_promotion(self):
        r=m.study(self.reg,self.raw,self.days)
        self.assertFalse(r["promotion_allowed"])
        self.assertEqual(r["strict_pit_eligible"],0)
    def test_scope_guard(self):
        self.reg["records"][0]["backlog_scope"]="segment"
        with self.assertRaises(ValueError):m.study(self.reg,self.raw,self.days)
    def test_xtse_holiday(self):
        d=m.sessions("2026-07-01","2026-07-03")
        self.assertEqual(d[0],"2026-07-02")
