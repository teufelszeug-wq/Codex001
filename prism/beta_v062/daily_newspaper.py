"""One edition, five feature races and all ordinary races, using only saved shared forecasts.
A3 CMYK/300dpi; right-to-left vertical newspaper. Page count follows the day's card.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from PIL import Image
from pypdf import PdfWriter
import argparse,json,math,re
from generic_paper import Page,W,H,L,R,DPI,C,circ,japanese,mark_map,stats,time_label,article,brief,preflight,draw_front,read,sha,fullwidth_num
JST=timezone(timedelta(hours=9))
VENUES=('水沢','大井','笠松','園田','高知')
FEATURES=(('大井',10),('水沢',12),('笠松',11),('園田',11),('高知',8))
FEATURE_TITLES={('大井',10):'東京二歳優駿牝馬',('水沢',12):'桐花賞',('笠松',11):'東海ゴールドカップ',('園田',11):'園田ジュニアカップ',('高知',8):'高知県知事賞'}
COURSE_NOTE={
 ('大井',10):'大井の二歳牝馬の争い。主催者が参考レースに挙げるローレル賞、プリンセスカップなど、各地からの臨戦過程を確認したい。',
 ('水沢',12):'水沢ダート二千メートル。年末の岩手を締めくくる重賞。距離実績に加え、長く脚を使えるかが焦点。',
 ('笠松',11):'二〇二四年から二千五百メートルへ変更された東海ゴールドカップ。八つのコーナーを通るため、距離の持久力と二周目の動きが鍵。',
 ('園田',11):'園田の二歳戦は千七百メートル。六つのコーナーを回る。主催者の展望ではジューンスピークの連勝にも言及している。',
 ('高知',8):'高知ダート二千四百メートルの大一番。普段と違う長距離への対応が見どころ。短距離中心の近走とは分けて評価したい。'}
def text_fit(p,t,cx,y,s,w,h,**kw):
    return p.horizontal(t,cx,y,s,w,h,minsize=21,**kw)
def issue_header(p,cfg,title,subtitle,num):
    p.box(R-410,54,R,179,fill=C(cfg['masthead']['background']))
    p.horizontal('PRISM',R-205,71,75,380,95,True,C(cfg['masthead']['foreground']),label='masthead')
    p.vertical('十二月三十一日',R-454,49,21,147,39,minsize=19,label='date')
    p.vertical(title,R-545,49,25,150,48,True,p.teal,minsize=20,label='section')
    p.vertical(subtitle,R-615,48,22,151,44,minsize=18,label='section_note')
    p.vertical('前日版',L+25,54,26,125,44,True,minsize=23)
    p.vertical('ベータ',L+82,52,26,125,44,minsize=23)
    p.horizontal(str(num),W/2,82,50,130,64,True,label='page_number')
    p.line(L,204,R,204,8,p.black)
def footer(p,num):
    p.line(L,H-135,R,H-135,6,p.black)
    p.horizontal('PRISM',R-115,H-116,32,210,54,True,p.teal)
    p.horizontal(str(num),W/2,H-116,34,80,56,True)
    p.vertical('前日予想',L+25,H-120,21,103,38,minsize=19)
    p.vertical('当日情報別更新',L+68,H-120,15,103,27,minsize=13)
    p.vertical('出典・地方競馬',L+110,H-120,15,103,27,minsize=13)
    p.vertical('情報サイト',L+145,H-120,17,103,28,minsize=15)
    p.vertical('ＪＲＡ公式',L+180,H-120,17,103,28,minsize=15)
def load_race(root,k,cfg):
    dest=root/'forecasts'/f'{k[0]}_{k[1]:02}';paths=[dest/'card.json',dest/'forecast.json',dest/'snapshot.json']
    c,r,s=map(read,paths);hs=preflight(c,r,s,paths[0],paths[1],cfg)
    assert c['official_cancelled_numbers']==sorted(set(c['official_cancelled_numbers'])) and not set(c['official_cancelled_numbers']).intersection(x['number'] for x in r['editor_rankings'])
    return c,r,s,hs
def card_image(cfg,c,r,s,hs):
    p=Page(cfg);draw_front(p,cfg,c,r,s,hs,datetime.now(timezone.utc),card_only=True,race_label_override=FEATURE_TITLES.get((c['venue'],int(c['race_id'].split('-')[-1]))))
    horses=[x for x in p.audit if x['label'].startswith('horse_')]
    assert len(horses)==len(hs) and [x['text'] for x in horses]==[h['name'] for h in hs]
    for h in hs:
        assert h['status']!='SCRATCHED' or any(x['label']==f"mark_{h['number']}" and x['text']=='取消' for x in p.audit)
    return p
def label(h):return circ(h['number'])+h['name']
def picks(c,r):
    by={h['number']:h for h in c['horses']}
    return [(by[q['number']],mark_map(r['editor_rankings']).get(q['number'],'・')) for q in r['editor_rankings'][:3]]
def lead_head(h):
    rr=sorted(h['past_runs'],key=lambda q:q['date'],reverse=True);n,g=stats(h)
    if rr and rr[0]['finish']==1:return '前走勝ちの勢い'
    if n>=3 and g==n:return '近走堅実'
    if n>=3 and g>=3:return '好走重ねる'
    if sum(h['distance_record'][:3]) and sum(h['distance_record'])>=2:return '距離実績に注目'
    return '条件適性に期待'
def brief_text(h,c):
    rr=sorted(h['past_runs'],key=lambda q:q['date'],reverse=True);n,g=stats(h);s=label(h)+'。'
    if rr:s+=f"前走{rr[0]['venue']}で{japanese(rr[0]['finish'])}着。"
    if n:s+=f"近{japanese(n)}走のダートで三着以内{japanese(g)}回。"
    d=h['distance_record']
    if sum(d):s+=f"同場同距離{japanese(sum(d))}戦、三着以内{japanese(sum(d[:3]))}回。"
    return s
def candidate_text(c,r,role):
    arr=r['readers'].get(role,{}).get('ranking',[]);by={h['number']:h for h in c['horses']}
    if not arr:return '評価資料不足。'
    h=by[arr[0]['number']]
    if role=='agari':
        facts=[e for e in arr[0]['evidence'] if e.get('comparison_scope') in ('OFFICIAL_COMPLETE_FIELD','OFFICIAL_FINISHERS_ALL')]
        if facts:
            q=max(facts,key=lambda e:e.get('percentile',0));return f"{label(h)}。{q['venue']}の過去走、上がり三ハロン{q['agari']:.1f}秒。完走{japanese(q['observed_rivals'])}頭で比較。"
    if role=='rio':
        t=brief_text(h,c);pair=h['official_current_pair_record'];return t+(f"今回の騎手と{japanese(sum(pair))}戦、三着以内{japanese(sum(pair[:3]))}回。" if sum(pair) else '今回のコンビの実績はない。')
    return brief_text(h,c)
def bar_chart(p,c,r,x1,x2,y1,y2):
    pp=picks(c,r);n=len(pp)
    if not pp:return
    p.vertical('近走の実績',x2-56,y1,64,670,96,True,p.red,True)
    chart_l=x1+35;chart_r=x2-142;chart_b=y1+615;slot=(chart_r-chart_l)/n
    p.line(chart_l,chart_b,chart_r,chart_b,5,p.black)
    for i,(h,m) in enumerate(pp):
        cx=chart_r-slot*(i+.5);total,good=stats(h);bw=min(125,slot*.45);unit=94
        if total:
            p.box(cx-bw/2,chart_b-total*unit,cx+bw/2,chart_b,fill=C([5,5,2,6]),outline=p.rule,width=2)
            if good:p.box(cx-bw/2,chart_b-good*unit,cx+bw/2,chart_b,fill=p.teal)
        p.horizontal(f'{good}/{total}' if total else '—',cx,chart_b-total*unit-53,45,slot-13,47,True)
        p.vertical(label(h),cx,chart_b+28,48,440,slot-20,True,minsize=28)
    p.article('濃色は三着以内の回数。分母は確認した近五走のダート出走数。勝率の予想ではない。',chart_r,chart_l,chart_b+490,min(y2,chart_b+660),41,minsize=31)
def feature(root,cfg,k,num,plan,cover=False):
    c,r,s,hs=load_race(root,k,cfg);p=card_image(cfg,c,r,s,hs);pp=picks(c,r)
    if not pp:raise ValueError('graded race lacks complete comparable forecast')
    lead=pp[0][0];y=2020;bottom=H-165
    p.line(L,y-21,R,y-21,8,p.black)
    # Main vertical headline, one editorial story, supporting candidates.
    right=R;split=1470
    p.line(split,y,split,bottom,4,p.rule)
    p.vertical('本紙',right-70,y+22,62,280,110,True,p.teal,True)
    p.vertical(lead_head(lead),right-70,y+360,96,1310,132,True,p.red,True,minsize=68,label='main_subhead')
    p.vertical(label(lead),right-270,y+24,147,1900,220,True,p.black,True,minsize=85,label='main_headline')
    rr=sorted(lead['past_runs'],key=lambda q:q['date'],reverse=True);n,g=stats(lead);d=lead['distance_record'];cour=lead['course']
    story=f'本紙は{label(lead)}に注目する。近{japanese(n)}走のダートで{japanese(g)}回、三着以内を確保。'
    if rr:story+=f'前走は{rr[0]["venue"]}の{rr[0]["race"].split("【")[0]}で{japanese(rr[0]["field_size"])}頭中{japanese(rr[0]["finish"])}着。'
    if sum(cour):story+=f'{c["venue"]}で{japanese(sum(cour))}戦して{japanese(cour[0])}勝、三着以内{japanese(sum(cour[:3]))}回の実績がある。'
    if sum(d):story+=f'同場同距離では{japanese(sum(d))}戦、三着以内{japanese(sum(d[:3]))}回。'
    else:story+='今回の距離での実績はまだない。'
    if len(pp)>=2:story+=' 相手には'+brief_text(pp[1][0],c)
    if len(pp)>=3:story+=' もう一頭、'+brief_text(pp[2][0],c)
    story+='前日時点の比較であり、馬場と調教、当日の状態を確認したい。'
    p.article(story,right-420,split+45,y+36,y+1900,76,minsize=54)
    # Supporting short column horizontally separated by a rule — no equal-size cards.
    sub_y=y+1940;p.line(split+25,sub_y,R-20,sub_y,4,p.rule)
    p.vertical('りおの視点',R-63,sub_y+22,51,600,92,True,p.teal,True,minsize=36)
    pair_split=split+850
    p.article(candidate_text(c,r,'rio'),R-148,pair_split+28,sub_y+28,bottom-40,56,minsize=38)
    p.line(pair_split,sub_y+22,pair_split,bottom-25,3,p.rule)
    p.vertical('コンビ実績',pair_split-52,sub_y+25,46,570,73,True,p.red,True,minsize=33)
    for i,(h,m) in enumerate(pp):
        cx=pair_split-190-i*218;rc=h['official_current_pair_record']
        p.vertical(label(h),cx,sub_y+30,40,590,180,True,minsize=28)
        p.horizontal(f'{sum(rc[:3])}/{sum(rc)}' if sum(rc) else '—',cx,bottom-85,38,195,56,True,minsize=27)
    p.horizontal('三着内／騎乗数',split+391,bottom-30,25,700,28,minsize=20)
    if cover:
        # Existing original newspaper ink illustration, never claim it depicts today's horse.
        im_path=root/'art'/'exec-4a36b8ca-dd5b-4ba4-be9d-a02cc73d8142.png'
        assert sha(im_path)=='b1ab909d2e3f473123c81001d30e20b8953ec8cf8ad3835863fd6e370bf75512'
        im=Image.open(im_path).convert('L')
        from PIL import ImageOps
        im=im.crop((0,0,1130,887));im=im.resize((1230,966),Image.Resampling.LANCZOS)
        zero=Image.new('L',im.size,0);ink=Image.merge('CMYK',(zero,zero,zero,ImageOps.invert(im)))
        p.im.paste(ink,(L+15,y+34))
        p.vertical('競馬イメージ挿絵',split-54,y+42,44,820,67,True,p.teal,True,minsize=30)
        p.vertical('実馬・実レース写真ではない',split-107,y+54,26,840,46,minsize=21)
        # One edition, all venues navigable directly from the cover.
        p.line(L,y+1040,split-26,y+1040,3,p.rule)
        p.vertical('平場案内',split-62,y+1060,40,235,67,True,p.teal,True,minsize=32)
        for i,v in enumerate(VENUES):
            nums=sorted({pn for (vv,rn),pn in plan.items() if vv==v and (vv,rn) not in FEATURES})
            cx=split-208-i*248
            p.vertical(v,cx,y+1055,44,150,200,True,minsize=30)
            p.horizontal(f'{nums[0]}–{nums[-1]}面' if len(nums)>1 else f'{nums[0]}面',cx,y+1209,31,225,48,True,minsize=23)
    else:
        bar_chart(p,c,r,L+30,split-28,y+25,y+1290)
    lower=y+1650;p.line(L,lower,split-25,lower,4,p.rule)
    if cover:
        # Cover editorial direction and navigation to four stakes, not a duplicate race title.
        p.vertical('大晦日五重賞',split-75,lower+20,59,640,95,True,p.red,True)
        for i,j in enumerate(FEATURES[1:]):
            fc,fr,_,_=load_race(root,j,cfg);h=picks(fc,fr)[0][0];cx=split-218-i*295
            p.vertical(FEATURE_TITLES[j],cx,lower+25,52,560,205,True,p.teal,True,minsize=31)
            p.horizontal(f"{fc['post_time'][11:16]}  第{plan[j]}面",cx,lower+600,34,278,60,True,minsize=22)
            p.vertical(label(h),cx,lower+675,47,bottom-(lower+675)-10,240,True,minsize=26)
    else:
        p.vertical('コースの鍵',split-82,lower+25,58,630,100,True,p.teal,True)
        p.article(COURSE_NOTE[k],split-174,L+30,lower+24,bottom-25,52,minsize=35)
    # Factual small subheadline in the area below the chart; data source shown in separate receipt.
    p.box(L,y+1310,split-26,y+1640,fill=C([0,0,0,0]));p.vertical('末脚の視点',split-68,y+1320,43,320,68,True,p.teal,True,minsize=30);p.article(candidate_text(c,r,'agari'),split-142,L+35,y+1318,y+1630,43,minsize=29)
    footer(p,num);return p,[k]
def detail_run(p,cfg,q,x,a,b,y,h,k,j):
    if q is None:
        p.vertical('資料なし',x,y+60,44,h-120,b-a-14,minsize=25,label=f'past_missing_{k}_{j}')
        return
    rc=cfg['racecard'];co=rc['finish_colors'].get(str(q['finish']),rc['finish_colors']['other']);cw=b-a
    p.horizontal(q['date'][5:].replace('-','/')+' '+q['venue'],x,y+15,31,cw-10,58,True,minsize=22)
    p.box(a+7,y+77,a+50,y+119,fill=C(co['bg']),outline=C(co['fg']),width=2)
    p.horizontal(q['finish'],a+28,y+85,30,38,40,True,C(co['fg']),minsize=22)
    t=q['race'].replace('　',' ').strip();maxw=cw-65
    while t and p.d.textlength(t+'…',font=p.font(25,True))>maxw:t=t[:-1]
    if t!=q['race'].strip():t+='…'
    p.horizontal(t,(a+54+b-7)/2,y+79,25,maxw,48,True,minsize=20)
    items=[('ダ' if q.get('surface')=='dirt' else '芝')+str(q['distance'])+' '+str(q.get('going') or '—'),time_label(q.get('time')),q.get('jockey') or '—',f"{q['weight']:g}kg" if q.get('weight') is not None else '斤—',f"{q['field_size']}頭 "+(str(q['popularity'])+'人気' if q.get('popularity') is not None else '人気—'),('馬'+str(q['bodyweight'])) if q.get('bodyweight') is not None else '馬—','上 '+(f"{q['agari']:.1f}" if q.get('agari') is not None else '—'),'-'.join(map(str,q.get('positions',[]))) or '通過—']
    for i,val in enumerate(items):p.horizontal(val,x,y+137+i*54,30,cw-10,45,i in (0,1,6),minsize=21,label=f'detail_{k}_{j}_{i}')
def detail(root,cfg,k,num):
    c,r,s,hs=load_race(root,k,cfg);q=card_image(cfg,c,r,s,hs)
    p=Page(cfg);issue_header(p,cfg,'五走詳細','重賞特集',num)
    p.im.paste(q.im.crop((0,205,W,1452)),(0,205))
    n=len(hs);edge=R-352;cw=(edge-L)/n;top=1452;block=650
    for j in range(5):
        y=top+j*block
        p.box(edge,y,R,y+block,fill=C([3,0,8,0]),outline=p.rule,width=3)
        p.vertical(japanese(j+1)+'走前',R-80,y+42,57,550,104,True,p.teal,True,minsize=32)
        p.vertical('開催・競走・時計',edge+120,y+32,31,520,70,minsize=25)
        p.vertical('騎手・斤量・上がり',edge+55,y+32,28,520,57,minsize=23)
        for h in hs:
            k0=h['number'];a=edge-k0*cw;b=edge-(k0-1)*cw;x=(a+b)/2
            rr=sorted(h['past_runs'],key=lambda v:v['date'],reverse=True)[:5];detail_run(p,cfg,rr[j] if j<len(rr) else None,x,a,b,y,block,k0,j)
            p.line(a,y,a,y+block,3,p.rule)
        p.line(L,y,R,y,5,p.black)
    p.line(L,top+5*block,R,top+5*block,6,p.black)
    footer(p,num);p.audit.extend(q.audit);return p,[k]
def normal_note(p,c,r,y1,y2):
    pp=picks(c,r)
    p.vertical('本紙',R-35,y1+6,46,300,52,True,p.teal,True,minsize=34)
    if not pp:
        miss=[h['name'] for h in c['horses'] if h['status']!='SCRATCHED' and not any(q['surface']=='dirt' for q in h['past_runs'])]
        msg='全頭を同条件で評価できる過去走が不足し、本紙印は保留。他担当の印は比較可能な馬の参考。'
        if miss:msg+='・'.join(miss)+'はダート実戦未確認。'
        p.article(msg,R-106,L+130,y1+8,y2,s=45,minsize=33);return
    lead=brief_text(pp[0][0],c)
    if len(pp)>1:lead+=' 相手候補は'+brief_text(pp[1][0],c)
    if len(pp)>2:lead+=' '+label(pp[2][0])+'にも注目。'
    p.article(lead,R-110,1680,y1+8,y2,s=44,minsize=34)
    p.line(1640,y1,1640,y2,3,p.rule)
    p.vertical('りお',1575,y1+10,44,250,68,True,p.teal,True)
    p.article(candidate_text(c,r,'rio'),1515,660,y1+10,y2,s=38,minsize=28)
    ar=r['readers']['ability']['ranking'];by={h['number']:h for h in c['horses']}
    if ar:
        p.line(618,y1,618,y2,3,p.rule)
        p.vertical('能力',555,y1+10,43,250,65,True,p.teal,True)
        p.article(label(by[ar[0]['number']])+'。過去走の格と着順を比較。',495,L+15,y1+10,y2,s=38,minsize=27)
def ordinary(root,cfg,ks,num):
    p=Page(cfg);issue_header(p,cfg,ks[0][0]+'競馬','全レース',num)
    for i,k in enumerate(ks):
        c,r,s,hs=load_race(root,k,cfg);q=card_image(cfg,c,r,s,hs);top=225+i*2267
        p.im.paste(q.im.crop((0,205,W,1955)),(0,top));p.audit.extend(q.audit)
        normal_note(p,c,r,top+1755,top+2215)
        p.line(L,top+2235,R,top+2235,7,p.black)
    if len(ks)==1:
        # Use the space for the venue's useful race guide rather than empty filler.
        v=ks[0][0];y=2535
        p.vertical('全競走の見どころ',R-102,y+25,102,1700,160,True,p.teal,True,minsize=83)
        rows=[a for a in read(root/'summary.json')['races'] if a['venue']==v]
        rows=sorted(rows,key=lambda a:a['race_no']);colw=(R-L-235)/len(rows)
        for i,a in enumerate(rows):
            cx=R-235-(i+.5)*colw
            p.horizontal(str(a['race_no'])+'R',cx,y+15,52,colw-15,65,True,p.teal,minsize=31)
            p.horizontal(a['post'][11:16],cx,y+95,43,colw-14,56,True,minsize=29)
            sel=a['ranking'];name=circ(sel[0]['number'])+sel[0]['name'] if sel else '印保留'
            p.vertical(name,cx,y+190,58,1050,colw-20,True,p.black,minsize=38)
            p.line(cx-colw/2,y+5,cx-colw/2,y+1320,2,p.rule)
        p.line(L,y+1375,R-170,y+1375,4,p.rule)
        p.article('時刻と本紙注目馬を掲載。前日版は当日の馬体重・馬場・オッズを待たずに発行する。取消などは発表後に別更新する。',R-280,L+140,y+1425,H-260,55,minsize=44)
    footer(p,num);return p,ks
def compose(root,cfgpath,out):
    root=Path(root);cfg=read(cfgpath);summary=read(root/'summary.json')
    assert summary['official_races']==59 and summary['official_entries']==615
    keys={(x['venue'],x['race_no']) for x in summary['races']};assert set(FEATURES)<=keys
    pages=[];plan={}
    for i,k in enumerate(FEATURES):
        plan[k]=len(pages)+1;pages.append(('cover' if i==0 else 'feature',[k]));pages.append(('detail',[k]))
    for v in VENUES:
        rest=sorted([k for k in keys if k[0]==v and k not in FEATURES],key=lambda q:q[1])
        for i in range(0,len(rest),2):
            g=rest[i:i+2];pages.append(('ordinary',g))
            for k in g:plan[k]=len(pages)
    assert set(plan)==keys
    pp=root/'paper_pages';pp.mkdir();audit=[]
    writer=PdfWriter()
    for i,(kind,ks) in enumerate(pages,1):
        if kind in ('cover','feature'):p,_=feature(root,cfg,ks[0],i,plan,kind=='cover')
        elif kind=='detail':p,_=detail(root,cfg,ks[0],i)
        else:p,_=ordinary(root,cfg,ks,i)
        path=pp/f'{i:02d}_{kind}.pdf';p.im.save(path,resolution=DPI,quality=87)
        preview=pp/f'{i:02d}_{kind}.png';p.im.convert('RGB').resize((1052,1488)).save(preview)
        writer.append(str(path),outline_item=f"{i}面 "+'・'.join(v+str(n)+'R' for v,n in ks)+(' 五走詳細' if kind=='detail' else ''))
        audit.append(dict(page=i,kind=kind,races=[list(k) for k in ks],file=path.name,sha256=sha(path),font_audit=p.audit))
        print('PAGE',i,kind,ks,len(p.audit),flush=True)
    assert len(writer.pages)==len(pages)
    writer.add_metadata({'/Title':'PRISM 2026年12月31日 前日版（ベータ）','/Subject':'地方5場59競走','/Author':'PRISM編集部（ベータ試作）'})
    with Path(out).open('xb') as f:writer.write(f)
    save= lambda x,y:Path(x).write_text(json.dumps(y,ensure_ascii=False,indent=2))
    save(root/'paper_audit.json',dict(config_version=cfg['schema_version'],config_sha256=sha(cfgpath),printed_at=datetime.now(JST).isoformat(),forecast_summary_sha256=sha(root/'summary.json'),pages=audit,coverage=sorted([list(k) for k in keys]),page_map=[dict(venue=v,race_no=n,page=pn) for (v,n),pn in sorted(plan.items())],classification='PRE_DAY_PRISM_BETA_EDITION',pdf_sha256=sha(out),pdf_pages=len(pages),cmyk_dpi=300,limitations=['表紙は既存PRISM競馬イメージ挿絵（実写ではない）','採用確定前のベータデザイン','印刷ICC実機校正未実施','実馬の写真・調教映像は未取得','正式全19担当・校正済確率は未完成','長い競走名は一部省略表示、完全名は原本参照']))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--out',required=True);p.add_argument('--config',default=str(Path(__file__).with_name('mpaper_editorial_20261230.json')));a=p.parse_args();compose(a.root,a.config,a.out)
