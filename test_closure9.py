"""Independent expected outcomes for retention, closure and legacy warnings."""
from copy import deepcopy
from itertools import product
from unittest import TestCase

from closure9 import active,commit,needs_review,audit_text
from outcomes import decision,resolve,propose,revert_scope,rounds
from test_targets8 import _make,_add
from workspace import fact_digest,can_verify


def save(old,d):
    commit(old,d,rounds(d)[len(rounds(old)):],decision(d))
    return d


def held(status,lock=False):
    d=_make([(45,'portrait')])
    uid=rounds(d)[0]['uid']
    if lock:d=save(d,propose(d,uid,[uid],'Deliver build 45','Test lead'))
    return save(d,dict(d,status=status))


def sign(old,version=45,direction='portrait',minute=16,intent='current',verdict='fixed',**fields):
    d=deepcopy(old)
    e=_add(d,version,direction,verdict,intent=intent,minute=minute)
    if fields:
        e.update(fields)
        e['facts']=fact_digest(d,e)
    return save(old,d)


class Closure(TestCase):
    def test_target_orientation_time_intent_and_status_matrix(self):
        for state,lock,version,angle,minute,intent in product(
                ['Pending','Reopened'],[False,True],[41,45,46],
                ['portrait','landscape'],[1,12,15,16],['current','history']):
            with self.subTest(case=(state,lock,version,angle,minute,intent)):
                row=held(state,lock)
                d=sign(row,version,angle,minute,intent)
                expected=(minute>15 and intent=='current' and angle=='portrait'
                          and (version==45 or (not lock and version==46)))
                self.assertEqual(d['status'],'Verified' if expected else state)
                self.assertEqual(resolve(d).status,d['status'])
                self.assertEqual(d['closure_history'][-1]['kind'],'release' if expected else 'kept')
                self.assertEqual(d['closure_history'][-1]['evidence'],rounds(d)[-1]['uid'])
                self.assertEqual(rounds(row),rounds(d)[:1])
                self.assertFalse(needs_review(d))

    def test_invalid_timestamp_or_file_import_does_not_prove_freshness(self):
        for ts in [None,'','not a date','2026-12-23T10:16','2026-12-23T02:15:00Z',
                   '2026-12-23T03:03:00Z','2050-07-01T00:00:00+08:00']:
            with self.subTest(ts=ts):
                d=sign(held('Reopened'),captured_at=ts,imported_at='2026-12-23T10:17:00+08:00')
                self.assertEqual(d['status'],'Reopened')
                self.assertIsNotNone(active(d))

    def test_different_control_and_preexisting_sources_remain_held(self):
        a=held('Pending')
        h=active(a)
        for opts in [dict(conditions='portrait role=other'),dict(adopted_from=h['seen'][0])]:
            self.assertEqual(sign(a,**opts)['status'],'Pending')
        h['batches'].append('preexisting')
        self.assertEqual(sign(a,batch_uid='preexisting')['status'],'Pending')

    def test_approval_is_explicit_and_evidence_remains_intact(self):
        old=sign(held('Pending'),version=41)
        self.assertTrue(can_verify(old))
        self.assertEqual(resolve(old).status,'Pending')
        hidden=save(old,dict(deepcopy(old),title='Unrelated edit'))
        self.assertEqual(old['closure_history'],hidden['closure_history'])
        d=save(hidden,dict(deepcopy(hidden),status='Verified'))
        self.assertEqual([h['kind'] for h in d['closure_history']],['hold','kept','confirm'])
        self.assertEqual(d['evidence'],old['evidence'])
        self.assertIsNone(active(d))
        self.assertFalse(needs_review(d))
        self.assertIn('E02',audit_text(d))
        with self.assertRaises(ValueError):save(d,dict(d,closure_history=[]))

    def test_unrelated_rounds_are_not_retroactively_approved_when_unpinned(self):
        old=sign(held('Pending',True),46)
        d=save(old,revert_scope(old,'Check current build','QA'))
        self.assertEqual(resolve(d).target['android']['build'],'46')
        self.assertEqual(d['status'],'Pending')
        self.assertEqual(sign(d,46,minute=17)['status'],'Verified')

    def test_failure_overrides_pending_and_only_relevant_pass_closes_it(self):
        old=sign(held('Pending'),verdict='persists')
        self.assertFalse(can_verify(old))
        self.assertEqual(resolve(old).status,'Reopened')
        row=sign(old,41,minute=17,intent='history')
        self.assertEqual(resolve(row).status,'Reopened')
        self.assertEqual(sign(row,minute=18)['status'],'Verified')

    def test_review_uid_survives_unrelated_edits_and_tracks_first_suspicious_round(self):
        d=_make([(45,'portrait'),(41,'portrait')])
        self.assertTrue(needs_review(d))
        uid=rounds(d)[-1]['uid']
        r=sign(d,41,intent='history')
        self.assertTrue(needs_review(r))
        self.assertEqual(r['closure_review_uid'],uid)
        self.assertIn('E03',audit_text(r))
        self.assertFalse(needs_review(sign(r)))
        newrow=sign(_make([(45,'portrait')]),41)
        self.assertFalse(needs_review(newrow))

    def test_second_hold_resets_evidence_boundary(self):
        row=sign(held('Pending'))
        self.assertEqual(row['status'],'Verified')
        again=save(row,dict(deepcopy(row),status='Reopened'))
        self.assertEqual(sign(again,minute=16)['status'],'Reopened')
        self.assertEqual(sign(again,minute=17)['status'],'Verified')
