"""Synthetic end-to-end archive selection -> official-shaped test CSV -> virtual receipts.
No real predictions or payments; all fixtures are deliberately fictitious.
"""
import json,unittest,tempfile
from pathlib import Path
from zipfile import ZipFile
from test_nar_result_adapter_v070 import fixture,NOW,RID
from settle_virtual_v070 import digest,sha
from edition_settlement_mixed_v070 import run,NAMES

class TestEdition(unittest.TestCase):
    def setup_case(self,root,missing=False):
        z,cap,c=fixture(root,missing=missing)
        c.update(stage='NUMBERED_CONFIRMED',result_fields_excluded=True,expected_count=8)
        pre='2099-01-01T01:00:00+00:00';post=c['post_time'];r='synthetic-run'
        f=dict(race_id=RID,run_id=r,common_card_hash=digest(c),field_size=8,created_at=pre,readers={})
        tickets=[]
        for kind,nums in [('単勝',[1]),('馬連',[1,8]),('ワイド',[1,4]),('三連単',[1,2,3])]:
            tickets.append(dict(ticket_id=digest([RID,'本紙',r,kind,nums]),bet_type=kind,combination=nums,point_count=1,yen=100))
        q=dict(submission_id=digest([RID,'本紙',r]),person='本紙',source_run_id=r,source_status='EDITOR',tickets=tickets,point_count=4,virtual_yen=400,status='VIRTUAL_SUBMITTED')
        l=dict(schema='PRISM_VIRTUAL_LEDGER_v064',classification='PREOFF_VIRTUAL_ONLY',no_purchase=True,unit_yen=100,race_id=RID,forecast_run_id=r,forecast_hash=digest(f),card_hash=digest(c),created_at=pre,post_time=post,points=4,virtual_yen=400,submissions=[q])
        enc=lambda x:json.dumps(x,ensure_ascii=False).encode()
        data=dict(card=enc(c),forecast=enc(f),ledger=enc(l))
        data['snapshot']=enc(dict(card_sha256=sha(data['card']),forecast_sha256=sha(data['forecast']),execution=r,saved_at=pre,post=post))
        data['receipt']=enc(dict(race_id=RID,card_sha256=sha(data['card']),forecast_sha256=sha(data['forecast']),snapshot_sha256=sha(data['snapshot']),virtual_ledger_sha256=sha(data['ledger']),source_immutable=True,run_id=r,forecast_saved_at=pre,post_time=post,paper_generated_at=pre,paper_status='SYNTHETIC_ONLY'))
        path=root/'synthetic_edition.zip'
        with ZipFile(path,'w') as arc:
            for k,v in data.items():arc.writestr(k+'.json',v)
        spec=dict(schema='PRISM_ARCHIVE_EDITION_SELECTION_v1',date='2099-01-01',publication_reference='SYNTHETIC_ONLY_NOT_PUBLISHED',
             archives={'fixture':{'filename':path.name,'sha256':sha(path.read_bytes())}},expected_races=1,expected_points=4,expected_virtual_yen=400,
             entries=[dict(race_id=RID,files={k:dict(archive='fixture',member=k+'.json') for k in NAMES},expected_ledger_sha256=sha(data['ledger']))])
        s=root/'selection.json';s.write_text(json.dumps(spec))
        return s,z,cap,spec
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap,_=self.setup_case(p)
            x=run(s,p,p/'out',as_of=NOW,nar_zip=z,nar_capture=cap)
            self.assertEqual(x['normal']['returned_yen'],500)
            self.assertEqual(x['normal']['roi_percent'],125)
            self.assertEqual(x['normal']['refunded_ticket_count'],1)
            self.assertEqual(x['normal_points'],4)
            self.assertEqual(x['status'],'SETTLED')
            with self.assertRaises(ValueError):run(s,p,p/'out',as_of=NOW)
    def test_partial(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap,_=self.setup_case(p,missing=True)
            x=run(s,p,p/'out',as_of=NOW,nar_zip=z,nar_capture=cap)
            self.assertEqual(x['normal']['pending_yen'],100)
            self.assertIsNone(x['normal']['returned_yen'])
    def test_pending_and_wrong_revision(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap,spec=self.setup_case(p)
            x=run(s,p,p/'pending',as_of=NOW)
            self.assertEqual(x['normal']['pending_ticket_count'],4)
            self.assertIsNone(x['normal']['returned_yen'])
            spec['archives']['fixture']['sha256']='0'*64;s.write_text(json.dumps(spec))
            with self.assertRaisesRegex(ValueError,'archive SHA mismatch'):run(s,p,p/'bad',as_of=NOW)

if __name__=='__main__':unittest.main()
