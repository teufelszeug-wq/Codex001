import unittest,tempfile,json,copy
from datetime import datetime,timezone
from pathlib import Path
from jra_precard_gate_v070 import *
class Gate(unittest.TestCase):
    def setUp(self):
        self.now=dt('2027-01-03T12:00:00+09:00')
        self.plan=dict(schema='prism.jra_publication_plan/v1',classification='SYNTHETIC_TEST',calendar_url='https://www.jra.go.jp/keiba/calendar2027/2027/1/0104.html',release_url='https://www.jra.go.jp/news/202612/122701.html',observed_at='2027-01-01T10:00:00+09:00',race_date='2027-01-04',unnumbered_release_not_before='2027-01-02T12:00:00+09:00',numbered_release_not_before='2027-01-03T10:00:00+09:00',expected_races=12,races=[dict(race_id=f'20270104-JRA-NAKAYAMA-{n:02}',venue='中山',name='合成試験',post_time=f'2027-01-04T{n//2+9:02}:{(n%2)*30:02}:00+09:00',surface='turf',distance=1600,race_type='flat') for n in range(1,13)])
        r=self.plan['races'][0];self.capture=copy.deepcopy(r);self.capture.update(schema=SCHEMA,capture_kind='SYNTHETIC_TEST',stage=DRAW,observed_at='2027-01-03T11:00:00+09:00',visible_heading='2027年1月4日 中山 1レース 合成試験 発走9時30分 芝1600m',complete_table_observed=True,result_fields_excluded=True,source_url='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106202701010120270104%2FAA',observed_count=3)
        hs=[]
        for n in range(1,4):
            history=dict(date='2026-12-20',venue='中山',race='試験前走',distance=1600,field_size=10,finish=2,surface='turf',time='1:35.0',visible_history_text='2026年12月20日 中山 試験前走 芝1600 10頭 2着 1:35.0')
            hs.append(dict(name=f'試験馬{n}',number=n,frame=n,jockey='試験騎手',weight=55.0,status='DECLARED',official_horse_id='JRA:'+f'202410000{n}',official_horse_url='https://www.jra.go.jp/JRADB/accessU.html?CNAME=pw01dud10'+f'202410000{n}'+'/AA',visible_draw_cells={'frame':str(n),'number':str(n)},visible_row_text=f'{n} {n} 試験馬{n} 試験騎手 55.0 '+history['visible_history_text'],past_runs=[history]))
        self.capture['horses']=hs
        self.capture['visible_horse_links']={h['name']:h['official_horse_url'] for h in hs}
        self.capture['visible_table_text']=self.capture['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in hs)
        self.staged=copy.deepcopy(self.capture);self.staged.update(stage=STAGE,observed_at='2027-01-02T12:20:00+09:00')
        for h in self.staged['horses']:h.update(number=None,frame=None,visible_draw_cells=None)
    def norm(self,o=None):return normalize(o or self.capture,self.plan,self.now,'a'*64,mode='SYNTHETIC_TEST')
    def test_release_and_plan(self):
        for when,status in [('2027-01-02T11:59:59+09:00','WAITING_UNNUMBERED_RELEASE'),('2027-01-02T12:00:00+09:00','UNNUMBERED_CAPTURE_WINDOW'),('2027-01-03T10:00:00+09:00','NUMBERED_CAPTURE_WINDOW')]:
            self.assertEqual(plan_check(self.plan,dt(when))[1]['status'],status)
        for stage,when in [(STAGE,'2027-01-02T11:59:59+09:00'),(DRAW,'2027-01-03T09:59:59+09:00')]:
            d=copy.deepcopy(self.staged if stage==STAGE else self.capture);d['observed_at']=when
            with self.assertRaises(ValueError):self.norm(d)
    def test_capture_live_classification_guard(self):
        with self.assertRaises(ValueError):normalize(self.capture,self.plan,self.now,'a'*64,mode='LIVE_FACT')
        d=copy.deepcopy(self.capture);d['stage']='REGISTRATION_PRELIMINARY'
        with self.assertRaises(ValueError):self.norm(d)
    def test_identity_and_time(self):
        d=copy.deepcopy(self.capture);d['source_url']=d['source_url'].replace('010120270104','010220270104')
        with self.assertRaises(ValueError):self.norm(d)
        d=copy.deepcopy(self.capture);d['horses'][0]['official_horse_id']='JRA:2024999999'
        with self.assertRaises(ValueError):self.norm(d)
        d=copy.deepcopy(self.capture);d['visible_heading']=d['visible_heading'].replace('2027年1月4日','2027年1月5日')
        with self.assertRaises(ValueError):self.norm(d)
        d=copy.deepcopy(self.capture);d['observed_at']='2027-01-03T12:01:00+09:00'
        with self.assertRaises(ValueError):self.norm(d)
    def test_result_and_history_exclusion(self):
        for location in ('capture','runner','future','dup','visible','stage_number'):
            d=copy.deepcopy(self.staged if location=='stage_number' else self.capture)
            if location=='capture':d['result']=1
            elif location=='runner':d['horses'][0]['finish']=1
            elif location=='future':d['horses'][0]['past_runs'][0]['date']='2027-01-04'
            elif location=='dup':d['horses'][0]['past_runs']*=2
            elif location=='visible':d['horses'][0]['past_runs'][0]['time']='0:10.0'
            else:d['horses'][0]['number']=1
            with self.assertRaises(ValueError):self.norm(d)
    def test_cancel_holes_and_count(self):
        d=copy.deepcopy(self.capture);h=d['horses'][1];h.update(status='CANCELLED',visible_row_text=h['visible_row_text']+' 取消');d['visible_table_text']=d['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in d['horses'])
        c,_=self.norm(d);self.assertEqual([x['number'] for x in c['horses']],[1,3]);self.assertEqual(c['official_cancelled_numbers'],[2])
        d['horses'][1]['visible_row_text']=d['horses'][1]['visible_row_text'].replace('取消','')
        with self.assertRaises(ValueError):self.norm(d)
        d=copy.deepcopy(self.capture);d['horses'][1]['number']=3
        with self.assertRaises(ValueError):self.norm(d)
    def test_comparison_no_name_only_transfer(self):
        a,_=self.norm(self.staged);b,_=self.norm()
        b['horses'][0].pop('official_horse_id');b['horses'][0].pop('official_horse_url');b['horses'][0]['past_runs']=[]
        b['horses'][1]['official_horse_id']='JRA:2024999999'
        c=compare_stage(a,b)
        self.assertEqual(c['matched_id'],['試験馬3']);self.assertEqual(c['name_only'],['試験馬1']);self.assertEqual(len(c['unknown']),1);self.assertEqual(c['history_transferred'],0);self.assertEqual(b['horses'][0]['past_runs'],[])
        self.assertEqual(compare_stage(None,b)['status'],'NO_UNNUMBERED_CAPTURE')
    def test_partial_pedigree_and_no_history(self):
        d=copy.deepcopy(self.capture)
        h=d['horses'][0];h['pedigree']={'sire':'試験父'};h['past_runs']=[];h['visible_row_text']+=' 試験父'
        d['visible_table_text']=d['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in d['horses'])
        c,_=self.norm(d);self.assertEqual(c['horses'][0]['observed_partial_pedigree']['sire'],'試験父');self.assertFalse('pedigree' in c['horses'][0]);self.assertEqual(c['horses'][0]['past_runs'],[])
        h['pedigree']={'sire':'試験父','dam':'試験母','damsire':'試験母父'};h['visible_row_text']+=' 試験母 試験母父'
        d['visible_table_text']=d['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in d['horses'])
        c,_=self.norm(d);self.assertEqual(c['horses'][0]['pedigree']['source'],d['source_url'])
    def test_capture_row_against_full_visible_text(self):
        d=copy.deepcopy(self.capture);d['horses'][0]['jockey']='別騎手';d['horses'][0]['visible_row_text']=d['horses'][0]['visible_row_text'].replace('試験騎手','別騎手')
        with self.assertRaises(ValueError):self.norm(d)
        d=copy.deepcopy(self.capture);d['visible_horse_links']['試験馬1']=d['visible_horse_links']['試験馬2']
        with self.assertRaises(ValueError):self.norm(d)
    def test_program_change_preserved_without_invention(self):
        d=copy.deepcopy(self.capture);d['post_time']='2027-01-04T09:35:00+09:00';d['visible_heading']=d['visible_heading'].replace('9時30分','9時35分')
        d['visible_table_text']=d['visible_heading']+'\n'+'\n'.join(h['visible_row_text'] for h in d['horses'])
        c,delta=self.norm(d);self.assertEqual(c['post_time'],d['post_time']);self.assertIn('post_time',delta)
    def test_output_immutable_and_synthetic_disarmed(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);i=root/'in';i.mkdir();p=i/'plan.json';c=i/'capture.json';a=i/'stage.json'
            for f,o in [(p,self.plan),(c,self.capture),(a,self.staged)]:f.write_bytes(raw(o))
            out=root/'out';z=build(p,c,out,stage_capture_path=a,mode='SYNTHETIC_TEST',as_of=self.now)
            self.assertEqual(build(p,c,out,stage_capture_path=a,mode='SYNTHETIC_TEST',as_of=self.now),z)
            self.assertFalse(z['live_fact_handoff_allowed']);self.assertEqual(read(out/'card.json')['stage'],'NUMBERED_SYNTHETIC_TEST')
            (out/'gate_receipt.json').write_text('{}')
            with self.assertRaises(ValueError):build(p,c,out,stage_capture_path=a,mode='SYNTHETIC_TEST',as_of=self.now)
    def test_inventory_partial_no_drop_and_conflicting_versions(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'plan.json';p.write_bytes(raw(self.plan));a=root/'u';b=root/'n';a.mkdir();b.mkdir()
            (a/'stage.json').write_bytes(raw(self.staged));(b/'draw.json').write_bytes(raw(self.capture))
            z=inventory(p,a,b,as_of=self.now,mode='SYNTHETIC_TEST')
            self.assertEqual((z['planned_count'],z['valid_unnumbered'],z['valid_numbered']),(12,1,1))
            self.assertEqual(sum(x['stages'][DRAW]['status']=='MISSING_CAPTURE' for x in z['races']),11)
            (b/'dup.json').write_bytes(raw(self.capture));(a/'bad.json').write_text('{}')
            z=inventory(p,a,b,as_of=self.now,mode='SYNTHETIC_TEST')
            self.assertEqual(z['races'][0]['stages'][DRAW]['status'],'CONFLICT_SELECT_EXPLICITLY');self.assertEqual(z['valid_numbered'],0);self.assertEqual(len(z['errors']),1)
            t=template(p,self.capture['race_id'],DRAW);self.assertEqual(t['capture_kind'],'UNOBSERVED_TEMPLATE');self.assertEqual(t['horses'],[]);self.assertFalse(t['complete_table_observed'])
    def test_fact_handoff_contract_mock_only(self):
        # Explicitly simulated fixture, not a real official observation. Mock
        # the renderer; assert the gate would hand off only a matching fact card.
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);i=root/'in';i.mkdir();p=i/'p';c=i/'c';pl=copy.deepcopy(self.plan);cap=copy.deepcopy(self.capture)
            pl['classification']='OFFICIAL_VISIBLE_SCHEDULE_TRANSCRIPTION';cap['capture_kind']='OFFICIAL_VISIBLE_TABLE_TRANSCRIPTION'
            p.write_bytes(raw(pl));c.write_bytes(raw(cap))
            def mock_run(card_path,*args,**kwargs):
                card=read(card_path);self.assertEqual(card['stage'],DRAW);self.assertFalse(card['prediction_eligible']);self.assertTrue(card['result_fields_excluded'])
                return dict(card_sha256=sha(Path(card_path).read_bytes()),publication_authorized=False,predictions_created=0,virtual_tickets_created=0)
            with patch('jra_precard_gate_v070.current_time',return_value=self.now),patch('jra_fact_paper_v070.run_live',side_effect=mock_run) as tool:
                z=run_fact(p,c,root/'gate',root/'fact',i/'cfg',i/'roster')
                self.assertFalse(z['publication_authorized']);self.assertEqual(tool.call_count,1)
            self.assertFalse((root/'fact').exists())
    def test_live_fallback_entry_rejects_postoff_and_synthetic(self):
        # Unit test of rejected path only; never call the renderer with synthetic as live.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);i=root/'in';i.mkdir();p=i/'p';c=i/'c';p.write_bytes(raw(self.plan));c.write_bytes(raw(self.capture))
            with self.assertRaises(ValueError):run_fact(p,c,root/'gate',root/'fact',i/'cfg',i/'roster')
            self.assertFalse((root/'fact').exists())
if __name__=='__main__':unittest.main()
