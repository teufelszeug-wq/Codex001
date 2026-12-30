"""Evidence-linked editorial notes, not fabricated independent AI dialogue."""
from .core import ROSTER

def prepare(report):
    fs={f['id']:f for f in report['forecasts']}; a=report['analysis']
    def position(key):
        f=fs[key]; top=f.get('ranking',f.get('picks',[]))[:3]
        return {'speaker':ROSTER[key],'status':f['status'],'selection':top,'reason':f.get('reason',''),'missing':f.get('missing',[])}
    return {'mode':'STRUCTURED_EDITORIAL_BRIEF','moderator':'篠宮律','reporter':'りお',
            'note':'実行済み計算結果を議題別に整理した資料。独立LLMの発言や実座談会ではない。',
            'topics':[
                {'title':'全頭・能力比較','positions':[position('ability'),position('editor')],'question':'近走指数の優位が今回の距離でも成立するか。'},
                {'title':'コース・展開・距離','positions':[position('course')],'question':'同競馬場実績と長距離適性を区別できるか。'},
                {'title':'状態・映像・末脚','positions':[position('condition'),position('agari')],'question':'映像・調教・区間ラップの不足はどの程度か。','history_horses':a['history_horses']},
                {'title':'本命比較・反証','positions':[position('nvalue'),position('rio'),position('editor')],'question':'指数の依存性と未取得情報を考慮した反証は何か。'},
                {'title':'占術別枠・結論','positions':[position('arcana'),position('editor')],'question':'占術は能力評価から分離し、買い目は確率校正まで保留。'}]}
