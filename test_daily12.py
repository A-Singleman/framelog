"""RC12 navigation. Use synthetic workspaces and only offscreen Qt events."""
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy
import test_privacy5 as fixtures
from test_audit import APP,issue,solid
from test_layout11 import setup,add
from test_targets8 import _make
from test_chronology10 import bad_time
from outcomes import apply,resolve,propose,rounds
from evidence12 import closing_images
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
import i18n


class ProofSelection(TestCase):
    def check(self,d,expected):
        snapshot=deepcopy(d)
        self.assertEqual(closing_images(d,resolve(d)),expected)
        self.assertEqual(d,snapshot)

    def test_missing_direction_failure_history_and_manual_hold(self):
        p,l='portrait','landscape'
        self.check(_make([(43,l)]),())
        self.check(_make([(43,l,'persists'),(44,p)]),())
        d=_make([(43,l,'persists'),(44,p),(44,l,'fixed','','current',15),(45,p,'fixed','','history')])
        self.check(d,(3,2))
        d['status']='Reopened'
        self.check(d,())

    def test_pin_with_bad_clock_replacement(self):
        d=_make([(43,'portrait'),(43,'portrait','fixed','','current',14)])
        first,second=rounds(d)
        d=propose(d,first['uid'],[first['uid'],second['uid']],'Customer target','Lead')
        bad_time(d,rounds(d)[0])
        apply(d)
        self.check(d,(2,))
        bad_time(d,rounds(d)[1])
        apply(d)
        self.check(d,())

    def test_layouts_need_matching_effective_rounds(self):
        d=setup('both')
        add(d,'compact')
        self.check(d,())
        add(d,'wide')
        self.check(d,(2,1))
        add(d,'wide',2)
        self.check(d,())
        add(d,'compact',2)
        self.check(d,(4,3))


class DailyWorkspace(TestCase):
    def setUp(self):
        self.t=fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.w=self.t.w

    def choose(self,name):
        box=self.w.project_switch
        n=box.findData(name)
        self.assertGreaterEqual(n,0)
        box.setCurrentIndex(n)
        APP.processEvents()

    def test_switch_flushes_only_source_and_clears_filters(self):
        w=self.w
        w.search.setText('No match')
        w.fields['title'].setPlainText('NORTH only')
        self.choose('NORTH Labs')
        self.assertEqual(w.current,self.t.foreign)
        self.assertEqual(w.history.count(),1)
        self.assertEqual(w.search.text(),'')
        self.assertEqual(w.store.load(self.t.id)[0]['title'],'NORTH only')
        self.assertNotEqual(w.fields['title'].toPlainText(),'NORTH only')
        self.choose('NORTH')
        self.assertEqual(w.history.count(),2)
        w.new_related()
        self.assertEqual(w.data['project'],'NORTH')
        self.assertEqual(w.project_switch.currentData(),'NORTH')
        self.choose('')
        self.assertFalse(w.pinned)
        # A fresh workspace includes its one unassigned startup draft.
        self.assertEqual(w.history.count(),5)
        w.project_switch.setCurrentIndex(w.project_switch.count()-1)
        self.assertTrue(w.unassigned_only)
        self.assertEqual(w.history.count(),1)
        self.assertEqual(w.data['project'],'')

    def test_error_or_composition_never_moves_dirty_issue(self):
        w=self.w
        w.fields['title'].setPlainText('Save me')
        with patch.object(w.store,'save',side_effect=OSError('Locked')),patch.object(QMessageBox,'warning') as warning:
            self.choose('NORTH Labs')
            warning.assert_called_once()
        self.assertEqual(w.current,self.t.id)
        self.assertEqual(w.project_switch.currentIndex(),0)
        self.assertEqual(w.fields['title'].toPlainText(),'Save me')
        self.assertTrue(w.dirty)
        w.fields['project'].composing=True
        self.choose('NORTH Labs')
        self.assertEqual(w.current,self.t.id)
        self.assertEqual(w.project_switch.currentIndex(),0)
        w.fields['project'].composing=False
        self.choose('NORTH Labs')
        self.assertEqual(w.current,self.t.foreign)
        self.assertEqual(w.store.load(self.t.id)[0]['title'],'Save me')

    def test_changed_owner_between_list_and_load_is_rejected(self):
        w=self.w
        with self.assertRaises(ValueError):w.show_case(self.t.foreign,expected_project='NORTH')
        self.assertEqual(w.current,self.t.id)
        self.assertEqual(w.data['project'],'NORTH')

    def test_switch_exact_similar_names_in_both_languages(self):
        w=self.w
        names=['北风 NORTH','北风 NORTH Labs','All projects','Report','报告 Archive','Report & Co']
        ids=[w.store.insert(issue(name),[solid()]) for name in names]
        w.refresh()
        for lang in ('zh','en'):
            i18n._select(lang)
            w.retranslate()
            for name,i in zip(names,ids):
                self.choose(name)
                self.assertEqual(w.current,i)
                self.assertEqual(w.topTitle.accessibleName(),name)
                self.assertEqual(w.history.count(),1)

    def test_comparison_after_verified_round_is_not_proof(self):
        from workspace import evidence
        w=self.w
        d=setup('compact')
        add(d,'compact')
        d['evidence'].append(evidence(kind='control',source='Import',version='1.4.2'))
        i=w.store.insert(d,[solid(width) for width in (256,320,480)])
        w.open_case(i)
        w.jump(2)
        self.assertEqual(w.timeline.currentIndex(),2)
        self.assertEqual(w.proof_indexes,(1,))
        self.assertIn('Viewing',w.view_label.text())
        w.proof_button.click()
        self.assertEqual(w.timeline.currentIndex(),1)
        self.assertEqual(w.board.base().width(),320)
        self.assertIn('Proof',w.view_label.text())

    def test_key_and_button_follow_real_images_at_minimum_width(self):
        w=self.w
        d=setup('both')
        add(d,'compact')
        add(d,'wide')
        i=w.store.insert(d,[solid(width) for width in (256,320,480)])
        w.open_case(i)
        w.resize(910,580)
        w.activateWindow()
        APP.processEvents()
        self.assertTrue(w.proof_button.isVisible())
        self.assertEqual(w.proof_indexes,(2,1))
        self.assertEqual(w.timeline.currentIndex(),0)
        self.assertIn('Viewing',w.view_label.text())
        QTest.keyClick(w,Qt.Key_End,Qt.AltModifier)
        APP.processEvents()
        self.assertEqual(w.timeline.currentIndex(),2)
        self.assertEqual(w.index,2)
        self.assertEqual(w.board.mode,1)
        self.assertIn('Proof',w.view_label.text())
        w.proof_button.click()
        self.assertEqual(w.timeline.currentIndex(),1)
        self.assertEqual(w.index,1)
        QTest.keyClick(w,Qt.Key_Home,Qt.AltModifier)
        APP.processEvents()
        self.assertEqual(w.timeline.currentIndex(),0)
        self.assertEqual(w.board.mode,0)
        self.assertFalse(w.dirty)
        w.fields['steps'].setPlainText('Changed')
        self.assertFalse(w.proof_button.isVisible())
        self.assertEqual(w.proof_indexes,())
        self.assertTrue(w.persist())
        self.assertFalse(w.proof_button.isVisible())
