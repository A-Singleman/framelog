"""RC8 regression checks, using the real editor, timeline and synthetic evidence."""
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
import i18n
from panels import Retest
from timeline6 import Timeline, step_note
import test_ui7 as ui
from outcomes import resolve


class DirectionAdvisory(TestCase):
    def setUp(self):
        self.t=ui.fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.owner=ui.prepare(self.t)
        self.w=self.t.w
        self.initial=self.w.data['steps']

    def test_switch_edit_restore_and_translate(self):
        wide=ui.capture(self.t,43,True)
        tall=ui.capture(self.t,43,False)
        d=Retest(self.w,self.w.data)
        d.show()
        self.addCleanup(d.close)
        self.assertFalse(d.step_hint.isVisible())
        d.material.setCurrentIndex(d.material.findData(wide))
        self.assertIn('Initial steps',d.step_hint.text())
        d.intent.setCurrentIndex(1)
        i18n._select('zh')
        self.assertIn('沿用初测',d.step_hint.text())
        i18n._select('en')
        self.assertEqual(d.steps.toPlainText(),self.initial)
        d.steps.setPlainText('Choose a different option in portrait')
        self.assertEqual(d.step_hint.text(),'Check orientation in steps')
        d.material.setCurrentIndex(d.material.findData(tall))
        self.assertFalse(d.step_hint.isVisible())
        self.assertEqual(d.steps.toPlainText(),self.initial)
        d.material.setCurrentIndex(d.material.findData(wide))
        self.assertEqual(d.steps.toPlainText(),'Choose a different option in portrait')
        self.assertNotIn('Initial steps',d.step_hint.text())
        d.steps.setPlainText('Rotate from portrait to landscape')
        self.assertFalse(d.step_hint.isVisible())
        d.steps.setPlainText('Select row 0042. Export in landscape.')
        self.assertFalse(d.step_hint.isVisible())
        self.assertEqual(self.initial,self.w.data['steps'])

    def test_import_replace_and_capture_suffix(self):
        d=Retest(self.w,self.w.data)
        d.show()
        self.addCleanup(d.close)
        d.attach(ui.solid(640,360,'#555555'))
        self.assertIn('Initial steps',d.step_hint.text())
        d.attach(ui.solid(360,640,'#555555'))
        self.assertFalse(d.step_hint.isVisible())
        self.assertTrue(step_note(self.w.data,dict(orientation='landscape',
            steps=self.initial+'\nFrame 01',capture_step='Frame 01')))
        self.assertFalse(step_note(self.w.data,dict(orientation='landscape',
            steps='先竖屏，再旋转到横屏导出。')))

    def sign(self,build,wide,verdict='fixed',replace=True,settings=''):
        idx=ui.capture(self.t,build,wide)
        def show(d):
            d.show()
            ui.fill(d,False,verdict)
            self.assertEqual(d.step_hint.isVisible(),wide)
            if replace:
                d.steps.setPlainText('Select row 0042. Export in '+d.conditions.text().lower()+'.')
                self.assertFalse(d.step_hint.isVisible())
            if settings:
                d.conditions.setText(d.conditions.text()+' · '+settings)
            d.rule.setPlainText('SPEC-X rows')
            d.expected.setPlainText('Only row 0042')
            d.ok.click()
            self.assertEqual(QDialog.result(d),1)
            return 1
        with patch.object(Retest,'exec',show):
            self.w.retest(idx)
        ui.APP.processEvents()
        self.t.warning.assert_not_called()
        return resolve(self.w.data)

    def test_read_back_matching_text_and_new_round(self):
        self.sign(43,True,replace=False)
        self.sign(44,False)
        self.t.restart()
        self.w=self.t.w
        self.w.open_case(self.owner)
        t=Timeline(self.w,self.w.data,index=1)
        t.show()
        self.addCleanup(t.close)
        self.assertIn(self.initial,t.browser.toPlainText())
        self.assertIn('Matches initial steps',t.step_hint.text())
        self.assertEqual(self.w.data['evidence'][1]['steps'],self.initial)
        i18n._select('zh')
        self.assertIn('步骤与初测相同',t.step_hint.text())
        t.table.setCurrentCell(1,0)
        self.assertFalse(t.step_hint.isVisible())
        i18n._select('en')

    def test_mixed_exception_does_not_hide_other_target_gap(self):
        self.sign(43,True,'persists',settings='Offline')
        self.sign(44,True,settings='Offline')
        result=self.sign(45,True,settings='Online')
        self.assertTrue(result.uncovered)
        self.assertEqual(result.gap,'direction')
        t=Timeline(self.w,self.w.data)
        t.show()
        self.addCleanup(t.close)
        t.edit.click()
        self.assertTrue(t.override_initial.isVisible())
        t.override_initial.click()
        self.assertIn('Offline',t.impact.toPlainText())
        self.assertIn('portrait',t.impact.toPlainText())
        self.assertNotIn('Verified',t.impact.toPlainText())

    def test_timeline_missing_target_is_not_an_initial_exception(self):
        self.assertEqual(self.sign(43,True,'persists').status,'Reopened')
        self.sign(44,True)
        out=self.sign(45,False)
        self.assertEqual(out.status,'Pending')
        self.assertEqual(out.gap,'target')
        t=Timeline(self.w,self.w.data)
        t.show()
        self.addCleanup(t.close)
        self.assertIn('landscape',t.warning.value)
        self.assertIn('(44)',t.warning.value)
        self.assertIn('(45)',t.warning.value)
        self.assertEqual(t.table.item(1,6).text(),'Prior pass')
        t.edit.click()
        self.assertFalse(t.override_initial.isVisible())
        self.assertIn('landscape',t.impact.toPlainText())
        t.table.item(0,0).setCheckState(Qt.Unchecked)
        self.assertIn('Verified',t.impact.toPlainText())
        t.table.item(0,0).setCheckState(Qt.Checked)
        self.assertNotIn('Verified',t.impact.toPlainText())
        self.assertFalse(t.override_initial.isVisible())
        i18n._select('zh')
        self.assertIn('横屏',t.impact.toPlainText())
        i18n._select('en')
        t.reject()
        self.assertEqual(self.sign(45,True).status,'Verified')
