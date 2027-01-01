import unittest
from sectional_grid_v070 import build
class TestSectional(unittest.TestCase):
    def fixture(self):
        base={'date':'2026-12-15','venue':'川崎','distance':1500,'surface':'dirt','going':'良','race':'実走','finish':2,'agari':39.1,'source':'https://www.keiba.go.jp/'}
        return {'race_id':'20270103-NAR-21-09','venue':'川崎','distance':1500,'surface':'dirt','post_time':'2027-01-03T15:00:00+09:00','stage':'NUMBERED_CONFIRMED','result_fields_excluded':True,'expected_count':2,'horses':[{'number':1,'frame':1,'name':'試験馬一','past_runs':[base,dict(base,date='2026-11-15',distance=1400,agari=36.2),dict(base,date='2026-10-15',agari=None)]},{'number':2,'frame':2,'name':'試験馬二','past_runs':[]}]}
    def test_conditions_missing(self):
        r,s=build(self.fixture());self.assertEqual(s,{'min_seconds':38,'max_seconds':41,'observed':1,'other':1,'unknown':1})
        self.assertEqual([q['agari'] for q in r[0]['runs']],[39.1,None,None])
        self.assertEqual(r[1]['runs'],[])
    def test_target_or_duplicates(self):
        c=self.fixture();c['horses'][0]['past_runs'][0]['date']='2027-01-03'
        with self.assertRaises(ValueError):build(c)
        c=self.fixture();c['horses'][0]['past_runs']*=2
        with self.assertRaises(ValueError):build(c)
        c=self.fixture();c['winner']=1
        with self.assertRaises(ValueError):build(c)
    def test_zero(self):
        c=self.fixture();c['horses'][0]['past_runs']=[]
        r,s=build(c);self.assertEqual(s['observed'],0);self.assertIsNone(s['min_seconds'])
if __name__=='__main__':unittest.main()
