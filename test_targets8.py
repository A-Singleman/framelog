"""Cross-version coverage invariants for the initial defect and later failures.
Synthetic signed rows only. Real persistence and report checks are in qa/audit8.
"""
from copy import deepcopy
from itertools import permutations
import unittest

from test_audit import issue,subsequent
from workspace import fact_digest,can_verify
from outcomes import apply,decision,resolve,rounds,propose,revert_scope


def _frame(row,entry,version,position,minute):
    width,height=(360,640) if position=='portrait' else (640,360)
    instant=f'2026-12-23T10:{minute:02}:00+08:00'
    label=f'1.0 ({version})'
    entry.update(version=label,source='Android ADB',orientation=position,
                 captured_at=instant,environment=f'Lab A Android 14 {width}x{height}',
                 android=dict(device='synthetic-device',package='com.example.demo',
                              width=width,height=height,build=str(version),version_name='1.0',
                              version=label,kind='emulator',model='Lab A',android='14',
                              issue=5,primary=row['evidence'][0]['uid'],taken=instant))


def _add(row,version,position,verdict='fixed',mode='',intent='current',minute=None):
    count=len(row['evidence'])
    entry=subsequent(verdict=verdict)
    _frame(row,entry,version,position,version-30 if minute is None else minute)
    entry.update(number=count+1,intent=intent,time=f'2026-12-23T11:{count:02}:00+08:00',
                 conditions=position+(' '+mode if mode else ''),steps=f'Select row 0042. Export in {position}.')
    entry['facts']=fact_digest(row,entry)
    row['evidence'].append(entry)
    apply(row,signing=True)
    return entry


def _make(events,initial='portrait'):
    row=issue('Cross-version laboratory')
    row.update(version='1.0 (42)',revision=2,conditions=initial,
               steps=f'Select row 0042. Export in {initial}.')
    _frame(row,row['evidence'][0],42,initial,2)
    first=row['evidence'][0]
    first.update(time=first['captured_at'],number=1)
    row['environment']=first['environment']
    for args in events:_add(row,*args)
    return row


class TargetCoverage(unittest.TestCase):
    def consistent(self,d,status):
        initial=deepcopy(d)
        ids=[e['uid'] for e in rounds(d)]
        uid=resolve(d).target['uid']
        pinned=propose(d,uid,ids,'Keep exact build and all rounds','Lead')
        restored=revert_scope(pinned,'Use automatic selection again','Lead')
        self.assertEqual(d,initial)
        for row in (d,pinned,restored):
            outcome=resolve(row)
            self.assertEqual(outcome.target['uid'],uid)
            self.assertEqual(row['evidence'],initial['evidence'])
            self.assertEqual(row['status'],status)
            self.assertEqual(decision(row).status,status)
            self.assertEqual(outcome.status,status)
            self.assertEqual(can_verify(row),status=='Verified')
            self.assertEqual(outcome.open,resolve(d).open)
            self.assertEqual(outcome.uncovered,resolve(d).uncovered)
        return resolve(d)

    def test_same_target_same_result_for_all_signing_orders_and_both_rotations(self):
        for initial,other in [('portrait','landscape'),('landscape','portrait')]:
            events=[(43,other,'persists'),(44,other),(45,initial)]
            for order in permutations(events):
                with self.subTest(order=order):
                    d=_make(order,initial)
                    outcome=self.consistent(d,'Pending')
                    self.assertFalse(outcome.open)
                    (failed,last),=outcome.uncovered
                    self.assertEqual((failed['version'],last['version']),('1.0 (43)','1.0 (44)'))
                    self.assertEqual(failed['orientation'],other)
                    self.assertEqual(outcome.target['version'],'1.0 (45)')

    def test_previous_build_full_coverage_does_not_carry_to_next_release(self):
        d=_make([(43,'landscape','persists'),(44,'landscape'),(44,'portrait')])
        self.consistent(d,'Verified')
        _add(d,45,'portrait')
        self.consistent(d,'Pending')
        _add(d,45,'landscape')
        self.consistent(d,'Verified')
        _add(d,46,'landscape')
        self.consistent(d,'Pending')
        _add(d,46,'portrait')
        self.consistent(d,'Verified')

    def test_single_direction_does_not_gain_a_requirement_from_an_extra_pass(self):
        self.consistent(_make([(45,'portrait')]),'Verified')
        self.consistent(_make([(43,'landscape'),(45,'portrait')]),'Verified')

    def test_two_conditions_in_one_direction_need_independent_proof(self):
        for first,second in [('role=guest','role=member'),('Offline','Online')]:
            d=_make([(43,'portrait','persists',first),(44,'portrait','fixed',first),
                     (45,'portrait','fixed',second)])
            outcome=self.consistent(d,'Pending')
            self.assertEqual(len(outcome.uncovered),1)
            _add(d,45,'portrait','fixed',first)
            self.consistent(d,'Verified')

    def test_partial_resolution_and_active_regression_are_distinct(self):
        d=_make([(43,'landscape','persists'),(45,'portrait')])
        self.assertTrue(self.consistent(d,'Reopened').open)
        _add(d,44,'landscape')
        self.assertTrue(self.consistent(d,'Pending').uncovered)
        _add(d,45,'landscape','persists',minute=16)
        self.assertTrue(self.consistent(d,'Reopened').open)
        _add(d,45,'landscape',minute=17)
        self.consistent(d,'Verified')

    def test_history_cannot_supply_current_or_intermediate_pass(self):
        d=_make([(43,'landscape','persists'),(45,'portrait')])
        _add(d,44,'landscape','fixed','','history')
        self.consistent(d,'Reopened')
        _add(d,44,'landscape')
        _add(d,45,'landscape','fixed','','history')
        self.consistent(d,'Pending')
        _add(d,45,'landscape')
        self.consistent(d,'Verified')

    def test_last_pass_uses_build_not_append_position(self):
        d=_make([(43,'landscape','persists'),(45,'landscape'),(46,'portrait'),(44,'landscape')])
        (_,last),=self.consistent(d,'Pending').uncovered
        self.assertEqual(last['version'],'1.0 (45)')

    def test_exclusion_reinstatement_and_pinned_target_against_later_build(self):
        d=_make([(43,'landscape','persists'),(44,'landscape'),(45,'portrait')])
        a,b,c=[e['uid'] for e in rounds(d)]
        limited=propose(d,c,[b,c],'Customer requests portrait only','Reviewer A')
        self.assertTrue(can_verify(limited))
        self.assertEqual(limited['scope_history'][-1]['excluded'],[a])
        pinned=propose(limited,c,[a,b,c],'Restore the failed condition','Reviewer B')
        self.assertEqual(pinned['status'],'Pending')
        _add(pinned,46,'portrait')
        _add(pinned,46,'landscape')
        self.assertEqual(resolve(pinned).target['uid'],c)
        self.assertNotEqual(resolve(pinned).status,'Verified')
        restored=revert_scope(pinned,'Check latest release','Reviewer C')
        self.assertEqual(restored['status'],'Verified')
        self.assertEqual(restored['evidence'],pinned['evidence'])

    def test_removing_intermediate_pass_cannot_leave_a_verified_result(self):
        d=_make([(43,'landscape','persists'),(44,'landscape'),(45,'portrait')])
        a,b,c=[e['uid'] for e in rounds(d)]
        missing=propose(d,c,[a,c],'Discard incorrect 44 evidence','Reviewer')
        self.assertEqual(missing['status'],'Reopened')
        self.assertEqual(resolve(missing).open[0]['uid'],a)
        restored=revert_scope(missing,'Include the old pass again','Reviewer')
        self.assertEqual(restored['status'],'Pending')

    def test_pin_and_restore_must_not_cancel_a_manual_hold(self):
        d=_make([(45,'portrait')])
        self.assertEqual(d['status'],'Verified')
        d['status']='Pending'
        self.assertTrue(can_verify(d))
        uid=resolve(d).target['uid']
        pinned=propose(d,uid,[uid],'Freeze the target while investigating','Lead')
        restored=revert_scope(pinned,'Return to automatic target selection','Lead')
        for row in (pinned,restored):
            self.assertEqual(row['status'],'Pending')
            self.assertEqual(row['scope_history'][-1]['result_status'],'Pending')
            self.assertEqual(resolve(row).status,'Pending')
            self.assertEqual(row['evidence'],d['evidence'])
        restored['status']='Verified'
        self.assertEqual(propose(restored,uid,[uid],'Freeze after review','Lead')['status'],'Verified')

    def test_manual_hold_survives_visiting_a_conflict_and_returning(self):
        d=_make([(43,'landscape','persists'),(44,'landscape'),(45,'portrait'),(45,'landscape')])
        self.assertEqual(d['status'],'Verified')
        d['status']='Pending'
        ids=[e['uid'] for e in rounds(d)]
        failure=propose(d,ids[0],ids,'Inspect the original landscape failure','Lead')
        self.assertEqual(failure['status'],'Reopened')
        restored=revert_scope(failure,'Resume work on build 45','Lead')
        self.assertEqual(restored['status'],'Pending')
        self.assertEqual(restored['scope_history'][-1]['result_status'],'Pending')
        _add(restored,44,'portrait','fixed','','history')
        self.assertEqual(restored['status'],'Pending')
        _add(restored,45,'landscape',minute=18)
        self.assertEqual(restored['status'],'Verified')
        uid=resolve(restored).target['uid']
        repinned=propose(restored,uid,[e['uid'] for e in rounds(restored)],'Confirm new evidence','Lead')
        self.assertEqual(repinned['status'],'Verified')


if __name__=='__main__':unittest.main()
