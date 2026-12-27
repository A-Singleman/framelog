"""Time conflicts must stay visible in every customer document, even after a valid fix."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from io import BytesIO
from zipfile import ZipFile
import unittest

import chronology10
import outcomes
from publication import build, summary, issue_pages
from test_publication6 import manual
from test_publication8 import APP, plain, ladder, UP, BOTH
from workspace import fact_digest


def timed(*events, offsets, owner=101):
    """Move test acquisition relative to each test's own signature, never to now()."""
    i,d,images=ladder(*events,owner=owner)
    for idx,seconds in offsets.items():
        e=d['evidence'][idx]
        signed=datetime.fromisoformat(e['time'])
        capture=(signed+timedelta(seconds=seconds)).astimezone(timezone.utc).isoformat()
        e['captured_at']=e['android']['taken']=capture
        e['facts']=fact_digest(d,e)
    outcomes.apply(d)
    return i,d,images


class Publication10(unittest.TestCase):
    def check(self,record,status,flagged=(),*,imported=False):
        i,d,images=record
        snapshot=deepcopy(d)
        self.assertEqual(status,d['status'])
        for lang in ('en','zh'):
            def t(en,zh):return zh if lang=='zh' else en
            state={'Pending':t('Pending retest','待复测'),'Verified':t('Verified','已验证'),
                   'Reopened':t('Reopened','重开')}[status]
            heading=t('Evidence timing','证据时间异常')
            target=outcomes.resolve(d).target
            build_id=target['version'] if target else t('Not set','尚未指定')
            channels={'summary':summary(i,d,lang)}
            for brief in (True,False):
                pages=[]
                data=build([(i,d,lambda:images)],lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(data)) as z:
                    self.assertIsNone(z.testzip())
                    md=z.read('report.md').decode()
                    self.assertEqual(z.read('report.pdf').count(b'/Type /Page\n'),len(pages))
                    for idx in flagged:
                        e=d['evidence'][idx]
                        self.assertEqual(f"FL-{i:04}/evidence-{e['number']:02}.png" in z.namelist(),not brief)
                row,=[line for line in md.splitlines() if line.startswith('| [FL-')]
                self.assertTrue(plain(row).endswith(plain(f'| {state} | {build_id} | {issue_pages(pages)[i]} |')),row)
                overview=md.split('## '+t('Issue index','问题目录'))[0]
                for value in (overview,row):self.assertEqual(heading in value,bool(flagged))
                for idx in flagged:self.assertIn(f"E{d['evidence'][idx]['number']:02}",row)
                kind='brief' if brief else 'full'
                channels[kind+' MD']=md
                channels[kind+' preview']='\n'.join(c[3] for page in pages for c in page[1:] if c[0]=='label')
            for channel,text in channels.items():
                body=plain(text)
                self.assertIn(plain(state),body,channel)
                self.assertEqual(plain(heading) in body,bool(flagged),channel)
                if status!='Verified':self.assertNotRegex(body,'Verified|Fixconfirmed|已验证|已确认修复')
                if flagged and status=='Verified':
                    valid=outcomes.resolve(d).proof_target
                    self.assertFalse(chronology10.problem(valid))
                    self.assertIn(plain(t('Valid retest','有效复测')),body)
                    self.assertIn(f"E{valid['number']:02}",body)
                for idx in flagged:
                    e=d['evidence'][idx]
                    effect=(t('Not valid for closure','不作结案依据') if e['conclusion']=='fixed'
                            else t('Observation retained','保留实测结果'))
                    message=chronology10.warning(e,lang)
                    self.assertEqual(body.count(plain(message)),1,(channel,message))
                    timestamp = e.get('imported_at') if imported else (e.get('captured_at') or e.get('imported_at'))
                    for term in (effect,e['time'],e['reviewer'],e['version'],timestamp):
                        self.assertIn(plain(term),body,(channel,term))
                    self.assertNotIn(e['uid'],text)
                    if imported:
                        self.assertIn(plain(t('Imported after signing','导入晚于签署')),body)
                        self.assertNotIn(plain(t('Captured after signing','采集晚于签署')),body)
                self.assertNotRegex(text,'HIDDEN|PRIVATE-TEST-DEVICE|closure_history')
                if lang=='en':self.assertNotRegex(text,'[一-鿿]')
        self.assertEqual(d,snapshot)

    def test_first_future_pass_retained_but_never_closes_issue(self):
        record=timed(UP,offsets={1:1})
        self.check(record,'Pending',[1])
        self.assertNotIn('Still failing',summary(*record[:2]))

    def test_own_signature_precedes_capture_but_later_signature_does_not(self):
        record=timed(UP,(45,'landscape','persists'),BOTH,UP,offsets={3:30})
        bad=record[1]['evidence'][3]
        self.assertLess(datetime.fromisoformat(bad['captured_at']),
                        datetime.fromisoformat(record[1]['evidence'][4]['time']))
        self.check(record,'Reopened',[3])
        self.assertIn('Still failing',summary(*record[:2]))

    def test_valid_pass_stays_valid_when_another_round_has_a_time_conflict(self):
        self.check(timed(UP,UP,offsets={2:1}),'Verified',[2])

    def test_pinned_anomaly_names_the_valid_retest_instead(self):
        i,d,images=timed(UP,UP,offsets={2:1})
        ids=[e['uid'] for e in outcomes.rounds(d)]
        pinned=outcomes.propose(d,ids[-1],ids,'Review build 45','Lead')
        self.check((i,pinned,images),'Verified',[2])
        for lang,label in [('en','Valid retest'),('zh','有效复测')]:
            row,=[s for s in summary(i,pinned,lang).splitlines() if s.startswith(label)]
            self.assertIn('E06',row)
            self.assertNotIn('E11',row)

    def test_valid_replacement_does_not_remove_original_warnings(self):
        self.check(timed(UP,UP,UP,offsets={1:15,2:10,3:0}),'Verified',[1,2])

    def test_equal_instants_with_different_offsets_need_no_warning(self):
        self.check(timed(UP,offsets={1:0}),'Verified')

    def test_failure_is_retained_with_a_timestamp_warning(self):
        record=timed((45,'portrait','persists'),offsets={1:30})
        self.check(record,'Reopened',[1])
        self.assertIn('Still failing',summary(*record[:2]))
        self.assertNotIn('Not valid for closure',summary(*record[:2]))

    def test_import_is_not_claimed_as_a_capture(self):
        d,images=manual(old_version='2.5')
        e=d['evidence'][-1]
        e['imported_at']=(datetime.fromisoformat(e['time'])+timedelta(seconds=1)).isoformat()
        e['facts']=fact_digest(d,e)
        outcomes.apply(d)
        self.check((12,d,images),'Reopened',[3],imported=True)

    def test_missing_timezone_preserves_the_signed_text_and_flags_it(self):
        d,images=manual(old_version='2.5')
        e=d['evidence'][-1]
        e['imported_at']=datetime.fromisoformat(e['imported_at']).replace(tzinfo=None).isoformat()
        e['facts']=fact_digest(d,e)
        outcomes.apply(d)
        self.assertEqual(chronology10.problem(e),'invalid')
        self.check((12,d,images),'Reopened',[3])


if __name__=='__main__':
    unittest.main(verbosity=2)
