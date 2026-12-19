import unittest
from research import sl13_gap_sensitivity as m


class HoldSensitivity(unittest.TestCase):
    def setUp(self):
        self.state=dict(last_mark_session=m.DAYS[0],shares=dict(QQQ=2,TQQQ=1),cash=10,last_equity=50)
        self.marks=dict(QQQ=10,TQQQ=20)
        self.rows=[[m.D(a),m.D(b)] for a,b in [(11,22),(22,44),(11,22)]]

    def test_rebase(self):
        result=m.estimate(self.state,self.marks,self.rows)
        self.assertFalse(result["recovery_authorized"])
        self.assertIsNone(result["verified_paper_nav"])
        self.assertEqual(result["rows"][1]["anchored_return"],"90")
        self.assertEqual(result["rows"][1]["anchored_change"],"94")
        self.assertEqual(result["rows"][2]["anchored_return"],"50")

    def test_reject_drift(self):
        for change in (dict(last_equity=51),dict(cash=-1),dict(last_mark_session=m.DAYS[1])):
            with self.assertRaises(ValueError):
                m.estimate({**self.state,**change},self.marks,self.rows)

    def test_missing_and_invalid(self):
        for rows in (self.rows[:2], self.rows[:2]+[[m.D("NaN"),m.D(1)]]):
            with self.assertRaises(ValueError):
                m.estimate(self.state,self.marks,rows)

    def test_wrong_archive(self):
        with self.assertRaises(ValueError):
            m.run(b"bad",b"bad",self.state,self.marks)
