"""Six additional RC17 counterexamples from independent delivery review.

The fixture uses signed synthetic Android observations with traceable E02/E03
tags. All expected states and client-facing distinctions are input constants.
"""
from copy import deepcopy
from pathlib import Path
import unittest

from acceptance_angle17 import fixture
from android_meta import environment
from message15 import DeliveryRecord
import outcomes
from publication import summary
from workspace import fact_digest, validate_state


def signed(key, change=None, pin=False):
    # Build the scenario before signing. Never edit a persisted record.
    d, _ = fixture(key, 2)
    if change:
        change(d)
    for entry in d['evidence'][1:]:
        entry['android']['taken'] = entry['captured_at']
        entry['environment'] = environment(entry['android'])
        entry['facts'] = fact_digest(d,entry)
    outcomes.apply(d)
    if pin:
        ids = [entry['uid'] for entry in d['evidence'][1:]]
        d = outcomes.propose(d,ids[0],ids,'Retain E02 and compare both rounds','Lead')
    validate_state(d)
    return d


def change_entry(index, **values):
    return lambda d: d['evidence'][index].update(values)


class AndroidEdges17(unittest.TestCase):
    def check(self, d, state, en, zh, *, banned=('', '')):
        self.assertEqual(d['status'],state)
        before = deepcopy(d)
        for lang,terms,avoid in [('en',en,banned[0]),('zh',zh,banned[1])]:
            letter = DeliveryRecord('Print Lab',((2,d),),lang,'',3,Path('offline.zip'),b'')
            note = letter.compose(lang)
            detail, = [s for s in note.splitlines() if s.startswith('FL-0002')]
            for name,text in [('delivery',detail),('short',summary(2,d,lang,compact=True)),
                              ('full',summary(2,d,lang))]:
                with self.subTest(language=lang, channel=name):
                    self.assertNotIn('SYNTH-PRIVATE-',text)
                    for token in (*terms,'E02','E03'):
                        self.assertIn(token.casefold(),text.casefold(),(name,token,text))
                    if avoid:
                        self.assertNotIn(avoid.casefold(),text.casefold())
        self.assertEqual(d,before)

    def test_same_direction_different_conditions(self):
        # The version and orientation are identical. The connection is not.
        for index in (1,2):
            with self.subTest(offline=index):
                d = signed('06',change_entry(index,conditions='Portrait / offline'))
                self.check(d,'Reopened',('different conditions','portrait'),('条件不同','竖屏'))

    def test_same_build_other_system(self):
        def switch_system(d):
            d['evidence'][1]['android']['android'] = '13'
        d = signed('01',switch_system)
        self.check(d,'Reopened',('environment','portrait','landscape'),('环境','竖屏','横屏'))

    def test_non_reproduction_in_layout_matrix(self):
        def declare_layouts(d):
            d['layout'] = 'both'
            d['evidence'][1]['layout'] = 'wide'
            d['evidence'][2]['layout'] = 'compact'
        d = signed('14',declare_layouts)
        self.check(d,'Reopened',('not reproduced','portrait','landscape'),('未复现','竖屏','横屏'))

    def test_explicitly_pinned_failure_followed_by_same_build_pass(self):
        d = signed('06',pin=True)
        self.check(d,'Reopened',('pinned failure','portrait'),('固定的失败记录','竖屏'))
        restored = outcomes.revert_scope(d,'Review all rounds automatically','Lead')
        self.assertEqual(restored['status'],'Verified')
        self.assertEqual(restored['evidence'],d['evidence'])

    def test_later_build_invalid_capture_visible_on_previous_verified_target(self):
        d = signed('08',change_entry(2,captured_at='2026-12-23T12:00:00+08:00'))
        self.assertEqual(d['target_uid'],d['evidence'][1]['uid'])
        self.check(d,'Verified',('insufficient evidence','1.0 (45)'),('证据有效性不足','1.0 (45)'),
                   banned=('Landscape passed (E03)','横屏已通过（E03）'))

    def test_historical_pin_does_not_hide_current_round(self):
        for sample, status in [('04','Pending'),('01','Reopened')]:
            with self.subTest(sample=sample):
                d = signed(sample,change_entry(1,intent='history'),pin=True)
                self.check(d,status,('Pinned target is a historical entry','landscape'),
                           ('固定目标为历史补录','横屏'),banned=('Historical results only','只有历史记录'))


if __name__=='__main__':
    unittest.main(verbosity=2)
