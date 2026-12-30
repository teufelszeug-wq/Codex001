"""Settle one frozen issue. Keep a single observation per race and policy."""
import argparse,json,sqlite3
from datetime import datetime,timezone
from pathlib import Path
from .core import digest
from .settlement import settle

def review(folder,result,db):
    folder=Path(folder)
    card=json.loads((folder/'input.json').read_text(encoding='utf8'))
    r=json.loads((folder/(card['race_id']+'_'+folder.name+'.json')).read_text(encoding='utf8'))
    with sqlite3.connect((folder/'prism_beta.sqlite3').resolve().as_uri()+'?mode=ro',uri=True) as con:
        saved=con.execute('SELECT input_json,report_json FROM runs WHERE run_id=?',(folder.name,)).fetchone()
    if not saved or [json.loads(x) for x in saved]!=[card,r] or r['analysis']['input_hash']!=digest(card):
        raise ValueError('発走前原本に不一致')
    if r['edition']!='PRE_START_BETA' or datetime.fromisoformat(r['created_at'])>=datetime.fromisoformat(card['post_time']):
        raise ValueError('再現版は学習対象外')
    if datetime.fromisoformat(result['observed_at'])>datetime.now(timezone.utc): raise ValueError('未来の結果')
    s=settle(r,result)
    s['edition']=r['edition']
    s['note']='発走前保存済みベータ版。担当別仮想単勝の合計。実購入なし。'
    finishes={x['number']:x['finish'] for x in result['results']}
    if len(result['results'])!=len(card['horses']) or {x['number']:x['name'] for x in result['results']}!={h['number']:h['name'] for h in card['horses']} or set(result['winners'])!={n for n,v in finishes.items() if v==1}:
        raise ValueError('確定着順不一致')
    s['review']=[]
    for f in r['forecasts']:
        order=[x['number'] for x in f.get('ranking',[])]
        if not order: continue
        s['review'].append(dict(agent=f['id'],method=f['method'],pick=order[0],finish=finishes[order[0]],
            winner_ranks=[order.index(n)+1 if n in order else None for n in result['winners']],coverage=len(order)))
    s['result_hash']=digest(result)
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE IF NOT EXISTS history (race TEXT PRIMARY KEY, surface TEXT, observed TEXT, payload TEXT)')
        key=(s['race_id'],card['surface'],datetime.fromisoformat(result['observed_at']).astimezone(timezone.utc).isoformat(),json.dumps(s,sort_keys=True,ensure_ascii=False))
        con.execute('INSERT OR IGNORE INTO history VALUES(?,?,?,?)',key)
        if con.execute('SELECT * FROM history WHERE race=?',(s['race_id'],)).fetchone()!=key:
            raise ValueError('別の精算済み原本があります')
    return s

def prior(db,c):
    cutoff=min(datetime.now(timezone.utc),datetime.fromisoformat(c['post_time'])).astimezone(timezone.utc).isoformat()
    by={}
    with sqlite3.connect(Path(db).resolve().as_uri()+'?mode=ro',uri=True) as con:
        for payload, in con.execute('SELECT payload FROM history WHERE surface=? AND observed<? AND race<>?',(c['surface'],cutoff,c['race_id'])):
            s=json.loads(payload)
            for t in s['rows']:
                if t['outcome']=='REFUND': continue
                method=next(x['method'] for x in s['review'] if x['agent']==t['agent'])
                item=by.setdefault(method,dict(n=0,wins=0,profit=0))
                item['n']+=1
                item['wins']+=int(t['outcome']=='HIT')
                item['profit']+=t['profit']
                item['smoothed_hit_rate']=(1+item['wins'])/(2+item['n'])
    return by

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('issue','result','db'): p.add_argument(k,type=Path)
    a=p.parse_args()
    print(json.dumps(review(a.issue,json.loads(a.result.read_text(encoding='utf8')),a.db),ensure_ascii=False,indent=2))
