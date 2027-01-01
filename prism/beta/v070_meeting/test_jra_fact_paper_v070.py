import copy,json,os,unittest,tempfile
from datetime import datetime,timezone
from pathlib import Path
from jra_fact_paper_v070 import prepare,render,sha,run_live
from prepublication_v070 import prepare as wrap
ROOT=Path(__file__).resolve()
CFG=Path('PRISM_BETA_v0.6.5/mpaper_editorial_20261230.json').resolve()
class JraFact(unittest.TestCase):
    def fixture(self):
        # Synthetic non-race test: no external lookup, no model, no prediction.
        observed='2026-12-01T00:00:00+00:00';p='2026-12-10T15:00:00+09:00'
        url='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106202605011120261210%2FAA'
        def h(n):return {'number':n,'frame':n,'name':'試験馬'+str(n),'jockey':'試験騎手','weight':55,'sex':'牡','age':3,'trainer':'試験調教師','pedigree':{'sire':'試験父','dam':'試験母','damsire':'試験母父','source':url},'past_runs':[{'date':'2026-11-29','race':'前走資料','venue':'東京','distance':2000,'surface':'turf','field_size':10,'finish':2,'source':url}]}
        return {'race_id':'20261210-JRA-NAKAYAMA-11','stage':'NUMBERED_CONFIRMED','race_type':'flat','model_family':'jra_turf','surface':'turf','distance':2000,'venue':'中山','name':'試験レース','post_time':p,'observed_at':observed,'result_fields_excluded':True,'expected_count':2,'horses':[h(1),h(2)],'sources':[{'url':url,'authority':'JRA','observed_at':observed,'sha256':'a'*64}]}
    def test_archive_no_prediction_and_exclusion(self):
        c=self.fixture();o=prepare(c);self.assertEqual(o['history_count'],2);self.assertEqual(o['mode'],'ARCHIVE_PROOF')
        self.assertNotIn('odds',o['rows'][0])
        for change in ('winner','result'):
            d=copy.deepcopy(c);d[change]=1
            with self.assertRaises(ValueError):prepare(d)
        d=copy.deepcopy(c);d['horses'][0]['past_runs'][0]['date']='2026-12-09'
        with self.assertRaises(ValueError):prepare(d)
        d=copy.deepcopy(c);d['horses'][0]['past_runs'][0]['source']='https://example.com/'
        self.assertEqual(prepare(d)['history_count'],1)
    def test_draw_source_rejected(self):
        c=self.fixture()
        for url in ('https://www.jra.go.jp/keiba/race/001/horse.html','https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106202605011220261210%2FAA'):
            d=copy.deepcopy(c);d['sources'][0]['url']=url
            with self.assertRaises(ValueError):prepare(d)
        d=copy.deepcopy(c);d['sources'][0].pop('sha256')
        with self.assertRaises(ValueError):prepare(d)
    def future_fixture(self):
        c=self.fixture();c['race_id']='20990104-JRA-NAKAYAMA-11';c['post_time']='2099-01-04T15:00:00+09:00';c['sources'][0]['url']='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106209901011120990104%2FAA';return c
    def test_live_entry_resume(self):
        c=self.future_fixture()
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inp=root/'input';inp.mkdir();card=inp/'card.json';card.write_text(json.dumps(c,ensure_ascii=False));roster=inp/'roster.json';roster.write_text('{}')
            out=root/'new';a=run_live(card,out,CFG,roster);b=run_live(card,out,CFG,roster)
            self.assertEqual(a,b);self.assertFalse(a['publication_authorized']);self.assertEqual(a['predictions_created'],0)
            (out/'paper/JRA_FACT_PROOF.pdf').write_bytes(b'bad')
            with self.assertRaises(ValueError):run_live(card,out,CFG,roster)
    def test_live_wrapper_fact_route(self):
        c=self.fixture();c['race_id']='20990104-JRA-NAKAYAMA-11';c['post_time']='2099-01-04T15:00:00+09:00'
        c['sources'][0]['url']='https://www.jra.go.jp/JRADB/accessD.html?CNAME=pw01dde0106209901011120990104%2FAA'
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);inp=root/'input';inp.mkdir();card=inp/'card.json';card.write_text(json.dumps(c,ensure_ascii=False));roster=inp/'roster.json';roster.write_text('{}')
            before=sha(card.read_bytes())
            # Ordinary v070 wrapper: unsupported JRA is fact-only, no forecast or ledger created.
            # Keep config outside both isolated input/output trees.
            out=root/'wrapper';r=wrap(card,out,CFG,roster,['りお'],mode='DEVELOPMENT')
            self.assertEqual(r['base']['status'],'FACT_ONLY_UNSUPPORTED_MODEL')
            event=Path(r['event_dir']);self.assertFalse((event/'frozen/forecast.json').exists())
            with self.assertRaises(ValueError):render(card,CFG,root/'unbound.pdf','LIVE_FACT_PROOF')
            p=root/'fact.pdf';z=render(card,CFG,p,'LIVE_FACT_PROOF',out)
            self.assertEqual((z['pages'],z['predictions_created'],z['virtual_tickets_created']),(2,0,0))
            self.assertFalse(z['publication_authorized']);self.assertEqual(before,sha(card.read_bytes()))
            with self.assertRaises(ValueError):render(card,CFG,p,'LIVE_FACT_PROOF',out)
            # Tampering with verified handoff prevents factual release.
            (event/'fact_only.json').write_text('{}')
            with self.assertRaises(ValueError):render(card,CFG,root/'bad.pdf','LIVE_FACT_PROOF',out)
if __name__=='__main__':unittest.main()
