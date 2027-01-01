"""Synthetic unit fixtures only; real official snapshot is verified separately."""
import json,tempfile,unittest
from pathlib import Path
from datetime import date,timedelta,datetime
from settle_virtual_v070 import sha,aggregate
from period_editorial_v070 import report,hit_stats,streaks,JST

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.addCleanup(self.tmp.cleanup)
    def day(self,d,*,state='WIN',partial=False,expected=1,person='本紙'):
        y=d.replace('-','');rid=y+'-NAR-X-01';h='a'*64
        t=dict(ticket_id=sha((d+person).encode()),submission_id='b'*64,person=person,bet_type='単勝',combination=[1],points=1,virtual_yen=100,status=state,yen_per_100={'WIN':200,'LOSE':0,'REFUND':100,'SPECIAL_PAYOUT':70}.get(state),race_id=rid)
        t['returned_yen']=t['yen_per_100']
        a=aggregate([t],100);s=dict(schema='PRISM_EDITION_VIRTUAL_SETTLEMENT_v070',classification='VIRTUAL_ONLY_NOT_REAL_WAGERS',edition_date=d,as_of=d+'T22:00:00+09:00',publication_reference='synthetic test only',normal_races=1,normal_points=1,normal=a,ordinary_status_counts={'SETTLED_VIRTUAL_ONLY':1},source_bindings=[dict(race_id=rid,sha256={'forecast':h})],status='PENDING_OR_PARTIAL' if partial else 'SETTLED',actual_purchase=False,new_tickets=0)
        sp=self.p/(d+'-summary.json');sp.write_text(json.dumps(s));sh=sha(sp.read_bytes())
        r=dict(race_id=rid,person=person,run_id='x',role='EDITOR',venue='X',surface='dirt',distance=1400,pick_number=1,actual_finish=1,state='EVALUATED_REFERENCE',forecast_sha256=h,result_hash='b'*64)
        q=dict(schema='PRISM_FEEDBACK_V070',classification='READ_ONLY_REFERENCE_EVALUATION_NO_RETRAINING',edition_date=d,source_edition_summary_sha256=sh,as_of=s['as_of'],normal=a,reference_rows=[r],ordinary_ticket_rows=[t],model_updated=False,new_tickets=0)
        fp=self.p/(d+'-feedback.json');fp.write_text(json.dumps(q))
        return dict(date=d,feedback=fp.name,feedback_sha256=sha(fp.read_bytes()),summary=sp.name,summary_sha256=sh,expected_flat_races=expected,fact_only_races=0)
    def spec(self,editions,start='2027-01-04',asof='2027-01-18T00:01:00+09:00'):
        return dict(schema='PRISM_PERIOD_REPORT_INPUT_v1',scope_start=start,as_of=asof,editions=editions)
    def test_partial_coverage(self):
        x=report(self.spec([self.day('2027-01-04')]),self.p)
        self.assertEqual(x['weeks'][0]['status'],'PARTIAL');self.assertEqual(len(x['weeks'][0]['missing_dates']),6)
        self.assertEqual(x['weeks'][0]['ordinary_hits']['ticket_hit_pct'],100)
        self.assertIsNone(x['streaks']['本紙']['complete_week_streak'])
    def test_two_complete_weeks(self):
        a=date(2027,1,4)
        x=report(self.spec([self.day((a+timedelta(days=i)).isoformat()) for i in range(14)]),self.p)
        self.assertEqual([w['status'] for w in x['weeks']],['COMPLETE','COMPLETE','PARTIAL'])
        self.assertEqual(x['streaks']['本紙']['complete_week_streak'],2)
        self.assertEqual(x['weeks'][0]['ordinary']['invested_yen'],700)
    def test_gap_breaks_streak(self):
        a=date(2027,1,4)
        x=report(self.spec([self.day((a+timedelta(days=i)).isoformat()) for i in range(21) if i!=10],asof='2027-01-25T00:01:00+09:00'),self.p)
        self.assertEqual([w['status'] for w in x['weeks']],['COMPLETE','PARTIAL','COMPLETE','PARTIAL'])
        self.assertEqual(x['streaks']['本紙']['complete_week_streak'],1)
    def test_refund_special_excluded(self):
        r=report(self.spec([self.day('2027-01-04',state='REFUND'),self.day('2027-01-05',state='SPECIAL_PAYOUT')]),self.p)['weeks'][0]
        self.assertEqual(r['ordinary']['returned_yen'],170)
        self.assertIsNone(r['ordinary_hits']['ticket_hit_pct']);self.assertEqual(r['ordinary_hits']['refunded'],1)
        self.assertEqual(r['ordinary_hits']['special'],1)
    def test_pending_and_incomplete_races(self):
        r=report(self.spec([self.day('2027-01-04',state='PENDING_RESULT',partial=True),self.day('2027-01-05',expected=2)]),self.p)['weeks'][0]
        self.assertIsNone(r['ordinary']['roi_percent']);self.assertEqual(r['unsettled_dates'],['2027-01-04','2027-01-05'])
        self.assertEqual(r['expected_flat_races'],3);self.assertEqual(r['published_races'],2)
    def test_source_tamper_duplicate_future(self):
        e=self.day('2027-01-04')
        with self.assertRaisesRegex(ValueError,'duplicate edition'):report(self.spec([e,e]),self.p)
        with self.assertRaisesRegex(ValueError,'not observable'):report(self.spec([e],asof='2027-01-04T12:00:00+09:00'),self.p)
        (self.p/e['feedback']).write_text('{}')
        with self.assertRaisesRegex(ValueError,'pinned SHA'):report(self.spec([e]),self.p)
    def test_inception_partial_and_month(self):
        e=self.day('2027-01-01')
        x=report(self.spec([e],start='2027-01-01',asof='2027-01-01T23:00:00+09:00'),self.p)
        self.assertEqual(x['weeks'][0]['not_in_scope'],['2026-12-28','2026-12-29','2026-12-30','2026-12-31'])
        self.assertEqual(len(x['months'][0]['future_dates']),30)
        self.assertEqual(x['months'][0]['status'],'PARTIAL')

if __name__=='__main__':unittest.main()
