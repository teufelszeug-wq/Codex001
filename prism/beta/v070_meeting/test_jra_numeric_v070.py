import copy,json,tempfile,unittest
from pathlib import Path
from datetime import datetime
from jra_numeric_v070 import *
class Numerical(unittest.TestCase):
    def setUp(self):
        self.at=dt('2027-01-02T03:35:00+09:00')
        self.card=dict(race_id='20260927-JRA-HANSHIN-12',name='試験',venue='阪神',post_time='2026-09-27T16:05:00+09:00',distance=1600,surface='turf',stage='NUMBERED_CONFIRMED',race_type='flat',observed_at='2026-12-28T00:51:36+00:00',source_classification=ARCHIVE,expected_count=3,sources=[dict(url='https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde1009202604091220260927/88',observed_at='2026-12-28T00:51:36+00:00',sha256='a'*64)],horses=[])
        for n in range(1,4):
            oid='JRA:'+f'202410000{n}'
            u='https://www.jra.go.jp/JRADB/accessU.html?CNAME=pw01dud10'+oid[4:]+'/AA'
            self.card['sources'].append(dict(url=u,observed_at='2026-12-28T00:51:36+00:00',sha256=f'{n}'*64))
            hist=[dict(date='2026-09-01',venue='東京',race='試験過去',distance=1600,surface='turf',race_type='flat',field_size=11,finish=n,source=u)]
            self.card['horses'].append(dict(name=f'試験馬{n}',number=n,frame=n,official_horse_id=oid,source_profile=u,past_runs=hist))
    def go(self,c=None):return model(c or self.card,'ARCHIVE',self.at)
    def test_exact_ranks_no_market(self):
        r=self.go();v=r['views']['same_surface_form']
        self.assertEqual(v['status'],'COMPLETE_UNCALIBRATED_REFERENCE')
        self.assertEqual([z['numbers'] for z in v['ranking_tie_groups']],[[1],[2],[3]])
        self.assertEqual([a['score'] for a in v['rows']],[100,90,80])
        self.assertEqual(v['low_support'],3);self.assertIsNone(r['win_probability']);self.assertIsNone(r['expected_value']);self.assertEqual(r['tickets'],[]);self.assertFalse(r['formal_forecast'])
    def test_rank_ties_and_invariance(self):
        self.card['horses'][1]['past_runs'][0]['finish']=1
        a=self.go();g=a['views']['same_surface_form']['ranking_tie_groups']
        self.assertEqual(g[0],dict(rank_from=1,rank_to=2,numbers=[1,2],score=100))
        self.card['horses'].reverse();b=self.go()
        self.assertEqual(a['views'],b['views'])
        self.card['horses'][0]['past_runs'][0]['finish']=1
        self.assertEqual(self.go()['views']['same_surface_form']['status'],'HOLD_ALL_TIED')
    def test_recency_weight_and_distance_fallback(self):
        h=self.card['horses'][0];o=h['past_runs'][0]
        h['past_runs'] += [dict(o,date='2026-08-01',finish=11,distance=1800),dict(o,date='2026-07-01',finish=6,distance=1801)]
        a=self.go()['views'];self.assertEqual(a['same_surface_form']['rows'][0]['score'],58.3333)
        self.assertEqual(a['same_surface_near_distance_form']['rows'][0]['score'],60)
        self.card['horses'][2]['past_runs'][0]['distance']=1801
        r=self.go();self.assertEqual(r['preferred_view'],'same_surface_form');self.assertEqual(r['views']['same_surface_near_distance_form']['ranking_tie_groups'],[])
    def test_missing_nonJRA_and_surface_not_zero(self):
        self.card['horses'][0]['past_runs'][0]['venue']='大井'
        self.card['horses'][1]['past_runs'][0]['surface']='dirt'
        r=self.go();v=r['views']['same_surface_form'];self.assertEqual(v['covered'],1);self.assertEqual(v['ranking_tie_groups'],[]);self.assertEqual([x['score'] for x in v['rows'][:2]],[None,None]);self.assertIsNone(r['preferred_view'])
    def test_true_zero_and_one_runner_not_comparable(self):
        self.card['horses'][0]['past_runs'][0]['finish']=11
        self.card['horses'][1]['past_runs'][0].update(field_size=1,finish=1)
        v=self.go()['views']['same_surface_form'];self.assertEqual(v['rows'][0]['score'],0);self.assertIsNone(v['rows'][1]['score'])
    def test_leakage_duplicate_and_invalid_rank(self):
        for field,value in [('date','2026-09-27'),('date','2026-09-28'),('finish',12),('result',1),('source','https://other.test')]:
            c=copy.deepcopy(self.card);c['horses'][0]['past_runs'][0][field]=value
            with self.assertRaises(ValueError):self.go(c)
        c=copy.deepcopy(self.card);c['horses'][0]['past_runs']*=2
        with self.assertRaises(ValueError):self.go(c)
        for field in ['odds','finish','popularity','pre_rating','video_ability','speed_mean3']:
            c=copy.deepcopy(self.card);c['horses'][0][field]=1
            with self.assertRaises(ValueError):self.go(c)
    def test_source_id_and_future_observation(self):
        for which in ('duplicate_id','wrong_id','source_time','source_sha','wrong_race','future_observation'):
            c=copy.deepcopy(self.card)
            if which=='duplicate_id':c['horses'][0]['official_horse_id']=c['horses'][1]['official_horse_id']
            elif which=='wrong_id':c['horses'][0]['official_horse_id']='JRA:2024999999'
            elif which=='source_time':c['sources'][1]['observed_at']='2027-01-03T00:00:00+09:00'
            elif which=='source_sha':c['sources'][1]['sha256']='bad'
            elif which=='wrong_race':c['race_id']='20260926-JRA-HANSHIN-12'
            else:c['observed_at']='2027-01-03T00:00:00+09:00'
            with self.assertRaises(ValueError):self.go(c)
    def test_no_new_or_live_field_from_archive(self):
        with self.assertRaises(ValueError):model(self.card,'LIVE_GATE',self.at)
        for k,v in [('stage','REGISTRATION_UNNUMBERED'),('race_type','jump'),('surface','jump')]:
            c=copy.deepcopy(self.card);c[k]=v
            with self.assertRaises(ValueError):self.go(c)
    def test_visible_gate_synthetic_contract_and_cancel_hole(self):
        from test_jra_precard_gate_v070 import Gate
        t=Gate();t.setUp();cap=t.capture;cap['horses'][1].update(status='CANCELLED',visible_row_text=cap['horses'][1]['visible_row_text']+' 取消')
        cap['visible_table_text']=cap['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in cap['horses'])
        c,_=t.norm(cap);r=model(c,'SYNTHETIC_TEST',t.now)
        self.assertEqual([x['number'] for x in r['views']['same_surface_form']['rows']],[1,3])
        self.assertFalse(r['formal_forecast']);self.assertFalse(r['publication_authorized'])
        with self.assertRaises(ValueError):model(c,'LIVE_GATE',t.now)
        with tempfile.TemporaryDirectory() as td:
            tpath=Path(td);(tpath/'plan.json').write_bytes(raw(t.plan));(tpath/'capture.json').write_bytes(raw(cap))
            with self.assertRaises(ValueError):run_live(tpath/'plan.json',tpath/'capture.json',tpath/'out.json')
            self.assertFalse((tpath/'out.json').exists())
    def test_immutable_report(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'ref.json';r=self.go();write_once(p,r);write_once(p,r);a=p.read_bytes()
            r['tickets']=[1]
            with self.assertRaises(ValueError):write_once(p,r)
            self.assertEqual(a,p.read_bytes())
if __name__=='__main__':unittest.main()
