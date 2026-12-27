"""The newest selection must not lend metadata to a different round."""
from itertools import permutations
import unittest

from outcomes import apply, resolve, propose, revert_scope, rounds, preview_gap
from test_targets8 import _make, _add
from workspace import fact_digest, can_verify


class IndependentEvidence(unittest.TestCase):
    def test_time_is_checked_for_each_direction(self):
        for minute in (1,2,3):
            events=[(43,'landscape','persists','','current',0),
                    (45,'landscape','fixed','','current',minute),
                    (45,'portrait','fixed','','current',4)]
            for order in permutations(events):
                d=_make(order)
                fixed=minute>2  # E01 was captured at 10:02.
                s=propose(d,resolve(d).target['uid'],[e['uid'] for e in rounds(d)],'No exclusions','Lab')
                for row in [d,s,revert_scope(s,'Keep current line','Lab')]:
                    self.assertEqual(can_verify(row),fixed)
                    self.assertEqual(resolve(row).status,'Verified' if fixed else 'Reopened')
                if not fixed:
                    _add(d,45,'landscape',minute=5)
                    self.assertTrue(can_verify(d))

    def test_missing_capture_must_not_use_signature_time(self):
        d=_make([(45,'portrait')])
        e=rounds(d)[0]
        del e['captured_at']
        e['facts']=fact_digest(d,e)
        self.assertEqual(apply(d).gap,'time')
        self.assertFalse(can_verify(d))

    def test_different_devices_do_not_prove_the_target_even_with_matching_text(self):
        for field in ('device','package','android','kind','model'):
            d=_make([(43,'landscape','persists'),(45,'landscape','fixed','','current',14),(45,'portrait')])
            for e in rounds(d)[:2]:
                e['android'][field]='different'
                e['facts']=fact_digest(d,e)
            self.assertFalse(can_verify(d),field)

    def test_signature_cannot_discharge_unconfirmed_checks_on_other_build(self):
        for mark in ('cannot_reproduce','uncertain'):
            d=_make([(43,'landscape',mark),(44,'landscape'),(45,'portrait')])
            self.assertFalse(can_verify(d))
            self.assertTrue(resolve(d).uncovered)
            _add(d,45,'landscape')
            self.assertTrue(can_verify(d))

    def test_preview_uses_full_history_without_writing_it(self):
        d=_make([(43,'landscape','persists'),(44,'landscape'),(44,'portrait')])
        next_row=rounds(_make([(45,'portrait')]))[0]
        tip=preview_gap(d,next_row)
        self.assertIn('1.0 (44)',tip)
        self.assertIn('1.0 (45)',tip)
        self.assertEqual(len(rounds(d)),3)
        self.assertEqual(d['status'],'Verified')
