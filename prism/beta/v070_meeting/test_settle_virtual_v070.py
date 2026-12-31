"""SYNTHETIC unit fixtures only. No real race outcome is asserted."""
import tempfile, unittest
from pathlib import Path
from copy import deepcopy
import json
from datetime import datetime,timezone
from settle_virtual_v070 import settle,sha,digest,read

NOW=datetime(2025,1,2,0,tzinfo=timezone.utc)
PRE='2025-01-01T00:00:00+00:00';POST='2025-01-01T05:00:00+00:00'
RID='SYNTHETIC-TEST-ONLY'
class VirtualSettlement(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)
        self.card={'race_id':RID,'stage':'NUMBERED_CONFIRMED','result_fields_excluded':True,'post_time':POST,'expected_count':6,
                   'horses':[{'number':i,'frame':(i+1)//2} for i in range(1,7)]}
        self.f={'race_id':RID,'run_id':'editor-test-run','common_card_hash':digest(self.card),'field_size':6,'created_at':PRE,'readers':{}}
        self.tickets=[]
        for b,ns,p in [('単勝',[1],2),('複勝',[2],1),('馬連',[1,2],1),('馬単',[2,1],1),('ワイド',[2,3],1),('三連複',[1,2,3],1),('三連単',[2,1,4],1),('枠連',[2,2],1)]:
            self.tickets.append({'ticket_id':digest([RID,'本紙',self.f['run_id'],b,ns]),'bet_type':b,'combination':ns,'point_count':p,'yen':100*p})
        self.sub={'submission_id':digest([RID,'本紙',self.f['run_id']]),'person':'本紙','source_run_id':self.f['run_id'],'source_status':'EDITOR',
                  'status':'VIRTUAL_SUBMITTED','tickets':self.tickets,'point_count':9,'virtual_yen':900}
        self.ld={'schema':'PRISM_VIRTUAL_LEDGER_v064','classification':'PREOFF_VIRTUAL_ONLY','no_purchase':True,'race_id':RID,
                 'forecast_run_id':self.f['run_id'],'forecast_hash':digest(self.f),'card_hash':digest(self.card),'created_at':PRE,
                 'unit_yen':100,'post_time':POST,'points':9,'virtual_yen':900,'submissions':[self.sub]}
        self.result={'race_id':RID,'status':'FINAL','observed_at':'2025-01-01T06:00:00+00:00',
                     'source_sha256':'a'*64,'source_url':'https://example.invalid/SYNTHETIC_ONLY',
                     'payouts':[{'bet_type':'単勝','combination':[1],'yen_per_100':300},
                                {'bet_type':'単勝','combination':[2],'yen_per_100':400},
                                {'bet_type':'複勝','combination':[2],'yen_per_100':150},
                                {'bet_type':'馬連','combination':[2,1],'yen_per_100':600},
                                {'bet_type':'馬単','combination':[1,2],'yen_per_100':1000},
                                {'bet_type':'ワイド','combination':[3,2],'yen_per_100':200},
                                {'bet_type':'三連複','combination':[3,2,1],'yen_per_100':1000},
                                {'bet_type':'枠連','combination':[2,2],'yen_per_100':500}],
                     'complete_bet_types':['単勝','複勝','馬連','馬単','ワイド','三連複','三連単','枠連'],
                     'refund_numbers':[4],'refund_combinations':[{'bet_type':'枠連','combination':[1,1]}],
                     'special_payouts':[],'frame_refund_complete':True}
        self.save()
    def put(self,n,x):
        p=self.p/n;p.write_text(json.dumps(x,ensure_ascii=False,indent=2));return sha(p.read_bytes())
    def save(self):
        lh=self.put('ledger',self.ld);ch=self.put('card',self.card);fh=self.put('forecast',self.f)
        sh=self.put('snapshot',{'card_sha256':ch,'forecast_sha256':fh,'execution':self.f['run_id'],'saved_at':PRE,'post':POST})
        rh=self.put('receipt',{'race_id':RID,'card_sha256':ch,'forecast_sha256':fh,'snapshot_sha256':sh,'virtual_ledger_sha256':lh,
                               'source_immutable':True,'run_id':self.f['run_id'],'forecast_saved_at':PRE,'post_time':POST,
                               'paper_generated_at':PRE,'paper_status':'SYNTHETIC_TEST_ONLY'})
        self.args=[self.p/x for x in ('ledger','card','forecast','snapshot','receipt')]+[lh,rh]
    def run_settle(self,result):return settle(*self.args,result,now=NOW)
    def test_ordinary_seven_and_frames_dead_heat_order_refund(self):
        o=self.run_settle(self.result); self.assertEqual(o['status'],'SETTLED_VIRTUAL_ONLY')
        rows={x['bet_type']:x for x in o['tickets']}
        self.assertEqual(rows['単勝']['returned_yen'],600)
        self.assertEqual(rows['馬単']['status'],'LOSE')
        self.assertEqual(rows['三連単']['status'],'REFUND')
        self.assertEqual(rows['枠連']['returned_yen'],500)
        self.assertEqual(o['totals']['returned_yen'],3150)
        self.assertEqual(o['totals']['net_yen'],2250)
    def test_partial_missing_kind_and_empty_table_not_zero(self):
        r=deepcopy(self.result);r['complete_bet_types'].remove('複勝')
        r['payouts']=[p for p in r['payouts'] if p['bet_type']!='馬連']
        o=self.run_settle(r);rows={x['bet_type']:x for x in o['tickets']}
        self.assertEqual(rows['複勝']['status'],'PENDING_INCOMPLETE_BET_TYPE')
        self.assertEqual(rows['馬連']['status'],'PENDING_MISSING_PAYOUT_TABLE')
        self.assertIsNone(o['totals']['returned_yen']);self.assertIsNone(o['totals']['net_yen'])
    def test_special_refund_frame_hold_and_cancel(self):
        r=deepcopy(self.result);r['payouts']=[p for p in r['payouts'] if p['bet_type']!='ワイド']
        r['special_payouts']=[{'bet_type':'ワイド','yen_per_100':70}];r['frame_refund_complete']=False
        o=self.run_settle(r);rows={x['bet_type']:x for x in o['tickets']}
        self.assertEqual(rows['ワイド']['returned_yen'],70);self.assertEqual(rows['枠連']['status'],'PENDING_FRAME_REFUND')
        c={k:v for k,v in r.items() if k in ('race_id','observed_at','source_url','source_sha256')};c['status']='CANCELED'
        self.assertEqual(self.run_settle(c)['totals']['returned_yen'],900)
    def test_pending_and_future_observation(self):
        self.assertEqual(self.run_settle(None)['status'],'PENDING')
        r=deepcopy(self.result);r['observed_at']='2025-01-01T04:00:00+00:00'
        with self.assertRaises(ValueError):self.run_settle(r)
        r['observed_at']='2025-01-03T00:00:00+00:00'
        with self.assertRaises(ValueError):self.run_settle(r)
    def test_conflicts_and_tampering_rejected(self):
        r=deepcopy(self.result);r['payouts'].append(deepcopy(r['payouts'][0]))
        with self.assertRaises(ValueError):self.run_settle(r)
        r=deepcopy(self.result);r['refund_numbers'].append(1)
        with self.assertRaises(ValueError):self.run_settle(r)
        self.ld['submissions'][0]['tickets'].append(deepcopy(self.tickets[0]));self.save()
        with self.assertRaises(ValueError):self.run_settle(self.result)
    def test_expected_hash_prevents_original_mutation(self):
        self.ld['virtual_yen']=0;self.put('ledger',self.ld)
        with self.assertRaises(ValueError):self.run_settle(self.result)
if __name__=='__main__':unittest.main()
