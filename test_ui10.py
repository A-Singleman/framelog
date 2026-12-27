"""RC10. Real Qt forms driven by simulated evidence and signing clocks, never the OS clock."""
from datetime import datetime, timedelta, timezone
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtWidgets import QDialog
from adb5 import Shot
from android_meta import append_capture, snapshot
from chronology10 import problem, warning, warnings
from engine import image_bytes
import i18n
from panels import Retest, translated
import test_ui7 as ui
from timeline6 import Timeline
from workspace import can_verify


class EvidenceTimeUI(TestCase):
    def setUp(self):
        self.t=ui.fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.owner=ui.prepare(self.t)
        self.w=self.t.w
        self.initial=datetime.fromisoformat(self.w.data['evidence'][0]['time'])
        self.signed=self.initial+timedelta(hours=1)

    def restart(self):
        self.t.restart()
        self.w=self.t.w
        self.w.open_case(self.owner)

    def save_frame(self, *, build=45, wide=False, outcome='fixed', history=False,
                   offset=-5, utc=False, check=None):
        self.signed+=timedelta(minutes=1)
        stamp=self.signed+timedelta(seconds=offset)
        if utc:stamp=stamp.astimezone(timezone.utc)
        shot=self.t.mobile_shot(code=str(build),color='#356986')
        if wide:shot=Shot(shot.target,image_bytes(ui.solid(640,360,'#294560')),640,360)
        append_capture(self.w,snapshot(self.owner,self.w.data),shot,stamp.isoformat())
        idx=len(self.w.images)-1
        def sign(d):
            d.show()
            if offset>0:
                self.assertEqual(d.intent_tip.text().count('E%02d'%(idx+1)),1)
                self.assertNotIn('Not valid for closure',d.intent_tip.text())
            ui.fill(d,history,outcome)
            d.steps.setPlainText('Select row 0042. Export in '+d.conditions.text().lower()+'.')
            ui.APP.processEvents()
            if check:check(d)
            d.ok.click()
            self.assertEqual(QDialog.result(d),1)
            return 1
        with patch('workspace.now',return_value=self.signed.isoformat()),patch.object(Retest,'exec',sign):
            self.w.retest(idx)
        self.t.warning.assert_not_called()
        where=self.w.data['evidence'][-1]
        self.assertEqual(where['time'],self.signed.isoformat())
        self.assertEqual(where['captured_at'],stamp.isoformat())
        self.assertEqual(where['conclusion'],outcome)
        return where

    def assert_state(self,status,eligible):
        self.assertEqual(self.w.fields['status'].currentData(),status)
        self.assertEqual(self.w.data['status'],status)
        self.assertEqual(self.w.store.current(self.owner)['status'],status)
        self.assertEqual(can_verify(self.w.data),eligible)
        select=self.w.fields['status']
        self.assertEqual(select.model().item(select.findData('Verified')).isEnabled(),eligible)

    def timeline(self,index=0):
        t=Timeline(self.w,self.w.data,index)
        t.show()
        self.addCleanup(t.close)
        ui.APP.processEvents()
        return t

    def test_first_pass_check_ui_and_scope_before_and_after_restart(self):
        def inspect(d):
            for lang in ('zh','en'):
                i18n._select(lang)
                tip=d.intent_tip.text()
                expected=warning(d.round_entry())
                self.assertTrue(expected)
                self.assertIn(expected,tip)
                self.assertEqual(tip.count('E02'),1)
                self.assertIn(self.signed.isoformat(),tip)
        entry=self.save_frame(offset=10,check=inspect)
        self.assert_state('Pending',False)
        self.assertIn('E02',self.w.statusText.value)
        self.restart()
        self.assert_state('Pending',False)
        self.assertEqual(entry,self.w.data['evidence'][1])
        t=self.timeline(1)
        for lang in ('zh','en'):
            i18n._select(lang)
            detected=warning(entry)
            self.assertIn('E02',detected)
            self.assertIn(detected,t.warning.value)
            self.assertIn(detected,self.w.round_description.value)
            self.assertIn(entry['captured_at'],self.w.fields['status'].toolTip())
            self.assertIn(entry['time'],self.w.timeline.itemData(1,ui.Qt.ToolTipRole))
            self.assertIn(entry['captured_at'],t.browser.toPlainText())
            self.assertIn(entry['time'],t.browser.toPlainText())
            self.assertIn('E02',t.table.item(0,4).toolTip())
            self.assertEqual(t.table.item(0,2).text(),translated('fixed'))
        t.edit.click()
        self.assertTrue(t.valid)
        self.assertFalse(t.override_initial.isVisible())
        self.assertIn('E02',t.impact.toPlainText())
        self.assertNotIn('Verified',t.impact.toPlainText())

    def test_earlier_bad_pass_never_clears_other_direction_on_a_later_signature(self):
        self.save_frame()
        ui.select(self.w.fields['status'],'Reopened')
        ui.APP.processEvents()
        self.assertTrue(self.w.persist())
        self.restart()
        self.save_frame(wide=True,outcome='persists')
        bad=self.save_frame(wide=True,offset=30)
        self.assert_state('Reopened',False)
        def inspect(d):
            self.assertIn('E04',d.intent_tip.text())
            self.assertIn(bad['time'],d.intent_tip.text())
            self.assertNotIn('Signing will verify',d.intent_tip.text())
        later=self.save_frame(check=inspect)
        self.assertGreater(later['time'],bad['captured_at'])
        self.restart()
        self.assert_state('Reopened',False)
        self.assertIn('E04',self.w.round_description.value)
        t=self.timeline(3)
        self.assertIn('E04',t.warning.value)
        self.assertIn('E03',t.warning.value)
        t.resize(747,510)
        t.edit.click()
        ui.APP.processEvents()
        self.assertTrue(t.table.item(2,0).icon().isNull())
        rect=t.table.visualItemRect(t.table.item(2,0))
        self.assertTrue(t.table.viewport().rect().contains(rect.center()))
        self.assertLess(t.confirm.geometry().bottom(),t.pages.height())
        t.reject()
        self.save_frame(wide=True)
        self.assert_state('Verified',True)
        self.assertIn('E04',warnings(self.w.data))

    def test_valid_pass_and_history_anomaly_have_separate_effects(self):
        first=self.save_frame(utc=True,offset=0)
        self.assertFalse(problem(first))
        self.assert_state('Verified',True)
        def inspect(d):
            self.assertIn('Historical',d.intent_tip.text())
            self.assertIn('E03',d.intent_tip.text())
        second=self.save_frame(build=46,history=True,offset=30,check=inspect)
        self.assertEqual(problem(second),'future')
        self.restart()
        self.assert_state('Verified',True)
        self.assertIn('E03',self.w.round_description.value)
        self.assertNotIn('E02',warnings(self.w.data))

    def test_bad_time_failure_keeps_the_observation(self):
        def inspect(d):
            self.assertIn(warning(d.round_entry()),d.intent_tip.text())
            self.assertEqual(d.intent_tip.text().count('E02'),1)
        bad=self.save_frame(offset=60,outcome='persists',check=inspect)
        self.restart()
        self.assert_state('Reopened',False)
        self.assertIn(bad['captured_at'],self.w.round_description.value)
        t=self.timeline(1)
        self.assertEqual(t.table.item(0,2).text(),translated('persists'))

    def test_manual_import_is_named_as_import_not_capture(self):
        d=Retest(self.w,self.w.data)
        d.show()
        self.addCleanup(d.close)
        with patch('panels.now',return_value=(self.signed+timedelta(seconds=5)).isoformat()), \
                patch('workspace.now',return_value=self.signed.isoformat()):
            d.attach(ui.solid(330,620,'#345987'))
            d.version.setText('1.0 (45)')
            ui.select(d.conclusion,'fixed')
            self.assertIn('Imported',d.intent_tip.text())
            self.assertNotIn('Captured after signing',d.intent_tip.text())
            self.assertIn('E02',d.intent_tip.text())
