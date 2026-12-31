import unittest
from virtual_ledger import ledger
from prism_beta.core import digest
class Tests(unittest.TestCase):
    def fixture(self,classification):
        c={'race_id':'SYNTHETIC','post_time':'2099-01-01T10:00:00+09:00','horses':[{'number':1,'name':'架空馬A'},{'number':2,'name':'架空馬B'}]}
        r=[{'number':1,'name':'架空馬A','score':1.},{'number':2,'name':'架空馬B','score':0.}]
        f={'race_id':c['race_id'],'common_card_hash':digest(c),'created_at':'2098-12-31T10:00:00+09:00','run_id':'SYNTHETIC_RUN','classification':classification,'editor_rankings':r,'readers':{}}
        return ledger(f,c,archive=True)
    def test_mixed_classification(self):
        x=self.fixture('LIVE_PREOFF_MIXED_JRA_NAR_UNCALIBRATED_NO_BETS');self.assertEqual(x['points'],0);self.assertEqual(x['virtual_yen'],0);self.assertEqual(x['submissions'][0]['status'],'HOLD_NO_BET')
    def test_regular_unchanged(self):
        x=self.fixture('LIVE_PREOFF_NAR_ARCHIVE_WINDOW_TRIAL');self.assertEqual(x['points'],1);self.assertEqual(x['virtual_yen'],100)
    def test_hold(self):
        self.assertEqual(self.fixture('HOLD_RECENT_COMPARATIVE_EVIDENCE_INCOMPLETE')['points'],0)
if __name__=='__main__':unittest.main()
