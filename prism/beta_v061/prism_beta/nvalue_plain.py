"""JRA conditional-race fallback using prior race classes and relative finishes.
Fixed ordinal hypotheses only; never equate local grades/SPS and JRA ratings.
"""
from __future__ import annotations
import re, unicodedata
from statistics import median
from math import fsum
from .discipline import discipline

JRA_VENUES={'札幌','函館','福島','新潟','東京','中山','中京','京都','阪神','小倉'}
WEIGHTS={'新馬':.40,'未勝利':.45,'1勝':.60,'2勝':.73,'3勝':.85,'OP':.88,'L':.90,'G3':.94,'G2':.97,'G1':1.0}
MIN_SAME_SURFACE_COVERAGE=.70

def nf(s): return unicodedata.normalize('NFKC',str(s or '')).upper()

def jra_class(run):
    if run.get('venue') not in JRA_VENUES or discipline(run)!='flat':
        return None
    grade=nf(run.get('grade'))
    g=re.fullmatch(r'G([123]|I|II|III)',grade)
    if g:
        return 'G'+{'I':'1','II':'2','III':'3'}.get(g[1],g[1])
    if grade in ('L','リステッド'):return 'L'
    # Specific class label has priority over generic names. Unknown named races
    # with no official class label are not guessed.
    for label in (nf(run.get('class_label')),nf(run.get('race'))):
        m=re.search(r'([123])勝(?:クラス|ク)?',label)
        if m:return m[1]+'勝'
        if '未勝利' in label:return '未勝利'
        if '新馬' in label:return '新馬'
        if label in ('OP','オープン') or 'オープン' in label or grade=='OP':return 'OP'
    return None

def calc(rows,card):
    """Return one common class-order scale for a whole field if coverage allows.
    When no surface observation exists, cross-surface evidence is a weak prior;
    foreign/local-only or unknown class uses a disclosed neutral field prior.
    """
    all_evidence={}
    for r in rows:
        items=[]
        for h in r['history']:
            cls=jra_class(h)
            if cls is None or h.get('finish') is None or h['field_size']<=1 or h.get('surface') not in ('turf','dirt'): continue
            q=(h['field_size']-h['finish'])/(h['field_size']-1)
            items.append({'date':h['date'],'venue':h['venue'],'race':h['race'],'class':cls,
                          'surface':h['surface'],'finish':h['finish'],'field_size':h['field_size'],'source':h['source'],
                          'ordinal_class_weight':WEIGHTS[cls],'relative_finish':q,'value':WEIGHTS[cls]*(.25+.75*q)})
        same=[x for x in items if x['surface']==card['surface']]
        other=[x for x in items if x['surface']!=card['surface']]
        def agg(run):
            w=[1/(i+1)**.5 for i in range(len(run))]
            return fsum(x['value']*a for x,a in zip(run,w))/fsum(w) if w else None
        all_evidence[r['number']]={'same':same,'other':other,'same_score':agg(same),'other_score':agg(other)}
    known=[x['same_score'] for x in all_evidence.values() if x['same_score'] is not None]
    if len(known)/len(rows)<MIN_SAME_SURFACE_COVERAGE:
        return None,all_evidence
    prior=median(known);base={}
    for n,x in all_evidence.items():
        same=len(x['same']);other=len(x['other'])
        if same:
            # Mild shrinkage on genuine same-surface observations.
            v=(same*x['same_score']+prior)/(same+1)
            status='OBSERVED_SAME_SURFACE_CLASS_FORM'
        elif other:
            # Restricted transfer, not measured turf-to-dirt equivalence.
            v=(.25*other*x['other_score']+3*prior)/(.25*other+3)
            status='CROSS_SURFACE_WEAK_PRIOR'
        else:
            v=prior
            status='FIELD_PRIOR_ONLY_NO_COMPARABLE_RUN'
        x.update(estimate=v,status=status,field_prior=prior,same_surface_samples=same,other_surface_samples=other)
        base[n]=v
    return base,all_evidence
