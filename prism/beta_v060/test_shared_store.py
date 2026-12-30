import json,tempfile,unittest,threading,time
from concurrent.futures import ThreadPoolExecutor
from shared_store import SharedStore
META=dict(source='official fixture',observed_at='2026-12-28T12:00:00+09:00',data_as_of='2026-12-28T12:00:00+09:00')
class TestStore(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.s=SharedStore(self.tmp.name)
 def tearDown(self):self.tmp.cleanup()
 def test_singleflight(self):
  called=[];lock=threading.Lock()
  def collect():
   with lock:called.append(1)
   time.sleep(.05);return b'official snapshot',META
  with ThreadPoolExecutor(max_workers=7) as ex:
   rs=list(ex.map(lambda _:self.s.get_or_collect('20261229-NAR-OI-09/card','draw',collect),range(7)))
  self.assertEqual(len(called),1);self.assertEqual(sum(x[1]=='CACHE_HIT' for x in rs),6)
  self.assertEqual(len({x[0].digest for x in rs}),1)
 def test_immutable_and_dedup(self):
  self.s.put('race/card','draw',b'a',**META)
  self.s.put('race/card','preoff',b'a',**META)
  self.assertEqual(self.s.stats()['objects'],1);self.assertEqual(self.s.stats()['versions'],2)
  with self.assertRaises(ValueError):self.s.put('race/card','draw',b'b',**META)
  self.assertEqual(self.s.get('race/card','draw').payload,b'a')
 def test_incremental_refresh(self):
  calls=[]
  def col(b):
   calls.append(b);return b,META
  for k,rev,b in [('race/card','draw',b'card'),('race/market','12:50',b'odds'),('race/market','13:30',b'new odds'),('race/card','draw',b'wrong')]:
   self.s.get_or_collect(k,rev,lambda:col(b))
  self.assertEqual(calls,[b'card',b'odds',b'new odds'])
 def test_failure_not_cached(self):
  def fail():raise OSError('connection interrupted')
  with self.assertRaises(OSError):self.s.get_or_collect('race/card','draw',fail)
  self.assertIsNone(self.s.get('race/card','draw'))
  self.assertEqual(self.s.get_or_collect('race/card','draw',lambda:(b'ok',META))[1],'COLLECTED')
 def test_no_future(self):
  with self.assertRaises(ValueError):
   self.s.put('race/card','draw',b'a',**dict(META,data_as_of='2026-12-29T00:00:00+09:00'))
 def test_missing_no_network(self):
  self.assertIsNone(self.s.get('race/card','missing'))
if __name__=='__main__':unittest.main()
