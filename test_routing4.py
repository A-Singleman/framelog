"""RC4 customer isolation. Offscreen Qt, fresh databases and a fake clipboard.

See ../qa/routing4 for retained customer packages and independent PDF readback.
"""
from contextlib import closing, ExitStack
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import traceback
import unittest
from unittest.mock import patch
from zipfile import ZipFile

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox

import i18n
from framelog import Studio
from panels import Decision, Delivery, Retest, Review
from publication import build, summary
from test_audit import APP, STAMP, issue, solid
from workspace import Store, confirmed


class RoutingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='routing 归属 ')
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).resolve() / 'cases.sqlite3'
        self.errors = []
        guards = ExitStack()
        self.addCleanup(guards.close)
        guards.enter_context(patch.object(sys, 'excepthook', side_effect=lambda *args:
                                          self.errors.extend(traceback.format_exception(*args))))
        for method in ('warning', 'exec'):
            guards.enter_context(patch.object(QMessageBox, method, return_value=QMessageBox.No))
        self.clip = guards.enter_context(patch.object(QApplication, 'clipboard')).return_value
        guards.enter_context(patch.object(i18n, '_preference', None))
        self.addCleanup(i18n._select, i18n.language())
        i18n.init_language(self.path.parent)
        self.w = None
        self.addCleanup(self.cleanup_window)
        self.open_window()
        self.client = self.w.store.insert(issue('NORTH'), [solid(color='#175f93')])
        self.w.new()
        self.other = self.w.current
        self.w.replace(solid(color='#dc55ab'))
        for key, text in dict(title='TULIP8391', steps='Open local file', actual='Private result',
                              environment='Lab only', version='1.0').items():
            field = self.w.fields[key]
            (field.setPlainText if hasattr(field, 'setPlainText') else field.setText)(text)
        self.w.status_choice('Recorded')
        self.assertTrue(self.w.save())
        self.project.setFocus()
        APP.processEvents()

    @property
    def project(self):
        return self.w.fields['project']

    def open_window(self, owner=None):
        self.w = Studio(self.path, False)
        self.w.show()
        if owner is not None:
            self.w.show_case(owner)
        APP.processEvents()

    def close_window(self):
        self.assertTrue(self.w.close())
        self.w.deleteLater()
        APP.sendPostedEvents(self.w, QEvent.DeferredDelete)
        self.w = None
        APP.processEvents()

    def cleanup_window(self):
        if self.w is not None:
            self.w.dirty = False
            self.close_window()
        self.assertFalse(self.errors, ''.join(self.errors))

    def raw(self, i):
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)) as db:
            d = json.loads(db.execute('SELECT body FROM issues WHERE id=?', (i,)).fetchone()[0])
            images = dict(db.execute('SELECT uid,png FROM pictures WHERE owner=?', (i,)))
        self.assertCountEqual(images, [e['uid'] for e in d['evidence'] + d['archived']])
        if i == self.other:
            self.assertEqual(d['title'], 'TULIP8391')
            self.assertEqual(QImage.fromData(images[d['evidence'][0]['uid']]).pixelColor(0, 0).name(),
                             '#dc55ab')
        return d

    def pending(self, project='NORTH', i=None):
        d = self.raw(i or self.other)
        self.assertEqual(d['project'], project)
        self.assertTrue(d.get('project_draft'))
        self.assertFalse(d.get('owner_project'))
        self.assertFalse(d.get('receipt'))
        self.assertFalse(confirmed(d))

    def type_prefix(self, wait=0):
        self.project.setFocus()
        QTest.keyClicks(self.project, 'NORTH')
        self.assertEqual(self.project.text(), 'NORTH')
        if wait:
            QTest.qWait(wait)
            self.pending()
        self.assertFalse(self.project.isReadOnly())

    def select_client(self):
        history = self.w.history
        item = next(history.item(n) for n in range(history.count())
                    if history.item(n).data(Qt.UserRole) == self.client)
        history.scrollToItem(item)
        QTest.mouseClick(history.viewport(), Qt.LeftButton, Qt.NoModifier,
                         history.visualItemRect(item).center())
        APP.processEvents()
        self.assertEqual(self.w.current, self.client)

    def check_exports(self):
        self.w.show_case(self.client)
        for brief in (False, True):
            dlg = Delivery(self.w, True)
            dlg.show()
            APP.processEvents()
            self.assertEqual(dlg.selected(), [self.client])
            self.assertEqual(list(dlg.meta), [self.client])
            dlg.include_drafts.setChecked(True)
            dlg.all_button.click()
            if not dlg.selected():
                dlg.all_button.click()
            self.assertEqual(dlg.selected(), [self.client])
            dlg.format.setCurrentIndex(2 if brief else 0)
            dlg.make.click()
            self.assertTrue(dlg.thread.wait(15000))
            APP.processEvents()
            self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
            self.assertEqual(dlg.first_page - 1, 0 if brief else 1)
            dlg.files.setCurrentIndex(0)
            self.assertNotIn('TULIP8391', dlg.md.toPlainText())
            self.assertIn(f'FL-{self.client:04}', dlg.md.toPlainText())
            output = self.path.with_name('brief.pdf' if brief else 'report.zip')
            with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(output), '')):
                dlg.save.click()
            if brief:
                self.assertEqual(output.read_bytes(), dlg.archive.read('report.pdf'))
            else:
                self.assertEqual(output.read_bytes(), dlg.package)
                with ZipFile(output) as archive:
                    name = f'FL-{self.client:04}/evidence-01.png'
                    self.assertCountEqual(archive.namelist(), ['report.md', 'report.pdf', name])
                    self.assertEqual(archive.read('report.md').decode(), dlg.md.toPlainText())
                    self.assertEqual(QImage.fromData(archive.read(name)).pixelColor(0, 0).name(), '#175f93')
            dlg.close()

    def exit_path(self, delay, history):
        self.type_prefix(delay)
        if history:
            self.select_client()
        self.close_window()
        for _ in range(2):
            self.pending()
            self.open_window(self.other)
            self.assertEqual(self.project.text(), 'NORTH')
            self.assertFalse(self.project.isReadOnly())
            self.close_window()
        self.open_window(self.other)
        self.check_exports()

    def test_immediate_close(self):
        self.exit_path(0, False)

    def test_first_close_after_autosave(self):
        self.exit_path(850, False)

    def test_immediate_mouse_history(self):
        self.exit_path(0, True)

    def test_mouse_history_after_autosave(self):
        self.exit_path(850, True)

    def test_focus_search_and_new_preserve_editability(self):
        self.type_prefix()
        self.w.fields['version'].setFocus()
        APP.processEvents()
        self.assertFalse(self.project.isReadOnly())
        self.w.find()
        QTest.keyClicks(self.w.search, 'Cannot export')
        QTest.qWait(850)
        self.assertEqual(self.w.current, self.other)
        self.pending()
        QTest.keyClick(self.w.search, Qt.Key_N, Qt.ControlModifier)
        self.assertNotEqual(self.w.current, self.other)
        self.pending()

    def test_search_outside_results_keeps_explicit_delivery_target(self):
        QTest.keyClicks(self.project, 'NORTH Labs')
        QTest.keyClick(self.project, Qt.Key_Return)
        self.w.find()
        QTest.keyClicks(self.w.search, f'FL-{self.client:04}')
        APP.processEvents()
        self.assertEqual(self.w.history.count(), 1)
        self.assertIsNone(self.w.history.currentItem())
        self.assertEqual(self.w.current, self.other)
        self.assertTrue(self.w.outside.isVisible())
        self.assertIn(f'FL-{self.other:04}', self.w.outside.text())
        self.assertIn('NORTH Labs', self.w.ship.toolTip())
        dlg = Delivery(self.w, True)
        dlg.show()
        APP.processEvents()
        self.assertEqual(dlg.selected(), [self.other])
        self.assertEqual(list(dlg.meta), [self.other])
        self.assertIn('NORTH Labs', dlg.context.text())
        self.assertIn('1', dlg.quantity.text())
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        self.assertTrue(dlg.context.isVisible() and dlg.quantity.isVisible())
        self.assertIn('NORTH Labs', dlg.context.text())
        self.assertIn('1', dlg.quantity.text())
        self.assertIn('TULIP8391', dlg.md.toPlainText())
        self.assertNotIn(f'FL-{self.client:04}', dlg.md.toPlainText())
        dlg.close()
        self.w.activateWindow()
        self.w.search.setFocus()
        QTest.keyClick(self.w.search, Qt.Key_Return)
        APP.processEvents()
        self.assertEqual(self.w.current, self.client)
        self.assertFalse(self.w.outside.isVisible())

    def test_preedit_focus_and_language_then_commit_unicode(self):
        self.w.store.insert(issue('北方'), [solid()])
        event = QInputMethodEvent()
        event.setCommitString('北方')
        APP.sendEvent(self.project, event)
        APP.sendEvent(self.project, QInputMethodEvent('shi yan', []))
        QTest.qWait(850)
        self.pending('北方')
        self.w.toggle_language()
        APP.processEvents()
        self.assertEqual(i18n.language(), 'zh')
        self.assertEqual(self.project.text(), '北方')
        self.assertTrue(self.project.hasFocus())
        self.w.toggle_language()
        APP.processEvents()
        self.assertEqual(i18n.language(), 'en')
        self.pending('北方')
        self.select_client()
        self.pending('北方')
        self.w.open_case(self.other)
        self.project.setFocus()
        self.project.end(False)
        event = QInputMethodEvent()
        event.setCommitString('实验室')
        APP.sendEvent(self.project, event)
        QTest.keyClick(self.project, Qt.Key_Return)
        self.check_confirmed('北方实验室')

    def test_enter_and_ctrl_s_during_preedit_do_not_approve_prefix(self):
        event = QInputMethodEvent()
        event.setCommitString('北方')
        APP.sendEvent(self.project, event)
        APP.sendEvent(self.project, QInputMethodEvent('shi yan', []))
        QTest.keyClick(self.project, Qt.Key_S, Qt.ControlModifier)
        self.assertFalse(self.project.isReadOnly())
        QTest.qWait(850)
        self.pending('北方')
        QTest.keyClick(self.project, Qt.Key_Return)
        self.assertFalse(self.project.isReadOnly())
        self.pending('北方')
        commit = QInputMethodEvent()
        commit.setCommitString('实验室')
        APP.sendEvent(self.project, commit)
        QTest.keyClick(self.project, Qt.Key_S, Qt.ControlModifier)
        self.check_confirmed('北方实验室')

    def test_leaving_preedit_does_not_block_next_record(self):
        self.type_prefix()
        APP.sendEvent(self.project, QInputMethodEvent('shi yan', []))
        self.w.new()
        self.pending()
        QTest.keyClicks(self.project, 'South')
        QTest.keyClick(self.project, Qt.Key_Return)
        self.assertTrue(confirmed(self.raw(self.w.current)))
        self.pending()

    def check_confirmed(self, project):
        self.assertTrue(self.project.isReadOnly())
        d = self.raw(self.other)
        self.assertEqual(d['owner_project'], project)
        self.assertFalse(d.get('project_draft'))
        self.assertEqual(d['receipt']['method'], 'explicit')
        self.assertTrue(confirmed(d))
        self.close_window()
        self.open_window(self.other)
        self.assertTrue(self.project.isReadOnly())
        self.assertEqual(self.project.text(), project)
        self.assertEqual(self.raw(self.other)['receipt'], d['receipt'])

    def test_ctrl_s_after_pause(self):
        self.type_prefix(850)
        QTest.keyClicks(self.project, ' Labs')
        QTest.keyClick(self.project, Qt.Key_S, Qt.ControlModifier)
        self.check_confirmed('NORTH Labs')
        self.check_exports()

    def test_button_after_reopening(self):
        self.type_prefix()
        self.close_window()
        self.open_window(self.other)
        self.project.end(False)
        QTest.keyClicks(self.project, ' Labs')
        self.assertTrue(self.w.confirm_project.isVisible())
        QTest.mouseClick(self.w.confirm_project, Qt.LeftButton)
        self.check_confirmed('NORTH Labs')

    def test_export_copy_and_direct_reports_do_not_approve(self):
        self.type_prefix()
        with patch.object(Delivery, 'exec', return_value=0) as export:
            self.w.export(True)
            self.w.export(False)
            export.assert_not_called()
        self.w.copy_md()
        self.clip.setText.assert_not_called()
        self.assertTrue(self.w.persist())
        self.pending()
        d, images = self.w.store.load(self.other)
        with self.assertRaises(ValueError):
            summary(self.other, d)
        for brief in (True, False):
            for source in (images, lambda: images):
                preview = []
                with self.assertRaises(ValueError):
                    build([(self.other, d, source)], preview=preview, brief=brief)
                self.assertEqual(preview, [])

    def test_related_import_environment_and_copy(self):
        self.type_prefix()
        with patch.object(QInputDialog, 'getItem', return_value=('Other environment', True)) as choose:
            self.w.environment()
            choose.assert_not_called()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')) as pick:
            self.w.related_import()
            pick.assert_not_called()
        self.w.related_paste()
        self.clip.image.assert_not_called()
        self.w.new_related(True)
        self.w.image_case(solid(), 'Import')
        self.assertEqual(self.w.current, self.other)
        self.assertTrue(self.w.persist())
        self.pending()
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.save_copy()
        self.assertNotEqual(self.w.current, self.other)
        self.pending(i=self.w.current)
        self.pending()

    def test_review_judgement_retest_and_extra_evidence(self):
        self.type_prefix()
        status = self.w.fields['status']
        status.setCurrentIndex(status.findData('Draft'))
        QTest.keyClick(self.project, Qt.Key_Return, Qt.ControlModifier)
        self.assertIsNotNone(self.w.assessment)
        self.assertEqual(self.raw(self.other)['status'], 'Recorded')
        self.assertFalse(self.w.assessment.next_button.isEnabled())
        self.pending()
        self.w.assessment.cancel.click()
        for dialog, command in ((Review, self.w.review), (Decision, self.w.decide),
                                (Retest, self.w.retest)):
            with patch.object(dialog, 'exec', return_value=0):
                command()
            self.assertTrue(self.w.persist())
            self.pending()
        self.w.add_control()
        self.w.replace(solid(color='#112233'))
        self.assertEqual(len(self.raw(self.other)['evidence']), 2)
        self.pending()

    def test_accepting_synthetic_frames_and_adoption_keep_owner_unset(self):
        self.type_prefix()
        with patch('framelog.CaptureDialog') as capture:
            self.w.capture()
            callback = capture.call_args.args[1]
            self.assertTrue(callback([(solid(), [], 'Local QA frame', STAMP, 'Synthetic')]))
        self.w.capture_dialog = None
        self.assertTrue(self.raw(self.other)['evidence'][1]['pending'])
        self.pending()
        self.w.jump(1)
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.adopt()
        self.assertEqual(self.raw(self.other)['evidence'][1]['kind'], 'control')
        self.pending()
        self.check_exports()

    def test_draft_cannot_supply_same_project_environment(self):
        self.type_prefix()
        self.w.open_case(self.client)
        with patch.object(QInputDialog, 'getItem', return_value=('', False)) as choose:
            self.w.environment()
            choose.assert_not_called()
        history = self.w.history
        self.w.pinned = 'NORTH'
        self.w.refresh()
        self.assertEqual([history.item(j).data(Qt.UserRole) for j in range(history.count())], [self.client])
        self.w.pinned = ''
        self.w.unassigned_only = True
        self.w.refresh()
        pending = [history.item(j).data(Qt.UserRole) for j in range(history.count())]
        self.assertIn(self.other, pending)
        self.assertNotIn(self.client, pending)
        self.pending()

    def test_confirmed_status_draft_distinct_from_unassigned_project(self):
        self.type_prefix()
        self.w.open_case(self.client)
        draft = issue('NORTH')
        draft['status'] = 'Draft'
        same = self.w.store.insert(draft, [solid()])
        dlg = Delivery(self.w, True)
        self.assertCountEqual(dlg.meta, [self.client, same])
        self.assertEqual(dlg.selected(), [self.client])
        dlg.include_drafts.setChecked(True)
        dlg.all_button.click()
        self.assertCountEqual(dlg.selected(), [self.client, same])
        self.assertNotIn(self.other, dlg.selected())
        dlg.close()

    def test_busy_database_approval_does_not_survive_as_draft_receipt(self):
        self.type_prefix()
        self.w.store.db.execute('PRAGMA busy_timeout=10')
        with closing(sqlite3.connect(self.path)) as blocker:
            blocker.execute('BEGIN IMMEDIATE')
            self.assertFalse(self.w.save())
            self.assertFalse(self.w.close())
            self.assertFalse(self.w.data.get('receipt'))
            self.assertFalse(self.raw(self.other).get('receipt'))
            blocker.rollback()
        self.w.recover.click()
        self.pending()
        self.assertFalse(self.project.isReadOnly())
        QTest.keyClicks(self.project, ' Labs')
        QTest.keyClick(self.project, Qt.Key_Return)
        self.check_confirmed('NORTH Labs')

    def external_transfer(self):
        self.w.show_case(self.client)
        other = Store(self.path)
        try:
            other.transfer(self.client, 'NORTH', 'NORTH Labs')
        finally:
            other.db.close()

    def test_copy_rechecks_after_another_window_transfers(self):
        self.external_transfer()
        self.w.copy_md()
        self.clip.setText.assert_not_called()

    def test_related_creation_after_another_window_transfers(self):
        self.external_transfer()
        self.w.new_related(True)
        self.assertEqual(self.w.current, self.client)
        self.w.image_case(solid(), 'Import')
        self.assertEqual(self.w.current, self.client)
        self.assertEqual(self.raw(self.client)['owner_project'], 'NORTH Labs')

    def test_conflict_rescue_must_not_reuse_stale_owner(self):
        self.external_transfer()
        field = self.w.fields['title']
        (field.setPlainText if hasattr(field, 'setPlainText') else field.setText)('Rescued edit')
        self.assertFalse(self.w.save())
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.save_copy()
        self.assertNotEqual(self.w.current, self.client)
        rescued = self.raw(self.w.current)
        self.assertEqual(rescued['title'], 'Rescued edit')
        self.assertFalse(confirmed(rescued))
        self.assertFalse(rescued.get('receipt'))
        self.assertEqual(self.raw(self.client)['owner_project'], 'NORTH Labs')

    def remove_receipt(self):
        d = self.raw(self.client)
        d.pop('receipt')
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('UPDATE issues SET body=? WHERE id=?', (json.dumps(d), self.client))

    def test_missing_receipt_rejected_before_render(self):
        self.w.show_case(self.client)
        dlg = Delivery(self.w, True)
        self.remove_receipt()
        dlg.make.click()
        if dlg.thread:
            self.assertTrue(dlg.thread.wait(15000))
            APP.processEvents()
            self.assertIsNone(dlg.thread.result)
        self.assertEqual(dlg.stack.currentIndex(), 0)
        dlg.close()
        self.w.show_case(self.client)
        self.assertNotIn(self.client, Delivery(self.w, True).meta)

    def test_missing_receipt_same_revision_blocked_at_write(self):
        self.w.show_case(self.client)
        dlg = Delivery(self.w, True)
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        self.remove_receipt()
        path = self.path.with_name('blocked.zip')
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
            dlg.save.click()
        self.assertFalse(path.exists())
        self.assertIsNone(dlg.dest)
        dlg.close()

    def test_unchecked_origin_changes_project_after_preview(self):
        self.w.show_case(self.client)
        peer = self.w.store.insert(issue('NORTH'), [solid()])
        dlg = Delivery(self.w, True)
        for row in range(dlg.rows.count()):
            item = dlg.rows.item(row)
            item.setCheckState(Qt.Checked if item.data(Qt.UserRole) == peer else Qt.Unchecked)
        self.assertEqual(dlg.selected(), [peer])
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        other = Store(self.path)
        try:
            other.transfer(self.client, 'NORTH', 'NORTH Labs')
        finally:
            other.db.close()
        path = self.path.with_name('stale.zip')
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(path), '')):
            dlg.save.click()
        self.assertFalse(path.exists())
        self.assertIsNone(dlg.dest)
        dlg.close()

    def test_legacy_same_name_requires_each_record_to_be_reviewed(self):
        self.type_prefix()
        self.assertTrue(self.w.save())
        self.close_window()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA user_version=4')
            for i in (self.client, self.other):
                d = self.raw(i)
                d.pop('receipt')
                db.execute('UPDATE issues SET body=? WHERE id=?', (json.dumps(d), i))
            original = db.execute('SELECT * FROM issues ORDER BY id').fetchall()
            pictures = db.execute('SELECT * FROM pictures ORDER BY owner,uid').fetchall()
        self.open_window(self.other)
        backup = self.w.store.backup
        self.assertEqual(backup.with_suffix('.sha256').read_text().split()[0],
                         hashlib.sha256(backup.read_bytes()).hexdigest())
        with closing(sqlite3.connect(backup.as_uri() + '?mode=ro', uri=True)) as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(), (4,))
            self.assertEqual(db.execute('SELECT * FROM issues ORDER BY id').fetchall(), original)
            self.assertEqual(db.execute('SELECT * FROM pictures ORDER BY owner,uid').fetchall(), pictures)
        for i in (self.client, self.other):
            d = self.raw(i)
            self.assertTrue(d['legacy_hold'] and d['project_draft'])
            self.assertEqual(d['owner_project'], 'NORTH')
            self.assertFalse(confirmed(d))
        with patch.object(self.w, 'confirm', return_value=False) as prompt:
            self.assertFalse(self.w.save())
            prompt.assert_called_once()
        self.w.open_case(self.client)
        with patch.object(self.w, 'confirm', return_value=True) as prompt:
            self.assertTrue(self.w.save())
            prompt.assert_called_once()
        self.assertTrue(confirmed(self.raw(self.client)))
        self.assertTrue(self.raw(self.other)['legacy_hold'])
        self.check_exports()


if __name__ == '__main__':
    unittest.main(verbosity=2)
