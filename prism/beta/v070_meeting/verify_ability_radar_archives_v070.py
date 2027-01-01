"""Read-only regression of frozen numbered flat race archives."""
import argparse, json
from pathlib import Path
from collections import Counter
from ability_radar_v070 import check_frozen,build,sha
def verify(root):
    races=[]; totals=Counter(); exclusions=Counter()
    for p in sorted(Path(root).glob('*/frozen/card.json')):
        s=p.with_name('snapshot.json')
        cb,sb=p.read_bytes(),s.read_bytes()
        card,_=check_frozen(cb,sb)
        report=build(card)
        assert cb==p.read_bytes() and sb==s.read_bytes()
        totals.update(report['coverage']);exclusions.update(report['excluded'])
        races.append(dict(race_id=card['race_id'], card_sha256=sha(cb),snapshot_sha256=sha(sb),horse_count=len(report['rows']),coverage=report['coverage']))
    if not races:raise ValueError('no archive')
    if len({r['race_id'] for r in races})!=len(races):raise ValueError('duplicate race')
    return dict(race_count=len(races),horse_count=sum(r['horse_count'] for r in races),coverage=dict(totals),excluded=dict(exclusions),races=races,classification='READ_ONLY_COVERAGE_NOT_FORECAST')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');p.add_argument('output')
    a=p.parse_args();r=verify(a.root)
    with open(a.output,'x') as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print({k:v for k,v in r.items() if k!='races'})
