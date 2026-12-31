"""Human-transcribed, one official card per race; offline normalization.
Input schema: JSON identity list and prior run list per horse (no result or odds
for the target), with actual capture URL/time and explicit observed row counts.
"""
import argparse,json,hashlib
from pathlib import Path
from datetime import datetime,date
from prism_beta.core import validate
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def read(p):return json.loads(Path(p).read_text())
def normalize(raw_path,schedule_path,out):
    raw=read(raw_path);sched=read(schedule_path);day=sched['date']
    v=raw['venue'];r=int(raw['race_no']);vs=sched['venues'][v];s=next(x for x in vs['races'] if int(x['race_no'])==r)
    post=datetime.fromisoformat(f"{day}T{s['post_time']}:00+09:00")
    captured=datetime.fromisoformat(raw['observed_at']);assert captured.utcoffset() is not None and captured<post
    assert raw['date']==day and raw['source_url'].startswith('https://') and raw['distance']==int(''.join(x for x in s['course'] if x.isdigit()))
    assert raw.get('target_results_used') is False and raw['post_time']==s['post_time']
    hs=raw['horses'];canc=raw.get('cancelled_numbers',[])
    assert len(hs)+len(canc)==s['registered'] and len({h['number'] for h in hs})==len(hs)
    for h in hs:
        assert h['official_nar_id'].startswith('NAR:') and h.get('birth_date') and h['name']
        assert h['age']==int(day[:4])-int(h['birth_date'][:4])
        assert 'result' not in h and 'finish' not in h and h.get('odds') is None
        assert all(date.fromisoformat(x['date'])<post.date() and x['source']==raw['source_url'] for x in h.get('past_runs',[]))
        assert len(h.get('past_runs',[]))<=5
    c=dict(race_id=f'{day.replace("-","")}-NAR-{v}-{r:02d}',venue=v,name=s['name'],post_time=post.isoformat(),distance=raw['distance'],turn=s['course'][0],race_type='flat',surface='dirt',stage='NUMBERED_CONFIRMED',model_family='nar_dirt',horses=hs,expected_count=len(hs),official_cancelled_numbers=canc,official_cancelled_source=raw['source_url'] if canc else None,official_grade=s.get('grade') or None,history_basis='VISIBLE_CURRENT_CARD_RECENT_RUNS',sources=[dict(url=raw['source_url'],observed_at=raw['observed_at'],sha256=sha(raw_path),classification='OFFICIAL_VISIBLE_FIELD_TRANSCRIPTION_NOT_RAW_HTML'),dict(url=vs['source'],observed_at=sched['checked_at'],sha256=sha(schedule_path),classification='OFFICIAL_VISIBLE_SCHEDULE_TRANSCRIPTION')],result_fields_excluded=['target results','target post-race fields'],comparison_limitations=['単一公式出馬表の手動転記、近走5走まで','当日馬場、オッズ、馬体重、調教映像未確認','騎手ID未確認、実表のコンビ成績と区別'])
    validate(c)
    out=Path(out);out.mkdir(parents=True,exist_ok=False);(out/'card.json').write_text(json.dumps(c,ensure_ascii=False,indent=2));return c
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--raw',required=True);p.add_argument('--schedule',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    c=normalize(a.raw,a.schedule,a.out);print(c['race_id'],len(c['horses']),sum(len(h.get('past_runs',[])) for h in c['horses']))
