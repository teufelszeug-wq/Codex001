"""Further evidence-only graphs for internal use. Actual observed values, not probabilities."""
import argparse,html,json,collections,hashlib
from pathlib import Path
def svg(title,subtitle,rows,out):
    esc=lambda x:html.escape(str(x));h=78+30*len(rows);s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="930" height="{h}" viewBox="0 0 930 {h}"><rect width="100%" height="100%" fill="white"/><g font-family="Noto Sans CJK JP,sans-serif" font-size="15" fill="#172737"><text x="12" y="25" font-size="21">{esc(title)}</text><text x="12" y="48" font-size="13">{esc(subtitle)}</text>']
    for k,(label,value,detail) in enumerate(rows):
        y=75+k*30;s.append(f'<text x="12" y="{y}">{esc(label)}</text>')
        if value is not None:s.append(f'<rect x="260" y="{y-13}" width="{max(0,min(280,value*280)):.1f}" height="15" fill="#386d7e"/>')
        s.append(f'<text x="560" y="{y}">{esc(detail)}</text>')
    s.append('</g></svg>');out.write_text(''.join(s))
def run(meeting,card,out):
    out.mkdir(exist_ok=False);e=json.loads((meeting/'evidence.json').read_text());c=json.loads(card.read_text());forrole=lambda r:[x for x in e if x['role']==r]
    rows=[(f"{x['number']} {x['name']}",None if not x['card_history'] else sum(r['finish']<=3 for r in x['card_history'])/len(x['card_history']),f"近{len(x['card_history'])}走: "+' / '.join(f"{r['finish']}着" for r in x['card_history'])) for x in forrole('ability')]
    svg('堂前岳　直近の実走戦績','確認済の最大5走。棒は3着内割合、クラス等未補正。',rows,out/'recent_form.svg')
    rows=[]
    for x in forrole('course'):
        rs=[r for r in x['card_history'] if r['venue']==c['venue'] and r['distance']==c['distance'] and r['surface']==c['surface']];counts=[sum(r['finish']==k for r in rs) for k in (1,2,3)];counts.append(len(rs)-sum(counts))
        rows.append((f"{x['number']} {x['name']}",sum(counts[:3])/len(rs) if rs else None,f"{len(rs)}走   "+'-'.join(map(str,counts)) if rs else '同条件の確認走なし'))
    svg('宮坂直矩　同場・同距離の確認戦績','近5走の範囲、1着-2着-3着-着外／未出走の断定ではない。',rows,out/'course_record.svg')
    groups=collections.defaultdict(list)
    for x in forrole('agari'):
        for r in x['archived_evidence']:
            if isinstance(r,dict) and r.get('agari') is not None and r.get('date') and r.get('observed_rivals',0)>1:groups[(r['date'],r['venue'],r['race'])].append((x,r))
    rows=[]
    for k,items in sorted(groups.items(),reverse=True):
        if len(items)<2:continue
        for x,r in sorted(items,key=lambda a:a[1]['agari']):
            rows.append((f"{x['number']} {x['name']}",None,f"{k[0]} {k[1]} {r['agari']:.1f}秒 ({r['observed_rivals']}/{r['official_field_size']}頭観測)"))
    svg('高梨慧　同一過去レース内の観測上がり3F','同じレース内のみ。数値の観測範囲を明示。',rows or [('対象データなし',None,'未評価')],out/'sectional_observations.svg')
    (out/'receipt.json').write_text(json.dumps({'source_evidence_sha256':hashlib.sha256((meeting/'evidence.json').read_bytes()).hexdigest(),'card_sha256':hashlib.sha256(card.read_bytes()).hexdigest(),'charts':{x.name:hashlib.sha256(x.read_bytes()).hexdigest() for x in out.glob('*.svg')},'scope':'actual data-derived presentation illustrations, not newspaper or probability'},ensure_ascii=False,indent=2))
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('meeting',type=Path);a.add_argument('card',type=Path);a.add_argument('out',type=Path);r=a.parse_args();run(r.meeting,r.card,r.out)
