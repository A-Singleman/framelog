"""Exercise the real retest and scope forms with synthetic Android and desktop evidence."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from test_audit import APP, solid
import test_privacy5 as fixtures
from acceptance import click, select
from adb5 import Shot
from engine import image_bytes
from outcomes import resolve
from panels import Retest, Delivery
from timeline6 import Timeline
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog
import i18n


def prepare(t):
    i=t.mobile_issue()
    w=t.w
    w.fields['title'].setPlainText('Portrait export fails on build 42')
    w.fields['steps'].setPlainText('Select row 0042. Export in portrait.')
    w.fields['expected'].setPlainText('Only row 0042 should export in portrait.')
    assert w.persist()
    click(w.decide_button)
    APP.processEvents()
    x=w.assessment
    select(x.source,'requirement')
    x.basis.setPlainText('SPEC-X portrait')
    x.conditions.setText('Portrait')
    select(x.verdict,'defect')
    x.reason.setPlainText('All rows exported')
    x.reviewer.setText('Initial QA')
    click(x.ok)
    APP.processEvents()
    assert w.data['decision']=='defect'
    return i

def capture(t,build,wide=False):
    shot=t.mobile_shot(code=str(build),color='#337862')
    if wide:shot=Shot(shot.target,image_bytes(solid(640,360,'#337862')),640,360)
    t.append_shot(shot)
    return len(t.w.images)-1

def fill(d,history=False,conclusion='fixed'):
    e=d.d['evidence'][d.index]
    d.intent.setCurrentIndex(int(history))
    d.conditions.setText('Landscape' if e['android']['width']>e['android']['height'] else 'Portrait')
    d.result.setPlainText('Only row 0042' if conclusion=='fixed' else 'All rows')
    d.reviewer.setText('Reviewer')
    select(d.conclusion,conclusion)
    APP.processEvents()

class FirstRoundUI(unittest.TestCase):
    def setUp(self):
        self.t=fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.owner=prepare(self.t)
        self.w=self.t.w

    def sign(self,build,wide=False,history=False,conclusion='fixed',verify=None):
        idx=capture(self.t,build,wide)
        def show(x):
            x.show()
            APP.processEvents()
            self.assertEqual(x.index,idx)
            fill(x,history,conclusion)
            self.assertTrue(x.scope.isVisible())
            if verify:verify(x)
            x.ok.click()
            self.assertEqual(QDialog.result(x),1)
            return 1
        with patch.object(Retest,'exec',show):
            self.w.retest(idx)
        APP.processEvents()
        self.t.warning.assert_not_called()
        return resolve(self.w.data)

    def test_earlier_and_sideways_then_complete_without_extra_confirmation(self):
        def observe(d):
            self.assertIn('(42)',d.initial_check.value)
            self.assertIn('Portrait',d.required_check.value)
            self.assertIn('(41)',d.round_check.value)
            self.assertIn('earlier',d.intent_tip.text().lower())
            i18n._select('zh')
            self.assertIn('早',d.intent_tip.text())
            self.assertEqual(d.reviewer.text(),'Reviewer')
            i18n._select('en')
        earlier=self.sign(41,verify=observe)
        self.assertEqual(earlier.status,'Pending')
        self.assertIsNone(earlier.target)
        self.assertIn('Not set',self.w.round_heading.value)
        self.assertIn('earlier',self.w.round_description.value.lower())
        def view(d):
            self.assertIn('Landscape',d.round_check.value)
            self.assertIn('portrait',d.intent_tip.text().lower())
        angle=self.sign(43,True,verify=view)
        self.assertEqual(angle.status,'Pending')
        self.assertIn('portrait',self.w.round_description.value.lower())
        final=self.sign(43)
        self.assertEqual(final.status,'Verified')
        self.assertEqual(final.target['version'],'1.0 (43)')
        self.assertFalse(self.w.data.get('scope_history'))

    def test_only_history_does_not_assign_target_after_restart(self):
        for j,conclusion in enumerate(['fixed','persists']):
            result=self.sign(41-j,history=True,conclusion=conclusion)
            self.assertIsNone(result.target)
            self.assertEqual(result.status,'Pending')
        self.t.restart()
        w=self.w=self.t.w
        w.open_case(self.owner)
        self.assertIsNone(w.data.get('target_uid'))
        self.assertNotIn('(41)',w.round_heading.value)
        self.assertIn('Not set',w.round_heading.value)
        self.assertEqual(w.history.item(0).data(Qt.UserRole+1)[4],'Not set')
        d=Retest(w,w.data)
        d.show()
        self.assertIn('Not set',d.intent_tip.text())
        self.assertEqual(d.version.text(),'')
        t=Timeline(w,w.data)
        t.show()
        self.assertIn('Not set',t.target_label.value)
        self.assertEqual(t.target.currentIndex(),-1)
        self.assertTrue(t.view.isEnabled())
        t.edit.click()
        self.assertFalse(t.confirm.isEnabled())
        self.assertFalse(t.save.isEnabled())
        x=Delivery(w,True)
        row,=[x.rows.item(n) for n in range(x.rows.count()) if x.rows.item(n).data(Qt.UserRole)==self.owner]
        self.assertIn('Target not set',row.text())
        for widget in (t,d,x):widget.reject()

    def test_initial_exception_requires_separate_opt_in_and_signed_reversal(self):
        self.sign(43,True)
        w=self.w
        signed=deepcopy(w.data['evidence'])
        def limit(t):
            t.show()
            t.edit.click()
            t.reason.setText('Landscape only under signed pilot')
            t.reviewer.setText('QA pilot')
            self.assertTrue(t.override_initial.isVisible())
            t.confirm.click()
            self.assertNotIn('Verified',t.impact.toPlainText())
            t.override_initial.click()
            self.assertFalse(t.confirm.isChecked())
            self.assertIn('Verified',t.impact.toPlainText())
            self.assertIn('portrait',t.impact.toPlainText().lower())
            t.confirm.click()
            t.save.click()
            return t.result()
        with patch.object(Timeline,'exec',limit):w.round_details()
        self.assertEqual(w.data['status'],'Verified')
        self.assertTrue(w.data['scope_history'][-1]['override_initial'])
        self.assertIn('Limited scope',w.round_description.value)
        x=Delivery(w,True)
        row,=[x.rows.item(n) for n in range(x.rows.count()) if x.rows.item(n).data(Qt.UserRole)==self.owner]
        self.assertIn('Limited scope',row.text())
        x.reject()
        def restore(t):
            t.show()
            t.edit.click()
            self.assertFalse(t.override_initial.isChecked())
            t.auto.click()
            self.assertFalse(t.target.isEnabled())
            self.assertFalse(t.override_initial.isVisible())
            t.reason.setText('Both directions reinstated')
            t.reviewer.setText('QA full')
            self.assertIn('Pending retest',t.impact.toPlainText())
            t.confirm.click()
            t.save.click()
            return t.result()
        with patch.object(Timeline,'exec',restore):w.round_details()
        self.assertEqual(w.data['status'],'Pending')
        self.assertEqual(w.data['evidence'],signed)
        self.assertTrue(w.data['scope_history'][-1]['auto'])
        self.assertEqual(len(w.data['scope_history']),2)
        self.assertIsNone(resolve(w.data).scope)
        self.assertNotIn('Limited scope',w.round_description.value)
        t=Timeline(w,w.data)
        t.show()
        t.history.click()
        for part in ('QA full','QA pilot','Automatic scope','Limited scope'):
            self.assertIn(part,t.browser.toPlainText())
        t.reject()

    def test_switch_target_revokes_exception_and_consent(self):
        self.sign(41)
        self.sign(43,True)
        t=Timeline(self.w,self.w.data)
        t.show()
        t.edit.click()
        t.reason.setText('Specific release')
        t.reviewer.setText('Lead')
        t.override_initial.click()
        t.confirm.click()
        self.assertTrue(t.save.isEnabled())
        t.target.setCurrentIndex(0)
        self.assertFalse(t.override_initial.isChecked())
        self.assertFalse(t.save.isEnabled())
        t.override_initial.click()
        t.confirm.click()
        t.table.item(1,0).setCheckState(Qt.Unchecked)
        self.assertFalse(t.override_initial.isChecked())
        self.assertFalse(t.confirm.isChecked())
        t.back.click()
        t.edit.click()
        self.assertFalse(t.override_initial.isChecked())
        self.assertFalse(t.save.isEnabled())
        t.reject()

    def test_manual_version_refresh_and_cancel(self):
        self.w.open_case(self.t.clean)
        d=Retest(self.w,self.w.data)
        d.show()
        d.attach(solid())
        d.version.setText('0.9')
        self.assertIn('earlier',d.intent_tip.text().lower())
        d.version.setText('1.1')
        self.assertNotIn('earlier',d.intent_tip.text().lower())
        d.intent.setCurrentIndex(1)
        self.assertIn('Historical',d.intent_tip.text())
        i18n._select('zh')
        self.assertIn('历史',d.intent_tip.text())
        d.cancel.click()
        self.assertEqual(len(self.w.data['evidence']),1)
