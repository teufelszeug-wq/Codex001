import unittest,copy
from jra_fact_paper_v070 import prepare
class JraPartial(unittest.TestCase):
    def card(self):
        u='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106202605011120261210%2FAA'
        return dict(race_id='20261210-JRA-NAKAYAMA-11',name='合成試験',venue='中山',distance=2000,surface='turf',race_type='flat',stage='NUMBERED_CONFIRMED',post_time='2026-12-10T15:00:00+09:00',observed_at='2026-12-09T10:00:00+09:00',expected_count=2,result_fields_excluded=True,official_source_kind='OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION',sources=[dict(authority='JRA',url=u,observed_at='2026-12-09T10:00:00+09:00',sha256='a'*64,scope='VISIBLE_TABLE_TRANSCRIPTION_NOT_RAW_ORIGIN_BYTES')],horses=[dict(number=n,frame=n,name=f'試験馬{n}',jockey='試験騎手',weight=55.0,observed_partial_pedigree=dict(sire='試験父',source=u)) for n in (1,2)])
    def test_partial_pedigree_preserved_missing_fields_not_invented(self):
        a=prepare(self.card())
        self.assertEqual(a['rows'][0]['pedigree'],{'sire':'試験父','dam':None,'damsire':None})
        self.assertEqual(a['draw_sources'][0]['scope'],'VISIBLE_TABLE_TRANSCRIPTION_NOT_RAW_ORIGIN_BYTES')
    def test_partial_requires_exact_source(self):
        c=self.card();c['horses'][0]['observed_partial_pedigree']['source']='https://www.jra.go.jp/unknown'
        with self.assertRaises(ValueError):prepare(c)
        c=self.card();c.pop('official_source_kind')
        with self.assertRaises(ValueError):prepare(c)
if __name__=='__main__':unittest.main()
