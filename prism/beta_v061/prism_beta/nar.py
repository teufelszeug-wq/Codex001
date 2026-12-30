"""Numbered NAR flat cards. No scraping or API key needed to replay."""
import hashlib, re, unicodedata
from datetime import datetime,timezone
from statistics import mean
from .core import validate, shrunk_top3

def normalize(raw,html=None):
    race=raw['race']
    post=race['date']+'T'+race['scheduled_off_jst']+':00+09:00'
    at=datetime.fromisoformat(raw['captured_at'])
    if at.tzinfo is None or at>=datetime.fromisoformat(post) or at>datetime.now(timezone.utc):
        raise ValueError('出馬表取得時刻不正')
    if race['surface']!='dirt' or race['venue'] in ('帯広','帯広ば') or 'ばんえい' in race['name']:
        raise ValueError('地方平地ダート専用')
    if not raw['race_id'].startswith(race['date'].replace('-','')+'-NAR-') or not raw['race_id'].endswith('-%02d'%race['race_number']):
        raise ValueError('開催情報不一致')
    src=raw['source']
    if html is not None:
        if hashlib.sha256(html).hexdigest()!=raw['source_html_sha256']: raise ValueError('原本不一致')
        page=html.decode('utf8')
        nums=re.findall(r'class="horseNum">\s*(\d+)',page)
        names=re.findall(r'class="horseName"[^>]*>([^<]+)',page)
        if list(zip(nums,names))!=[(str(h['number']),h['name']) for h in raw['horses']]:
            raise ValueError('原本の馬名・馬番不一致')
    c=dict(race_id=raw['race_id'],name=race['name'],stage='NUMBERED_CONFIRMED',race_type='flat',
           venue=race['venue'],surface='dirt',distance=race['distance_m'],post_time=post,
           expected_count=raw['checks']['horse_count'],horses=[],model_family='nar_dirt',
           sources=[dict(url=src,observed_at=raw['captured_at'],sha256=raw['source_html_sha256'])])
    for h in raw['horses']:
        row={k:h[k] for k in ('name','number','frame','age','sex','jockey','trainer','weight','horse_profile_url')}
        row['pedigree']=dict(h['pedigree'],source=src)
        for k,j in [('career','全'),('course','場'),('distance_record','距')]:
            row[k]=[h['record'][j][x] for x in ('first','second','third','other')]
            if any(type(n)!=int or n<0 for n in row[k]): raise ValueError('成績不正')
        row['past_runs']=[]
        for p in h['past_runs']:
            row['past_runs'].append(dict(date=p['date'],venue=p['venue_raw'].removesuffix('ナ'),race=p['race'],
                distance=p['distance_m'],surface=p['surface'] or 'unknown',field_size=p['field_size'],
                provider=p['provider'],finish=p['finish'],positions=p['positions'] or [],agari=p['estimated_last3f'],weight=p.get('weight_kg'),
                source=src,detail_source=p.get('race_result_url') or src,going=p['going'],time=p['time'],race_type='flat'))
        c['horses'].append(row)
    validate(c)
    return c

def grade(name):
    s=unicodedata.normalize('NFKC',name).upper()
    m=re.search(r'(?:JPN|G)(III|II|I|[123])',s)
    if m: return {'I':1,'II':.82,'III':.72,'1':1,'2':.82,'3':.72}[m[1]]
    return .56 if '重賞' in s or 'オープン' in s else .38

def evaluate(c,r,fs):
    if c['surface']!='dirt': raise ValueError('馬場種別不一致')
    metrics=[]
    for h in c['horses']:
        runs=sorted((p for p in h['past_runs'] if p['surface']=='dirt' or
                     (p['surface']=='unknown' and p['provider']=='international')),key=lambda p:p['date'],reverse=True)
        if not runs: raise ValueError('近走資料なし '+h['name'])
        vals=[grade(p['race'])*(.25+.75*(p['field_size']-p['finish'])/max(1,p['field_size']-1)) for p in runs]
        level=mean(vals)
        recent=sum(v/(i+2) for i,v in enumerate(vals))/sum(1/(i+2) for i in range(len(vals)))
        fit=.45*shrunk_top3(h['course'])+.55*shrunk_top3(h['distance_record'])
        metrics.append(dict(name=h['name'],number=h['number'],ability=level,course=fit,
            editor=.55*level+.30*recent+.15*fit,starts=len(vals),unknown_surface=sum(p['surface']=='unknown' for p in runs)))
    r['analysis']['nar_metrics']=metrics
    r['analysis']['warnings']=['海外の馬場未確認走は格と相対着順の比較に限定。地方の距離欄と場欄は重複しうる。試作の重みは未校正。']
    for k,label in [('editor','格と頭数を考慮した着順、近況、大井など当該場と距離の実績を総合'),
                    ('ability','過去の競走格と頭数を考慮した着順の平均'),
                    ('course','当該場と距離の三着内率を少数出走ほど控えめに評価')]:
        ranking=[dict(number=x['number'],name=x['name'],score=round(x[k],5)) for x in sorted(metrics,key=lambda x:(-x[k],x['number']))]
        fs[k].update(method='nar_dirt_'+k+'_054',ranking=ranking,status='RULE_BASELINE',reason=label,missing=[],features=[k])
    fs['rio']['reason']='通算での三着以内の安定感。対戦相手の違いは割り引きたい。'
    if not fs['nvalue']['ranking']: fs['nvalue']['reason']='市場との比較材料が不足。今回は見送り。'
