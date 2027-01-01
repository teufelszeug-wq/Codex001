"""All synthetic tests. Actual historical source tests use a separate script."""
import json,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from zipfile import ZipFile
from copy import deepcopy
from lxml import html,etree
from jra_result_adapter_v070 import adapt,KIND
from edition_settlement_mixed_v070 import run,NAMES
from settle_virtual_v070 import digest,sha
RID='20990101-JRA-TOKYO-01';POST='2099-01-01T10:00:00+09:00';PRE='2099-01-01T00:00:00+09:00'
OBS='2099-01-01T11:00:00+09:00';NOW=datetime.fromisoformat('2099-01-01T13:00:00+09:00')
URL='https://www.jra.go.jp/JRADB/accessS.html?CNAME=pw01sde0105209901010120990101/AA'
def fixture(root):
    horses=[dict(number=i,name=f'TEST{i}',frame=i,official_horse_id=f'JRA:{2099000000+i}') for i in range(1,9)]
    rows=''.join(f'<tr><td class="place">{i if i<8 else "除外"}</td><td class="waku"><img alt="枠{i}色"/></td><td class="num">{i}</td><td class="horse"><a href="/JRADB/accessU.html?CNAME=pw01dud10{2099000000+i}/AA">TEST{i}</a></td></tr>' for i in range(1,9))
    combos={'win':[('1',300)],'place':[('1',120),('2',140),('3',180)],'wakuren':[('1-2',500)],'wide':[('1-2',200),('1-3',250),('2-3',300)],'umaren':[('1-2',600)],'umatan':[('1-2',1000)],'trio':[('1-2-3',800)],'tierce':[('1-2-3',2000)]}
    items=''.join('<li class="'+k+'">'+''.join(f'<div class="line"><div class="num">{a}</div><div class="yen">{v:,}円</div></div>' for a,v in pairs)+'</li>' for k,pairs in combos.items())
    s=f'<html><head><title>レース結果 JRA</title></head><body><div class="race_header">2099年1月1日（木曜） 1回東京1日 発走時刻：10時00分<div class="race_number"><img alt="1レース"/></div></div><table>{rows}</table><div class="refund_area"><div class="refund_unit"><ul>{items}</ul></div><div class="refund_unit restoration">返還馬番 8番 返還同枠 8枠</div></div></body></html>'
    p=root/'result.html';p.write_bytes(s.encode('cp932'));c=root/'result.capture.txt';c.write_text(OBS+'\n'+URL+'\n'+sha(p.read_bytes()))
    card=dict(race_id=RID,stage='NUMBERED_CONFIRMED',result_fields_excluded=True,post_time=POST,expected_count=8,venue='東京',horses=horses)
    return p,c,card
def put(root,p,c):
    e=dict(race_id=RID,html=p.name,capture=c.name,html_sha256=sha(p.read_bytes()),capture_sha256=sha(c.read_bytes()))
    m=root/'jra.json';m.write_text(json.dumps(dict(schema='PRISM_JRA_RESULT_MANIFEST_v1',date='2099-01-01',entries=[e])))
    return m
class TestJRA(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name);self.p,self.c,self.card=fixture(self.root)
    def rewrite(self,d):
        self.p.write_bytes(etree.tostring(d,encoding='unicode').encode('cp932'))
        self.c.write_text(OBS+'\n'+URL+'\n'+sha(self.p.read_bytes()))
    def dom(self):return html.fromstring(self.p.read_bytes().decode('cp932'))
    def get(self,**kw):return adapt(self.p,self.c,RID,card=self.card,as_of=NOW,**kw)
    def test_ordinary_and_refund(self):
        r=self.get();self.assertEqual(r['status'],'FINAL');self.assertEqual(len(r['complete_bet_types']),8);self.assertEqual(r['refund_numbers'],[8]);self.assertFalse(r['frame_refund_complete']);self.assertEqual(len(r['payouts']),12)
    def test_missing_payout_not_loss(self):
        d=self.dom();e=d.xpath('//li[@class="wide"]/div')[0];e.getparent().remove(e);self.rewrite(d)
        r=self.get();self.assertEqual(r['unresolved_bet_types'],['ワイド']);self.assertFalse(any(x['bet_type']=='ワイド' for x in r['payouts']))
    def test_bad_refund_hold(self):
        d=self.dom();d.xpath('//div[contains(@class,"restoration")]')[0].text='返還馬番 7番';self.rewrite(d)
        self.assertEqual(self.get()['status'],'PENDING')
    def test_identity_tamper_and_future(self):
        c=deepcopy(self.card);c['horses'][0]['name']='wrong'
        with self.assertRaises(ValueError):adapt(self.p,self.c,RID,card=c,as_of=NOW)
        with self.assertRaises(ValueError):adapt(self.p,self.c,RID,card=self.card,as_of=datetime.fromisoformat(PRE))
        self.p.write_bytes(self.p.read_bytes()+b' ')
        with self.assertRaises(ValueError):self.get()
    def test_result_derived_card_rejected(self):
        self.card['source_classification']='RESULT_DERIVED_FIELD_HISTORICAL_PROFILE_REPLAY_ONLY'
        with self.assertRaises(ValueError):self.get()
    def test_mismatching_header(self):
        d=self.dom();d.xpath('//div[@class="race_header"]')[0].text='2099年1月2日（木曜） 1回東京1日 発走時刻：10時00分';self.rewrite(d)
        with self.assertRaises(ValueError):self.get()
    def test_mixed_archive_virtual(self):
        p=self.root;f=dict(race_id=RID,run_id='synthetic-test',common_card_hash=digest(self.card),field_size=8,created_at=PRE,readers={})
        ts=[]
        for k,a in [('単勝',[1]),('馬連',[1,8]),('ワイド',[2,3]),('三連単',[1,3,2]),('枠連',[1,2])]:
            ts.append(dict(ticket_id=digest([RID,'本紙',f['run_id'],k,a]),bet_type=k,combination=a,point_count=1,yen=100))
        q=dict(submission_id=digest([RID,'本紙',f['run_id']]),person='本紙',source_run_id=f['run_id'],source_status='EDITOR',tickets=ts,point_count=5,virtual_yen=500,status='VIRTUAL_SUBMITTED')
        l=dict(schema='PRISM_VIRTUAL_LEDGER_v064',classification='PREOFF_VIRTUAL_ONLY',no_purchase=True,unit_yen=100,race_id=RID,forecast_run_id=f['run_id'],forecast_hash=digest(f),card_hash=digest(self.card),created_at=PRE,post_time=POST,points=5,virtual_yen=500,submissions=[q])
        enc=lambda x:json.dumps(x,ensure_ascii=False).encode()
        data=dict(card=enc(self.card),forecast=enc(f),ledger=enc(l))
        data['snapshot']=enc(dict(card_sha256=sha(data['card']),forecast_sha256=sha(data['forecast']),execution=f['run_id'],saved_at=PRE,post=POST))
        data['receipt']=enc(dict(race_id=RID,card_sha256=sha(data['card']),forecast_sha256=sha(data['forecast']),snapshot_sha256=sha(data['snapshot']),virtual_ledger_sha256=sha(data['ledger']),source_immutable=True,run_id=f['run_id'],forecast_saved_at=PRE,post_time=POST,paper_generated_at=PRE,paper_status='SYNTHETIC_ONLY'))
        z=p/'synthetic.zip'
        with ZipFile(z,'w') as a:
            for k,v in data.items():a.writestr(k+'.json',v)
        spec=dict(schema='PRISM_ARCHIVE_EDITION_SELECTION_v1',date='2099-01-01',publication_reference='SYNTHETIC_ONLY_NOT_PUBLISHED',archives={'fixture':{'filename':z.name,'sha256':sha(z.read_bytes())}},expected_races=1,expected_points=5,expected_virtual_yen=500,entries=[dict(race_id=RID,files={k:dict(archive='fixture',member=k+'.json') for k in NAMES},expected_ledger_sha256=sha(data['ledger']))])
        s=p/'selection.json';s.write_text(json.dumps(spec));m=put(p,self.p,self.c)
        before=sha(z.read_bytes())
        r=run(s,p,p/'output',jra_manifest=m,jra_root=p,as_of=NOW)
        self.assertEqual(r['normal']['confirmed_returned_yen'],700);self.assertEqual(r['normal']['pending_yen'],100);self.assertIsNone(r['normal']['roi_percent']);self.assertEqual(r['normal']['refunded_ticket_count'],1)
        self.assertEqual(sha(z.read_bytes()),before);self.assertFalse(r['actual_purchase'])
        r=run(s,p,p/'out2',as_of=NOW)
        self.assertEqual(r['normal']['pending_yen'],500)
        self.p.write_bytes(self.p.read_bytes()+b' ')
        r=run(s,p,p/'out3',jra_manifest=m,jra_root=p,as_of=NOW)
        self.assertEqual(r['normal']['pending_yen'],500)
if __name__=='__main__':unittest.main()
