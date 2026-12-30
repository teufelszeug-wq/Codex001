"""Optional offline astronomy; objective data only, no divination or race probability."""
from datetime import datetime, timezone
from math import atan2, cos, sin, radians, degrees, isfinite

TERMS=('春分','清明','穀雨','立夏','小満','芒種','夏至','小暑','大暑','立秋','処暑','白露','秋分','寒露','霜降','立冬','小雪','大雪','冬至','小寒','大寒','立春','雨水','啓蟄')

def solar_term(lon):
    return TERMS[int((lon%360)//15)]

def bearing(a,b):
    """Initial great-circle bearing clockwise from true north, decimal degrees."""
    if len(a)!=2 or len(b)!=2: raise ValueError('latitude,longitude required')
    for lat,lon in (a,b):
        if not (isfinite(lat) and isfinite(lon) and -90<=lat<=90 and -180<=lon<=180): raise ValueError('invalid coordinates')
    if tuple(a)==tuple(b): return None
    lat1,lon1=map(radians,a); lat2,lon2=map(radians,b); dl=lon2-lon1
    x=sin(dl)*cos(lat2); y=cos(lat1)*sin(lat2)-sin(lat1)*cos(lat2)*cos(dl)
    if abs(x)<1e-12 and abs(y)<1e-12:return None
    return degrees(atan2(x,y))%360

def astronomy(post_time):
    dt=datetime.fromisoformat(post_time)
    if dt.utcoffset() is None: raise ValueError('timezone required')
    utc=dt.astimezone(timezone.utc)
    try: import swisseph as swe
    except ImportError: return {'status':'UNAVAILABLE','reason':'optional pyswisseph not installed'}
    jd=swe.julday(utc.year,utc.month,utc.day,utc.hour+utc.minute/60+utc.second/3600+utc.microsecond/3.6e9,swe.GREG_CAL)
    bodies={'太陽':swe.SUN,'月':swe.MOON,'水星':swe.MERCURY,'金星':swe.VENUS,'火星':swe.MARS,'木星':swe.JUPITER,'土星':swe.SATURN}
    planets={}
    for name,body in bodies.items():
        pos,flags=swe.calc_ut(jd,body,swe.FLG_MOSEPH|swe.FLG_SPEED)
        if not flags&swe.FLG_MOSEPH: raise RuntimeError('unexpected ephemeris provider')
        planets[name]={'longitude_deg':round(pos[0],6),'latitude_deg':round(pos[1],6),'longitude_speed_deg_day':round(pos[3],6)}
    sun=planets['太陽']['longitude_deg']; moon=planets['月']['longitude_deg']
    return {'status':'COMPUTED','time_utc':utc.isoformat(),'provider':'Swiss Ephemeris/Moshier offline','provider_version':str(swe.version),
            'coordinate_system':'apparent geocentric tropical ecliptic of date','julian_day_ut':jd,'bodies':planets,
            'moon_sun_elongation_deg':round((moon-sun)%360,6),'solar_term':solar_term(sun),
            'limitations':['地心黄道座標。競馬場からの方位・高度とは異なる。','二十八宿・六壬・陰陽道占断は未実装。','天体位置を競走能力や勝率に変換しない。']}

def geography(card):
    coords=card.get('course_geometry')
    if not coords:return {'status':'UNAVAILABLE','reason':'検証済みコース座標未取得'}
    return {'status':'COMPUTED','straight_true_bearing_deg':bearing(coords['straight_start'],coords['finish']), 'source':coords['source'], 'limitations':['直線始点からゴールへの初期真方位。風水解釈ではない。']}
