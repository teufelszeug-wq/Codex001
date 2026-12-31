"""Portable regression checks, synthetic rows only; no archived forecasts or cards."""
import copy, unittest
from datetime import datetime,timedelta,timezone
from prism_beta.core import validate,digest
from virtual_ledger import ledger,reference_lines
def fixture():
    now=datetime.now(timezone.utc)
    c=dict(race_id='fixture',surface='dirt',venue='fixture',race_type='flat',distance=1400,
           post_time=(now+timedelta(hours=1)).isoformat(),sources=[{'url':'https://example.invalid/fixture'}],
           expected_count=2,official_cancelled_numbers=[2],official_cancelled_source='https://example.invalid/scratch',
           horses=[{'number':n,'name':name,'frame':frame,'past_runs':[]} for n,name,frame in [(1,'Fixture A',1),(3,'Fixture B',3)]])
    rr=[dict(number=h['number'],name=h['name'],score=i+1) for i,h in enumerate(c['horses'])]
    names={'rio':'りお','ability':'堂前岳','course':'宮坂直矩','agari':'高梨慧','condition':'佐伯恒一','nvalue':'御影透'}
    f=dict(race_id=c['race_id'],common_card_hash=digest(c),created_at=now.isoformat(),run_id='editor',
           classification='LIVE_TEST_NOT_REAL',editor_rankings=rr,
           readers={r:dict(name=n,run_id='fixture-'+r,status='SYNTHETIC',ranking=rr) for r,n in names.items()})
    return c,f
class TestPublicV064(unittest.TestCase):
    def test_cancelled_numbers(self):
        c,_=fixture();validate(c)
        c.pop('official_cancelled_source')
        with self.assertRaises(ValueError):validate(c)
    def test_ledger_is_unique_and_no_purchase(self):
        c,f=fixture();l=ledger(f,c)
        self.assertTrue(l['no_purchase']);self.assertEqual(l['virtual_yen'],100*l['points'])
        keys=[t['ticket_id'] for s in l['submissions'] for t in s['tickets']]
        self.assertEqual(len(keys),len(set(keys)))
        again=ledger(f,c);self.assertEqual([s['submission_id'] for s in l['submissions']],[s['submission_id'] for s in again['submissions']])
        self.assertEqual({r['submission_id'] for r in reference_lines(l)},{s['submission_id'] for s in l['submissions']})
    def test_hold_and_postoff(self):
        c,f=fixture();f['classification']='HOLD_MISSING_DATA';self.assertEqual(ledger(f,c)['points'],0)
        c['post_time']=(datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
        f['common_card_hash']=digest(c)
        with self.assertRaises(ValueError):ledger(f,c)
    def test_hash_mismatch(self):
        c,f=fixture();c['expected_count']=3
        with self.assertRaises(ValueError):ledger(f,c)
if __name__=='__main__':unittest.main()
