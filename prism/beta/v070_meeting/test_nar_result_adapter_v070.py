"""Isolated synthetic CSV regression: no real result, no wager."""
import unittest,csv,io,zipfile,tempfile,hashlib
from pathlib import Path
from datetime import datetime,timezone
from nar_result_adapter_v070 import adapt,slots
DATE='20990101';RID='20990101-NAR-架空-01';NOW=datetime(2099,1,2,tzinfo=timezone.utc)
KEY={'競馬場':'架空','競走年月日':DATE,'レース番号':'1','レース名':'SYNTHETIC TEST'}
def csv_bytes(rows):
    f=io.StringIO();fields=list(dict.fromkeys(k for r in rows for k in r));w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows(rows);return f.getvalue().encode('utf-8-sig')
def fixture(d,*,missing=False,bad_name=False,no_pay=False,early=False,canceled=False):
    h=[]
    for n in range(1,9):
        h.append(dict(KEY,馬番=str(n),馬名='SYNTHETIC_'+str(n),枠番=str(n),着順='' if n==8 or canceled else str(n),着差='競走取止め' if canceled else '出走取消' if n==8 else ''))
    comb={'単勝':[(1,)],'複勝':[(1,),(2,),(3,)],'枠連':[(1,2)],'馬連':[(1,2)],'馬単':[(1,2)],'ワイド':[(1,2),(1,3),(2,3)],'三連複':[(1,2,3)],'三連単':[(1,2,3)]}
    p=dict(KEY);counts={}
    for bet,keys,amt in slots():
        idx=counts.get(bet,0);counts[bet]=idx+1
        for k,v in zip(keys,comb[bet][idx]):p[k]=str(v)
        p[amt]='200'
    if missing:p['ワイド組番3馬番1']=p['ワイド組番3馬番2']=p['ワイド払戻金3（円）']=''
    z=Path(d)/'synthetic.zip'
    with zipfile.ZipFile(z,'w') as f:
        f.writestr(DATE+'_racelist.csv',csv_bytes([KEY]))
        f.writestr(DATE+'_horselist.csv',csv_bytes(h))
        f.writestr(DATE+'_payback.csv',csv_bytes([p]) if not(no_pay or canceled) else csv_bytes([p]).splitlines(keepends=True)[0])
    cap=Path(d)/'capture.txt';cap.write_text(('2099-01-01T00:00:00+00:00' if early else '2099-01-01T12:00:00+00:00')+'\nhttps://www.keiba.go.jp/KeibaWeb/DataDownload/RaceDataDownload?synthetic=1\n'+hashlib.sha256(z.read_bytes()).hexdigest()+'\n')
    c=dict(race_id=RID,post_time='2099-01-01T06:00:00+00:00',horses=[dict(number=n,name='wrong' if n==1 and bad_name else 'SYNTHETIC_'+str(n),frame=n) for n in range(1,9)],official_cancelled_numbers=[])
    return z,cap,c
class Adapter(unittest.TestCase):
    def get(self,**kw):
        with tempfile.TemporaryDirectory() as d:
            z,cap,c=fixture(d,**kw)
            return adapt(z,cap,RID,card=c,as_of=NOW)
    def test_full_and_refund(self):
        a=self.get();self.assertEqual(a['status'],'FINAL');self.assertEqual(len(a['complete_bet_types']),8);self.assertEqual(a['refund_numbers'],[8]);self.assertFalse(a['frame_refund_complete'])
    def test_missing_table_not_loss(self):
        a=self.get(missing=True);self.assertNotIn('ワイド',a['complete_bet_types']);self.assertIn('ワイド',a['unresolved_bet_types']);self.assertFalse(any(x['bet_type']=='ワイド' for x in a['payouts']))
    def test_identity_mismatch(self):
        with self.assertRaisesRegex(ValueError,'name mismatch'):self.get(bad_name=True)
    def test_early_or_no_payments(self):
        self.assertEqual(self.get(early=True)['status'],'PENDING');self.assertEqual(self.get(no_pay=True)['status'],'PENDING')
    def test_canceled(self):
        self.assertEqual(self.get(canceled=True)['status'],'CANCELED')
    def test_hash_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            z,cap,c=fixture(d);cap.write_text(cap.read_text().replace(hashlib.sha256(z.read_bytes()).hexdigest(),'0'*64))
            with self.assertRaisesRegex(ValueError,'SHA'):adapt(z,cap,RID,card=c,as_of=NOW)
if __name__=='__main__':unittest.main()
