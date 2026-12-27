"""Signed-round previews and status history in the real Qt forms, using synthetic images."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from android_meta import append_capture, snapshot
from closure9 import audit_text, preview
import i18n
from panels import Retest
from timeline6 import Timeline
import test_ui7 as ui
import workspace


class RetestApprovalUI(TestCase):
    def setUp(self):
        self.t=ui.fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.owner=ui.prepare(self.t)
        self.w=self.t.w

    def form(self, index=None):
        d=Retest(self.w,self.w.data)
        if index is not None:
            d.material.setCurrentIndex(d.material.findData(index))
        d.show()
        self.addCleanup(d.close)
        return d

    def restart(self):
        self.t.restart()
        self.w=self.t.w
        self.w.open_case(self.owner)

    def sign(self, index, check=None):
        def run(dialog):
            dialog.show()
            ui.fill(dialog)
            if check:check(dialog)
            dialog.ok.click()
            self.assertEqual(QDialog.result(dialog),1)
            return 1
        with patch.object(Retest,'exec',run):
            self.w.retest(index)
        ui.APP.processEvents()
        self.t.warning.assert_not_called()

    def hold(self, status='Reopened'):
        self.sign(ui.capture(self.t,45))
        self.assertEqual(self.w.data['status'],'Verified')
        ui.select(self.w.fields['status'],status)
        ui.APP.processEvents()
        self.assertTrue(self.w.persist())
        self.restart()
        self.assertEqual(self.w.data['status'],status)

    def test_preview_uses_real_draft_and_retains_existing_warnings(self):
        first=ui.capture(self.t,41)
        last=ui.capture(self.t,45)
        original=deepcopy(self.w.data['evidence'])
        seen=[]
        def inspect(d,entry):
            seen.append(deepcopy(entry))
            return 'Review the overall status.'
        with patch('closure9.preview',side_effect=inspect):
            x=self.form(first)
            self.assertIn('earlier',x.intent_tip.text().lower())
            self.assertIn('Review the overall status.',x.intent_tip.text())
            ui.fill(x,True)
            self.assertEqual(seen[-1]['intent'],'history')
            self.assertIn('Historical',x.intent_tip.text())
            self.assertIn('Review the overall status.',x.intent_tip.text())
            self.assertEqual(seen[-1]['conclusion'],'fixed')
            self.assertEqual(seen[-1]['uid'],original[first]['uid'])
            self.assertEqual(seen[-1]['captured_at'],original[first]['time'])
            x.material.setCurrentIndex(x.material.findData(last))
            self.assertEqual(seen[-1]['intent'],'current')
            self.assertEqual(seen[-1]['conclusion'],'uncertain')
            self.assertEqual(seen[-1]['reviewer'],'')
            ui.fill(x,False,'persists')
            x.conditions.setText('Portrait · Guest')
            x.result.setPlainText('All rows still exported')
            x.reviewer.setText('Signed by second tester')
            self.assertEqual(seen[-1]['conclusion'],'persists')
            x.ok.click()
            before,after=seen[-1].copy(),x.entry.copy()
            for data in (before,after):data.pop('time')
            self.assertEqual(before,after)
            self.assertEqual(original,self.w.data['evidence'])

    def test_import_identity_survives_typing_and_changes_on_replacement(self):
        x=self.form()
        x.attach(ui.solid(360,640,'#ad4056'))
        old=x.round_entry()
        x.version.setText('47')
        x.intent.setCurrentIndex(1)
        current=x.round_entry()
        self.assertEqual(current['uid'],old['uid'])
        self.assertEqual(current['imported_at'],old['imported_at'])
        self.assertNotIn('captured_at',current)
        x.attach(ui.solid(720,360,'#357825'))
        self.assertNotEqual(x.round_entry()['uid'],old['uid'])
        self.assertEqual(x.round_entry()['orientation'],'landscape')

    def test_queued_older_preview_status_history_and_restart(self):
        idx=ui.capture(self.t,41)
        self.hold()
        def inspect(x):
            tip=preview(x.d,x.round_entry())
            self.assertTrue(tip)
            self.assertIn(tip,x.intent_tip.text())
            self.assertIn('will not replace',x.intent_tip.text())
            x.intent.setCurrentIndex(1)
            history=preview(x.d,x.round_entry())
            self.assertTrue(history)
            self.assertIn(history,x.intent_tip.text())
            self.assertIn('Historical',x.intent_tip.text())
            i18n._select('zh')
            note=preview(x.d,x.round_entry())
            self.assertTrue(note)
            self.assertIn(note,x.intent_tip.text())
            self.assertNotEqual(note,history)
            i18n._select('en')
            ui.fill(x)
        self.sign(idx,inspect)
        self.restart()
        self.assertEqual(self.w.data['status'],'Reopened')
        t=Timeline(self.w,self.w.data)
        t.show()
        self.addCleanup(t.close)
        self.assertTrue(t.history.isVisible())
        t.history.click()
        for lang in ['en','zh']:
            i18n._select(lang)
            audit=audit_text(self.w.data)
            self.assertTrue(audit)
            for line in audit.splitlines():
                self.assertIn(' '.join(line.split()),' '.join(t.browser.toPlainText().split()))
        self.assertFalse(t.view.isEnabled())
        t.history.click()
        self.assertTrue(t.view.isEnabled())
        i18n._select('en')

    def test_invalid_capture_and_manual_status_warnings_coexist(self):
        self.hold()
        append_capture(self.w,snapshot(self.owner,self.w.data),
                       self.t.mobile_shot(code='45'),'2026-12-23T10:01:00+08:00')
        def inspect(x):
            self.assertIn('Capture must follow',x.intent_tip.text())
            self.assertIn('Reopened',x.intent_tip.text())
            i18n._select('zh')
            self.assertIn('初测后取证',x.intent_tip.text())
            self.assertIn('重开',x.intent_tip.text())
            i18n._select('en')
        self.sign(len(self.w.images)-1,inspect)
        self.assertEqual(self.w.data['status'],'Reopened')
        self.restart()
        self.assertEqual(self.w.data['status'],'Reopened')

    def test_scope_preview_explains_retained_status(self):
        self.hold('Pending')
        t=Timeline(self.w,self.w.data)
        t.show()
        self.addCleanup(t.close)
        self.assertIn('Status retained',t.warning.value)
        t.edit.click()
        self.assertTrue(t.valid)
        self.assertIn('retained status',t.rule.text())
        self.assertIn('Pending retest  →  Pending retest',t.impact.toPlainText())
        self.assertFalse(t.save.isEnabled())
        t.back.click()
        self.assertFalse(t.editing)
        t.history.click()
        self.assertIn('Return to details',t.note.text())

    def test_rc8_later_queued_same_build_does_not_flip_live_selector(self):
        first=ui.capture(self.t,45)
        queued=ui.capture(self.t,45)
        uid=self.w.data['evidence'][queued]['uid']
        self.sign(first)
        self.assertEqual(self.w.data['status'],'Verified')
        # Build a synthetic RC8 row. Before RC9 a manual status was stored
        # directly on the issue, without an accompanying closure history.
        self.w.open_case(self.t.clean)
        with self.w.store.db as db:
            db.execute("UPDATE issues SET body=json_set(body,'$.status','Reopened') WHERE id=?",
                       (self.owner,))
        self.restart()
        self.assertEqual(self.w.data['status'],'Reopened')
        idx=next(j for j,x in enumerate(self.w.data['evidence']) if x['uid']==uid)
        self.sign(idx,lambda x:self.assertIn('Reopened',x.intent_tip.text()))
        self.assertEqual(self.w.store.current(self.owner)['status'],'Reopened')
        self.assertEqual(self.w.data['status'],'Reopened')
        self.assertEqual(self.w.fields['status'].currentData(),'Reopened')
        self.w.fields['title'].setPlainText('New wording for the same issue')
        self.assertTrue(self.w.persist())
        self.restart()
        self.assertEqual(self.w.data['status'],'Reopened')

    def test_related_new_capture_after_hold(self):
        self.hold('Pending')
        QTest.qWait(15)
        append_capture(self.w,snapshot(self.owner,self.w.data),
                       self.t.mobile_shot(code='45'),workspace.now())
        def inspect(x):
            tip=preview(x.d,x.round_entry())
            self.assertTrue(tip)
            self.assertIn(tip,x.intent_tip.text())
            self.assertNotIn('will not replace',x.intent_tip.text())
        self.sign(len(self.w.images)-1,inspect)
        self.restart()
        self.assertEqual(self.w.data['status'],'Verified')
        self.assertTrue(audit_text(self.w.data))

    def test_history_is_plain_text_and_scope_is_still_visible(self):
        self.sign(ui.capture(self.t,45))
        from outcomes import propose
        uid=self.w.data['evidence'][-1]['uid']
        case=propose(self.w.data,uid,[uid],'Signed scope','QA owner')
        note='<img src="hidden"> & <b>untrusted reason</b>'+'\n'+'E02'
        with patch('closure9.audit_text',return_value=note):
            t=Timeline(self.w,case)
            t.show()
            self.addCleanup(t.close)
            t.history.click()
            text=t.browser.toPlainText()
            self.assertIn(note.splitlines()[0],text)
            self.assertIn('Signed scope',text)
            self.assertIn('QA owner',text)
