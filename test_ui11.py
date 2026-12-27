"""Layout-specific sign-off through the real assessment, retest and timeline forms."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog
from acceptance import select
import i18n
from layout11 import layout_of, missing_layouts
from outcomes import resolve
from panels import Retest
from test_audit import APP,issue,solid
import test_privacy5 as fixtures
from timeline6 import Timeline
from workspace import can_verify,evidence


class LayoutForms(TestCase):
    def setUp(self):
        self.t=fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.w=self.t.w

    def prepare(self,key='compact',*,notes='',env='Windows / 96 dpi',candidate=False):
        d=issue('JF-027')
        d.update(version='1.4.0',environment=env,steps='Select 0042. Preview the CSV.',conditions=notes)
        if key:d['layout']=key
        d['evidence'][0].update(version=d['version'],environment=env)
        frames=[solid(680,670,'#123045')]
        if candidate:
            d['evidence'].append(evidence('control',source='Import',version='1.4.1'))
            frames.append(solid(960,670,'#006545'))
        self.owner=self.w.store.insert(d,frames)
        self.w.open_case(self.owner)
        APP.processEvents()

    def restart(self):
        self.t.restart()
        self.w=self.t.w
        self.w.open_case(self.owner)
        APP.processEvents()

    def sign(self,key='',verdict='fixed',version='1.4.1',inspect=None,same=False,width=960):
        def drive(d):
            d.show()
            d.attach(solid(width,670,'#134567'))
            d.version.setText(version)
            if key:select(d.layout_choice,key)
            d.result.setPlainText('One row.' if verdict=='fixed' else 'Six rows.')
            d.reviewer.setText('QA B')
            select(d.conclusion,verdict)
            APP.processEvents()
            if inspect:inspect(d)
            if same:
                self.assertTrue(d.sign_same.isVisible())
                d.sign_same.click()
            else:d.ok.click()
            self.assertEqual(QDialog.result(d),1)
            return 1
        with patch.object(Retest,'exec',drive):self.w.retest()
        self.t.warning.assert_not_called()
        APP.processEvents()
        return self.w.data['status']

    def test_change_and_remove_requirement_invalidates_prior_verification(self):
        self.prepare('')
        def change(key):
            self.w.decide_button.click()
            p=self.w.assessment
            self.assertFalse(p.dirty)
            select(p.layout_choice,key)
            self.assertTrue(p.dirty)
            self.assertFalse(p.reviewer.text())
            self.assertEqual(p.verdict.currentData(),'needs_context')
            select(p.verdict,'defect')
            p.reason.setPlainText('Unexpected shipments')
            p.reviewer.setText('Lead reviewer')
            p.ok.click()
            APP.processEvents()
            self.assertIsNone(self.w.assessment)
        change('compact')
        self.restart()
        self.assertEqual(self.w.data['layout'],'compact')
        self.assertEqual(self.sign('compact',width=680),'Verified')
        change('')
        self.restart()
        self.assertNotIn('layout',self.w.data)
        self.assertEqual(self.w.data['history'][-1]['layout'],'compact')
        self.assertEqual(self.w.data['status'],'Pending')
        self.assertFalse(can_verify(self.w.data))

    def test_wide_pass_then_narrow_fails_and_later_repair(self):
        self.prepare()
        def inspect(d):
            for lang,need,seen in [('en','Compact','Wide'),('zh','窄屏','宽屏')]:
                i18n._select(lang)
                self.assertIn(need,d.required_check.value)
                self.assertEqual(d.layout_choice.currentText(),seen)
                self.assertIn(need,d.intent_tip.text())
                self.assertIn(seen,d.intent_tip.text())
                self.assertTrue(d.step_hint.isVisible())
                self.assertEqual(d.reviewer.text(),'QA B')
            i18n._select('en')
        self.assertEqual(self.sign('wide',inspect=inspect),'Pending')
        self.restart()
        self.assertEqual(self.w.data['status'],'Pending')
        self.assertEqual(missing_layouts(self.w.data),('compact',))
        self.assertIn('Compact',self.w.round_description.value)
        self.assertIn('Wide',self.w.round_description.value)
        self.assertFalse(can_verify(self.w.data))
        self.assertEqual(self.w.history.currentItem().data(Qt.UserRole+4),'Retest needed')
        self.assertEqual(self.sign('compact','persists',width=680),'Reopened')
        self.assertEqual(self.sign('wide',version='1.4.2'),'Reopened')
        self.assertEqual(self.sign('compact',version='1.4.2',width=680),'Verified')
        self.restart()
        self.assertTrue(can_verify(self.w.data))
        self.assertEqual([e['layout'] for e in self.w.data['evidence'][1:]],['wide','compact','wide','compact'])

    def test_failure_first_cannot_be_erased_by_other_layout(self):
        self.prepare()
        self.assertEqual(self.sign('compact','persists',width=680),'Reopened')
        self.assertEqual(self.sign('wide'),'Reopened')
        self.restart()
        self.assertEqual(resolve(self.w.data).open[0]['layout'],'compact')
        t=Timeline(self.w,self.w.data,2)
        self.addCleanup(t.close)
        t.show()
        APP.processEvents()
        self.assertIn('Compact',t.warning.value)
        self.assertIn('Wide',t.table.item(1,3).text())
        self.assertIn('Layout tested',t.browser.toPlainText())

    def test_two_layouts_need_independent_observations_on_one_build(self):
        self.prepare('both')
        self.assertEqual(self.sign('wide'),'Pending')
        self.assertEqual(missing_layouts(self.w.data),('compact',))
        self.assertEqual(self.sign('compact',version='1.4.2',width=680),'Pending')
        self.assertEqual(missing_layouts(self.w.data),('wide',))
        self.assertEqual(self.sign('wide',version='1.4.2'),'Verified')
        self.assertFalse(self.w.data.get('scope_history'))

    def test_same_size_is_not_a_claim_but_one_explicit_action_can_sign(self):
        self.prepare()
        def inspect(x):
            self.assertTrue(x.sign_same.isVisible())
            self.assertIn('Compact',x.sign_same.text())
            self.assertEqual(x.ok.text(),'Save without layout')
            self.assertEqual(x.layout_choice.currentData(),'unknown')
            self.assertEqual(x.round_entry()['layout'],'unknown')
        self.assertEqual(self.sign(width=680,inspect=inspect),'Pending')
        self.assertEqual(self.sign(width=680,same=True,version='1.4.2'),'Verified')
        self.assertEqual(self.w.data['evidence'][-1]['layout'],'compact')

    def test_alt_l_keeps_standard_tab_path_and_opens_layout_picker(self):
        self.prepare()
        self.w.decide_button.click()
        p=self.w.assessment
        p.conditions.setFocus()
        APP.processEvents()
        QTest.keyClick(p.conditions,Qt.Key_L,Qt.AltModifier)
        APP.processEvents()
        self.assertTrue(p.layout_choice.view().isVisible())
        p.layout_choice.hidePopup()
        self.assertFalse(p.dirty)
        p.cancel.click()
        d=Retest(self.w,self.w.data)
        self.addCleanup(d.close)
        d.show()
        d.version.setFocus()
        APP.processEvents()
        QTest.keyClick(d.version,Qt.Key_L,Qt.AltModifier)
        APP.processEvents()
        self.assertTrue(d.layout_choice.view().isVisible())
        d.layout_choice.hidePopup()
        self.assertEqual(d.layout_choice.currentData(),'unknown')

    def test_different_layout_after_typing_reviewer_requires_fresh_signature(self):
        self.prepare()
        d=Retest(self.w,self.w.data)
        self.addCleanup(d.close)
        d.show()
        d.attach(solid(960,670))
        select(d.layout_choice,'wide')
        d.reviewer.setText('QA B')
        d.conditions.setText('Preserve remarks')
        self.assertEqual(d.reviewer.text(),'QA B')
        select(d.layout_choice,'compact')
        self.assertFalse(d.reviewer.text())
        self.assertEqual(d.conditions.text(),'Preserve remarks')

    def test_legacy_notes_and_environment_are_not_copied_as_observation(self):
        self.prepare('',notes='Compact layout / Export CSV',env='Windows / Compact')
        def inspect(x):
            self.assertEqual(x.env.text(),'Windows')
            self.assertEqual(x.conditions.text(),'Export CSV')
            self.assertEqual(x.layout_choice.currentData(),'unknown')
            self.assertFalse(x.sign_same.isVisible())
            x.conditions.setText('Wide layout')
            self.assertFalse(x.reviewer.text())
            self.assertEqual(x.layout_choice.currentData(),'wide')
            x.env.setText('Windows / Compact')
            self.assertEqual(layout_of(x.round_entry()),'unknown')
            self.assertIn('Layout unclear',x.intent_tip.text())
            x.env.setText('Windows / Wide')
            self.assertEqual(x.layout_choice.currentData(),'wide')
            x.reviewer.setText('QA B')
        self.assertEqual(self.sign(inspect=inspect),'Pending')

    def test_full_width_legacy_layout_must_not_become_a_new_observation(self):
        self.prepare('',notes='ｌａｙｏｕｔ＝Ｃｏｍｐａｃｔ',env='Windows / Ｃｏｍｐａｃｔ')
        def inspect(x):
            self.assertEqual(x.initial_layout,'compact')
            self.assertEqual(x.layout_choice.currentData(),'unknown')
            self.assertEqual(layout_of(x.round_entry()),'unknown')
        self.assertEqual(self.sign(inspect=inspect),'Pending')

    def test_drafts_per_image_replace_and_cancel(self):
        self.prepare(candidate=True)
        old=deepcopy(self.w.data)
        d=Retest(self.w,self.w.data)
        self.addCleanup(d.close)
        d.show()
        d.attach(solid(680,670))
        select(d.layout_choice,'compact')
        d.reviewer.setText('QA A')
        select(d.material,1)
        self.assertEqual(d.layout_choice.currentData(),'unknown')
        self.assertFalse(d.reviewer.text())
        select(d.layout_choice,'wide')
        d.material.setCurrentIndex(0)
        self.assertEqual(d.layout_choice.currentData(),'compact')
        d.attach(solid(960,670))
        self.assertEqual(d.layout_choice.currentData(),'unknown')
        select(d.material,1)
        self.assertEqual(d.layout_choice.currentData(),'wide')
        i18n._select('zh')
        self.assertEqual(d.layout_choice.currentText(),'宽屏')
        d.reject()
        self.assertEqual(self.w.data,old)

    def test_scope_can_be_signed_then_restored_without_altering_evidence(self):
        self.prepare()
        self.assertEqual(self.sign('wide'),'Pending')
        saved=deepcopy(self.w.data['evidence'])
        def edit(t):
            t.show()
            t.resize(747,510)
            t.edit.click()
            APP.processEvents()
            if t.result_now.scope:
                t.auto.click()
                self.assertIn('Pending',t.impact.toPlainText())
            else:
                self.assertTrue(t.override_initial.isVisible())
                self.assertFalse(t.override_initial.isChecked())
                self.assertIn('Pending',t.impact.toPlainText())
                t.override_initial.click()
                self.assertIn('Compact',t.impact.toPlainText())
                self.assertIn('Verified',t.impact.toPlainText())
            self.assertFalse(t.save.isEnabled())
            t.reason.setText('Pilot rollout')
            t.reviewer.setText('Scope lead')
            t.confirm.click()
            t.save.click()
            return t.result()
        with patch.object(Timeline,'exec',edit):
            for expected in ('Verified','Pending'):
                self.w.round_details()
                self.restart()
                self.assertEqual(self.w.data['status'],expected)
                self.assertEqual(self.w.data['evidence'],saved)
        history=self.w.data['scope_history']
        self.assertTrue(history[0]['override_initial'])
        self.assertEqual(history[0]['reviewer'],'Scope lead')
        self.assertTrue(history[1]['auto'])
