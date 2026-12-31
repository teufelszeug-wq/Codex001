import unittest
from specialist_evidence import pair_report,position_report,match
class EvidenceTests(unittest.TestCase):
 def test_name_never_verified_without_id(self):
    self.assertEqual(match('矢野貴之','矢野貴'),'ABBREVIATED_NAME_CANDIDATE_NOT_ID')
    self.assertEqual(match('笹川翼','笹川翼'),'EXACT_NAME_CANDIDATE_NOT_ID')
    self.assertEqual(match('笹川翼','笹川翼','1','2'),'DIFFERENT_ID')
    self.assertEqual(match('笹川翼','笹川','1','1'),'ID_MATCH')
 def test_zero_distinct_unknown(self):
    rows=pair_report({'horses':[{'number':1,'name':'A','official_current_pair_record':[0,0,0,0]},{'number':2,'name':'B'}]})
    self.assertEqual(rows[0]['pair_starts'],0);self.assertIsNone(rows[0]['pair_top3_rate'])
    self.assertIsNone(rows[1]['pair_starts']);self.assertIsNone(rows[1]['pair_top3_rate'])
    self.assertEqual(rows[0]['current_identity_status'],'ID_UNCONFIRMED_NO_PROFILE_LINK')
 def test_link_not_verified(self):
    r=pair_report({'horses':[{'number':1,'name':'A','jockey_profile_url':'https://example.com/profile','official_jockey_id':'1'}]})[0]
    self.assertEqual(r['current_identity_status'],'PROFILE_LINK_UNCONFIRMED_ID')
 def test_position_absence_not_zero_rating(self):
    c={'venue':'川崎','surface':'dirt','distance':1600,'horses':[{'number':1,'name':'A','past_runs':[]},{'number':2,'name':'B','past_runs':[{'date':'2026-08-01','venue':'川崎','distance':1600,'race':'test','field_size':12,'positions':[3,3,2,1],'finish':1,'source':'https://example.com','surface':'dirt'}]}]}
    a,b=position_report(c)
    self.assertEqual(a['status'],'NO_POSITION_DATA')
    self.assertEqual((b['observed_count'],b['same_condition_first_quarter_count']),(1,1))
if __name__=='__main__':unittest.main()
