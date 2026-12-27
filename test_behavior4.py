"""RC4 cross-feature checks. Only synthetic, offscreen workspaces are used."""
from contextlib import ExitStack
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

import i18n
from framelog import Studio
from panels import Decision
from test_audit import APP, STAMP, issue, solid, subsequent
from workspace import can_verify, confirmed, evidence, validate_delivery


class BehaviorTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(tempfile.TemporaryDirectory(prefix='behavior4-'))
        self.path = Path(folder) / 'cases.sqlite3'
        stack.enter_context(patch.object(QApplication, 'clipboard'))
        for key in ('exec', 'warning', 'critical'):
            stack.enter_context(patch.object(QMessageBox, key, return_value=QMessageBox.No))
        self.errors = []
        stack.enter_context(patch.object(sys, 'excepthook', side_effect=lambda *args:
                                         self.errors.extend(traceback.format_exception(*args))))
        stack.enter_context(patch.object(i18n, '_preference', None))
        self.addCleanup(i18n._select, i18n.language())
        i18n.init_language(self.path.parent)
        self.w = Studio(self.path, False)
        self.addCleanup(self.cleanup)
        self.w.show()
        APP.processEvents()

    def cleanup(self):
        w = self.w
        w.delay.stop()
        w.dirty = False
        w.exit_assessment()
        self.assertTrue(w.close())
        w.deleteLater()
        APP.sendPostedEvents(w, QEvent.DeferredDelete)
        APP.processEvents()
        self.assertFalse(self.errors, ''.join(self.errors))

    def verified(self, *, marked=False, size=128):
        d = issue('A')
        d['evidence'].append(subsequent(verdict='fixed'))
        d['status'] = 'Verified'
        if marked:
            d['evidence'][0]['marks'] = [['box', .1, .3, .5, .9], ['mask', .6, .2, .9, .4],
                                         ['ignore', .1, .1, .5, .2]]
            for entry in d['evidence']:
                entry.update(reviewed=True, reviewed_at=STAMP)
        i = self.w.store.insert(d, [solid(), solid(w=size, color='#4fb197')])
        self.w.show_case(i)
        self.assertTrue(can_verify(self.w.data))
        return i

    def resign(self, editor):
        editor.verdict.setCurrentIndex(editor.verdict.findData('not_defect'))
        self.assertEqual(editor.reviewer.text(), '')
        editor.reviewer.setText('Second QA')
        editor.ok.click()

    def check_reassessment(self, i):
        self.assertIsNone(self.w.assessment)
        self.assertFalse(self.w.dirty)
        d = self.w.store.current(i)
        self.assertFalse(can_verify(d))
        self.assertEqual(d['status'], 'Pending')
        self.assertEqual(d['decision'], 'not_defect')
        self.assertEqual(d['reviewer'], 'Second QA')
        self.assertEqual(d['history'][-1]['decision'], 'defect')
        self.assertEqual(d['history'][-1]['decided_at'], STAMP)
        self.assertEqual(d['evidence'][-1]['conclusion'], 'fixed')

    def test_change_only_verdict_on_verified_issue_inline(self):
        i = self.verified()
        self.w.edit_assessment()
        self.resign(self.w.assessment)
        self.check_reassessment(i)

    def test_change_only_verdict_on_verified_issue_modal(self):
        i = self.verified()

        def interact(dialog):
            self.resign(dialog)
            return QDialog.result(dialog)

        with patch.object(Decision, 'exec', interact):
            self.w.decide()
        self.check_reassessment(i)

    def test_unchanged_and_reviewer_only_preserve_tested_facts(self):
        i = self.verified()
        w = self.w
        w.edit_assessment()
        w.lang_button.click()
        w.assessment.ok.click()
        first = w.store.current(i)
        self.assertEqual(first['history'], [])
        self.assertEqual(first['decided_at'], STAMP)
        w.edit_assessment()
        w.assessment.reviewer.setText('QA2')
        w.assessment.ok.click()
        second = w.store.current(i)
        self.assertEqual(second['status'], 'Verified')
        self.assertTrue(can_verify(second))
        self.assertEqual(second['reviewer'], 'QA2')
        self.assertEqual(len(second['history']), 1)
        self.assertEqual(second['history'][0]['reviewer'], first['reviewer'])

    def test_reuse_marks_once_then_undo_redo_across_saves(self):
        i = self.verified(marked=True)
        w = self.w
        original = deepcopy(w.data['evidence'][0]['marks'])
        validate_delivery(*w.store.load(i))
        w.jump(1)
        w.board.setFocus()
        APP.processEvents()
        self.assertTrue(w.can_reuse_marks())
        QTest.keyClick(w.board, Qt.Key_M, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(w.board.marks, original)
        self.assertIsNot(w.board.marks[1], w.data['evidence'][0]['marks'][1])
        self.assertFalse(w.can_reuse_marks())
        QTest.keyClick(w.board, Qt.Key_M, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(len(w.board.undo_stack), 1)
        self.assertTrue(w.persist())
        self.assertTrue(can_verify(w.store.current(i)))
        with self.assertRaises(ValueError):
            validate_delivery(*w.store.load(i))
        w.jump(0)
        w.jump(1)
        w.lang_button.click()
        QTest.keyClick(w.board, Qt.Key_Z, Qt.ControlModifier)
        self.assertTrue(w.persist())
        self.assertEqual([e['marks'] for e in w.store.current(i)['evidence']], [original, []])
        with self.assertRaises(ValueError):
            validate_delivery(*w.store.load(i))
        w.redo.click()
        self.assertTrue(w.persist())
        w.show_case(i)
        self.assertEqual([e['marks'] for e in w.data['evidence']], [original, original])
        self.assertFalse(any(e['reviewed'] for e in w.data['evidence']))

    def test_marks_do_not_spread_to_mismatched_control_or_candidate(self):
        self.verified(marked=True, size=129)
        w = self.w
        w.jump(1)
        self.assertFalse(w.can_reuse_marks())
        w.apply_initial_marks()
        self.assertFalse(w.board.marks)
        d = issue('A')
        d['evidence'][0]['marks'] = [['mask', .1, .1, .9, .9]]
        d['evidence'] += [evidence('control'), evidence('capture', pending=True)]
        w.show_case(w.store.insert(d, [solid(), solid(), solid()]))
        for j in (1, 2):
            w.jump(j)
            self.assertFalse(w.can_reuse_marks())
            w.apply_initial_marks()
            self.assertFalse(w.board.marks)
        self.assertFalse(w.dirty)

    def test_cancel_assessment_retains_independent_annotations(self):
        i = self.verified(marked=True)
        w = self.w
        w.jump(1)
        w.edit_assessment()
        w.assessment.basis.setPlainText('Unconfirmed edits')
        w.reapply.click()
        self.assertTrue(w.persist())
        w.lang_button.click()
        w.assessment.cancel.click()
        w.show_case(i)
        self.assertTrue(w.data['evidence'][1]['marks'])
        self.assertTrue(can_verify(w.data))
        self.assertEqual(w.data['basis'], issue()['basis'])
        self.assertEqual(w.data['decided_at'], STAMP)

    def test_signed_assessment_keeps_concurrent_canvas_edits(self):
        i = self.verified(marked=True)
        w = self.w
        w.jump(1)
        w.edit_assessment()
        w.reapply.click()
        self.assertTrue(w.persist())
        self.resign(w.assessment)
        self.check_reassessment(i)
        self.assertTrue(w.store.current(i)['evidence'][1]['marks'])
        with self.assertRaises(ValueError):
            validate_delivery(*w.store.load(i))
        w.undo.click()
        self.assertTrue(w.persist())
        self.assertFalse(w.store.current(i)['evidence'][1]['marks'])

    def test_cancel_after_failed_signature_does_not_later_commit_it(self):
        i = self.verified(marked=True)
        w = self.w
        w.jump(1)
        w.edit_assessment()
        w.reapply.click()
        with patch.object(w.store, 'save', side_effect=OSError('Disk full')):
            self.resign(w.assessment)
        self.assertEqual(w.store.current(i)['decision'], 'defect')
        self.assertIsNotNone(w.assessment)
        w.assessment.cancel.click()
        w.new()
        self.assertNotEqual(w.current, i)
        saved = w.store.current(i)
        self.assertEqual(saved['decision'], 'defect')
        self.assertEqual(saved['decided_at'], STAMP)
        self.assertEqual(saved['history'], [])
        self.assertTrue(saved['evidence'][1]['marks'])
        self.assertTrue(can_verify(saved))

    def test_retry_failed_signature_preserves_draft_and_writes_history_once(self):
        i = self.verified()
        w = self.w
        w.edit_assessment()
        with patch.object(w.store, 'save', side_effect=OSError('Disk full')):
            self.resign(w.assessment)
        self.assertIsNotNone(w.assessment)
        w.lang_button.click()
        self.assertEqual(w.assessment.reviewer.text(), 'Second QA')
        self.assertEqual(w.assessment.verdict.currentData(), 'not_defect')
        w.assessment.ok.click()
        self.check_reassessment(i)
        self.assertEqual(len(w.store.current(i)['history']), 1)

    def test_immediate_commit_keeps_unsaved_diff_threshold(self):
        i = self.verified()
        w = self.w
        w.edit_assessment()
        w.switch(3)
        self.assertTrue(w.limit.isVisible() and w.limit.isEnabled())
        w.limit.setValue(42)
        self.assertTrue(w.dirty)
        self.resign(w.assessment)
        self.check_reassessment(i)
        self.assertEqual(w.limit.value(), 42)
        self.assertEqual(w.board.tolerance, 42)
        self.assertEqual(w.store.current(i)['threshold'], 42)

    def test_confirm_and_next_keeps_signature_on_original_only(self):
        i = self.verified()
        w = self.w
        w.board.setFocus()
        APP.processEvents()
        QTest.keyClick(w.board, Qt.Key_J, Qt.ControlModifier)
        editor = w.assessment
        self.assertIsNotNone(editor)
        editor.verdict.setCurrentIndex(editor.verdict.findData('not_defect'))
        editor.reviewer.setFocus()
        QTest.keyClicks(editor.reviewer, 'Second QA')
        QTest.keyClick(editor.reviewer, Qt.Key_Return, Qt.ControlModifier | Qt.ShiftModifier)
        self.check_reassessment(i)
        self.assertNotEqual(w.current, i)
        fresh = w.store.current(w.current)
        self.assertTrue(confirmed(fresh))
        self.assertEqual(fresh['project'], 'A')
        self.assertEqual(fresh['decision'], 'needs_context')
        self.assertFalse(any(fresh[k] for k in ('reviewer', 'history', 'decided_at', 'steps', 'evidence')))

    def test_record_and_assess_shortcut_keeps_project_as_draft(self):
        w = self.w
        i = w.current
        field = w.fields['project']
        field.setFocus()
        APP.processEvents()
        QTest.keyClicks(field, 'CLIENT')
        QTest.keyClick(field, Qt.Key_Return, Qt.ControlModifier)
        self.assertIsNotNone(w.assessment)
        self.assertFalse(w.assessment.next_button.isEnabled())
        w.assessment.cancel.click()
        current = w.store.current(i)
        self.assertEqual(current['status'], 'Recorded')
        self.assertFalse(confirmed(current))
        self.assertFalse(field.isReadOnly())

    def test_cancel_clear_then_confirm_and_undo(self):
        i = self.verified(marked=True)
        w = self.w
        first = deepcopy(w.data['evidence'][0])
        with patch.object(w, 'confirm', return_value=False):
            w.clearbtn.click()
        self.assertEqual(w.data['evidence'][0], first)
        with patch.object(w, 'confirm', return_value=True):
            w.clearbtn.click()
        self.assertTrue(w.persist())
        self.assertEqual(w.store.current(i)['evidence'][0]['marks'], [])
        with self.assertRaises(ValueError):
            validate_delivery(*w.store.load(i))
        w.undo.click()
        self.assertTrue(w.persist())
        self.assertEqual(w.store.current(i)['evidence'][0]['marks'], first['marks'])
        self.assertFalse(w.store.current(i)['evidence'][0]['reviewed'])

    def test_delete_cancel_then_delete_active_and_archived_photos(self):
        w = self.w
        i = w.store.insert(issue('A'), [solid()])
        w.show_case(i)
        with patch.object(w, 'confirm', return_value=True):
            w.replace(solid(color='#e23235'))
        query = 'SELECT COUNT(*) FROM pictures WHERE owner=?'
        self.assertEqual(w.store.db.execute(query, (i,)).fetchone()[0], 2)
        w.fields['title'].setPlainText('Pending edit')
        with patch.object(w, 'confirm', return_value=False):
            w.remove()
        self.assertEqual(w.current, i)
        self.assertEqual(w.store.current(i)['title'], 'Pending edit')
        with patch.object(w, 'confirm', return_value=True):
            w.remove()
        self.assertNotEqual(w.current, i)
        self.assertEqual(w.store.db.execute(query, (i,)).fetchone()[0], 0)
        self.assertFalse(w.delay.isActive())
        self.assertFalse(w.board.undo_stack)
        with self.assertRaises(ValueError):
            w.store.current(i)

    def test_delete_last_issue_returns_to_blank_unconfirmed_issue(self):
        w = self.w
        i = w.current
        w.replace(solid())
        with patch.object(w, 'confirm', return_value=True):
            w.remove()
        self.assertNotEqual(w.current, i)
        self.assertFalse(confirmed(w.data))
        self.assertFalse(w.images)
        self.assertEqual(len(w.store.list()), 1)
        self.assertFalse(w.store.db.execute('SELECT 1 FROM pictures').fetchall())

    def test_delete_with_project_filter_does_not_jump_to_different_client(self):
        w = self.w
        older = w.store.insert(issue('A'), [solid()])
        target = w.store.insert(issue('A'), [solid()])
        w.store.insert(issue('B'), [solid()])
        w.pinned = 'A'
        w.show_case(target)
        with patch.object(w, 'confirm', return_value=True):
            w.remove()
        self.assertEqual(w.current, older)
        self.assertEqual(w.history.currentItem().data(Qt.UserRole), older)
        self.assertFalse(w.outside.isVisible())

    def test_delete_rechecks_revision_after_confirmation(self):
        i = self.verified()
        w = self.w

        def confirm(message):
            new = w.store.current(i)
            new['note'] = 'Saved elsewhere'
            w.store.save(i, new)
            return True

        with patch.object(w, 'confirm', confirm):
            w.remove()
        self.assertEqual(w.current, i)
        self.assertEqual(w.store.current(i)['note'], 'Saved elsewhere')
        self.assertEqual(len(w.store.load(i)[1]), 2)

    def test_delete_only_matching_issue_restores_consistent_list(self):
        w = self.w
        target = w.store.insert(issue('A'), [solid()])
        other = w.store.insert(issue('B'), [solid()])
        w.pinned = 'A'
        w.show_case(target)
        with patch.object(w, 'confirm', return_value=True):
            w.remove()
        self.assertEqual(w.current, other)
        self.assertEqual(w.history.currentItem().data(Qt.UserRole), other)
        self.assertFalse(w.pinned)
        self.assertFalse(w.outside.isVisible())

    def test_language_keeps_recovery_actions_after_save_conflict(self):
        i = self.verified()
        w = self.w
        newer = w.store.current(i)
        newer['note'] = 'Saved elsewhere'
        w.store.save(i, newer)
        w.fields['title'].setPlainText('Local draft')
        self.assertFalse(w.persist())
        self.assertTrue(w.recover.isVisible() and w.rescue.isVisible())
        w.lang_button.click()
        self.assertTrue(w.recover.isVisible() and w.rescue.isVisible())
        with patch.object(w, 'confirm', return_value=True):
            w.rescue.click()
        self.assertNotEqual(w.current, i)
        self.assertFalse(confirmed(w.store.current(w.current)))
        self.assertEqual(w.store.current(w.current)['title'], 'Local draft')
        self.assertEqual(w.store.current(i)['note'], 'Saved elsewhere')
        self.assertNotEqual(w.store.current(i)['title'], 'Local draft')


class CaptureLifecycleTests(unittest.TestCase):
    def test_offscreen_survives_capture_collection_and_studio_reopen(self):
        import gc
        from PySide6.QtGui import QGuiApplication
        from capture import CaptureDialog

        self.assertEqual(QGuiApplication.platformName(), 'offscreen')
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(QApplication, 'clipboard'))
        stack.enter_context(patch.object(QMessageBox, 'warning', return_value=QMessageBox.No))
        stack.enter_context(patch.object(i18n, '_preference', None))
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='capture-gc-')))
        stack.callback(i18n._select, i18n.language())
        i18n.init_language(folder)

        def open_and_close():
            # Standalone owners may keep a reference to their dialog until GC.
            # No target is selected and no screen pixels are requested.
            owner = {}
            dialog = owner['dialog'] = CaptureDialog(None, lambda frames: owner.update(saved=frames))
            dialog.hotkey_check.setChecked(False)
            dialog.show()
            APP.processEvents()
            self.assertTrue(dialog.close())
            APP.processEvents()

        for _ in range(10):
            open_and_close()
        gc.collect()
        APP.sendPostedEvents(None, QEvent.DeferredDelete)
        APP.processEvents()
        self.assertTrue(QGuiApplication.screens())
        self.assertFalse(QGuiApplication.primaryScreen().availableGeometry().isEmpty())

        w = Studio(folder / 'cases.sqlite3', False)
        try:
            w.show()
            APP.processEvents()
            i = w.store.insert(issue('A'), [solid()])
            w.show_case(i)
            w.edit_assessment()
            editor = w.assessment
            editor.verdict.setCurrentIndex(editor.verdict.findData('not_defect'))
            editor.reviewer.setText('Second QA')
            w.lang_button.click()
            APP.processEvents()
            self.assertTrue(i18n.zh())
            self.assertEqual(editor.reviewer.text(), 'Second QA')
            editor.ok.click()
            self.assertIsNone(w.assessment)
            self.assertEqual(w.store.current(i)['decision'], 'not_defect')
            self.assertEqual(w.store.current(i)['reviewer'], 'Second QA')
        finally:
            w.exit_assessment()
            w.close()
            w.deleteLater()
            APP.sendPostedEvents(w, QEvent.DeferredDelete)
            APP.processEvents()


if __name__ == '__main__':
    unittest.main()
