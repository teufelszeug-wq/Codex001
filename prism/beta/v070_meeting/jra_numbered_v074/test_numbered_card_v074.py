import unittest,tempfile,copy,os,json,hashlib
from pathlib import Path
from lxml import html,etree
from numbered_card_v074 import parse,run,load,raw,sha,dt,normalize,delta
from prior_binding_v074 import binding
from prior_evidence_v073 import classify_verified
ROOT=Path(os.environ.get('PRISM_CANDIDATE30_ROOT','/tmp/jra30'))
RID='20270104-JRA-NAKAYAMA-11'
NOW=dt('2027-01-03T10:35:00+09:00')
def baseline(rid=RID):
 d=rid[6:8];name=(rid.split('-')[2]+rid.split('-')[3]) if d=='04' else rid
 path=ROOT/('raw'+d[-1])/'raw'/(name+'.html')
 c=ROOT/('c2'+d[-1]+('' if d=='04' else '')) # 24/25
 return path,path.with_suffix('.capture.json'),c/f'jan{d[-1]}_jra_programme_visible.json',c/'normalized'/rid/'card.json',ROOT/'c29'/'reports'/(rid+'.json')
def fixture(p,mutate=None,changes=True):
 doc=html.fromstring(p.read_bytes().decode('cp932'));tb=doc.xpath('//table[caption[contains(.,"出馬表")]]')[0]
 rows=tb.xpath('./tbody/tr');n=len(rows);nf=min(n,8)
 # Explicitly fabricated number/frame assignment, not real draw. Retain
 # the visible prior cells solely for parser regression.
 for i,tr in enumerate(rows):
  cells=tr.xpath('./td');num=i+1;frame=(i*nf)//n+1
  cells[1].text=str(num)
  if i and ((i-1)*nf)//n+1==frame:tr.remove(cells[0])
  else:
   count=sum((j*nf)//n+1==frame for j in range(i,n))
   cells[0].set('rowspan',str(count));etree.SubElement(cells[0],'img',alt=f'{frame}枠')
 # Number 2 cancellation, distinct current marker. Burden change #3.
 if changes:
  etree.SubElement(rows[1].xpath('./td[@class="horse"]')[0],'span').text=' 出走取消 '
  wt=rows[2].xpath('./td[@class="jockey"]/p[@class="weight"]')[0];wt.text='54.0'
 if mutate:mutate(doc,rows)
 return html.tostring(doc,encoding='unicode').encode('cp932',errors='xmlcharrefreplace')
class Numbered(unittest.TestCase):
 def setUp(self):
  self.p,self.mp,self.pp,self.old,self.rep=baseline();self.plan=load(self.pp);self.plan['classification']='SYNTHETIC_TEST'
  self.temp=tempfile.TemporaryDirectory();self.r=Path(self.temp.name);self.inp=self.r/'input';self.inp.mkdir();self.out=self.r/'out'
 def tearDown(self):self.temp.cleanup()
 def prep(self,mutate=None,body=None):
  p=self.inp/'synthetic.html';p.write_bytes(fixture(self.p,mutate) if body is None else body);m=load(self.mp);m.update(sha256=sha(p),observed_at='2027-01-03T10:31:00+09:00',classification='SYNTHETIC_TEST')
  pp=self.inp/'plan.json';pp.write_bytes(raw(self.plan));mp=self.inp/'meta.json';mp.write_bytes(raw(m));return p,mp,pp
 def result(self,mutate=None,body=None):
  p,mp,pp=self.prep(mutate,body);return run(p,mp,pp,self.old,self.out,NOW,'SYNTHETIC_TEST')
 def test_rowspan_cancel_and_deltas(self):
  z=self.result();c=load(self.out/'card.json');n=len(load(self.old)['horses']);self.assertEqual(z['active_count'],n-1);self.assertEqual(c['official_cancelled_numbers'],[2]);self.assertEqual(c['stage'],'NUMBERED_SYNTHETIC_TEST');self.assertFalse(z['live_fact_handoff_allowed']);self.assertEqual(len(z['identity_delta']['matched']),n)
  self.assertNotIn(c['official_cancelled_rows'][0]['official_horse_id'],z['identity_delta']['absent_not_confirmed_cancelled'])
  self.assertTrue(any(x['field']=='weight' for x in z['identity_delta']['changes']))
  facts=load(self.out/'prior_evidence.json');self.assertEqual(facts[0]['frame_cell_first_number'],facts[1]['frame_cell_first_number'])
 def test_repeated_same_snapshot(self):
  a=self.result();b=self.result();self.assertEqual(a,b)
  with self.assertRaises(ValueError):self.result(lambda d,r:r[3].xpath('.//p[@class="weight"]')[0].__setattr__('text','55.0'))
 def test_live_rejects_synthetic(self):
  p,m,pl=self.prep()
  with self.assertRaises(ValueError):run(p,m,pl,self.old,self.out,NOW,'LIVE_FACT')
 def test_unreleased(self):
  p,m,pl=self.prep();self.plan['numbered_release_not_before']=None;self.plan.update(release_basis='OBSERVED_UNNUMBERED_ONLY',observed_at=self.plan['unnumbered_release_not_before']);pl.write_bytes(raw(self.plan))
  with self.assertRaises(ValueError):run(p,m,pl,self.old,self.out,NOW,'SYNTHETIC_TEST')
 def test_too_early_or_future(self):
  p,m,pl=self.prep();data=load(m)
  for t in ('2027-01-03T09:59:59+09:00','2027-01-03T10:36:00+09:00','2027-01-04T16:00:00+09:00'):
   v=dict(data,observed_at=t);m.write_bytes(raw(v))
   with self.assertRaises(ValueError):run(p,m,pl,self.old,self.out,NOW,'SYNTHETIC_TEST')
 def test_raw_hash_and_wrong_locator(self):
  p,m,pl=self.prep();data=load(m);m.write_bytes(raw(dict(data,sha256='a'*64)))
  with self.assertRaises(ValueError):run(p,m,pl,self.old,self.out,NOW,'SYNTHETIC_TEST')
  m.write_bytes(raw(dict(data,url=data['url'].replace('1120270104','1220270104'))))
  with self.assertRaises(ValueError):run(p,m,pl,self.old,self.out,NOW,'SYNTHETIC_TEST')
 def test_unobserved_frame_and_hole(self):
  for fn in (lambda d,r:r[0].remove(r[0].xpath('./td[@class="waku"]')[0]),lambda d,r:r[0].xpath('./td[@class="waku"]')[0].set('rowspan','1'),lambda d,r:r[3].xpath('./td[@class="num"]')[0].__setattr__('text','9'),lambda d,r:r[0].xpath('./td[@class="waku"]/img')[0].set('alt','不明')):
   with self.assertRaises(ValueError):self.result(fn)
 def test_past_cancellation_not_current(self):
  def mutant(d,r):
   etree.SubElement(r[0].xpath('./td[contains(@class,"past")]')[0],'span').text=' 取消 '
  z=self.result(mutant);self.assertEqual(z['cancelled_count'],1)
 def test_actual_unnumbered_raw_rejected(self):
  with self.assertRaises(ValueError):self.result(body=self.p.read_bytes())
 def test_current_result_text_rejected(self):
  def mutant(d,r):d.xpath('//table[caption[contains(.,"出馬表")]]/thead/tr/th')[2].text='着順'
  with self.assertRaises(ValueError):self.result(mutant)
 def test_history_unknown_until_proof(self):
  self.result();c=load(self.out/'card.json')
  self.assertTrue(any(h['past_runs'] for h in c['horses']))
  self.assertTrue(all(q['race_type'] in ('unknown','jump') for h in c['horses'] for q in h['past_runs']))
 def test_short_clock_and_jump_verification(self):
  def mut(d,r):
   c=r[0].xpath('./td[contains(@class,"past")]')[0];t=c.xpath('.//p[@class="time"]')[0];t.text='56.6'
  self.result(mut);f=load(self.out/'prior_evidence.json')[0]['prior_facts'][0];self.assertEqual(f['normalized_clock'],'0:56.6');self.assertEqual(f['status'],'UNRESOLVED_NO_OFFICIAL_RESULT');self.assertNotIn('time',f['observed_prior'])
 def test_binding_id_and_prior_exact(self):
  self.result();c=load(self.out/'card.json');s=load(self.out/'prior_evidence.json')
  b=binding(self.p,self.mp,self.old,self.rep,s,c);self.assertEqual(b['history_transferred'],0);self.assertTrue(b['references']);self.assertGreater(b['counts'].get('EXACT_PRIOR_REFERENCE_ONLY',0),0)
  for h in s:
   for f in h['prior_facts']:
    if 'raw_card_cell' in f:f['raw_card_cell']+=' modified'
  b=binding(self.p,self.mp,self.old,self.rep,s,c);self.assertEqual(b['counts'].get('EXACT_PRIOR_REFERENCE_ONLY',0),0)
 def test_id_conflict_or_unconfirmed_absence(self):
  self.result();c=load(self.out/'card.json');old=load(self.old);c['horses'][0]['official_horse_id']='JRA:2024999999'
  q=delta(old,c);self.assertTrue(q['identity_conflicts']);self.assertTrue(q['absent_not_confirmed_cancelled']);self.assertTrue(q['new_id'])
 def test_postoff_live_rejection(self):
  # Synthetic fixture is explicitly barred from live; test logical clock gate
  # in isolation with the archived-mode capture mocked as observed, not emitted.
  p,m,pl=self.prep();data=load(m);data.pop('classification');plan=copy.deepcopy(self.plan);plan['classification']='OFFICIAL_VISIBLE_SCHEDULE_TRANSCRIPTION'
  with self.assertRaisesRegex(ValueError,'postoff'):parse(p,data,plan,dt('2027-01-04T20:00:00+09:00'),'LIVE_FACT')
 def test_bound_entry_and_receipt(self):
  p,m,pl=self.prep()
  q=run(p,m,pl,self.old,self.out,NOW,'SYNTHETIC_TEST',old_html=self.p,old_meta=self.mp,supplement=self.rep)
  self.assertGreater(q['historical_reference_counts']['EXACT_PRIOR_REFERENCE_ONLY'],0)
  self.assertEqual(q['historical_reference_sha'],sha(self.out/'prior_binding.json'))
  self.assertFalse(q['live_fact_handoff_allowed'])
 def test_unknown_release_derived_only_from_numbered(self):
  from observed_numbered_plan_v074 import derive
  p,mp,pp,old,rep=baseline('20270105-JRA-NAKAYAMA-11')
  m=load(mp);plan=load(pp);plan['classification']='SYNTHETIC_TEST'
  x=self.inp/'p5.json';x.write_bytes(raw(plan));z=self.inp/'u5.html';z.write_bytes(p.read_bytes())
  y=self.inp/'m5.json';m.update(sha256=sha(z),classification='SYNTHETIC_TEST',observed_at='2027-01-03T10:31:00+09:00');y.write_bytes(raw(m))
  with self.assertRaises(ValueError):derive(x,z,y,NOW,mode='SYNTHETIC_TEST')
  z.write_bytes(fixture(p,changes=False));m['sha256']=sha(z);y.write_bytes(raw(m))
  with self.assertRaises(ValueError):derive(x,z,y,NOW)
  out=derive(x,z,y,NOW,mode='SYNTHETIC_TEST')
  self.assertEqual(out['numbered_release_not_before'],m['observed_at'])
  self.assertIsNone(load(x)['numbered_release_not_before'])
 def test_batch_partial_duplicate_and_idempotence(self):
  from batch_numbered_v074 import batch
  p,m,pl=self.prep()
  rawdir=self.r/'batchraw';rawdir.mkdir();a=rawdir/'first.html';a.write_bytes(p.read_bytes());a.with_suffix('.capture.json').write_bytes(m.read_bytes())
  z=batch(rawdir,pl,ROOT/'c24',ROOT/'raw4'/'raw',ROOT/'c29'/'reports',self.out,NOW,'SYNTHETIC_TEST')
  self.assertEqual(z['expected'],24);self.assertEqual(sum(q['status']=='SYNTHETIC_TEST_NOT_LIVE' for q in z['results']),1)
  self.assertEqual(z,batch(rawdir,pl,ROOT/'c24',ROOT/'raw4'/'raw',ROOT/'c29'/'reports',self.out,NOW,'SYNTHETIC_TEST'))
  b=rawdir/'second.html';b.write_bytes(a.read_bytes());b.with_suffix('.capture.json').write_bytes(m.read_bytes())
  z=batch(rawdir,pl,ROOT/'c24',ROOT/'raw4'/'raw',ROOT/'c29'/'reports',self.out,NOW,'SYNTHETIC_TEST');self.assertEqual(sum(q['status']=='CONFLICT_SELECT_EXPLICITLY' for q in z['results']),1)
if __name__=='__main__':unittest.main()
