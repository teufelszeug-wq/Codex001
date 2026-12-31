"""Regression for separately frozen ledgers; synthetic facts only."""
import unittest,json
from datetime import datetime,timezone
from pathlib import Path
from settle_virtual_v070 import sha
import test_settle_virtual_v070 as fixture
PRE=fixture.PRE
from issued_selection_v070 import check_members

class LedgerChronology(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.VirtualSettlement();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
    def revise(self,mode='final'):
        t=self.fixture
        s=json.loads((t.p/'snapshot').read_bytes());r=json.loads((t.p/'receipt').read_bytes())
        if mode.startswith('simultaneous'):
            s.update(ledger_sha256=t.args[-2],ledger_saved_at=PRE)
            if mode.endswith('wrong'):s['ledger_sha256']='f'*64
        else:
            t.ld['created_at']='2025-01-01T00:01:00+00:00'
            lh=t.put('ledger',t.ld);t.args[-2]=lh;r['virtual_ledger_sha256']=lh
            s.update(ledger_gate='FINAL_PREOFF_LEDGER_REPLACES_UNISSUED_DRAFT_ONLY',
                ledger_sha256=lh,ledger_saved_at='2025-01-01T00:02:00+00:00',unissued_draft_ledger_sha='a'*64)
            r['paper_generated_at']='2025-01-01T00:03:00+00:00'
            if mode=='wrong_sha':s['ledger_sha256']='f'*64
            if mode=='late':s['ledger_saved_at']='2025-01-01T06:00:00+00:00'
            if mode=='no_gate':s.pop('ledger_gate')
            if mode=='same_draft':s['unissued_draft_ledger_sha']=lh
        r['snapshot_sha256']=t.put('snapshot',s);t.args[-1]=t.put('receipt',r)
    def test_later_explicit_final_freeze(self):
        self.revise();self.assertEqual(self.fixture.run_settle(None)['status'],'PENDING')
    def test_later_wrong_sha(self):
        self.revise('wrong_sha')
        with self.assertRaises(ValueError):self.fixture.run_settle(None)
    def test_later_after_post(self):
        self.revise('late')
        with self.assertRaises(ValueError):self.fixture.run_settle(None)
    def test_later_no_gate(self):
        self.revise('no_gate')
        with self.assertRaises(ValueError):self.fixture.run_settle(None)
    def test_reissued_same_draft_rejected(self):
        self.revise('same_draft')
        with self.assertRaises(ValueError):self.fixture.run_settle(None)
    def test_simultaneous_ledger_hash(self):
        self.revise('simultaneous');self.assertEqual(self.fixture.run_settle(None)['status'],'PENDING')
    def test_simultaneous_hash_conflict(self):
        self.revise('simultaneous_wrong')
        with self.assertRaises(ValueError):self.fixture.run_settle(None)
if __name__=='__main__':unittest.main()
