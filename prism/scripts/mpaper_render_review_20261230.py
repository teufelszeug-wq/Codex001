"""Explicit comparison-preview CLI; layout/marks/articles/date remain a prototype.

This wrapper does not integrate canonical history/sharedDB/publication or certify
editorial compliance. No input, PIL import, drawing or output occurs on import.
"""
import argparse,json,zipfile,re,hashlib,shutil,sys,math
from pathlib import Path,PurePosixPath
from datetime import datetime,timezone

PROTOTYPE_BASE_HEAD='c5c7416a75dcb6af214af83919cf5f6ba73dd497'
MAX_JSON_BYTES=12_000_000
MIN_RENDER_FREE_BYTES=22_000_000
W,H=3400,4808;L,R,RR=48,3030,3352
def C(a):return tuple(round(v*255/100) for v in a)
fontbase='/usr/share/fonts/opentype/noto/'
def F(s,b=False,ser=False): return ImageFont.truetype(fontbase+('NotoSerifCJK-Regular.ttc' if ser else 'NotoSansCJK-Bold.ttc' if b else 'NotoSansCJK-Regular.ttc'),s,index=0)
def hori(cx,y,t,s=32,b=False,color=None): d.text((cx,y),str(t),font=F(s,b),fill=ink if color is None else color,anchor='mt')
def vt(cx,y,t,s=32,mh=520,b=False,color=None,ser=False):
 if color is None:color=ink
 t=str(t);f=F(s,b,ser)
 while d.textbbox((0,0),t,font=f,direction='ttb')[3]>mh and s>14:s-=1;f=F(s,b,ser)
 bb=d.textbbox((0,0),t,font=f,direction='ttb');d.text((cx-(bb[2]+bb[0])/2,y-bb[1]),t,font=f,fill=color,direction='ttb')
def hline(y,a=L,b=RR,width=3):d.line((a,y,b,y),fill=line,width=width)
def vline(x,y1,y2,width=3):d.line((x,y1,x,y2),fill=line,width=width)
def textarticle(x1,x2,y,bottom,heading,by,body,headline=None,size=47):
 if headline is None:headline=red
 d.rectangle((x1,y,x2,bottom),outline=ink,width=3)
 vt(x2-66,y+18,heading,64,bottom-y-40,True,headline,True)
 vt(x2-151,y+18,by,35,bottom-y-40,True,teal)
 n=max(1,(bottom-y-40)//size); ncol=(len(body)+n-1)//n
 while ncol*(size+4)>x2-x1-250 and size>24:
  size-=1; n=max(1,(bottom-y-40)//size); ncol=(len(body)+n-1)//n
 step=max(size+4,min(110,(x2-x1-250)//max(1,ncol)))
 for j in range(ncol):vt(x2-235-j*step,y+20,body[j*n:(j+1)*n],size,bottom-y-40,False,ink,True)
def card(top,runs,identity_height,run_height,marks=True):
 f1=top+65;f2=f1+65;iden=f2+identity_height; jockey=iden+108; m_end=jockey+216 if marks else jockey
 end=m_end+run_height*runs
 d.rectangle((R,top,RR,end),fill=C([0,1,7,0]),outline=ink,width=5)
 hori((R+RR)/2,top+3,'大井',59,True)
 d.rectangle((R+30,top+95,RR-30,top+235),fill=ink)
 hori((R+RR)/2,top+112,'9R',88,True,white)
 vt(RR-44,top+255,'十五時四十分発走',33,identity_height-35,True)
 vt(R+142,top+255,'東京大賞典',57,identity_height-35,True,red,True)
 vt(R+45,top+255,'ダート二千メートル',32,identity_height-35)
 hori((R+RR)/2,iden+8,'性齢・斤量',32,True);hori((R+RR)/2,iden+56,'騎手',32,True)
 if marks:
  for j,n in enumerate(['本紙','りお','能力']):hori((R+RR)/2,jockey+j*72+6,n,43,True)
 for k in range(runs):
  y=m_end+k*run_height
  vt(RR-60,y+12,['前走','二走前','三走前','四走前','五走前'][k],45,run_height-25,True)
  vt(R+132,y+12,'日付・開催・距離・着順',29,run_height-25)
  vt(R+43,y+12,'時計・上がり・通過順',27,run_height-25)
 for h in hs:
  n=h['number'];f=h['frame'];x1=int(R-n*cw);x2=int(R-(n-1)*cw);cx=(x1+x2)/2
  if n%2==0:d.rectangle((x1,top,x2,end),fill=C([2,0,2,0]))
  cl=rc['frame_colors'][str(f)];d.rectangle((x1,top,x2,f1),fill=C(cl['bg']));hori(cx,top+3,f,46,True,C(cl['fg']));hori(cx,f1+3,n,46,True)
  vt(x1+45,f2+28,h['name'],53,identity_height-39,True)
  for j,(k,label) in enumerate([('sire','父'),('dam','母'),('damsire','母父')]):
   px=x2-25-j*42;hori(px,f2+4,label,21,True,teal)
   t=h['pedigree'].get(k) or '未確認'
   if re.search('[a-zA-Z]',t):
    ft=F(23);bb=d.textbbox((0,0),t,font=ft);tmp=Image.new('CMYK',(bb[2]+6,bb[3]+6),white);ImageDraw.Draw(tmp).text((2,0),t,font=ft,fill=ink);tmp=tmp.rotate(270,expand=True);im.paste(tmp,(int(px-tmp.width/2),f2+37))
   else:vt(px,f2+38,t,29,identity_height-46)
  hori(cx,iden+4,f"{h['sex']}{h['age']} {h['weight']:g}kg",30,True)
  hori(cx,iden+48,h['jockey'].split('（')[0],35,True)
  if marks:
   for j,order in enumerate([[8,11,5],[8,11,1],[5,8,11]]):
    mark='◎○▲'[order.index(n)] if n in order else '・';hori(cx,jockey+j*72+2,mark,55,True,red if mark=='◎' else ink)
  for k in range(runs):
   y=m_end+k*run_height; ps=h['past_runs']
   if k>=len(ps):vt(cx,y+15,'資料なし',32,run_height-30);continue
   a=ps[k];fin=a.get('finish');cl=rc['finish_colors'].get(str(fin),rc['finish_colors']['other'])
   if fin in [1,2,3]:d.rectangle((x1+6,y+72,x1+100,y+180),fill=C(cl['bg']),outline=C(cl['fg']),width=4 if fin==1 else 2)
   hori(cx,y+4,a['date'][5:].replace('-','/'),27,True);hori(cx,y+37,f"{a.get('distance','—')}m {a.get('going') or '—'}",27)
   nm=re.sub(r'[３４34]歳?上.*$','',a.get('race','')).replace('オープン重賞','').replace('オープン','')
   vt(x2-25,y+75,nm,28,run_height-187,True)
   vt(x2-63,y+75,a.get('venue','').replace('（2026再開後）',''),25,run_height-187)
   hori(x1+53,y+80,fin if fin is not None else '—',52,True,C(cl['fg']));hori(x1+53,y+139,'着',24,True,C(cl['fg']))
   hori(cx,y+run_height-107,a.get('time') or '—',31,True)
   ag=a.get('agari');hori(cx,y+run_height-73,'上 '+(f'{ag:.1f}' if ag is not None else '—'),27)
   hori(cx,y+run_height-39,'-'.join(map(str,a.get('positions') or [])) or '—',24)
  vline(x1,top,end,5 if n==15 or hs[n]['frame']!=f else 2)
 for y in [top,f1,f2,iden,jockey]+([jockey+72,jockey+144,m_end] if marks else [])+[m_end+i*run_height for i in range(runs+1)]:hline(y,width=5 if y in (top,iden,m_end,end) else 2)
 return end
def header(title,sub,style):
 d.rectangle((2950,42,RR,235),fill=teal);hori(3150,60,'PRISM',84,True,white);hori(3150,170,'競馬新聞',30,True,white)
 hori(1480,44,title,152 if style=='記事型' else 132,True,red);vt(2900,42,'十二月二十八日発行',27,195)
 vt(62,35,sub.replace('　／　','・'),22,225,True);hline(275,width=8)
def page(style):
 global im,d
 im=Image.new('CMYK',(W,H),white);d=ImageDraw.Draw(im);header('東京大賞典','前日予想・紙面構成見本　／　詳細馬柱は次面',style)
 end=card(290,rc['front_recent_runs'],590 if style=='馬柱重視型' else 480,520 if style=='馬柱重視型' else 428)
 y=end+35
 # bespoke vertical articles organised by story rather than internal rank
 article1='⑧アウトレンジに注目したい。前走のＪＢＣクラシックを制し、白山大賞典でも三着。大井二千メートルの帝王賞では二着に入った。今回の舞台での実績と近走の安定感は魅力だ。⑪ディクテオンは帝王賞三着とコリアカップ勝ち、⑤フォーエバーヤングは海外でも高い実績を残す。舞台への適性と相手関係を踏まえた一戦に注目する。'
 article2='私が注目するのは⑧アウトレンジ。ＪＢＣクラシック一着、白山大賞典三着と、近走の安定した走りが魅力です。大井での実績もあります。海外から戻る⑤フォーエバーヤングの状態や、⑪ディクテオンの末脚も気になります。'
 article3='⑪ディクテオンは大井の帝王賞で最後六百メートルを三六・七秒で走り三着。コリアカップも勝っている。終盤の伸びが今回の見どころだ。⑦セラフィックコールや③ホウオウルーレットにも目を向けたい。'
 article4='⑤フォーエバーヤングはサウジやドバイ、米国でも戦ってきた。大井での勝利実績もある。外国のレースと国内の時計は条件が異なるため、単純に比較はできない。舞台が変わっても能力を発揮できるかが焦点だ。'
 mid=y+int((H-120-y)*.57)
 extra=[
 ('大井での実績','宮坂直矩','⑧アウトレンジは大井二千メートルに出走した実績を評価。⑤フォーエバーヤングも二〇二四年に同条件で勝っている。海外から戻る馬を右回りだけで不利と判断しない。'),
 ('時計と仕上がり','佐伯恒一','十三頭の調教時計を確認。連闘の②と時計未公表の⑩は、情報不足を理由に評価を落とさない。当日の馬体重と状態も別途確認したい。'),
 ('前走の好走馬','編集部','⑧アウトレンジはＪＢＣクラシック一着。③ホウオウルーレット同二着、⑦セラフィックコール同三着。三頭は前走で直接顔を合わせている。近走欄でも比較できる。'),
 ('海外の脚色','高梨慧','⑤フォーエバーヤングは海外での最後の区間の速さがレースごとに異なる。サウジでの伸びと米国の近走を区別し、日本の最後六百メートルの時計とはそのまま比べない。')]
 if style=='馬柱重視型':
  # Four narrow columns in two tiers, all proportioned to text.
  rows=[[( '大井で力を発揮','本紙',article1),('近走の安定感','りお',article2),('末脚鋭いディクテオン','高梨慧',article3),('海外実績にも注目','堂前岳',article4)],extra]
  mid=y+(H-110-y)*55//100
  for j,row in enumerate(rows):
   yy=y if j==0 else mid+18;bb=mid if j==0 else H-110
   for k,(hd,by,body) in enumerate(row):
    xx2=RR-k*826;xx1=max(L,xx2-807)
    textarticle(xx1,xx2,yy,bb,hd,by,body,size=45 if j==0 else 38)
 else:
  # Main lead takes a broad upper block; shorter columns beneath it.
  mid=y+(H-110-y)*49//100
  textarticle(1770,RR,y,mid,'大井で力を発揮','本紙',article1,size=59)
  textarticle(880,1750,y,mid,'近走の安定感','りお',article2,size=46)
  textarticle(L,860,y,mid,'末脚鋭いディクテオン','高梨慧',article3,size=46)
  for k,(hd,by,body) in enumerate([('海外実績にも注目','堂前岳',article4),*extra[:3]]):
   xx2=RR-k*826;xx1=max(L,xx2-807);textarticle(xx1,xx2,mid+18,H-110,hd,by,body,size=43)
 hori(1700,H-78,'前日保存の公式出馬表・過去走から制作　　試作印は前日試算の上位３頭　　未取得は「—」',26)
 return im
def detail():
 global im,d
 im=Image.new('CMYK',(W,H),white);d=ImageDraw.Draw(im);header('東京大賞典','全頭詳細馬柱・５走前まで','馬柱重視型')
 card(290,rc['detail_recent_runs'],650,635)
 hori(1700,H-78,'過去走着順：１着赤　２着青　３着緑　　未取得は「—」　　前日時点の保存データ',30)
 return im
def _render_review(config,document,output_dir):
 # Only this explicit render path imports PIL or invokes the unchanged layout.
 global Image,ImageDraw,ImageFont,p,c,rc,pal,hs,cw,ink,white,red,teal,line
 from PIL import Image,ImageDraw,ImageFont
 p=output_dir;c=config;rc=c['racecard'];pal=c['color_space']['palette']
 hs=sorted(document['card']['horses'],key=lambda x:x['number']);cw=(R-L)/len(hs)
 ink=C(pal['black']);white=C(pal['white']);red=C(pal['red']);teal=C(pal['teal']);line=C(pal['rule'])
 a=page('馬柱重視型');b=page('記事型');q=detail();outputs=[]
 for name,pg in [('A_馬柱重視',a),('B_記事重視',b),('詳細馬柱',q)]:
  path=p/(name+'_preview.png')
  with path.open('xb') as target:pg.convert('RGB').resize((1020,1442)).save(target,format='PNG')
  outputs.append(str(path))
 path=p/'PRISM_紙面比較_CMYK.pdf'
 with path.open('x+b') as target:a.save(target,format='PDF',save_all=True,append_images=[b,q],resolution=290,quality=95)
 return [*outputs,str(path)]


def _decode_json(data):
 def unique(items):
  value={}
  for key,item in items:
   if key in value:raise ValueError('duplicate JSON key')
   value[key]=item
  return value
 def constant(_):raise ValueError('non-finite JSON number')
 return json.loads(data.decode('utf-8'),object_pairs_hook=unique,parse_constant=constant)


def _read_json(path):
 with path.open('rb') as stream:data=stream.read(MAX_JSON_BYTES+1)
 if len(data)>MAX_JSON_BYTES:raise ValueError('JSON input exceeds read limit')
 return _decode_json(data),hashlib.sha256(data).hexdigest()


def _read_input(args):
 if args.input_json:return (*_read_json(args.input_json),None)
 member=args.member
 if not member or PurePosixPath(member).is_absolute() or '..' in PurePosixPath(member).parts or '\\' in member:
  raise ValueError('an explicit safe ZIP member is required')
 with zipfile.ZipFile(args.input_zip) as archive:
  selected=[info for info in archive.infolist() if info.filename==member]
  if len(selected)!=1:raise ValueError('ZIP member must exist exactly once')
  info=selected[0]
  if info.is_dir() or info.flag_bits&1 or info.file_size>MAX_JSON_BYTES:
   raise ValueError('ZIP member is encrypted, a directory or exceeds read limit')
  with archive.open(info) as stream:data=stream.read(MAX_JSON_BYTES+1)
  if len(data)>MAX_JSON_BYTES:raise ValueError('ZIP member exceeds read limit')
 return _decode_json(data),hashlib.sha256(data).hexdigest(),member


def _validate(config,document):
 if not isinstance(config,dict) or config.get('schema_version')!='1.4':raise ValueError('unsupported comparison config')
 try:
  rc=config['racecard'];colors=config['color_space']
  if colors['model']!='CMYK' or type(rc['front_recent_runs']) is not int or type(rc['detail_recent_runs']) is not int or rc['front_recent_runs']!=1 or rc['detail_recent_runs']!=5:raise ValueError('unsupported comparison layout')
  palettes=[colors['palette'][key] for key in ['black','white','red','teal','rule']]
  palettes += [rc['frame_colors'][str(n)][key] for n in range(1,9) for key in ['bg','fg']]
  palettes += [rc['finish_colors'][str(n)][key] for n in [1,2,3,'other'] for key in ['bg','fg']]
  if any(not isinstance(a,list) or len(a)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=100 for v in a) for a in palettes):raise ValueError('invalid CMYK palette')
  horses=document['card']['horses']
  if not isinstance(horses,list) or len(horses)!=15:raise ValueError('this unchanged prototype requires exactly15 horses')
  if any(not isinstance(h,dict) or type(h.get('number')) is not int for h in horses) or {h['number'] for h in horses}!=set(range(1,16)):raise ValueError('horse numbers must be unique1 through15')
  for h in horses:
   if type(h.get('frame')) is not int or not 1<=h['frame']<=8:raise ValueError('invalid frame number')
   if any(not isinstance(h.get(key),str) or not h[key] for key in ['name','sex','jockey']):raise ValueError('missing comparison horse text')
   if type(h.get('age')) is not int or h['age']<=0 or type(h.get('weight')) not in (int,float) or not math.isfinite(h['weight']) or h['weight']<=0:raise ValueError('unsupported age or weight')
   if not isinstance(h.get('pedigree'),dict) or not isinstance(h.get('past_runs'),list) or any(not isinstance(row,dict) or not isinstance(row.get('date'),str) for row in h['past_runs']):raise ValueError('invalid pedigree or past runs')
 except (KeyError,TypeError) as error:raise ValueError('missing or invalid comparison input fields') from error


def _new_output_path(path):
 path=path.expanduser().absolute()
 if path.exists() or path.is_symlink():raise ValueError('output directory must not already exist')
 path=path.resolve(strict=False)
 if not path.parent.is_dir():raise ValueError('output parent directory must already exist')
 return path


def assess_render_startup(output_dir):
 # Fixed minimum from the existing20M reserve +2M publication-startup estimate.
 free=shutil.disk_usage(output_dir.parent).free
 return {'stage':'comparison_render_startup','free_bytes':free,'required_free_bytes':MIN_RENDER_FREE_BYTES,
         'admitted':free>=MIN_RENDER_FREE_BYTES,'estimate_only':True,'space_reserved':False,'success_guaranteed':False}


def main(argv=None):
 parser=argparse.ArgumentParser(description='Isolated comparison prototype; hardcoded marks/articles/date and unapplied layout rules remain. Not formal publication.')
 parser.add_argument('--config',required=True,type=Path)
 source=parser.add_mutually_exclusive_group(required=True)
 source.add_argument('--input-json',type=Path);source.add_argument('--input-zip',type=Path)
 parser.add_argument('--member',help='Required with --input-zip; no extraction is performed')
 parser.add_argument('--output-dir',required=True,type=Path,help='Explicit new directory under an existing parent; existing paths are refused')
 parser.add_argument('--validate-only',action='store_true',help='Read/validate inputs only; no PIL, capacity probe, mkdir or rendering')
 args=parser.parse_args(argv)
 if args.member and not args.input_zip:parser.error('--member requires --input-zip')
 try:
  output_dir=_new_output_path(args.output_dir)
  config,config_sha=_read_json(args.config);document,input_sha,member=_read_input(args);_validate(config,document)
  receipt={'prototype_base_HEAD':PROTOTYPE_BASE_HEAD,'entrypoint_SHA256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
           'input_validation_scope':'shape and palette only; no source identity or forecast binding certification','config_schema_version':config['schema_version'],'config_SHA256':config_sha,'input_SHA256':input_sha,
           'input_member':member,'output_dir':str(output_dir),'comparison_prototype_only':True,'formal_publication':False,
           'layout_marks_articles_and_date_unchanged':True,'canonical_integration':False,'observed_at_UTC':datetime.now(timezone.utc).isoformat()}
  if args.validate_only:receipt.update(status='VALIDATED_INPUT_ONLY',rendered=False)
  else:
   admission=assess_render_startup(output_dir);receipt['storage_admission']=admission
   if not admission['admitted']:
    receipt.update(status='DEFERRED_INSUFFICIENT_STORAGE',rendered=False);print(json.dumps(receipt,ensure_ascii=False));return 1
   output_dir.mkdir() # exclusive directory creation; a concurrent creation is refused
   receipt.update(status='RENDERED_COMPARISON_PROTOTYPE',rendered=True,outputs=_render_review(config,document,output_dir))
  print(json.dumps(receipt,ensure_ascii=False));return 0
 except (OSError,ValueError,KeyError,TypeError,zipfile.BadZipFile,ImportError) as error:
  parser.error(str(error))


if __name__=='__main__':
 sys.exit(main())
