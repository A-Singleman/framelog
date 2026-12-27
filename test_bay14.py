"""BR-028 report and clipboard regressions. Only synthetic cases, no system clipboard."""
from copy import deepcopy
from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
import test_summary13 as privacy
from test_publication11 import APP, order, add, pictures, plain
from outcomes import apply, resolve
from coverage7 import layout_results, preview_gap
from workspace import fact_digest
from publication import summary, build
import i18n


def fixed_then_regressed():
    d=order('both')
    for layout in ('compact','wide'):add(d,layout)
    assert d['status']=='Verified'
    return d


class BayRoom(TestCase):
    def check_channels(self,d,expected,status):
        snapshot=deepcopy(d)
        self.assertEqual(d['status'],status)
        for lang,phrase in zip(('en','zh'),expected):
            self.assertEqual(layout_results(d,lang=lang),phrase)
            views=[summary(21,d,lang,compact=flag) for flag in (False,True)]
            for brief in (False,True):
                pages=[]
                raw=build([(21,d,pictures(d))],lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(raw)) as z:views.append(z.read('report.md').decode())
                views.append('\n'.join(c[3] for p in pages for c in p[1:] if c[0]=='label'))
            for view in views:
                self.assertIn(plain(phrase),plain(view))
                self.assertNotRegex(view,'Initial test not covered|初测未覆盖|Layout still needed|待复测布局')
                self.assertIn('1.4.2',view)
        self.assertEqual(d,snapshot)

    def test_first_page_explains_regression_without_the_timeline(self):
        d=fixed_then_regressed()
        add(d,'compact','persists',version='1.4.2')
        add(d,'wide',version='1.4.2')
        for lang in ('en','zh'):
            for brief in (False,True):
                pages=[]
                build([(21,d,pictures(d))],lang,preview=pages,brief=brief)
                cover=' '.join(c[3] for c in pages[0][1:] if c[0]=='label')
                self.assertIn(plain(layout_results(d,lang=lang)),plain(cover))

    def test_compact_fails_then_wide_passes(self):
        d=fixed_then_regressed()
        add(d,'compact','persists',version='1.4.2')
        self.assertEqual(layout_results(d,lang='en'),'Compact failed (E04) · Wide not tested')
        add(d,'wide',version='1.4.2')
        self.check_channels(d,('Compact failed (E04) · Wide passed (E05)',
                               '窄屏失败（E04） · 宽屏通过（E05）'),'Reopened')

    def test_wide_passes_then_compact_fails(self):
        d=fixed_then_regressed()
        add(d,'wide',version='1.4.2')
        self.check_channels(d,('Compact not tested · Wide passed (E04)',
                               '窄屏未测 · 宽屏通过（E04）'),'Pending')
        tentative=deepcopy(d)
        e=add(tentative,'compact','persists',version='1.4.2')
        self.assertIn('窄屏失败' if i18n.language()=='zh' else 'Compact failed',preview_gap(d,e))
        self.check_channels(tentative,('Compact failed (E05) · Wide passed (E04)',
                                      '窄屏失败（E05） · 宽屏通过（E04）'),'Reopened')

    def test_invalid_clock_is_neither_missing_nor_a_pass(self):
        d=fixed_then_regressed()
        e=add(d,'compact',version='1.4.2')
        e['imported_at']='2026-12-23T13:00:00+08:00'
        e['facts']=fact_digest(d,e)
        apply(d)
        add(d,'wide',version='1.4.2')
        self.assertNotEqual(resolve(d).status,'Verified')
        self.assertEqual(layout_results(d,lang='en'),
                         'Compact invalid evidence · evidence after signing (E04) · Wide passed (E05)')
        self.assertIn('Not valid for closure',summary(21,d,compact=True))

    def test_latest_target_only_and_repaired_passes(self):
        d=fixed_then_regressed()
        e=add(d,'compact','persists',version='1.4.2')
        add(d,'wide',version='1.4.2')
        add(d,'compact',version='1.4.3')
        self.assertEqual(layout_results(d,lang='en'),'Wide not tested · Compact passed (E06)')
        self.assertNotEqual(d['status'],'Verified')
        add(d,'wide',version='1.4.3')
        self.assertEqual(layout_results(d,lang='en'),'Compact passed (E06) · Wide passed (E07)')
        self.assertEqual(d['status'],'Verified')
        self.assertIn(e,d['evidence'])

    def test_short_ticket_preserves_result_and_separates_observation(self):
        d=fixed_then_regressed()
        add(d,'compact','persists',version='1.4.2')
        add(d,'wide',version='1.4.2')
        body=summary(21,d,compact=True)
        self.assertLessEqual(len(body.splitlines()),9)
        self.assertLess(len(body),len(summary(21,d)))
        for text in ('Reopened','Initial observation · 1.4.0','Target 1.4.2',
                     'E04 · 1.4.2 · Compact','E05 · 1.4.2 · Wide','Still failing','Fixed','Steps','Expected'):
            self.assertIn(text,body)
        self.assertNotIn('E02',body)

    def test_unresolved_conditions_and_changed_steps_survive_shortening(self):
        d=fixed_then_regressed()
        e=add(d,'compact','persists',version='1.4.2',changed='Select row 0043 in offline mode.')
        e.update(environment='Windows x64',conditions='region=west, offline')
        e['facts']=fact_digest(d,e)
        apply(d)
        add(d,'wide',version='1.4.2')
        ticket=summary(21,d,compact=True)
        failed,=[s for s in ticket.splitlines() if s.startswith('E04')]
        for part in (e['steps'],e['conditions'],e['environment'],'Still failing','Compact'):
            self.assertIn(part,failed)
        self.assertIn('Initial conditions · One selection',ticket)
        self.assertIn('This round only',ticket)

    def test_ticket_uses_existing_privacy_checks_even_for_omitted_note(self):
        case=privacy.CustomerSummary()
        self.addCleanup(case.doCleanups)
        case.setUp()
        def ticket():
            case.stub.reset_mock()
            case.clip.reset_mock()
            case.message.reset_mock()
            QTest.mouseClick(case.w.ticket_button,Qt.LeftButton)
            APP.processEvents()
        case.note('Synthetic reference')
        ticket()
        case.clip.assert_called_once()
        case.stub.setText.assert_called_once()
        prior=case.text
        self.assertEqual(prior,summary(case.w.current,case.w.store.current(case.w.current),compact=True))
        for bad in ('qa@example.invalid','C:\\Users\\Demo\\file.txt'):
            case.note(bad)
            ticket()
            case.clip.assert_not_called()
            case.message.assert_called_once()
            self.assertEqual(case.text,prior)
        case.note('Synthetic reference')
        with patch('publication._ticket_lines',return_value=['qa@example.invalid']):
            ticket()
            case.clip.assert_not_called()
            case.message.assert_called_once()
            self.assertEqual(case.text,prior)
