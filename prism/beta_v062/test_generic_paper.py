import json, tempfile, unittest
from pathlib import Path
from datetime import datetime,timezone
from generic_paper import render, mark_map, time_label, preflight, read, sha, W, H
from prism_beta.core import digest
HERE=Path(__file__).resolve().parent
CFG=HERE/'mpaper_editorial_20261230.json'
class TestGenericPaper(unittest.TestCase):
    def fixture(self,root,total=6):
        horses=[]
        for i in range(1,total+1):
            horses.append({'number':i,'frame':min(8,(i-1)*8//total+1),'name':f'試験馬{i}','sex':'牝','age':3,'weight':54.0,'jockey':'テスト騎手','pedigree':{'sire':'架空父','dam':'架空母','damsire':'架空母父'},'career':[1,2,3,4], 'course':[1,1,0,2], 'distance_record':[1,0,0,1], 'official_current_pair_record':[1,0,0,0],
                           'past_runs':[{'date':'2025-01-01','venue':'試験場','race':'テスト競走','field_size':max(9,total),'finish':i,'surface':'dirt','distance':1400,'going':'良','time':'1293','weight':54,'jockey':'テスト騎手','bodyweight':450,'popularity':i,'agari':40.1,'positions':[1,2,3]}]})
        c={'race_id':'20251231-NAR-試験場-1','name':'校正用競走','venue':'試験場','distance':1400,'surface':'dirt','post_time':'2025-12-31T11:05:00+09:00','horses':horses,'expected_count':total,'official_grade':'普通'}
        order=[{'number':h['number'],'name':h['name'],'score':h['number']} for h in horses]
        r={'race_id':c['race_id'],'common_card_hash':digest(c),'field_size':total,'run_id':'fixture','editor_rankings':order,'readers':{'rio':{'ranking':order[::-1]},'ability':{'ranking':order[::-1]}},'tickets':[]}
        (root/'card.json').write_text(json.dumps(c,ensure_ascii=False))
        (root/'forecast.json').write_text(json.dumps(r,ensure_ascii=False))
        s={'saved_at':'2025-12-31T10:00:00+09:00','post':c['post_time'],'execution':r['run_id'],'card_sha256':sha(root/'card.json'),'forecast_sha256':sha(root/'forecast.json')}
        (root/'snapshot.json').write_text(json.dumps(s))
        return c,r,s
    def test_ties_and_time(self):
        self.assertEqual(mark_map([{'number':1,'score':1},{'number':2,'score':1},{'number':3,'score':3}]),{1:'◎',2:'◎',3:'○'})
        self.assertEqual(time_label('509'),'0:50.9')
        self.assertEqual(time_label('1293'),'1:29.3')
        self.assertEqual(time_label('2:04.5'),'2:04.5')
    def test_render_preserves_sources_and_is_postoff(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);c,r,s=self.fixture(d);out=d/'paper.pdf';receipt=render(d,CFG,out)
            self.assertTrue(out.read_bytes().startswith(b'%PDF'))
            self.assertEqual(receipt['classification'],'POSTOFF_LAYOUT_REPRODUCTION_OF_PREOFF_FORECAST')
            self.assertEqual(receipt['color_mode'],'CMYK')
            self.assertEqual(receipt['card_sha256'],s['card_sha256'])
            self.assertEqual(receipt['forecast_sha256'],s['forecast_sha256'])
            self.assertEqual(sha(d/'card.json'),s['card_sha256'])
            self.assertEqual(sha(d/'forecast.json'),s['forecast_sha256'])
            labels={x['label']:x for x in receipt['font_audit']}
            self.assertTrue(all(labels[f'horse_{i}']['text']==h['name'] for i,h in enumerate(c['horses'],1)))
            self.assertTrue(all(labels[f'horse_{i}']['bbox'][0]>labels[f'horse_{i+1}']['bbox'][0] for i in range(1,6)))
            self.assertTrue(all(0<=x['bbox'][0]<x['bbox'][2]<=W and 0<=x['bbox'][1]<x['bbox'][3]<=H for x in receipt['font_audit']))
            self.assertIn('edition',labels)
            self.assertTrue(any(x['text']=='発走前原本再現' for x in receipt['font_audit']))
            with self.assertRaises(FileExistsError):render(d,CFG,out)
    def test_eighteen_parallel_runner_layout(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);c,r,s=self.fixture(d,total=18)
            # Long but genuine-format pedigree test: no clipping to fit narrow columns.
            c['horses'][0]['name']='ロングホーステストケース'
            c['horses'][0]['pedigree']['dam']='エーシンマダムジー'
            c['horses'][0]['pedigree']['damsire']="Giant's Causeway"
            r['common_card_hash']=digest(c)
            (d/'card.json').write_text(json.dumps(c,ensure_ascii=False))
            (d/'forecast.json').write_text(json.dumps(r,ensure_ascii=False))
            s['card_sha256']=sha(d/'card.json');s['forecast_sha256']=sha(d/'forecast.json')
            (d/'snapshot.json').write_text(json.dumps(s))
            receipt=render(d,CFG,d/'wide.pdf')
            self.assertEqual(receipt['field'],18)
            labels={x['label']:x for x in receipt['font_audit']}
            self.assertEqual(labels['horse_1']['text'],c['horses'][0]['name'])
            self.assertTrue(all(labels[f'horse_{i}']['bbox'][0]>labels[f'horse_{i+1}']['bbox'][0] for i in range(1,18)))
    def test_original_tampered_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);c,r,s=self.fixture(d)
            c['horses'][0]['name']='tampered'
            (d/'card.json').write_text(json.dumps(c))
            with self.assertRaises(AssertionError): render(d,CFG,d/'bad.pdf')
    def test_late_original_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);c,r,s=self.fixture(d);s['saved_at']=s['post']
            (d/'snapshot.json').write_text(json.dumps(s))
            with self.assertRaises(AssertionError):render(d,CFG,d/'late.pdf')
if __name__=='__main__':unittest.main()
