"""Isolated RC4 dialog regressions, with synthetic data and offscreen Qt only."""
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QWidget
import i18n
from panels import Decision, DecisionPanel, Delivery, Retest, Review
from publication import _load_fonts
from test_audit import APP, issue, solid, subsequent
from workspace import Store, evidence


class PanelChecks(unittest.TestCase):
    def setUp(self):
        _load_fonts()
        self.tmp = tempfile.TemporaryDirectory(prefix='dialogs4-')
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        # Keep preference files and workspaces outside the operator's real data.
        self.addCleanup(i18n._select, i18n.language())
        pref = patch.object(i18n, '_preference', self.folder / '.framelog-language')
        pref.start()
        self.addCleanup(pref.stop)
        i18n._select('en')
        self.w = w = QWidget()
        w.path = self.folder / 'test.sqlite3'
        w.store = Store(w.path)
        w.images = [solid(), solid(color='#458745'), solid(color='#474394')]
        row = issue('NORTH')
        row['evidence'] += [subsequent(), evidence('capture', pending=True, steps='Local only')]
        w.current = w.store.insert(row, w.images)
        w.data = w.store.current(w.current)
        self.addCleanup(self.shutdown)
        errors = patch('panels.warning')
        self.warning = errors.start()
        self.addCleanup(errors.stop)

    def shutdown(self):
        self.w.close()
        self.w.deleteLater()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        self.w.store.db.close()

    def deliver(self):
        dlg = Delivery(self.w, True)
        dlg.show()
        APP.processEvents()
        return dlg

    def generate(self, dlg):
        dlg.prepare()
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()

    def revoke(self, rowid):
        # Simulate an older writer that revokes assignment without a revision bump.
        store = self.w.store
        row = store.current(rowid)
        del row['receipt']
        with store.db:
            store.db.execute('UPDATE issues SET body=? WHERE id=?', (json.dumps(row), rowid))

    def test_inline_shortcuts_and_signature(self):
        panel = DecisionPanel(self.w, self.w.data, refresh=lambda:self.w.data)
        panel.resize(335, 528)
        self.w.resize(335, 528)
        self.w.show()
        panel.show()
        APP.processEvents()
        panel.source.setFocus()
        for field in (panel.basis, panel.conditions, panel.expected, panel.actual,
                      panel.quantity, panel.verdict, panel.reason, panel.reviewer):
            QTest.keyClick(APP.focusWidget(), Qt.Key_Tab)
            self.assertIs(APP.focusWidget(), field)
        calls = []
        panel.committed.connect(lambda d, advance: calls.append((d,advance)))
        self.assertFalse(panel.dirty)
        panel.basis.setPlainText('Revised rule')
        self.assertTrue(panel.dirty)
        panel.verdict.setCurrentIndex(panel.verdict.findData('defect'))
        QTest.keyClick(panel.reviewer, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(calls, [])
        self.assertTrue(self.warning.called)
        self.assertEqual(panel.reviewer.text(),'')
        panel.reviewer.setText('QA 2')
        QTest.keyClick(panel.reviewer, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(len(calls),1)
        record, advance = calls[0]
        self.assertTrue(advance)
        self.assertEqual(record['reviewer'], 'QA 2')
        self.assertEqual(record['history'][0]['reviewer'], self.w.data['reviewer'])
        self.assertEqual(record['basis'], 'Revised rule')
        self.assertFalse(panel.dirty)

    def test_quantity_uses_stable_report_keys(self):
        dlg = Decision(self.w, self.w.data)
        dlg.quantity.setChecked(True)
        dlg.measure.setCurrentIndex(dlg.measure.findData('sku_pieces'))
        dlg.applicable.setChecked(True)
        for key, text in [('before','0'),('requested','1'),('pieces_per_unit','1'),('after','3')]:
            dlg.inputs[key].setText(text)
        dlg.calc.click()
        self.assertEqual(dlg.verdict.currentData(),'rule_mismatch')
        self.assertIn('Observed 3',dlg.reason.toPlainText())
        dlg.reviewer.setText('QA 2')
        i18n.set_language('zh')
        self.assertIn('实际 3',dlg.reason.toPlainText())
        i18n.set_language('en')
        self.assertEqual(dlg.reviewer.text(), 'QA 2')
        dlg.ok.click()
        self.assertEqual(dlg.result(),QDialog.Accepted)
        self.assertFalse(dlg.d['reason_user'])
        self.assertIn('实际 3',dlg.d['reason'])

    def test_literal_reason_and_focus(self):
        dlg = Decision(self.w, self.w.data)
        dlg.show()
        APP.processEvents()
        text = '0 + 1 × 1 = 1，实际 3。'
        dlg.reason.setPlainText(text)
        dlg.reason.setFocus()
        dlg.reviewer.setText('QA 2')
        dlg.reason.selectAll()
        for _ in range(2):
            QTest.mouseClick(dlg.ui_language, Qt.LeftButton)
            APP.processEvents()
            self.assertEqual(dlg.reason.textCursor().selectedText(),text)
            self.assertEqual(dlg.reviewer.text(),'QA 2')
            self.assertIs(APP.focusWidget(),dlg.reason)
        dlg.ok.click()
        self.assertTrue(dlg.d['reason_user'])
        self.assertEqual(dlg.d['reason'], text)

    def test_retest_input_survives_switch(self):
        dlg = Retest(self.w,self.w.data)
        index = dlg.material.findData(2)
        self.assertGreater(index,0)
        dlg.material.setCurrentIndex(index)
        dlg.version.setText('2.0')
        dlg.result.setPlainText('User text 结果')
        dlg.reviewer.setText('QA 2')
        dlg.conclusion.setCurrentIndex(dlg.conclusion.findData('fixed'))
        i18n.set_language('zh')
        self.assertEqual(dlg.material.currentIndex(),index)
        self.assertEqual(dlg.conclusion.currentData(),'fixed')
        self.assertEqual(dlg.result.toPlainText(),'User text 结果')
        self.assertEqual(dlg.reviewer.text(),'QA 2')
        dlg.material.setCurrentIndex(0)
        self.assertEqual(dlg.reviewer.text(),'')
        self.assertEqual(dlg.result.toPlainText(),'')
        dlg.material.setCurrentIndex(index)
        self.assertEqual(dlg.result.toPlainText(),'User text 结果')
        self.assertEqual(dlg.reviewer.text(),'')
        self.assertEqual(dlg.conclusion.currentData(),'uncertain')

    def test_review_language_and_shortcut(self):
        dlg = Review(self.w,self.w.data['evidence'],self.w.images,0)
        dlg.show()
        APP.processEvents()
        dlg.note.setFocus()
        QTest.keyClicks(dlg.note, 'Literal note')
        i18n.set_language('zh')
        self.assertEqual(dlg.note.text(), 'Literal note')
        self.assertFalse(dlg.entries[0]['reviewed'])
        QTest.keyClick(dlg.note, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(dlg.selector.currentIndex(),1)
        self.assertEqual(dlg.entries[0]['note'], 'Literal note')
        self.assertTrue(dlg.entries[0]['reviewed'])
        self.assertFalse(dlg.entries[1]['reviewed'])
        readonly = Review(self.w,dlg.entries,self.w.images,1,True)
        readonly.check()
        self.assertFalse(dlg.entries[1]['reviewed'])

    def test_old_dialogs_ignore_subsequent_evidence_changes(self):
        retest = Retest(self.w, self.w.data)
        review = Review(self.w, self.w.data['evidence'], self.w.images, 0)
        retest.reject()
        review.reject()
        with patch.object(sys, 'excepthook') as unexpected:
            self.w.data['evidence'].pop()
            self.w.images.pop()
            i18n.set_language('zh')
            self.w.data['evidence'].extend([evidence('control'),evidence('control')])
            self.w.images.extend([solid(),solid()])
            i18n.set_language('en')
            unexpected.assert_not_called()

    def test_revoked_row_never_reaches_preview(self):
        other = self.w.store.insert(issue('NORTH'), [solid()])
        dlg = self.deliver()
        dlg.select_all()
        self.assertIn(other, dlg.selected())
        self.revoke(other)
        self.generate(dlg)
        self.assertIsNone(dlg.thread.result)
        self.assertTrue(dlg.thread.error)
        self.assertEqual(dlg.stack.currentIndex(),0)
        self.assertIn('Preview failed',dlg.status.text())
        i18n.set_language('zh')
        self.assertIn('归属',dlg.status.text())
        self.assertNotIn(other,self.deliver().meta)

    def test_revocation_after_render_before_presentation(self):
        dlg = self.deliver()
        dlg.prepare()
        self.assertTrue(dlg.thread.wait(15000))
        self.assertTrue(dlg.thread.result)
        self.revoke(self.w.current)
        APP.processEvents()
        self.assertIsNone(dlg.thread.result)
        self.assertEqual(dlg.stack.currentIndex(),0)
        self.assertTrue(dlg.thread.error)
        self.assertFalse(dlg.save.isVisible())

    def test_close_waits_for_worker_and_switch_keeps_language(self):
        from publication import build
        ready, release = Event(), Event()
        def pause(*args, **kwargs):
            ready.set()
            release.wait(3)
            return build(*args, **kwargs)
        dlg = self.deliver()
        with patch('panels.build',side_effect=pause):
            dlg.prepare()
            self.assertTrue(ready.wait(3))
            try:
                i18n.set_language('zh')
                self.assertIn('生成',dlg.status.text())
                self.assertEqual(dlg.thread.language,'en')
                dlg.reject()
                self.assertIn('取消',dlg.status.text())
                self.assertTrue(dlg.thread.isInterruptionRequested())
                self.assertTrue(dlg.isVisible())
            finally:
                release.set()
                self.assertTrue(dlg.thread.wait(15000))
                APP.processEvents()
        self.assertFalse(dlg.isVisible())
        self.assertIsNone(dlg.dest)
        self.assertIsNone(dlg.thread.result)

    def test_no_advance_shortcut_without_project(self):
        panel = DecisionPanel(None, self.w.data)
        self.addCleanup(panel.deleteLater)
        panel.next_button.setEnabled(False)
        panel.show()
        panel.reviewer.setFocus()
        APP.processEvents()
        commits = []
        panel.committed.connect(lambda d, advance: commits.append(advance))
        QTest.keyClick(panel.reviewer, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(commits,[])
        QTest.keyClick(panel.reviewer, Qt.Key_Return, Qt.ControlModifier)
        self.assertEqual(commits,[False])

    def test_shortcut_and_user_choices_move_focus_without_signing(self):
        panel = DecisionPanel(None, self.w.data)
        self.addCleanup(panel.deleteLater)
        panel.resize(335,520)
        panel.show()
        panel.reason.setFocus()
        APP.processEvents()
        panel.source.setCurrentIndex(panel.source.findData('customer'))
        self.assertTrue(panel.reason.hasFocus())
        QTest.keyClick(panel.reason, Qt.Key_1, Qt.ControlModifier)
        self.assertEqual(panel.source.currentData(), 'requirement')
        self.assertTrue(panel.basis.hasFocus())
        panel.basis.setPlainText('SPEC-R2')
        QTest.keyClick(panel.basis, Qt.Key_2, Qt.ControlModifier)
        self.assertEqual(panel.verdict.currentData(), 'defect')
        self.assertTrue(panel.reviewer.hasFocus())
        self.assertFalse(panel.reviewer.text())
        panel.verdict.setFocus()
        QTest.keyClick(panel.verdict, Qt.Key_Home)
        self.assertTrue(panel.reason.hasFocus())
        panel.source.setFocus()
        QTest.keyClick(panel.source, Qt.Key_Down)
        self.assertTrue(panel.basis.hasFocus())
        self.assertEqual(panel.basis.toPlainText(), 'SPEC-R2')
        panel.close()

    def test_retest_focus_tracks_import_and_explicit_verdict(self):
        retest = Retest(self.w, self.w.data)
        retest.show()
        APP.processEvents()
        retest.steps.setFocus()
        retest.attach(solid())
        self.assertTrue(retest.version.hasFocus())
        retest.version.setText('2.1')
        retest.conclusion.setCurrentIndex(2)
        self.assertTrue(retest.version.hasFocus())
        retest.conclusion.setFocus()
        QTest.keyClick(retest.conclusion, Qt.Key_End)
        self.assertTrue(retest.reviewer.hasFocus())
        self.assertEqual(retest.reviewer.text(),'')
        self.assertEqual(retest.conclusion.currentData(),'fixed')

    def test_moved_project_invalidates_unselected_anchor(self):
        other = self.w.store.insert(issue('NORTH'), [solid()])
        dlg = self.deliver()
        dlg.rows.item(0).setCheckState(Qt.Unchecked)
        dlg.rows.item(1).setCheckState(Qt.Checked)
        self.assertEqual(dlg.selected(), [other])
        self.revoke(self.w.current)
        self.generate(dlg)
        self.assertTrue(dlg.thread.error)
        self.assertIsNone(dlg.thread.result)
        self.assertEqual(self.deliver().selected(),[])
        self.assertFalse(self.deliver().meta)

    def test_export_language_and_write_race(self):
        dlg = self.deliver()
        dlg.scope.setText('User text 范围')
        dlg.lang.setCurrentIndex(0)
        self.generate(dlg)
        self.assertFalse(dlg.thread.error)
        dlg.files.setCurrentIndex(1)
        payload = dlg.package
        preview = dlg.photo.img.copy()
        i18n.set_language('zh')
        self.assertEqual(dlg.lang.currentIndex(),0)
        self.assertEqual(dlg.scope.text(),'User text 范围')
        self.assertEqual(dlg.files.currentIndex(),1)
        self.assertEqual(dlg.photo.img,preview)
        self.assertEqual(dlg.package,payload)
        self.assertIn('NORTH', dlg.context.value)
        self.assertIn('1',dlg.quantity.text())
        target = self.folder / 'stale.zip'
        def revoke(*args):
            self.revoke(self.w.current)
            return str(target)
        with patch.object(dlg,'choose_destination',side_effect=revoke):
            dlg.save.click()
        self.assertFalse(target.exists())
        self.assertTrue(self.warning.called)


if __name__ == '__main__':
    unittest.main()
