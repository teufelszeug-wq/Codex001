"""Official archived JRA results -> conservative virtual-settlement result.
No network, no model evaluation, no bets. Historical proof is not an issued ledger."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from urllib.parse import urlparse,parse_qs
from collections import defaultdict
import re
from lxml import html
from nar_result_adapter_v070 import expected,canon
from settle_virtual_v070 import require,sha,stamp,ARITY

VENUES={'SAPPORO':('01','札幌'),'HAKODATE':('02','函館'),'FUKUSHIMA':('03','福島'),'NIIGATA':('04','新潟'),'TOKYO':('05','東京'),'NAKAYAMA':('06','中山'),'CHUKYO':('07','中京'),'KYOTO':('08','京都'),'HANSHIN':('09','阪神'),'KOKURA':('10','小倉')}
JST=timezone(timedelta(hours=9))
KIND={'win':'単勝','place':'複勝','wakuren':'枠連','wide':'ワイド','umaren':'馬連','umatan':'馬単','trio':'三連複','tierce':'三連単'}
def cls(c):return "contains(concat(' ',normalize-space(@class),' '),' "+c+" ')"
def only(seq,msg):
    require(len(seq)==1,msg);return seq[0]
def tx(e):return ' '.join(e.text_content().split())
def positive(s):return bool(re.fullmatch(r'[1-9][0-9]*',s))
def result_identity(raw,source):
    u=urlparse(source)
    require(u.scheme=='https' and u.hostname in ('jra.go.jp','www.jra.go.jp') and u.path=='/JRADB/accessS.html','not official JRA result URL')
    q=only(parse_qs(u.query).get('CNAME',[]),'missing/duplicate JRA CNAME')
    m=re.fullmatch(r'pw01sde(?:01|10)(\d{2})(\d{4})(\d{2})(\d{2})(\d{2})(\d{8})/[0-9A-Fa-f]{2}',q)
    require(m,'unrecognized JRA result key')
    track,year,meet,meetday,no,day=m.groups()
    require(track in {c for c,_ in VENUES.values()} and day[:4]==year and 1<=int(no)<=12,'invalid JRA result key')
    try:s=raw.decode('cp932')
    except UnicodeDecodeError:s=raw.decode('utf-8')
    d=html.fromstring(s)
    require(any('レース結果' in t for t in d.xpath('//title/text()')),'not a result document')
    head=only(d.xpath('//div[@class="race_header"]'),'missing/duplicate result header')
    h=tx(head);dt=re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日[^ ]*\s+(\d+)回(\S+?)(\d+)日',h)
    require(dt,'unrecognized official event date')
    y,mo,dd,met,jp,md=dt.groups();keyday=f'{int(y):04d}{int(mo):02d}{int(dd):02d}'
    name=only([k for k,v in VENUES.items() if v==(track,jp)],'official venue mismatch')
    require(keyday==day and int(met)==int(meet) and int(md)==int(meetday),'result URL/header date or meeting mismatch')
    img=only(head.xpath('.//div[@class="race_number"]/img/@alt'),'missing race number')
    require(img==f'{int(no)}レース','result URL/header race mismatch')
    tm=re.search(r'発走時刻：\s*(\d{1,2})時(\d{2})分',h)
    require(tm,'missing official post time')
    post=datetime(int(y),int(mo),int(dd),int(tm[1]),int(tm[2]),tzinfo=JST)
    return d,f'{day}-JRA-{name}-{no}',post,jp
def adapt(html_path,capture,race_id,*,card=None,as_of=None):
    raw=Path(html_path).read_bytes()
    fields=Path(capture).read_text().splitlines()
    require(len(fields)==3 and sha(raw)==fields[2],'official HTML/capture SHA mismatch')
    captured,source,h=fields;obs=stamp(captured);now=as_of or datetime.now(timezone.utc)
    require(now.utcoffset() is not None and obs<=now,'future or naive as-of')
    d,rid,post,venue=result_identity(raw,source)
    require(rid==race_id,'official result race mismatch')
    base=dict(race_id=rid,observed_at=captured,source_url=source,source_sha256=h,
        classification='OFFICIAL_JRA_RESULT_ADAPTER' if card is not None else 'ARCHIVE_RESULT_PROOF_ONLY_NOT_LEDGER_BOUND',
        venue=venue,official_post_time=post.isoformat())
    if card is not None:
        require(card.get('race_id')==rid and card.get('stage')=='NUMBERED_CONFIRMED' and card.get('result_fields_excluded') is True,'frozen preoff card required')
        require(card.get('venue') in (None,venue),'frozen venue mismatch')
        require(not str(card.get('source_classification','')).startswith('RESULT_DERIVED'),'result-derived card prohibited')
        post=max(post,stamp(card['post_time']))
    if obs<post:return dict(base,status='PENDING',reason='CAPTURE_BEFORE_SCHEDULED_POST')
    entries=d.xpath('//tr[td[@class="place"] and td[@class="horse"]]')
    areas=d.xpath('//div['+cls('refund_area')+']')
    if not entries or len(areas)!=1:return dict(base,status='PENDING',reason='MISSING_OFFICIAL_RESULT_OR_PAYOUT')
    by={};ranks=defaultdict(list);frames={};nonstarts=set()
    for row in entries:
        cells={t.get('class'):t for t in row.xpath('./td')}
        n=tx(cells['num']);name=tx(cells['horse']);status=tx(cells['place'])
        require(positive(n) and int(n)<=18 and name and int(n) not in by,'invalid or duplicate horse entry')
        n=int(n);f=only(cells['waku'].xpath('.//img/@alt'),'missing frame icon')
        m=re.fullmatch(r'枠([1-8]).*',f);require(m,'unrecognized frame')
        fr=int(m[1]);frames[n]=fr
        a=only(cells['horse'].xpath('.//a[contains(@href,"accessU.html")]'),'missing horse official ID')
        code=only(parse_qs(urlparse(a.get('href')).query).get('CNAME',[]),'invalid horse key')
        hm=re.search(r'dud(?:10|00)(\d{10})/',code);require(hm,'invalid horse official ID')
        if positive(status):ranks[int(status)].append(n)
        elif status in ('取消','除外'):nonstarts.add(n)
        elif status not in ('中止','失格'):return dict(base,status='PENDING',reason='UNKNOWN_OR_UNFINISHED_HORSE_STATUS')
        by[n]=dict(number=n,name=name,frame=fr,official_horse_id='JRA:'+hm[1],finish=int(status) if positive(status) else None,status='FINISHED' if positive(status) else status)
    require(len({x['official_horse_id'] for x in by.values()})==len(by),'duplicate horse official identity')
    frozen=set(by);pre_cancel=set()
    if card is not None:
        horses=card['horses'];frozen={x['number'] for x in horses};pre_cancel=set(card.get('official_cancelled_numbers',[]))
        require(len(frozen)==len(horses)==card['expected_count'] and not frozen&pre_cancel and set(by)==frozen|pre_cancel,'official field differs from frozen registration')
        require(pre_cancel<=nonstarts,'preoff scratch not confirmed')
        for x in horses:
            t=by[x['number']]
            require(x['name']==t['name'] and x.get('frame')==t['frame'],'official name/frame mismatch')
            if x.get('official_horse_id'):require(x['official_horse_id']==t['official_horse_id'],'official horse ID mismatch')
    area=areas[0]
    normal_units=area.xpath('.//div['+cls('refund_unit')+' and not('+cls('restoration')+')]')
    if len(normal_units)!=1 or not ranks:return dict(base,status='PENDING',reason='INCOMPLETE_PAYOUT_OR_RANKS')
    # Only explicit return numbers paired with result scratch codes are accepted.
    restor=area.xpath('.//div['+cls('restoration')+']')
    if nonstarts:
        if len(restor)!=1:return dict(base,status='PENDING',reason='SCRATCH_WITHOUT_EXPLICIT_REFUND_NOTICE')
        rt=tx(restor[0]);rm=re.search(r'返還馬番\s*([^返]+)',rt)
        refunded={int(x) for x in re.findall(r'(\d+)番',rm[1])} if rm else set()
        if refunded!=nonstarts:return dict(base,status='PENDING',reason='REFUND_NOTICE_MISMATCH')
    elif restor:return dict(base,status='PENDING',reason='UNINTERPRETED_REFUND_NOTICE')
    # Registered >=8 but <8 starters: sale-start field count ambiguous; accept
    # place depth only if the complete explicit payout set matches one valid depth.
    expect=expected(ranks,frames,len(by))
    expected_place=[expect['複勝']]
    if len(by)>=8 and len(by)-len(nonstarts)<8:
        expected_place.append({(n,) for rank,group in ranks.items() if rank<=2 for n in group})
    seen={};partial=set()
    for node in normal_units[0].xpath('.//li'):
        kind=KIND.get(node.get('class'))
        if kind is None:continue
        for line in node.xpath('.//div['+cls('line')+']'):
            try:
                n=tx(only(line.xpath('./div['+cls('num')+']'),'missing combination'))
                amount=tx(only(line.xpath('./div['+cls('yen')+']'),'missing payout'))
                require(re.fullmatch(r'[1-9][0-9]*(?:-[1-9][0-9]*)*',n),'invalid payout combination')
                a=canon(kind,[int(x) for x in n.split('-')])
                require(len(a)==ARITY[kind] and (kind=='枠連' or len(set(a))==len(a)),'wrong payout arity')
                require(re.fullmatch(r'(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)円',amount),'unrecognized payout')
                y=int(amount[:-1].replace(',',''));require(y>=100 and y%10==0,'nonordinary or invalid payout')
                allowed=set.union(*expected_place) if kind=='複勝' else expect[kind]
                require(a in allowed,'payout inconsistent with official ranks')
            except (ValueError,KeyError):
                partial.add(kind);continue
            key=kind,a
            require(key not in seen,'duplicate payout entry')
            seen[key]=y
    complete=[]
    for kind,want in expect.items():
        got={a for k,a in seen if k==kind}
        ok=got in expected_place if kind=='複勝' else got==want
        if got and ok and kind not in partial:complete.append(kind)
    if not seen:return dict(base,status='PENDING',reason='NO_VERIFIED_ORDINARY_PAYOUT')
    safe=[dict(bet_type=k,combination=list(a),yen_per_100=y) for (k,a),y in sorted(seen.items()) if k in complete]
    return dict(base,status='FINAL',complete_bet_types=sorted(complete),payouts=safe,
        refund_numbers=sorted(nonstarts&frozen),refund_combinations=[],special_payouts=[],
        frame_refund_complete=not bool(nonstarts),unresolved_bet_types=sorted(set(ARITY)-set(complete)),
        official_horse_rows=len(by),rank_facts=[by[n] for n in sorted(by)],
        note='枠連取消時の個別返還組合せ、特払い、競走取止め、WIN5は未対応・保留。欠けた払戻をゼロ扱いしない。')
