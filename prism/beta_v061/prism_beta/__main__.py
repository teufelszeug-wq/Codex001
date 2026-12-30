import argparse,json
from pathlib import Path
from .core import load_card,run,save
from .ingest import merge_file
from .settlement import settle
from .reporting import save_markdown

def main():
    p=argparse.ArgumentParser(description='PRISM BETA 共通分析・予想試作')
    p.add_argument('card',type=Path,nargs='?'); p.add_argument('--out',type=Path,default=Path('output'))
    p.add_argument('--virtual-test',action='store_true',help='固定100円の開発用仮想単勝。実購入なし')
    p.add_argument('--merge',nargs=3,metavar=('BASE','ADDITION','NEW_CARD'),type=Path)
    p.add_argument('--settle',nargs=2,metavar=('REPORT','RESULT'),type=Path)
    p.add_argument('--paper',nargs=2,metavar=('REPORT','CARD'),type=Path)
    p.add_argument('--registration-preview',nargs=2,metavar=('REGISTRATION','NEW_REPORT'),type=Path)
    p.add_argument('--jump-preview',nargs=2,metavar=('NUMBERED_JUMP_CARD','NEW_REPORT'),type=Path)
    p.add_argument('--bind-registration',nargs=3,metavar=('REGISTRATION','NUMBERED_CARD','NEW_CARD'),type=Path)
    a=p.parse_args()
    modes=[a.paper,a.merge,a.settle,a.registration_preview,a.bind_registration,a.jump_preview]
    if sum(bool(m) for m in modes)>1 or any(modes) and (a.card is not None or a.virtual_test):
        p.error('実行モードは1つだけ指定')
    if a.registration_preview:
        from .registration import load_json,validate_registration,save_new
        from .independent import build_shared,execute_readers
        reg=validate_registration(load_json(a.registration_preview[0]))
        from .discipline import discipline,jump_evidence
        if discipline(reg)=="jump":
            save_new(a.registration_preview[1],jump_evidence(reg))
            print('障害登録段階・別系統資料:',a.registration_preview[1]); return
        shared=build_shared(reg)
        result=execute_readers(shared)
        receipt={'classification':'REGISTRATION_EVIDENCE_ONLY','prediction_eligible':False,
                 'race_id':reg['race_id'],'shared':shared,**result}
        save_new(a.registration_preview[1],receipt)
        print('登録段階・共通判断材料:',a.registration_preview[1]); return
    if a.jump_preview:
        from .registration import save_new
        from .discipline import jump_evidence
        c=load_card(a.jump_preview[0])
        save_new(a.jump_preview[1],jump_evidence(c))
        print('障害確定カード資料:',a.jump_preview[1]); return
    if a.bind_registration:
        from .registration import load_json,bind_registration,save_new
        reg=load_json(a.bind_registration[0]); draw=load_json(a.bind_registration[1])
        bound=bind_registration(reg,draw)
        save_new(a.bind_registration[2],bound)
        print('確定カード照合:',a.bind_registration[2]); return
    if a.paper:
        from .newspaper import render_paper
        report=json.loads(a.paper[0].read_text(encoding='utf-8'))
        receipt=render_paper(report,load_card(a.paper[1]),a.out)
        print(json.dumps(receipt,ensure_ascii=False,indent=2)); return
    if a.merge:
        merge_file(*a.merge); print('追加データ保存:',a.merge[-1]); return
    if a.settle:
        result=settle(*[json.loads(f.read_text()) for f in a.settle]); a.out.mkdir(parents=True,exist_ok=True)
        dest=a.out/(result['run_id']+'_settlement.json')
        with dest.open('x',encoding='utf-8') as f: json.dump(result,f,ensure_ascii=False,indent=2)
        print('開発用精算:',dest); return
    if a.card is None: p.error('card または --merge / --settle が必要')
    card=load_card(a.card); r=run(card,a.virtual_test); path=save(r,card,a.out)
    print(f"{card['race_id']} | {len(card['horses'])}頭 | {r['run_id']}")
    for f in r['forecasts']:
        top=f.get('ranking',f.get('picks',[]))[:3]
        print(f"{f['name']} [{f['status']}] "+' / '.join(str(x['number'])+' '+x['name'] for x in top))
    print(f'保存: {path}')
    md=path.with_suffix('.md'); save_markdown(r,md); print(f'全頭分析: {md}')
if __name__=='__main__': main()
