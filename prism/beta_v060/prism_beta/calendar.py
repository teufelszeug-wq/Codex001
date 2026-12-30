"""Gregorian civil-date sexagenary cycle. Not an Onmyodo divination rule."""
from datetime import datetime
STEMS='甲乙丙丁戊己庚辛壬癸'; BRANCHES='子丑寅卯辰巳午未申酉戌亥'
ELEMENTS=('木','木','火','火','土','土','金','金','水','水')

def calendar_data(post_time):
    d=datetime.fromisoformat(post_time)
    if d.utcoffset() is None: raise ValueError('timezone required')
    jdn=d.date().toordinal()+1721425
    i=(jdn+49)%60
    return {'status':'COMPUTED','civil_date':str(d.date()),'jdn':jdn,'day_cycle_index':i,
            'day_ganzhi':STEMS[i%10]+BRANCHES[i%12],'stem_element':ELEMENTS[i%10],
            'stem_polarity':'陽' if i%2==0 else '陰',
            'source':'https://eco.mtk.nao.ac.jp/koyomi/topics/html/topics2023_1.html',
            'method':'(JDN+49)%60; local Gregorian civil day; no Zi-hour rollover',
            'limitations':['日干支のみ。命式・節月・旧暦・六壬は未実装。競馬への占断は行わない。']}
