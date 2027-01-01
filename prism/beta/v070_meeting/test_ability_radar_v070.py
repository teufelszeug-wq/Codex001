"""Synthetic regression only. No real forecasts or purchases."""
import unittest, tempfile,json,copy
from pathlib import Path
from ability_radar_v070 import build,check_frozen,sha,render,time
SRC='https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=21'
def fixture(n=4):
    hs=[]
    for i in range(1,n+1):
        hist=[]
        for d in (1,2):
            hist.append(dict(date=f'2098-12-{d:02d}',venue='試験場',race='合成試験',distance=1400,surface='dirt',turn='左',going='良',race_type='flat',provider='NAR',field_size=18,finish=i,positions=[i],time=f'1:{22+i/2:04.1f}',agari=35+i/3,source=SRC))
        hs.append(dict(number=i,frame=min(8,i),name=f'試験馬{i}',past_runs=hist))
    return dict(race_id='20990101-NAR-試験場-01',venue='試験場',distance=1400,surface='dirt',turn='左',name='試験競走',race_type='flat',stage='NUMBERED_CONFIRMED',post_time='2099-01-01T12:00:00+09:00',result_fields_excluded=True,expected_count=n,official_cancelled_numbers=[],horses=hs,sources=[dict(url=SRC,sha256='a'*64,observed_at='2098-12-05T10:00:00+09:00')])
class Radar(unittest.TestCase):
    def test_six_axes_and_zeros(self):
        c=fixture();r=build(c);self.assertEqual(r['coverage'],{k:4 for k in r['coverage']})
        a=r['rows'][0]['axes'];b=r['rows'][-1]['axes'];self.assertEqual(a['speed']['value'],100);self.assertEqual(b['speed']['value'],0);self.assertEqual(a['course']['value'],100);self.assertEqual(b['course']['value'],0)
        self.assertEqual(a['early']['value'],100);self.assertEqual(a['distance']['n'],2)
    def test_missing_is_not_zero_or_mixed(self):
        c=fixture();c['horses'][0]['past_runs'][0]['going']='重'
        c['horses'][0]['past_runs'][1]['turn']='右'
        c['horses'][1]['past_runs'][0]['provider']='JRA'
        c['horses'][1]['past_runs'][1]['source']='https://example.com/test'
        r=build(c);a=r['rows'][0]['axes'];self.assertIsNone(a['speed']['value']);self.assertEqual(a['course']['n'],1);self.assertIsNone(a['course']['value']);self.assertIsNone(r['rows'][1]['axes']['consistency']['value'])
    def test_low_comparison_horse_count(self):
        r=build(fixture(2))
        self.assertEqual(r['coverage']['speed'],0);self.assertEqual(r['coverage']['closing'],0)
    def test_condition_variation_not_mixed(self):
        c=fixture();c['course_variant']='A';c['horses'][0]['past_runs'][0]['course_variant']='B'
        for h in c['horses'][1:]:
            for q in h['past_runs']:q['course_variant']='A'
        self.assertEqual(build(c)['rows'][0]['axes']['course']['n'],0)
    def test_future_duplicate_and_result_rejected(self):
        for mode in ('future','duplicate','result','cancel'):
            c=fixture()
            if mode=='future':c['horses'][0]['past_runs'][0]['date']='2099-01-01'
            elif mode=='duplicate':c['horses'][0]['past_runs'].append(copy.deepcopy(c['horses'][0]['past_runs'][0]))
            elif mode=='result':c['horses'][0]['finish']=1
            else:c['official_cancelled_numbers']=[1]
            with self.assertRaises(ValueError):build(c)
    def test_time_and_ties(self):
        self.assertEqual(time('1:24.5'),84.5);self.assertEqual(time('0:55.5'),55.5);self.assertIsNone(time('1:60.0'))
        c=fixture()
        for h in c['horses']:
            for p in h['past_runs']:p['time']='1:25.0'
        self.assertTrue(all(r['axes']['speed']['value']==50 for r in build(c)['rows']))
    def test_frozen_and_source(self):
        c=fixture();raw=json.dumps(c).encode();s=dict(card_sha256=sha(raw),saved_at='2098-12-06T00:00:00+09:00',post=c['post_time']);sr=json.dumps(s).encode();check_frozen(raw,sr)
        with self.assertRaises(ValueError):check_frozen(raw+b' ',sr)
        c['sources'][0]['observed_at']='2098-12-07T00:00:00+09:00';raw=json.dumps(c).encode();s['card_sha256']=sha(raw)
        with self.assertRaises(ValueError):check_frozen(raw,json.dumps(s).encode())
if __name__=='__main__':unittest.main()
