"""Synthetic-only review tests; no real race result is generated."""
import unittest,tempfile,json
from pathlib import Path
from zipfile import ZipFile
import test_edition_settlement_v070 as edition_fixture
from test_nar_result_adapter_v070 import NOW
from settle_virtual_v070 import sha,digest
from edition_settlement_v070 import run
from review_feedback_v070 import feedback,period
class Review(unittest.TestCase):
    def setup_case(self,p):
        s,z,cap,spec=edition_fixture.TestEdition().setup_case(p)
        old=p/'synthetic_edition.zip';a=ZipFile(old)
        b={n:json.loads(a.read(n)) for n in a.namelist()};a.close()
        c=b['card.json'];f=b['forecast.json'];l=b['ledger.json'];r=b['receipt.json'];sn=b['snapshot.json']
        f['editor_rankings']=[dict(number=x['number'],name=x['name'],score=1) for x in c['horses']]
        enc=lambda x:json.dumps(x,ensure_ascii=False).encode()
        l['forecast_hash']=digest(f);sn['forecast_sha256']=sha(enc(f));r['forecast_sha256']=sha(enc(f));r['snapshot_sha256']=sha(enc(sn));r['virtual_ledger_sha256']=sha(enc(l))
        q=p/'synthetic_review_edition.zip'
        with ZipFile(q,'x') as arc:
            for n,x in b.items():arc.writestr(n,enc(x))
        spec['archives']['fixture'].update(filename=q.name,sha256=sha(q.read_bytes()))
        spec['entries'][0]['expected_ledger_sha256']=r['virtual_ledger_sha256'];s.write_text(json.dumps(spec))
        return s,z,cap
    def test_settled_reference_and_period(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap=self.setup_case(p);o=p/'out';run(s,p,o,as_of=NOW,nar_zip=z,nar_capture=cap)
            h=sha((o/'edition_summary.json').read_bytes());r=feedback(o,h)
            self.assertEqual(r['people']['本紙']['reference']['evaluated'],1);self.assertEqual(r['people']['本紙']['reference']['win'],1)
            self.assertFalse(r['model_updated']);q=p/'review.json';q.write_text(json.dumps(r));a=sha(q.read_bytes())
            self.assertEqual(period([(q,a)])['ordinary']['returned_yen'],500)
            with self.assertRaisesRegex(ValueError,'duplicate edition'):period([(q,a),(q,a)])
    def test_pending_reference_no_rate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap=self.setup_case(p);o=p/'out';run(s,p,o,as_of=NOW)
            r=feedback(o,sha((o/'edition_summary.json').read_bytes()))
            self.assertEqual(r['people']['本紙']['reference']['states'],{'PENDING_RESULT':1});self.assertIsNone(r['people']['本紙']['reference']['win_pct'])
    def test_receipt_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);s,z,cap=self.setup_case(p);o=p/'out';run(s,p,o,as_of=NOW,nar_zip=z,nar_capture=cap)
            v=o/'race_results/01_virtual.json';r=json.loads(v.read_bytes());r['totals']['returned_yen']=0;v.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError,'settlement receipt mismatch'):feedback(o,sha((o/'edition_summary.json').read_bytes()))
if __name__=='__main__':unittest.main()
