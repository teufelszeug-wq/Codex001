"""Additive 0.6.6 material-based meeting trial. No live LLM debate or issue mutation."""
import argparse,csv,hashlib,html,json,math,statistics
from datetime import datetime,timezone,date,timedelta
from pathlib import Path
from uuid import uuid4
ROLES={'ability':'堂前岳','course':'宮坂直矩','rio':'りお','agari':'高梨慧','condition':'佐伯恒一','nvalue':'御影透'}
FULL=('ability','course','rio')
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(o):return sha(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
def stamp(s):
    d=datetime.fromisoformat(s)
    if d.utcoffset() is None:raise ValueError('timezone absent')
    return d
def histcheck(o,cut):
    if isinstance(o,dict):
        if 'date' in o:
            d=o['date'];d=date.fromisoformat(d) if isinstance(d,str) else None
            if d is None or d>=cut:raise ValueError('target/future dated evidence')
        for v in o.values():histcheck(v,cut)
    elif isinstance(o,list):
        for v in o:histcheck(v,cut)
def load_verified(p):
    raw={k:(p/(k+'.json')).read_bytes() for k in ('snapshot','card','forecast')};s,c,f=(json.loads(raw[k]) for k in ('snapshot','card','forecast'))
    for k in ('card','forecast'):
        if s[k+'_sha256']!=sha(raw[k]):raise ValueError('SHA mismatch '+k)
    post,saved,created=map(stamp,(c['post_time'],s['saved_at'],f['created_at']))
    if not created<=saved<post or stamp(s['post'])!=post or f['run_id']!=s['execution']:raise ValueError('archive not preoff')
    if c['race_id']!=f['race_id'] or canonical(c)!=f['common_card_hash'] or not c['result_fields_excluded']:raise ValueError('card/forecast mismatch')
    field={h['number']:h for h in c['horses']}
    if len(field)!=len(c['horses']) or len(field)!=f['field_size'] or set(field)&set(c.get('official_cancelled_numbers',[])):raise ValueError('invalid active field')
    cut=min(post.date(),saved.astimezone(post.tzinfo).date()+timedelta(days=1))
    histcheck(c['horses'],cut);histcheck(f.get('annual_context'),cut);histcheck(f['readers'],cut)
    for x in c.get('sources',[]):
        if x.get('observed_at') and stamp(x['observed_at'])>saved:raise ValueError('source observed after snapshot')
    ids=set()
    for role,r in f['readers'].items():
        if not r['run_id'] or r['run_id'] in ids:raise ValueError('duplicate reader run')
        ids.add(r['run_id']);rows={q['number']:q for q in r['rows']}
        if len(rows)!=len(r['rows']) or set(rows)!=set(field) or any(q['name']!=field[n]['name'] for n,q in rows.items()):raise ValueError('reader identity mismatch '+role)
        rank=r['ranking'];ns=[q['number'] for q in rank]
        if len(set(ns))!=len(ns) or any(n not in rows or q['name']!=field[n]['name'] or q.get('score') is None or q['score']!=rows[n].get('score') for n,q in zip(ns,rank)):raise ValueError('reader rank mismatch '+role)
    return s,c,f,raw
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def history(h):return sorted([x for x in h.get('past_runs',[]) if isinstance(x.get('finish'),int) and isinstance(x.get('field_size'),int) and 0<x['finish']<=x['field_size']],key=lambda x:x['date'],reverse=True)
def formtext(h):
    rs=history(h)[:3]
    return '直近の確認済着順 '+ '、'.join(f"{r['finish']}着/{r['field_size']}頭（{r['date']} {r['venue']}）" for r in rs) if rs else '確認済みの完走記録なし'
def run(p,out):
    s,c,f,raw=load_verified(p);expected={h['number']:h for h in c['horses']};n=len(expected);hold='HOLD' in f['classification'] or not f.get('editor_rankings')
    ranks={};ev=[];refs={};materials=[]
    for role,person in ROLES.items():
        if role not in f['readers']:continue
        r=f['readers'][role];rank={q['number']:i+1 for i,q in enumerate(r['ranking'])};ranks[role]=rank
        for q in r['rows']:
            no=q['number'];h=expected[no];rr=q.get('evidence',[]);val=q.get('score');key=f'{role}-{no}'
            if role=='agari':
                pts=[x for x in rr if isinstance(x,dict) and finite(x.get('agari')) and x.get('date')];facts='、'.join(f"{x['date']} {x['venue']} {x['agari']}秒（観測{x.get('observed_rivals','?')}/{x.get('official_field_size','?')}頭）" for x in pts) or '同一過去レース比較なし'
            elif role=='course':
                same=[x for x in history(h) if x.get('venue')==c['venue'] and x.get('surface')==c['surface'] and x.get('distance')==c['distance']];facts=f"確認済み過去走の同場同距離 {len(same)}走・3着内{sum(x['finish']<=3 for x in same)}回（全キャリアではない）"
            elif role=='condition':
                days=next((x.get('days_since_last') for x in rr if isinstance(x,dict) and x.get('days_since_last') is not None),None);facts=(f'前走間隔{days}日。' if days is not None else '前走間隔未確認。')+'調教・映像・馬体未確認'
            elif role=='nvalue':
                m=q.get('model',{});facts=f"能力比較の参照走数{m.get('history_count','不明')}、距離適性標本{m.get('fit_samples','不明')}。オッズ・勝率校正不足、期待値未評価";rr=[m] if m else []
            else:facts=formtext(h)
            e=dict(id=key,role=role,person=person,number=no,name=h['name'],rank=rank.get(no),score=val if finite(val) else None,reason=q.get('reason'),fact=facts,reader_run_id=r['run_id'],reader_status=r['status'],model=f"v064 saved local rule:{role}",archived_evidence=rr,card_history=history(h)[:5],source_refs=c.get('sources',[]),source_snapshot_sha=s['forecast_sha256']);ev.append(e);refs[(role,no)]=e
        materials.append(dict(role=role,person=person,reader_run_id=r['run_id'],table=f'{role}.csv',figure=f'{role}.svg',status=r['status']))
    grade_roles=[r for r in FULL if len(ranks.get(r,{}))==n and all(refs[r,i]['score'] is not None for i in expected)]
    means={i:statistics.mean((ranks[r][i]-1)/max(n-1,1) for r in grade_roles) for i in expected} if len(grade_roles)>=2 and not hold else {}
    diag=[]
    for i,h in sorted(expected.items()):
        m=means.get(i);label='未評価' if m is None else ('S' if m<=.20 else 'A' if m<=.50 else 'B')
        diag.append(dict(number=i,name=h['name'],status='ACTIVE',grade=label,mean_rank_percentile=m,reason=('元予想見送り・比較不足' if hold else '複数全頭評価不足') if m is None else '全頭比較の平均相対順位（勝率ではない）',comment_refs=[refs[r,i]['id'] for r in ranks if (r,i) in refs],comments=[dict(person=refs[r,i]['person'],rank=refs[r,i]['rank'],fact=refs[r,i]['fact'],evidence_id=refs[r,i]['id']) for r in ('ability','course','agari','rio','condition') if (r,i) in refs]))
    for i in c.get('official_cancelled_numbers',[]):diag.append(dict(number=i,name=None,status='CANCELLED',grade='取消',reason='公式取消番号。現行cardから除外済',comment_refs=[]))
    diag.sort(key=lambda x:x['number']);turns=[]
    def say(speaker,kind,text,ids=(),reply=None):
        assert set(ids)<=set(x['id'] for x in ev)
        key='turn'+str(len(turns)+1);turns.append(dict(id=key,speaker=speaker,kind=kind,text=text,evidence_ids=list(ids),reply_to=reply));return key
    say('篠宮律','OPEN',f"{c['name']}、{c['venue']}{c['distance']}mの資料を持ち寄ろう。"+('今回は元予想が見送り。無理に結論を出さない。' if hold else '判断の違いと見落としを確認したい。'))
    for role in [r for r in ('ability','course','agari','nvalue') if ranks.get(r)]:
        i=min(ranks[role],key=ranks[role].get);e=refs[role,i]
        t=say(e['person'],'PRESENT',f"私の比較で注目するのは{i}番{e['name']}。{e['fact']}。{e['reason']}。",[e['id']])
        if role=='course' and ('ability',i) in refs:
            aa=refs['ability',i];typ='SUPPORT' if aa['rank']==1 else 'CONTEXT';placement='私も首位' if aa['rank']==1 else ('比較%d番手'%aa['rank'] if aa['rank'] is not None else '未評価')
            say('堂前岳',typ,f"能力面で{aa['name']}は{placement}。{aa['fact']}。",[aa['id'],e['id']],t)
        if role=='agari':
            qid=say('りお','QUESTION',f"{e['name']}の末脚ですが、過去レース全頭と比べられていますか？",[e['id']],t);say('高梨慧','LIMIT','資料に示した観測範囲の比較です。欠けている相手を速い・遅いとは判定しません。',[e['id']],qid)
        if role=='nvalue':say('篠宮律','LIMIT','能力比較と、オッズを含む期待値は別。市場情報・勝率校正が不足しているため、この資料で期待値の高低を断定しない。',[e['id']],t)
    if 'ability' in ranks and 'course' in ranks and n>=4:
        i=min(ranks['ability'],key=ranks['ability'].get) if ranks['ability'] else None
        if i is not None and ranks['course'].get(i,0)>math.ceil(n/2):
            a,b=refs['ability',i],refs['course',i];t=say('りお','QUESTION',f"{i}番{a['name']}は能力では首位ですが、コース面はどうですか？",[a['id'],b['id']]);say('宮坂直矩','CAUTION',f"私の比較では{b['rank']}番手。{b['fact']}。能力とは別の条件面の留保です。",[b['id']],t)
    if ranks.get('rio') and not hold:
        i=min(ranks['rio'],key=ranks['rio'].get);e=refs['rio',i];say('りお','OWN_VIEW',f"私自身は{i}番{e['name']}に注目です。{e['fact']}。",[e['id']])
    say('篠宮律','CLOSE','専門資料が不足した項目は未確認のまま残す。映像視聴・調教・厩舎取材の実施証拠はない。ここで元予想を変更しない。')
    chosen={t['id'] for t in turns if t['kind'] in ('SUPPORT','CAUTION','QUESTION','LIMIT','OWN_VIEW') and t['evidence_ids']}
    for t in turns:
        if t['reply_to'] in chosen:chosen.add(t['id'])
    for t in reversed(turns):
        if t['id'] in chosen and t['reply_to']:chosen.add(t['reply_to'])
    editorial=dict(editor='篠宮律',state='DRAFT_SELECTION_NOT_PUBLISHED',selected_turn_ids=[t['id'] for t in turns if t['id'] in chosen],material_refs=sorted({e for t in turns if t['id'] in chosen for e in t['evidence_ids']}),reason='根拠のある同意・疑問・比較制限・独自見解を優先。全員・全議事録の掲載義務なし',hold=hold)
    out.mkdir(parents=True,exist_ok=False)
    def put(name,obj):(out/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    put('evidence.json',ev);put('diagnosis.json',dict(definition='S:平均相対順位20%以内、A:50%以内、B:それ以外、未評価:保留または資料不足。勝率でない。取消別。',grade_roles=grade_roles,heads=diag));put('internal_meeting.json',dict(mode='SAVED_RULE_RECORD_CONTEXTUAL_TEMPLATE_DIALOGUE_NOT_LIVE_LLM_DEBATE',turns=turns,materials=materials,original_forecast_unchanged=True,video='NOT_VIEWED',updates=[]));put('editorial_selection.json',editorial)
    for mat in materials:
        role=mat['role'];items=[x for x in ev if x['role']==role];fields=['id','number','name','rank','score','fact','reader_run_id','reader_status','source_snapshot_sha']
        with (out/mat['table']).open('w',newline='',encoding='utf-8-sig') as fp:
            w=csv.DictWriter(fp,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(items)
        esc=lambda v:html.escape(str(v));W=870;H=65+36*len(items);parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}"><rect width="100%" height="100%" fill="white"/><g font-family="sans-serif" font-size="14" fill="#222"><text x="15" y="24" font-size="18">{esc(mat["person"])}：保存済比較順位（勝率でない）</text><text x="15" y="45">{esc(mat["status"])}</text>']
        for j,x in enumerate(items):
            y=68+j*36;rank=x['rank'];txt='未評価' if rank is None else f'{rank}位';bw=0 if rank is None else 210*(n-rank+1)/n
            parts.append(f'<text x="15" y="{y}">{x["number"]} {esc(x["name"])}</text><rect x="235" y="{y-13}" width="{bw:.2f}" height="14" fill="#385f78"/><text x="460" y="{y}">{esc(txt)}</text><text x="535" y="{y}">{esc(x["id"])}</text>')
        parts.append('</g></svg>');(out/mat['figure']).write_text(''.join(parts),encoding='utf8')
    if any((p/(k+'.json')).read_bytes()!=v for k,v in raw.items()):raise ValueError('source mutated')
    receipt=dict(version='0.6.6',meeting_run_id=uuid4().hex,race_id=c['race_id'],generated_at=datetime.now(timezone.utc).isoformat(),archive_saved_at=s['saved_at'],source_hashes={k:sha(v) for k,v in raw.items()},head_count=n,cancelled_count=len(c.get('official_cancelled_numbers',[])),materials=len(materials),turns=len(turns),selected=len(chosen),no_network=True,no_actual_purchase=True,forecast_unchanged=True,source_classification=f['classification'],hold=hold,files={x.name:sha(x.read_bytes()) for x in out.iterdir() if x.is_file()});put('receipt.json',receipt);return receipt
def main():
    p=argparse.ArgumentParser();p.add_argument('--snapshot-dir',required=True,type=Path);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(run(a.snapshot_dir,a.out),ensure_ascii=False))
if __name__=='__main__':main()
