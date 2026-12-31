"""v0.6.0 independent NAR collector -> shared card -> independent local readers.
No external AI API. No bets. Evidence and forecast dates are retained.
"""
import argparse,json,re,hashlib,urllib.request,unicodedata
from datetime import datetime,date,timezone
from pathlib import Path
from urllib.parse import urljoin
from lxml import html
from statistics import mean,median
from shared_store import SharedStore,sha,time
from prism_beta.core import validate, analyze, digest, shrunk_top3, arcana
from prism_beta.nar import grade
from prism_beta.nvalue import model
from uuid import uuid4
NAMES={'ability':'堂前岳','course':'宮坂直矩','rio':'りお','nvalue':'御影透','agari':'高梨慧','condition':'佐伯恒一','arcana':'月詠紫苑（参考）'}
def txt(e):return ' '.join(e.text_content().split())
def jsonbytes(obj):return json.dumps(obj,ensure_ascii=False,sort_keys=True).encode()
def norm(t):return re.sub(r'\s+','',unicodedata.normalize('NFKC',t or '').split('(')[0])
def card_parse(b,url,at,expected_day,venue,race_no):
    d=html.fromstring(b.decode('utf-8'))
    hdr=txt(d.xpath('//h4[contains(., "発走")]')[0])
    m=re.search(r'(\d{4})年(\d+)月(\d+)日.+?第(\d+)競走\s+(\d+:\d+)発走',hdr)
    if not m:raise ValueError('公式開催見出し未確認')
    y,mo,da,no,off=m.groups(); day=f'{int(y):04d}-{int(mo):02d}-{int(da):02d}'
    if day!=expected_day or int(no)!=race_no or venue not in hdr.replace(' ',''):raise ValueError('開催・場・R不一致')
    post=day+'T'+off+':00+09:00'
    if time(at)>=time(post):raise ValueError('発走済カードは発走前入力にしない')
    name=txt(d.xpath('//h3')[0]); body=txt(d)
    dm=re.search(r'ダート\s+(\d+)ｍ',body)
    if not dm or 'ばんえい' in name:raise ValueError('地方平地ダートに限定')
    rows=[]; market=[]; frame=None
    for num in d.xpath('//td[@class="horseNum"]'):
        if not txt(num).isdigit():continue
        tr=num.getparent();rs=[tr]
        for i in range(4):rs.append(rs[-1].getnext())
        ts=[r.xpath('./td') for r in rs]; n=int(txt(num));first=ts[0]
        fr=tr.xpath('./td[contains(@class,"courseNum")]')
        if fr:frame=int(txt(fr[0]))
        if frame is None:raise ValueError('枠番なし')
        link=tr.xpath('.//a[@class="horseName"]')[0]; jl=tr.xpath('.//a[@class="jockeyName"]')[0]
        sa=txt(ts[1][0]); agem=re.fullmatch(r'(牡|牝|セン|セ)(\d+)',sa)
        if not agem:raise ValueError('性齢不正 '+sa)
        wt=txt(ts[1][3]).split(); pair=[int(a) for a in wt[1].split('-')] if len(wt)>1 and re.fullmatch(r'\d+-\d+-\d+-\d+',wt[1]) else None
        dob=re.fullmatch(r'(\d{2})\.(\d{2})生',txt(ts[1][2])); birth_date=f'{int(y)-int(agem[2]):04d}{dob[1]}{dob[2]}' if dob else None
        h=dict(birth_date=birth_date,number=n,frame=frame,name=txt(link),sex=agem[1],age=int(agem[2]),weight=float(wt[0]),jockey=txt(jl),jockey_profile_url=urljoin(url,jl.get('href')),horse_profile_url=urljoin(url,link.get('href')),trainer=txt(ts[2][1]),pedigree={'sire':txt(ts[2][0]),'dam':txt(ts[3][0]),'damsire':txt(ts[4][0]).strip('（）()'),'source':url},official_current_pair_record=pair,past_runs=[])
        for row in tr.xpath('./td[contains(@class,"result")]/table//tr'):
            tds=row.xpath('./td')
            keys={'全':'career','場':'course','距':'distance_record'}
            if len(tds)==5 and txt(tds[0]) in keys:
                h[keys[txt(tds[0])]]=[int(txt(x).rstrip('-')) for x in tds[1:]]
        infos=tr.xpath('./td[div[@class="raceInfo"]]')
        # rows have five past-run cells at end, independent of rowspan frame.
        for i,info in enumerate(infos):
            t=txt(info);m1=re.search(r'^(\d+)\s+(\d{2}\.\d{2}\.\d{2})\s+(\S+)\s+(\d+)頭\s+(\S+)\s+(芝|ダート|ダ)?(右|左|直)?(\d+)\s+(\d+)番',t)
            if not m1:
                if not t:continue
                raise ValueError(f'未対応過去走 {h["name"]}: {t}')
            finish,day_short,going,field,ve,surface,turn,dist,hn=m1.groups()
            rd='20'+day_short.replace('.','-');rn=txt(ts[1][-5+i]);detail=ts[1][-5+i].xpath('.//a/@href')
            m2=re.fullmatch(r'(\d+)人\s+(\d+)\s+(.+?)\s+(\d+(?:\.\d+)?)',txt(ts[2][-5+i]))
            m3=re.fullmatch(r'(\d+:\d{2}\.\d)\s+([\d-]+)\s+(\d+\.\d)',txt(ts[3][-5+i]))
            margin=txt(ts[4][-5+i]);mm=re.match(r'([0-9]+(?:\.[0-9]+)?)\s+(.+)',margin)
            history=dict(date=rd,venue=ve.removesuffix('ナ'),race=rn,distance=int(dist),surface='turf' if surface=='芝' else 'dirt',field_size=int(field),finish=int(finish),provider='JRA' if ve.startswith('Ｊ') else 'NAR',positions=[int(x) for x in m3[2].split('-')] if m3 else [],agari=float(m3[3]) if m3 else None,weight=float(m2[4]) if m2 else None,jockey=m2[3] if m2 else None,bodyweight=int(m2[2]) if m2 else None,popularity=int(m2[1]) if m2 else None,horse_number=int(hn),source=url,detail_source=urljoin(url,detail[0]) if detail else url,going=going,time=m3[1] if m3 else None,race_type='flat',margin=float(mm[1]) if mm else None,comparison_horse=mm[2] if mm else None)
            h['past_runs'].append(history)
        rows.append(h)
        odds=tr.xpath('./td[contains(@class,"odds_weight")]')
        if odds:
            mo=re.search(r'(\d+\.\d+)\s*\((\d+)人気\)',txt(odds[0]))
            if mo:market.append(dict(number=n,odds=float(mo[1]),popularity=int(mo[2])))
    race_id=day.replace('-','')+'-NAR-OI-'+f'{race_no:02d}'
    if venue!='大井':raise ValueError('今回のアダプタは大井のみ検証済')
    c=dict(race_id=race_id,name=name,stage='NUMBERED_CONFIRMED',race_type='flat',venue=venue,surface='dirt',distance=int(dm[1]),post_time=post,expected_count=len(rows),horses=rows,model_family='nar_dirt',sources=[dict(url=url,observed_at=at,sha256=sha(b))])
    validate(c)
    return c,market

def pull(s,race_id,rev,url,day,venue,race_no,archive=None):
    fetches=0;raw_key=race_id+'/official_card_html'
    def collect():
        nonlocal fetches
        if archive:
            p=Path(archive);b=p.read_bytes();at=datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat()
        else:
            fetches+=1
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=25) as f:b=f.read()
            at=datetime.now(timezone.utc).isoformat()
        # validate before persisting cache
        card_parse(b,url,at,day,venue,race_no)
        return b,dict(source=url,observed_at=at,data_as_of=at)
    raw,status=s.get_or_collect(raw_key,rev,collect)
    def normalize():
        c,market=card_parse(raw.payload,url,raw.observed_at,day,venue,race_no)
        return jsonbytes(c),dict(source=url,observed_at=raw.observed_at,data_as_of=raw.data_as_of)
    card,cstatus=s.get_or_collect(race_id+'/card_v060a',rev,normalize)
    # Mutable market snapshot is separate; the basic card contains no odds.
    def market_collect():
        c,market=card_parse(raw.payload,url,raw.observed_at,day,venue,race_no)
        return jsonbytes({'race_id':race_id,'observed_at':raw.observed_at,'source':url,'entries':market}),dict(source=url,observed_at=raw.observed_at,data_as_of=raw.data_as_of)
    m,mstatus=s.get_or_collect(race_id+'/market',rev,market_collect)
    return card,dict(raw=status,normalized=cstatus,market=mstatus,network_requests=fetches,source_sha256=raw.digest)

def local_reports(card,annual_context=None):
    a=analyze(card);before=digest(card);n=card['expected_count'];readers={}
    def mk(h,**r):return dict(number=h['number'],name=h['name'],**r)
    def dirt(h):return sorted([p for p in h['past_runs'] if p['surface']=='dirt' and p.get('finish') is not None],key=lambda p:p['date'],reverse=True)
    def rel(p):return (p['field_size']-p['finish'])/max(1,p['field_size']-1)
    # Independent local rules; hold only the read that lacks evidence.
    for role in ('ability','course','rio','agari','condition'):
        rows=[]
        for h in card['horses']:
            hist=dirt(h);score=None;reason='資料不足';evidence=[]
            if role=='ability' and hist:
                vals=[grade(p['race'])*(.25+.75*rel(p)) for p in hist];score=.6*mean(vals)+.4*median(vals[:3]);reason='過去の格と頭数を考慮した着順';evidence=hist[:3]
            elif role=='course' and 'course' in h and 'distance_record'in h:
                score=.45*shrunk_top3(h['course'])+.55*shrunk_top3(h['distance_record']);reason='当該競馬場と距離の実績。少数標本を縮約';evidence=[p for p in hist if p['venue']==card['venue'] or p['distance']==card['distance']]
            elif role=='rio' and hist:
                v=[rel(p) for p in hist];score=.5*mean(v[:3])+.3*mean(v)+.2*mean(p['finish']<=3 for p in hist);reason='近況の安定と着順';evidence=hist[:3]
            elif role=='agari':
                # Same-race comparison for entrants with common past race; no synthetic seconds or full-field ranks.
                for p in hist:
                    if p.get('agari') is None:continue
                    rivals=[(o['number'],q['agari']) for o in card['horses'] for q in dirt(o) if (q['date'],q['venue'],q['race'],q['distance'])==(p['date'],p['venue'],p['race'],p['distance']) and q.get('agari') is not None]
                    if len(rivals)>=2:evidence.append({'date':p['date'],'venue':p['venue'],'race':p['race'],'agari':p['agari'],'observed_rivals':len(rivals),'official_field_size':p['field_size'],'percentile':sum(x>p['agari'] for _,x in rivals)/(len(rivals)-1)})
                complete=next((e.get('complete_sectional_evidence',[]) for e in (annual_context or {}).get('entries',[]) if e['number']==h['number']),[])
                if complete:evidence=complete;score=mean(x['percentile'] for x in evidence);reason='保存済み公式全頭の比較が揃った過去レース内の相対上がり（試作）'
                elif evidence:score=mean(x['percentile'] for x in evidence);reason='今回出走馬の同一過去レース内限定比較。全出走馬比較未完'
            elif role=='condition':
                reason='前走間隔のみ確認。調教・映像未取得は減点しない';evidence=[{'days_since_last':(date.fromisoformat(card['post_time'][:10])-date.fromisoformat(hist[0]['date'])).days}] if hist else []
            rows.append(mk(h,score=score,reason=reason,evidence=evidence))
        valid=[r for r in rows if r['score'] is not None]
        readers[role]=dict(name=NAMES[role],run_id=uuid4().hex,status='FULL_FIELD_LOCAL_RULE_UNCALIBRATED' if len(valid)==n else ('PARTIAL_REFERENCE_ONLY' if valid else 'QUALITATIVE_ONLY'),rows=rows,ranking=sorted(valid,key=lambda x:(-x['score'],x['number'])))
    # Existing v056 NAR model requires the observed class/finish metrics from nar.evaluate.
    # Compute the same formula without importing the provisional editor ranking.
    a['nar_metrics']=[{'number':h['number'],'ability':mean(grade(p['race'])*(.25+.75*rel(p)) for p in dirt(h)),'course':.45*shrunk_top3(h['course'])+.55*shrunk_top3(h['distance_record']),'starts':len(dirt(h))} for h in card['horses'] if dirt(h) and 'course' in h and 'distance_record' in h]
    nv=model(card,a)
    vrows=[mk(h,score=None,reason='能力材料不足') for h in card['horses']]
    if nv.get('rows'):
        by={x['number']:x for x in nv['rows']}
        vrows=[mk(h,score=by[row['number']]['raw_win_share'],reason='未校正の能力配分、オッズ別',model=by[row['number']]) for h,row in zip(card['horses'],a['rows'])]
    readers['nvalue']=dict(name=NAMES['nvalue'],run_id=uuid4().hex,status=nv['status'],rows=vrows,ranking=sorted([x for x in vrows if x['score'] is not None],key=lambda x:(-x['score'],x['number'])),model=nv)
    sign=arcana(card,a);readers['arcana']=dict(name=NAMES['arcana'],run_id=uuid4().hex,status=sign['status'],rows=[mk(h,score=None,reason='別枠参考') for h in card['horses']],ranking=[],symbolic=sign)
    use=['ability','course','rio','nvalue'];use=[k for k in use if len(readers[k]['ranking'])==n]
    rankmaps={k:{x['number']:i+1 for i,x in enumerate(readers[k]['ranking'])} for k in use}
    editor=[mk(h,score=mean(rankmaps[k][h['number']] for k in use) if use else None) for h in card['horses']]
    editor=sorted(editor,key=lambda x:(x['score'] is None,x['score'],x['number']))
    # Official current pair record is distinct from 5-race history and historical name matches.
    pairs=[]
    for h in card['horses']:
        p=h.get('official_current_pair_record');history=sorted(h['past_runs'],key=lambda x:x['date'],reverse=True)
        matches=[x for x in history if norm(x.get('jockey'))==norm(h['jockey'])]
        contiguous=0
        for x in history:
            if norm(x.get('jockey'))==norm(h['jockey']):contiguous+=1
            else:break
        pairs.append(mk(h,jockey=h['jockey'],jockey_profile_url=h['jockey_profile_url'],official_pair_record=p,official_pair_count=sum(p) if p else None,win_rate=p[0]/sum(p) if p and sum(p) else None,top2=sum(p[:2])/sum(p) if p and sum(p) else None,top3=sum(p[:3])/sum(p) if p and sum(p) else None,observed_last5_name_matches=len(matches),observed_last5_total=len(history),observed_streak=contiguous,latest_jockey=history[0].get('jockey') if history else None,verification='CURRENT_RIDER_OFFICIAL_ID; PRIOR_NAME_MATCH_NOT_VERIFIED_ID; official pair aggregate separate'))
    if annual_context:
        for j,h in enumerate(card['horses']):
            ct=next((x for x in annual_context['entries'] if x['number']==h['number']),None)
            pairs[j]['annual_prior_rider_names']=sorted({x.get('jockey') for x in (ct or {}).get('history',[]) if x.get('jockey')})
            pairs[j]['annual_history_count']=len((ct or {}).get('history',[]))
    assert digest(card)==before and all(len(v['rows'])==n for v in readers.values())
    return {'race_id':card['race_id'],'classification':'LIVE_PREOFF_DEVELOPMENT_TRIAL_NOT_FORMAL','created_at':datetime.now(timezone.utc).isoformat(),'run_id':uuid4().hex,'common_card_hash':before,'field_size':n,'reader_count':len(readers),'readers':readers,'editor_rankings':editor,'editor_sources':use,'jockey_pair_evidence':pairs,'annual_context':annual_context,'annual_context_used_for_weights':False,'nar_metrics_reference':a['nar_metrics'],'tickets':[],'limitations':['上がりは過去の同一レースを今回出走馬に限り比較、公式全出走馬のタイムは未収集','状態は前走間隔のみ、映像・調教を別追加予定','確率校正なし。正式予想・買い目でない']}

def main():
 p=argparse.ArgumentParser();p.add_argument('--store',required=True);p.add_argument('--day',required=True);p.add_argument('--venue',default='大井');p.add_argument('--race-no',type=int,required=True);p.add_argument('--revision',required=True);p.add_argument('--archive');p.add_argument('--out',required=True);p.add_argument('--annual-db');a=p.parse_args()
 s=SharedStore(a.store);race_id=a.day.replace('-','')+'-NAR-OI-'+f'{a.race_no:02d}'
 url=f'https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/DebaTable?k_babaCode=20&k_raceDate={a.day.replace("-","/")}&k_raceNo={a.race_no}'
 c,receipt=pull(s,race_id,a.revision,url,a.day,a.venue,a.race_no,a.archive);card=json.loads(c.payload)
 context=None
 if a.annual_db:
    from annual_read import read_context
    dbhash=hashlib.file_digest(open(a.annual_db,'rb'),'sha256').hexdigest()
    def get_context():
        ex=[{'number':h['number'],'identity':[h['name'],h['birth_date'],h['pedigree']['sire'],h['pedigree']['dam'],h['pedigree']['damsire']]} for h in card['horses'] if h.get('birth_date')]
        ctx=read_context(a.annual_db,{'card':card,'expanded_history':{'rows':ex}})
        import sqlite3
        db=sqlite3.connect(Path(a.annual_db).resolve().as_uri()+'?mode=ro&immutable=1',uri=True)
        db.row_factory=sqlite3.Row
        for h,entry in zip(card['horses'],ctx['entries']):
            evidence=[]
            for q in h['past_runs']:
                if q['surface']!='dirt' or q.get('agari') is None:continue
                matches=[o for o in entry['official_results'] if o.get('day')==q['date'] and o.get('venue')==q['venue'] and o.get('finish')==q['finish'] and o.get('time')==q['time'] and o.get('agari')==q['agari']]
                if len(matches)!=1:continue
                rid=matches[0]['race_id'];rs=[dict(x) for x in db.execute('SELECT number,finish,status,agari,source_sha FROM nar_bulk_result WHERE race_id=?',(rid,))]
                valid=[x for x in rs if x['agari'] is not None and x['finish'] is not None]
                if len(valid)!=q['field_size']:continue
                evidence.append({'date':q['date'],'venue':q['venue'],'race':q['race'],'agari':q['agari'],'field_size':q['field_size'],'observed_rivals':len(valid),'percentile':sum(x['agari']>q['agari'] for x in valid)/(len(valid)-1),'source_race_id':rid,'source_sha':matches[0]['source_sha'],'comparison_scope':'OFFICIAL_COMPLETE_FIELD'})
            entry['complete_sectional_evidence']=evidence
        db.close();now=datetime.now(timezone.utc).isoformat()
        return jsonbytes(ctx),dict(source='annual snapshot '+dbhash,observed_at=now,data_as_of=now)
    cached,astatus=s.get_or_collect(race_id+'/annual_context_v060a',c.digest+'-'+dbhash,get_context);context=json.loads(cached.payload);receipt['annual_context']=astatus
 report=local_reports(card,context);report['collector']=receipt; report['source_observed_at']=c.observed_at
 m=s.get(race_id+'/market',a.revision);payload=json.loads(m.payload)
 if len(payload['entries'])==card['expected_count']:
    import copy
    market_card=copy.deepcopy(card);mp={x['number']:x for x in payload['entries']}
    for h in market_card['horses']:
        h.update(odds=mp[h['number']]['odds'],odds_observed_at=payload['observed_at'],odds_source=payload['source'])
    ma=analyze(market_card);ma['nar_metrics']=report['nar_metrics_reference']
    market_model=model(market_card,ma)
    base=report['readers']['nvalue']['model']
    if base.get('rows') and market_model.get('rows'):
        assert base['ability_input_hash']==market_model['ability_input_hash']
        assert [x['raw_win_share'] for x in base['rows']]==[x['raw_win_share'] for x in market_model['rows']]
    market_update={'classification':'SEPARATE_UNCALIBRATED_MARKET_REFERENCE','race_id':race_id,'model':market_model,'source_observed_at':payload['observed_at'],'odds_complete':True,'basic_card_hash':report['common_card_hash'],'tickets':[]}
 else:market_update={'classification':'INCOMPLETE_MARKET_REFERENCE','race_id':race_id,'odds_complete':False,'observed':len(payload['entries'])}
 out=Path(a.out);out.mkdir(parents=True,exist_ok=False)
 (out/'card.json').write_bytes(c.payload);(out/'forecast.json').write_bytes(jsonbytes(report));(out/'market_update.json').write_bytes(jsonbytes(market_update))
 print(json.dumps(dict(race=race_id,field_size=report['field_size'],readers={k:len(v['ranking']) for k,v in report['readers'].items()},collector=receipt,editor_sources=report['editor_sources'],all_prior_runs=sum(len(h['past_runs']) for h in card['horses'])),ensure_ascii=False))
if __name__=='__main__':main()
