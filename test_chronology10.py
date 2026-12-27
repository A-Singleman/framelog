"""Own-signature chronology. No system clock adjustment, no live devices."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from itertools import permutations,product
from unittest import TestCase

from chronology10 import instant,problem,warning
from closure9 import active,lost_hold
from outcomes import _replaces,resolve,decision,apply,propose,revert_scope,rounds
from test_targets8 import _make,_add
from test_closure9 import held,sign
from workspace import fact_digest,can_verify

P='portrait'
L='landscape'


def bad_time(d,e):
    # The timestamp is relative to the same evidence's signature, even
    # when another round was signed a minute later.
    e['captured_at']=(instant(e['time'])+timedelta(milliseconds=1)).isoformat()
    e['android']['taken']=e['captured_at']
    e['facts']=fact_digest(d,e)


class SignatureClock(TestCase):
    def test_equal_offsets_and_one_millisecond_either_side(self):
        for hours,ms in product([-11,-7,0,5.5,8,14],[-1,0,1]):
            e=rounds(_make([(45,P)]))[0]
            ts=instant(e['time'])+timedelta(milliseconds=ms)
            e['captured_at']=ts.astimezone(timezone(timedelta(hours=hours))).isoformat()
            self.assertEqual(problem(e),'future' if ms>0 else '')
            self.assertEqual(bool(warning(e,'zh')),ms>0)

    def test_malformed_either_side_fails_closed(self):
        for field,value in product(['captured_at','time'],['','bad',None,False,'2025-12-02T12:00:00','0001-01-01T00:00:00+14:00']):
            d=_make([(45,P)])
            e=rounds(d)[0]
            e[field]=value
            e['facts']=fact_digest(d,e)
            self.assertEqual(problem(e),'invalid')
            self.assertFalse(can_verify(d))
            self.assertEqual(decision(d).status,'Pending')

    def test_evidence_has_own_deadline_even_after_next_signature(self):
        d=_make([(43,L,'persists'),(45,L),(45,P)])
        a,b,c=rounds(d)
        bad_time(d,b)
        self.assertLess(instant(b['captured_at']),instant(c['time']))
        original=deepcopy(d)
        self.assertFalse(_replaces(d,b,a))
        self.assertEqual(resolve(d).open,(a,))
        self.assertEqual(resolve(d).status,'Reopened')
        self.assertFalse(can_verify(d))
        self.assertEqual(d,original)
        _add(d,45,L,minute=18)
        self.assertTrue(can_verify(d))
        self.assertEqual(problem(b),'future')

    def test_automatic_pin_revert_and_all_permutations(self):
        for initial,order,version in product((P,L),permutations((0,1,2)),(45,46)):
            other=L if initial==P else P
            seq=[(43,other,'persists'),(version,other),(version,initial)]
            d=_make([seq[j] for j in order],initial)
            entries=rounds(d)
            bad_time(d,entries[order.index(1)])
            apply(d)
            for pin in entries:
                pinned=propose(d,pin['uid'],[e['uid'] for e in entries],'All observations','Lead')
                for row in (d,pinned,revert_scope(pinned,'Return to release line','Lead')):
                    self.assertEqual(resolve(row).status,'Reopened')
                    self.assertFalse(can_verify(row))
                    self.assertEqual(resolve(row).open[0]['conclusion'],'persists')

    def test_invalid_first_has_no_manual_scope_shortcut(self):
        d=_make([(45,P)])
        e=rounds(d)[0]
        bad_time(d,e)
        self.assertEqual(apply(d).gap,'clock')
        self.assertFalse(can_verify(d))
        with self.assertRaises(ValueError):
            propose(d,e['uid'],[e['uid']],'Initial exception','Lead',override_initial=True)
        pinned=propose(d,e['uid'],[e['uid']],'Test this build','Lead')
        self.assertFalse(can_verify(pinned))
        valid=_add(pinned,45,P,minute=17)
        self.assertTrue(can_verify(pinned))
        self.assertEqual(resolve(pinned).proof_target['uid'],valid['uid'])

    def test_future_pass_neither_steals_target_nor_erases_valid_proof(self):
        for intent,version in product(('history','current'),(45,46)):
            d=_make([(45,P)])
            first=rounds(d)[0]
            second=_add(d,version,P,minute=17,intent=intent)
            bad_time(d,second)
            self.assertEqual(apply(d).status,'Verified')
            self.assertIs(resolve(d).target,first)
            self.assertEqual(instant(first['captured_at']),datetime(2026,12,23,2,15,tzinfo=timezone.utc))

    def test_bad_failure_is_retained(self):
        d=_make([(43,P,'persists'),(45,P)])
        failed,passed=rounds(d)
        bad_time(d,failed)
        self.assertFalse(_replaces(d,passed,failed))
        self.assertEqual(apply(d).status,'Reopened')
        self.assertEqual(resolve(d).open,(failed,))

    def test_manual_hold_uses_only_eligible_predecessors(self):
        for state in ('Pending','Reopened'):
            d=held(state)
            e=rounds(d)[0]
            future=(instant(e['time'])+timedelta(hours=3)).isoformat()
            kept=sign(d,captured_at=future)
            self.assertEqual(kept['status'],state)
            self.assertEqual(active(kept)['status'],state)
            fresh=sign(kept,minute=19)
            self.assertEqual(fresh['status'],'Verified')
            self.assertIsNone(active(fresh))
            self.assertIsNone(lost_hold(fresh))

    def test_reconstruct_mistaken_release_even_if_later_failure_hides_it(self):
        d=held('Reopened')
        e=_add(d,45,L,'persists',minute=16)
        bad=_add(d,45,L,minute=17)
        bad_time(d,bad)
        trigger=_add(d,45,P,minute=18)
        d['closure_history'].append(dict(kind='release',time=trigger['time'],evidence=trigger['uid'],status='Verified'))
        _add(d,47,P,'persists',minute=19)
        saved=deepcopy(d)
        restored=lost_hold(d)
        self.assertEqual(restored['anomalies'],[bad['uid']])
        self.assertEqual(restored['status'],'Reopened')
        self.assertEqual(saved,d)
        _add(d,47,P,minute=20)
        _add(d,47,L,minute=21)
        self.assertIsNone(lost_hold(d))
        self.assertEqual(e['conclusion'],'persists')

    def test_import_and_capture_are_distinct_clocks(self):
        signed='2026-12-23T12:00:00+08:00'
        e=dict(kind='retest',number=4,uid='e4',source='Import',time=signed,conclusion='fixed',
               imported_at='2026-12-23T04:01:00Z')
        self.assertEqual(problem(e),'future')
        self.assertIn('Imported after signing',warning(e,'en'))
        self.assertNotIn('Captured',warning(e,'en'))
        e['captured_at']='2026-12-23T03:58:00Z'
        self.assertEqual(problem(e),'future')
        self.assertIn('导入晚于签署',warning(e,'zh'))
        e['imported_at']='2026-12-23T03:59:00Z'
        self.assertEqual(problem(e),'')

    def test_legacy_recording_requires_proof_for_every_offset(self):
        e=dict(source='Window',batch_uid='series',kind='retest',uid='x',
               time='2026-12-23T12:00:00+08:00',conclusion='fixed')
        for stamp,expected in [('2026-12-21T12:11:00',''),('2026-12-22T04:00:00',''),
                               ('2026-12-22T04:00:01','invalid'),('2026-12-23T04:00:00','invalid'),
                               ('2026-12-24T04:00:00','future'),('2026-12-21','invalid')]:
            self.assertEqual(problem(dict(e,captured_at=stamp)),expected)
        for extra in [dict(android={'build':'45'}),dict(source='Import'),
                      dict(source='Clipboard'),dict(batch_uid=''),dict(time='2026-12-24T00:00:00')]:
            self.assertEqual(problem(dict(e,captured_at='2026-12-21T12:11:00',**extra)),'invalid')

    def test_unspecified_zone_never_proves_order_against_a_separate_failure(self):
        from test_audit import issue,subsequent
        a=subsequent(version='1.2',verdict='persists')
        b=subsequent(version='1.2',verdict='fixed')
        a['captured_at']='2026-12-21T11:59:00Z'
        b.update(batch_uid='series',captured_at='2026-12-21T12:00:00')
        self.assertEqual(problem(b),'')
        self.assertFalse(_replaces(issue(),b,a))
