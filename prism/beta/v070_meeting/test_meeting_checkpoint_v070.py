import tempfile,unittest,sqlite3,zipfile,json
from pathlib import Path
from datetime import datetime,timedelta,timezone
from actual_exchange_gate import canonical_bytes,digest
from meeting_queue import Queue
from meeting_checkpoint_v070 import create,restore,sha,verify_queue
class CheckpointTest(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.p=Path(self.t.name)
        now=datetime.now(timezone.utc);cutoff=(now-timedelta(hours=1)).isoformat()
        raw=canonical_bytes({'post_time':(now+timedelta(days=1)).isoformat(),'sources':[{'url':'https://example.org','observed_at':cutoff}],'horse':'テスト'})
        pack=canonical_bytes({'card_sha256':sha(raw),'cutoff':cutoff,'evidence':[{'id':'e','card_sha256':sha(raw),'pointer':'/horse','payload':'テスト','sha256':digest('テスト'),'observed_at':cutoff}]})
        self.db=self.p/'queue.sqlite';self.q=Queue.init(self.db,raw,pack,['A','B'])
    def tearDown(self):self.q.close();self.t.cleanup()
    def test_backup_and_resume_committed_claim(self):
        first=self.q.claim('A',300)
        answer=canonical_bytes({'text':'evidence','disposition':'present','claims':[{'evidence_id':'e','quote':'テスト'}]})
        self.q.complete(first['run_id'],answer,'observed-session','CHATGPT_AGENT',None)
        claim=self.q.claim('B',300)
        before=sha(self.db.read_bytes());arc=self.p/'cp.zip';manifest=create(self.db,arc)
        self.assertEqual(sha(self.db.read_bytes()),before)
        output=self.p/'restored.sqlite';restore(arc,manifest['archive_sha256'],output)
        self.assertEqual(verify_queue(output),verify_queue(self.db))
        q=Queue(output)
        try:
            q.complete(claim['run_id'],answer,'observed-session-B','CHATGPT_AGENT',None)
            self.assertEqual(q.handoff()['turn_count'],2)
            self.assertEqual(self.q.handoff()['turn_count'],1)
        finally:q.close()
        self.assertEqual(sha(self.db.read_bytes()),before)
    def test_reject_tampering_and_overwrite(self):
        arc=self.p/'cp.zip';m=create(self.db,arc)
        with self.assertRaises(ValueError):create(self.db,arc)
        with self.assertRaises(ValueError):restore(arc,'0'*64,self.p/'unchecked.sqlite')
        self.assertFalse((self.p/'unchecked.sqlite').exists())
        with self.assertRaises(ValueError):restore(arc,m['archive_sha256'],self.db)
        corrupt=self.p/'bad.zip'
        with zipfile.ZipFile(arc) as z,zipfile.ZipFile(corrupt,'w') as o:
            o.writestr('manifest.json',z.read('manifest.json'))
            o.writestr('meeting_queue.sqlite',z.read('meeting_queue.sqlite')+b'changed')
        with self.assertRaisesRegex(ValueError,'queue pin mismatch'):restore(corrupt,sha(corrupt.read_bytes()),self.p/'bad.sqlite')
        self.assertFalse((self.p/'bad.sqlite').exists())
if __name__=='__main__':unittest.main()
