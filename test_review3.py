"""Independent RC2 regressions. Qt offscreen, synthetic data and mocked clipboard only.

Run via unittest discovery, or python -B -X utf8 test_review3.py --keep NEW_DIR
to retain the workspaces, previews and deliveries for ../qa/integrity/readback.py.
"""
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import traceback
import unittest
from contextlib import closing
from copy import deepcopy
from unittest.mock import patch
from zipfile import ZipFile

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox, QWidget

from acceptance import draw, select
from capture import Frame
from engine import image_bytes
from framelog import Studio
from panels import Decision, Delivery, Retest, Review
from publication import build, summary
from test_audit import APP, STAMP, issue, solid, subsequent
from workspace import evidence

KEEP = None
BASE = '#17303a'
PRIVATE = '#cc0011'
IMPORTED = '#22adce'
PASTED = '#6267dd'
BLUE = '#135781'
GREEN = '#13ae77'


class ReviewTests(unittest.TestCase):
    def setUp(self):
        if KEEP:
            self.out = KEEP / self._testMethodName
            self.out.mkdir()
        else:
            folder = tempfile.TemporaryDirectory(prefix='复核 RC3 ')
            self.addCleanup(folder.cleanup)
            self.out = Path(folder.name)
        self.path = self.out / 'cases.sqlite3'
        self.errors = []
        self.guard(sys, 'excepthook', side_effect=lambda *args: self.errors.extend(
            traceback.format_exception(*args)))
        for name in ('exec', 'warning'):
            self.guard(QMessageBox, name, return_value=QMessageBox.No)
        self.clipboard = self.guard(QApplication, 'clipboard').return_value
        self.w = Studio(self.path, False)
        self.addCleanup(self.shutdown)
        self.w.show()
        APP.processEvents()

    def guard(self, obj, name, **kwargs):
        context = patch.object(obj, name, **kwargs)
        self.addCleanup(context.stop)
        return context.start()

    def shutdown(self):
        self.w.dirty = False
        self.w.close()
        APP.processEvents()
        self.assertFalse(self.errors, ''.join(self.errors))

    def seed(self, project='Example A', color=BASE):
        owner = self.w.store.insert(issue(project), [solid(color=color)])
        self.w.show_case(owner)
        return owner

    def raw(self, owner=None):
        """Verify committed JSON against the attachment table without calling Store.load."""
        owner = self.w.current if owner is None else owner
        with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)) as db:
            row = db.execute('SELECT body FROM issues WHERE id=?', (owner,)).fetchone()
            d = json.loads(row[0])
            blobs = dict(db.execute('SELECT uid,png FROM pictures WHERE owner=?', (owner,)))
        self.assertCountEqual(blobs, [e['uid'] for e in d['evidence'] + d['archived']])
        colors = {}
        for uid, blob in blobs.items():
            im = QImage.fromData(blob)
            self.assertFalse(im.isNull())
            colors[uid] = im.pixelColor(0, 0).name()
        return d, colors

    def snapshot(self, name, widget):
        if KEEP:
            APP.processEvents()
            self.assertTrue(widget.grab().save(str(self.out / (name + '.png'))))

    def reopen(self):
        owner = self.w.current
        self.assertTrue(self.w.close())
        self.w = Studio(self.path, False)
        self.w.show()
        self.w.show_case(owner)
        APP.processEvents()
        d, colors = self.raw()
        self.assertEqual(d, self.w.data)
        self.assertEqual([colors[e['uid']] for e in d['evidence']],
                         [im.pixelColor(0, 0).name() for im in self.w.images])
        return d

    def capture(self, *frames):
        self.w.capture()
        dlg = self.w.capture_dialog
        self.assertTrue(dlg.on_accept([
            Frame(solid(color=color), j, STAMP, 'Synthetic', text).result()
            for j, (text, color) in enumerate(frames, 1)]))
        dlg.accept()
        APP.processEvents()

    def image_file(self, color):
        dest = self.out / (color[1:] + '.png')
        if not dest.exists():
            self.assertTrue(solid(color=color).save(str(dest)))
        return str(dest)

    def mark(self, index, name):
        self.w.jump(index)
        self.w.tools[name].click()
        draw(self.w.board, (.2, .2, .7, .7))
        self.assertEqual(self.w.data['evidence'][index]['marks'][-1][0], name)
        self.assertTrue(self.w.save())

    def review(self):
        dlg = Review(self.w, self.w.data['evidence'], self.w.images, 0)
        for _ in dlg.entries:
            dlg.confirm.click()
        self.assertEqual(dlg.result(), QDialog.Accepted)
        self.w.touch()
        self.assertTrue(self.w.save())

    def deliver(self, name, expected, *, brief=False, pending=None):
        """Drive the real worker and save. Check every preview and ZIP image path."""
        dlg = Delivery(self.w, True)
        dlg.show()
        APP.processEvents()
        if brief:
            dlg.format.setCurrentIndex(2)
        if len(expected) > 1:
            dlg.all_button.click()
        self.assertCountEqual(dlg.selected(), expected.keys())
        if pending is not None:
            self.assertIn(f'跳过 {pending} 张候选', dlg.status.text())
        dlg.make.click()
        self.assertIsNotNone(dlg.thread)
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        if name in ('adopted', 'two-rounds'):
            self.snapshot(name + '-preview', dlg)
        dest = self.out / (name + ('.pdf' if brief else '.zip'))
        with patch.object(QFileDialog, 'getSaveFileName', return_value=(str(dest), '')):
            dlg.save.click()
        self.assertEqual(dest.read_bytes(), dlg.archive.read('report.pdf') if brief else dlg.package)
        if brief:
            self.assertTrue(dest.read_bytes().startswith(b'%PDF-'))
            return dlg.md.toPlainText()
        with ZipFile(dest) as pkg:
            self.assertIsNone(pkg.testzip())
            md = pkg.read('report.md').decode('utf8')
            self.assertEqual(md, dlg.md.toPlainText())
            links = re.findall(r'!\[.*?\]\(([^)]+)\)', md)
            self.assertCountEqual(pkg.namelist(), ['report.md', 'report.pdf', *links])
            paths = {f'FL-{owner:04}/evidence-{n:02}.png': color
                     for owner, entries in expected.items() for n, color in entries.items()}
            diffs = [f'FL-{owner:04}/diff-01-{n:02}.png'
                     for owner, entries in expected.items() for n in entries if n != 1]
            self.assertCountEqual(links, [*paths, *diffs])
            for path, color in paths.items():
                im = QImage.fromData(pkg.read(path))
                self.assertFalse(im.isNull())
                self.assertEqual(im.pixelColor(0, 0).name(), color, path)
            return md

    # 1. Replacement is not consent to deliver.
    def test_1_import_paste_repeat_cancel_preview_mask_then_adopt(self):
        other = self.seed(color=BLUE)
        owner = self.seed()
        expected = {other: {1: BLUE}, owner: {1: BASE}}
        self.capture(('LocalOnly', PRIVATE))
        original = self.raw()
        self.deliver('before', expected, pending=1)
        with patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')):
            self.w.openbtn.click()
        with patch.object(self.w, 'confirm', return_value=False):
            self.w.replace(solid(color=GREEN))
        self.assertEqual(self.raw(), original)
        with patch.object(QFileDialog, 'getOpenFileName',
                          return_value=(self.image_file(IMPORTED), '')), \
                patch.object(self.w, 'confirm', return_value=True):
            self.w.openbtn.click()
        d = self.reopen()
        self.assertEqual(self.w.images[1].pixelColor(0, 0).name(), IMPORTED)
        self.assertTrue(d['evidence'][1].get('pending'), d['evidence'][1])
        self.assertNotIn('LocalOnly', self.deliver('imported', expected, pending=1))
        self.w.jump(1)
        self.assertTrue(self.w.adoptbtn.isVisible())
        self.snapshot('candidate-after-import', self.w)
        self.review()
        self.clipboard.image.return_value = solid(color=PASTED)
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.pastebtn.click()
        self.clipboard.image.assert_called_once()
        d = self.reopen()
        self.assertTrue(d['evidence'][1].get('pending'))
        self.assertFalse(d['evidence'][1]['reviewed'])
        self.assertEqual(self.w.images[1].pixelColor(0, 0).name(), PASTED)
        colors = self.raw()[1]
        self.assertEqual([colors[e['uid']] for e in d['archived']], [PRIVATE, IMPORTED])
        self.mark(1, 'mask')
        self.w.board.undo()
        self.assertEqual(self.w.data['evidence'][1]['marks'], [])
        self.w.board.undo(True)
        self.assertTrue(self.w.save())
        self.assertEqual(self.raw()[0]['evidence'][1]['marks'][0][0], 'mask')
        with patch.object(self.w, 'confirm', return_value=False):
            self.w.adoptbtn.click()
        self.assertNotIn('LocalOnly', self.deliver('pasted', expected, pending=1))
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.adoptbtn.click()
        with self.assertRaises(ValueError):
            build([(owner, *self.w.store.load(owner))])
        self.review()
        d = self.reopen()
        self.assertEqual(d['evidence'][1]['kind'], 'control')
        expected[owner][2] = PASTED
        self.deliver('adopted', expected, pending=0)
        with ZipFile(self.out / 'adopted.zip') as pkg:
            for path in ('evidence-02.png', 'diff-01-02.png'):
                im = QImage.fromData(pkg.read(f'FL-{owner:04}/' + path))
                self.assertEqual(im.pixelColor(60, 40).name(), '#101922', path)

    def test_1_paste_alone_cannot_change_candidate_role(self):
        owner = self.seed()
        self.capture(('LocalOnly', PRIVATE))
        self.clipboard.image.return_value = solid(color=PASTED)
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.pastebtn.click()
        self.reopen()
        self.deliver('paste-only', {owner: {1: BASE}})
        self.assertTrue(self.w.data['evidence'][1].get('pending'))

    def test_1_write_boundary_rejects_accidental_replacement_promotion(self):
        owner = self.seed()
        self.capture(('LocalOnly', PRIVATE))
        before = self.raw()
        d = deepcopy(before[0])
        d['archived'].append(d['evidence'].pop())
        d['evidence'].append(evidence('control'))
        with self.assertRaises(ValueError):
            self.w.store.save(owner, d, [solid(), solid(color=IMPORTED)])
        self.assertEqual(self.raw(), before)

    # 2. Check source identity, rather than assuming entries stay in a given order.
    def allowed_sources(self):
        dlg = Retest(self.w, self.w.data)
        combo = dlg.material
        return {self.w.data['evidence'][combo.itemData(j)]['uid']
                for j in range(1, combo.count()) if combo.model().item(j).isEnabled()}

    def assert_local(self, uid, color=PRIVATE):
        d, colors = self.raw()
        self.assertEqual(colors[uid], color)
        self.assertNotIn(uid, self.allowed_sources())
        for j, e in enumerate(d['evidence']):
            if e['uid'] == uid:
                self.assertTrue(e.get('pending'))
                self.w.jump(j)
                self.assertFalse(self.w.adoptbtn.isVisible() and self.w.adoptbtn.isEnabled())
                with patch.object(self.w, 'confirm', return_value=True):
                    self.w.adopt()
                self.assertEqual(self.raw()[0], d)

    def test_2_baseline_uid_changed_same_fields(self):
        owner = self.seed()
        self.capture(('LocalOnly', PRIVATE))
        uid = self.w.data['evidence'][1]['uid']
        self.mark(0, 'box')
        self.assertIn(uid, self.allowed_sources())
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.replace(solid(color=BLUE))
        self.reopen()
        self.assert_local(uid)
        self.assertNotIn('LocalOnly', self.deliver('new-baseline', {owner: {1: BLUE}}))

    def approve_legacy_issue(self):
        from workspace import confirmed
        from publication import build
        self.assertFalse(confirmed(self.w.data))
        self.assertTrue(self.w.data.get('legacy_hold'))
        with self.assertRaises(ValueError):
            build([(self.w.current, *self.w.store.load(self.w.current))])
        with patch.object(self.w, 'confirm', return_value=False) as cancel:
            self.assertFalse(self.w.save())
            cancel.assert_called_once()
        self.assertFalse(confirmed(self.w.store.current(self.w.current)))
        with patch.object(self.w, 'confirm', return_value=True) as verify:
            self.assertTrue(self.w.save())
            verify.assert_called_once()
        self.assertTrue(confirmed(self.w.store.current(self.w.current)))

    def open_v3(self, d, colors):
        # Snapshot the v3 structure explicitly, without relying on current Store defaults.
        self.assertTrue(self.w.close())
        self.path = self.out / 'v3.sqlite3'
        d.update(owner_project=d['project'], revision=3)
        keep = ('uid', 'kind', 'time', 'source', 'version', 'environment', 'note', 'marks',
                'reviewed', 'baseline', 'result', 'conclusion', 'reviewer', 'steps', 'basis',
                'expected', 'conditions', 'pending')
        for group in ('evidence', 'archived'):
            d[group] = [{k: e[k] for k in keep if k in e} for e in d[group]]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('PRAGMA user_version=3')
            db.execute('CREATE TABLE issues(id INTEGER PRIMARY KEY AUTOINCREMENT, '
                       'body TEXT NOT NULL, a BLOB, b BLOB, updated TEXT NOT NULL)')
            db.execute('CREATE TABLE pictures(owner INTEGER REFERENCES issues(id) ON DELETE CASCADE, '
                       'uid TEXT, png BLOB NOT NULL, PRIMARY KEY(owner,uid))')
            db.execute('INSERT INTO issues(body,updated) VALUES(?,?)', (json.dumps(d), STAMP))
            for e, color in zip(d['evidence'] + d['archived'], colors, strict=True):
                db.execute('INSERT INTO pictures VALUES(1,?,?)', (e['uid'], image_bytes(solid(color=color))))
        self.w = Studio(self.path, False)
        self.w.show()
        self.reopen()

    def test_2_legacy_candidate_missing_binding_read_only(self):
        d = issue()
        d['evidence'].append(evidence('capture', pending=True, steps='OldScenario'))
        self.open_v3(d, (BASE, PRIVATE))
        self.assert_local(d['evidence'][1]['uid'])
        self.approve_legacy_issue()
        self.assertNotIn('OldScenario', self.deliver('legacy', {1: {1: BASE}}))
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.save_copy()
        self.assertNotEqual(self.w.current, 1)
        self.assert_local(d['evidence'][1]['uid'])

    def test_2_legacy_replacement_quarantined_retains_original_formal_references(self):
        d = issue()
        d['archived'].append(evidence('capture', pending=True, steps='LocalOnly'))
        d['evidence'].extend([evidence('control'), subsequent()])
        d['note'] = 'See E03 for the failed build.'
        self.open_v3(d, (BASE, IMPORTED, BLUE, PRIVATE))
        self.assert_local(d['evidence'][1]['uid'], IMPORTED)
        self.approve_legacy_issue()
        md = self.deliver('legacy-ambiguous', {1: {1: BASE, 3: BLUE}})
        self.assertIn(d['note'], md)
        self.assertNotRegex(md, r'\bE02\b')

    def test_2_retry_after_late_sqlite_failure_preserves_scene_edit(self):
        self.seed()
        self.capture(('OldScenario', PRIVATE))
        before = self.raw()
        uid = before[0]['evidence'][1]['uid']
        self.w.fields['steps'].setPlainText('A revised scenario')
        with patch.object(self.w.store, '_check_refs', side_effect=OSError('late failure')):
            self.assertFalse(self.w.save())
        self.assertEqual(self.raw(), before)
        self.assertEqual(self.w.fields['steps'].toPlainText(), 'A revised scenario')
        self.assertTrue(self.w.save())
        d = self.reopen()
        self.assertEqual(d['steps'], 'A revised scenario')
        self.assertEqual(len(d['history']), 1)
        self.assert_local(uid)

    def test_2_changed_input_cannot_reuse_candidate(self):
        for field in ('steps', 'version', 'environment', 'actual', 'expected'):
            with self.subTest(field=field):
                self.seed()
                self.capture(('OldScenario', PRIVATE))
                uid = self.w.data['evidence'][1]['uid']
                widget = self.w.fields[field]
                if field in ('version', 'environment'):
                    widget.setText('Changed')
                else:
                    widget.setPlainText('Changed')
                self.assertTrue(self.w.save())
                self.reopen()
                self.assert_local(uid)

    def test_2_transfer_cannot_reuse_candidate(self):
        owner = self.seed()
        self.capture(('OldScenario', PRIVATE))
        uid = self.w.data['evidence'][1]['uid']
        self.w.store.transfer(owner, 'Example A', 'New Project')
        self.reopen()
        self.assert_local(uid)
        self.w.store.transfer(owner, 'New Project', 'Example A')
        self.reopen()
        self.assert_local(uid)

    def test_2_old_candidate_not_reactivated_by_restoring_steps(self):
        self.seed()
        self.capture(('OldScenario', PRIVATE))
        uid = self.w.data['evidence'][1]['uid']
        initial = self.w.fields['steps'].toPlainText()
        for text in ('Completely different', initial):
            self.w.fields['steps'].setPlainText(text)
            self.assertTrue(self.w.save())
        self.reopen()
        self.assert_local(uid)
        self.capture(('Fresh', GREEN))
        fresh = self.w.data['evidence'][-1]['uid']
        self.assertEqual(self.allowed_sources(), {fresh})

    def test_2_adopted_control_retires_with_baseline(self):
        owner = self.seed()
        self.capture(('OldScenario', PRIVATE))
        uid = self.w.data['evidence'][1]['uid']
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.adopt()
            self.assertEqual(self.w.data['evidence'][1]['kind'], 'control')
            self.w.jump(0)
            self.w.replace(solid(color=BLUE))
        self.reopen()
        self.assertEqual(self.w.images[0].pixelColor(0, 0).name(), BLUE)
        self.assert_local(uid)
        self.assertNotIn('OldScenario', self.deliver('retired-control', {owner: {1: BLUE}}))

    def test_2_during_capture_steps_change_rejects_frames(self):
        self.seed()
        self.w.capture()
        self.w.fields['steps'].setPlainText('A revised scenario')
        dlg = self.w.capture_dialog
        result = dlg.on_accept([Frame(solid(color=PRIVATE), 1, STAMP, 'Synthetic', 'Old').result()])
        dlg.reject()
        self.assertFalse(result)
        self.assertEqual(len(self.raw()[1]), 1)

    # 3. No implied signature after changing either the facts or the human verdict.
    def test_3_each_change_requires_explicit_reviewer(self):
        self.seed()
        before = self.raw()
        changes = {
            'verdict': lambda d: select(d.verdict, 'not_defect'),
            'source': lambda d: select(d.source, 'customer'),
            'conditions': lambda d: d.conditions.setText('Alternative policy'),
            'basis': lambda d: d.basis.setPlainText('Policy B'),
            'expected': lambda d: d.expected.setPlainText('All rows'),
            'actual': lambda d: d.actual.setPlainText('No rows'),
            'reason': lambda d: d.reason.setPlainText('Rewritten explanation'),
            'quantity': lambda d: d.quantity.setChecked(True),
        }
        for name, change in changes.items():
            with self.subTest(field=name):
                dlg = Decision(self.w, self.w.data)
                change(dlg)
                if name != 'verdict':
                    select(dlg.verdict, 'defect')
                self.assertFalse(dlg.reviewer.text().strip())
                dlg.ok.click()
                self.assertEqual(dlg.result(), QDialog.Rejected)
                dlg.cancel.click()
                self.assertEqual(self.raw(), before)

    def test_3_revision_signature_history_and_reports(self):
        owner = self.seed()
        old = self.raw()[0]

        def change(dlg):
            dlg.basis.setPlainText('New policy B')
            select(dlg.verdict, 'not_defect')
            dlg.ok.click()
            self.assertEqual(dlg.result(), QDialog.Rejected)
            dlg.reviewer.setText('Riley QA')
            dlg.ok.click()
            self.assertEqual(dlg.result(), QDialog.Accepted)
            return dlg.result()

        with patch.object(Decision, 'exec', change):
            self.w.decide()
        d = self.reopen()
        self.assertEqual(self.w.judgement.text(), '非缺陷')
        self.assertEqual((d['decision'], d['reviewer']), ('not_defect', 'Riley QA'))
        self.assertTrue(d['decided_at'])
        self.assertNotEqual(d['decided_at'], STAMP)
        self.assertEqual(len(d['history']), 1)
        for key in ('basis', 'decision', 'reviewer', 'decided_at', 'reason'):
            self.assertEqual(d['history'][0][key], old[key], key)
        self.w.copy_md()
        self.clipboard.setText.assert_called_once()
        summary = self.clipboard.setText.call_args.args[0]
        expected = {owner: {1: BASE}}
        full = self.deliver('signed', expected)
        brief = self.deliver('signed-brief', expected, brief=True)
        for text in (summary, full, brief):
            self.assertIn('Riley QA', text)
            self.assertIn('Not a defect', text)
            # A literal plus sign in the timezone is Markdown-escaped.
            self.assertIn(d['decided_at'], text.replace(r'\+', '+'))
            self.assertNotIn('Tester QA', text)
        self.assertIn('New policy B', summary)
        self.assertIn('New policy B', full)

    def test_3_write_boundary_requires_preserving_signed_history(self):
        owner = self.seed()
        before = self.raw()
        changed = dict(before[0], basis='New policy', decision='not_defect')
        with self.assertRaises(ValueError):
            self.w.store.save(owner, changed)
        self.assertEqual(self.raw(), before)

    def test_3_padding_the_previous_name_is_not_reconfirmation(self):
        self.seed()
        dlg = Decision(self.w, self.w.data)
        dlg.reviewer.setText('Tester QA ')
        select(dlg.verdict, 'not_defect')
        dlg.ok.click()
        self.assertEqual(dlg.result(), QDialog.Rejected)

    def test_3_repeat_confirm_preserves_history_and_timestamp(self):
        self.seed()
        original = self.raw()[0]

        def confirm(dlg):
            dlg.ok.click()
            return dlg.result()

        with patch.object(Decision, 'exec', confirm):
            for _ in range(3):
                self.w.decide()
                d = self.reopen()
                for key in ('reviewer', 'decided_at', 'history', 'basis', 'decision'):
                    self.assertEqual(d[key], original[key], key)

    def test_3_explicit_same_reviewer_may_sign_revised_basis(self):
        self.seed()

        def change(dlg):
            dlg.conditions.setText('New condition')
            select(dlg.verdict, 'defect')
            self.assertFalse(dlg.reviewer.text())
            QTest.keyClicks(dlg.reviewer, 'Tester QA')
            dlg.ok.click()
            return dlg.result()

        with patch.object(Decision, 'exec', change):
            self.w.decide()
        d = self.reopen()
        self.assertEqual(d['conditions'], 'New condition')
        self.assertEqual(d['reviewer'], 'Tester QA')
        self.assertEqual(d['history'][0]['decided_at'], STAMP)
        self.assertNotEqual(d['decided_at'], STAMP)

    # 4. A typing pause must not decide the owning customer.
    def start_project(self, screenshot=True):
        self.w.new()
        if screenshot:
            self.w.replace(solid())
        else:
            self.w.fields['title'].setPlainText('Local fixture')
        project = self.w.fields['project']
        project.setFocus()
        APP.processEvents()
        self.assertTrue(project.hasFocus())
        return project

    def test_4_screenshot_first_typing_pause_explicit_save(self):
        self.seed(project='NORTH')
        for delay in (850, 0):
            with self.subTest(delay=delay):
                field = self.start_project()
                QTest.keyClicks(field, 'NORTH')
                QTest.qWait(delay)
                QTest.keyClicks(field, ' Labs')
                QTest.qWait(850)
                self.assertEqual(field.text(), 'NORTH Labs')
                draft = self.raw()[0]
                self.assertEqual(draft['project'], 'NORTH Labs')
                self.assertTrue(draft.get('project_draft'))
                self.assertFalse(draft.get('owner_project'))
                self.assertFalse(field.isReadOnly())
                if delay:
                    self.snapshot('paused-draft', self.w)
                QTest.keyClick(field, Qt.Key_S, Qt.ControlModifier)
                self.assertTrue(field.isReadOnly())
                self.assertEqual(self.reopen()['owner_project'], 'NORTH Labs')
                self.assertTrue(self.w.fields['project'].isReadOnly())

    def test_4_text_first_ime_reedit_and_explicit_commit(self):
        field = self.start_project(screenshot=False)
        commit = QInputMethodEvent()
        commit.setCommitString('北方')
        APP.sendEvent(field, commit)
        APP.sendEvent(field, QInputMethodEvent('shi yan', []))
        QTest.qWait(850)
        self.assertEqual(self.raw()[0]['project'], '北方')
        self.assertFalse(field.isReadOnly())
        commit = QInputMethodEvent()
        commit.setCommitString('实验')
        APP.sendEvent(field, commit)
        QTest.keyClicks(field, ' Lab2')
        QTest.qWait(850)
        QTest.keyClick(field, Qt.Key_Backspace)
        QTest.keyClicks(field, 's')
        self.assertEqual(field.text(), '北方实验 Labs')
        self.w.fields['version'].setFocus()
        APP.processEvents()
        self.assertTrue(self.w.fields['version'].hasFocus())
        self.assertFalse(field.isReadOnly())
        self.assertFalse(self.raw()[0].get('owner_project'))
        QTest.keyClick(self.w.fields['version'], Qt.Key_S, Qt.ControlModifier)
        self.assertTrue(field.isReadOnly())
        self.assertEqual(self.reopen()['owner_project'], '北方实验 Labs')

    def test_4_same_prefix_isolated_before_commit_and_recoverable(self):
        other = self.seed(project='NORTH')
        field = self.start_project()
        owner = self.w.current
        for key, value in (('title', 'For Labs'), ('steps', 'Open editor'),
                           ('actual', 'Wrong result'), ('environment', 'Lab environment')):
            widget = self.w.fields[key]
            if key == 'environment':
                widget.setText(value)
            else:
                widget.setPlainText(value)
        QTest.keyClicks(field, 'NORTH')
        QTest.qWait(850)
        d = self.raw()[0]
        self.assertEqual(d['project'], 'NORTH')
        # Use a SQLite backup while the edit is live, so closing the GUI cannot
        # accidentally turn a crash-recovery check into a normal commit check.
        snapshot = self.out / 'interrupted.sqlite3'
        with closing(sqlite3.connect(snapshot)) as db:
            self.w.store.db.backup(db)
        recovered = Studio(snapshot, False)
        self.addCleanup(recovered.close)
        recovered.show_case(other)
        row = Delivery(recovered, True)
        row.include_drafts.setChecked(True)
        self.assertNotIn(owner, row.meta)
        with patch.object(QInputDialog, 'getItem', return_value=('', False)) as choose:
            recovered.environment()
            choose.assert_not_called()
        with self.assertRaises(ValueError):
            build([(owner, *recovered.store.load(owner))])
        with self.assertRaises(ValueError):
            summary(owner, recovered.store.load(owner)[0])
        recovered.show_case(owner)
        self.assertFalse(recovered.fields['project'].isReadOnly())
        self.assertEqual(recovered.fields['project'].text(), 'NORTH')
        QTest.keyClicks(field, ' Labs')
        self.w.open_case(other)
        self.assertEqual(self.w.current, other)
        self.assertFalse(self.raw(owner)[0].get('owner_project'))
        self.assertTrue(self.raw(owner)[0].get('project_draft'))
        self.w.open_case(owner)
        self.assertFalse(field.isReadOnly())
        self.assertEqual(field.text(),'NORTH Labs')
        QTest.mouseClick(self.w.confirm_project,Qt.LeftButton)
        self.assertEqual(self.raw(owner)[0]['owner_project'], 'NORTH Labs')
        self.assertEqual(self.raw(other)[0]['owner_project'], 'NORTH')

    def test_4_restart_then_exit_must_not_commit_unfinished_name(self):
        field = self.start_project()
        owner = self.w.current
        QTest.keyClicks(field, 'NORTH')
        QTest.qWait(850)
        snapshot = self.out / 'interrupted.sqlite3'
        with closing(sqlite3.connect(snapshot)) as db:
            self.w.store.db.backup(db)
        for _ in range(2):
            recovered = Studio(snapshot, False)
            try:
                recovered.show()
                APP.processEvents()
                self.assertEqual(recovered.current, owner)
                self.assertTrue(recovered.data.get('project_draft'))
                self.assertEqual(recovered.fields['project'].text(), 'NORTH')
                self.assertFalse(recovered.fields['project'].isReadOnly())
            finally:
                self.assertTrue(recovered.close())

    def test_4_other_window_before_first_autosave_is_not_confirmation(self):
        field = self.start_project()
        QTest.keyClicks(field, 'NORTH')
        helper = QWidget()
        helper.show()
        self.addCleanup(helper.close)
        helper.activateWindow()
        QTest.qWait(850)
        self.assertFalse(field.hasFocus())
        self.assertFalse(field.isReadOnly())
        self.assertTrue(self.raw()[0].get('project_draft'))
        self.w.activateWindow()
        field.setFocus()
        APP.processEvents()
        QTest.keyClicks(field, ' Labs')
        self.assertTrue(self.w.save())
        self.assertEqual(self.raw()[0]['owner_project'], 'NORTH Labs')

    # 5. Compare visible labels, not just the order in a serialized array.
    def labels(self):
        def extract(combo):
            return [re.search(r'\b[EC]\d+\b', combo.itemText(j)).group()
                    for j in range(len(self.w.images))]
        live = extract(self.w.timeline)
        dlg = Review(self.w, self.w.data['evidence'], self.w.images, 0)
        self.assertEqual(live, extract(dlg.selector))
        dlg.reject()
        return live

    def retest(self, uid, version, conclusion='fixed'):
        def fill(dlg):
            index = next(j for j, e in enumerate(self.w.data['evidence']) if e['uid'] == uid)
            select(dlg.material, index)
            dlg.version.setText(version)
            dlg.result.setPlainText('One row' if conclusion == 'fixed' else 'All rows')
            dlg.reviewer.setText('Round QA')
            select(dlg.conclusion, conclusion)
            dlg.ok.click()
            self.assertEqual(QDialog.result(dlg), QDialog.Accepted)
            return QDialog.result(dlg)

        with patch.object(Retest, 'exec', fill):
            self.w.retest()
        d = self.reopen()
        self.assertEqual(d['status'], 'Verified' if conclusion == 'fixed' else 'Reopened')
        entry = next(e for e in d['evidence'] if e['uid'] == uid)
        self.assertEqual((entry['kind'], entry['version']), ('retest', version))

    def remove_image(self, uid):
        self.w.jump(next(j for j, e in enumerate(self.w.data['evidence']) if e['uid'] == uid))
        with patch.object(self.w, 'confirm', return_value=True):
            self.w.drop_image()
        self.assertIn(uid, [e['uid'] for e in self.reopen()['archived']])

    def test_5_private_and_formal_retest_ids_across_rounds(self):
        owner = self.seed()
        self.capture(('LocalOnly', PRIVATE), ('FailOption', BLUE), ('FixOption', GREEN))
        private, failed, fixed = [e['uid'] for e in self.w.data['evidence'][1:]]
        self.retest(failed, '1.1', 'persists')
        self.assertEqual(self.labels(), ['E01', 'C01', 'C03', 'E02'])
        self.snapshot('private-and-formal', self.w)
        self.w.fields['note'].setPlainText('See E02 for the failed build.')
        self.assertTrue(self.w.save())
        md = self.deliver('first-round', {owner: {1: BASE, 2: BLUE}}, pending=2)
        self.assertIn('See E02 for the failed build.', md)
        self.assertNotIn('FixOption', md)
        self.remove_image(private)
        self.retest(fixed, '1.2')
        self.capture(('LocalOnly', PRIVATE))
        note = 'See E02 for the failed build. See E03 for the fixed build.'
        self.w.fields['note'].setPlainText(note)
        self.assertTrue(self.w.save())
        self.reopen()
        labels = self.labels()
        self.assertEqual(labels[:3], ['E01', 'E02', 'E03'])
        self.assertTrue(labels[3].startswith('C'))
        self.assertEqual([e['number'] for e in self.w.data['evidence'][:3]], [1, 2, 3])
        self.w.copy_md()
        summary = self.clipboard.setText.call_args.args[0]
        self.assertIn(note, summary)
        expected = {owner: {1: BASE, 2: BLUE, 3: GREEN}}
        full = self.deliver('two-rounds', expected, pending=1)
        self.assertIn(note, full)
        brief = self.deliver('rounds-brief', expected, brief=True)
        for text in (summary, full, brief):
            self.assertNotIn('LocalOnly', text)
            for label in ('E02', 'E03'):
                self.assertIn(label, text)

    def add_control(self, color):
        self.w.add_control()
        self.w.replace(solid(color=color))
        entry = self.w.data['evidence'][-1]
        self.assertEqual(entry['kind'], 'control')
        return entry['uid']

    def test_5_archive_does_not_change_other_numbers_or_reuse_retired_id(self):
        owner = self.seed()
        first = self.add_control(BLUE)
        self.add_control(GREEN)
        self.assertEqual(self.labels(), ['E01', 'E02', 'E03'])
        self.remove_image(first)
        self.assertEqual(self.labels(), ['E01', 'E03'])
        self.add_control(IMPORTED)
        self.reopen()
        self.assertEqual(self.labels(), ['E01', 'E03', 'E04'])
        md = self.deliver('gap', {owner: {1: BASE, 3: GREEN, 4: IMPORTED}})
        self.assertNotRegex(md, r'\bE02\b')

    def test_5_existing_control_promoted_to_retest_keeps_number(self):
        owner = self.seed()
        uid = self.add_control(GREEN)
        self.add_control(BLUE)
        self.w.fields['note'].setPlainText('See E02 for the fixed build.')
        self.assertTrue(self.w.save())
        self.retest(uid, '1.2')
        self.assertEqual(dict(zip(self.labels(), [im.pixelColor(0, 0).name() for im in self.w.images])),
                         {'E01': BASE, 'E02': GREEN, 'E03': BLUE})
        md = self.deliver('control-retest', {owner: {1: BASE, 2: GREEN, 3: BLUE}})
        self.assertIn('See E02 for the fixed build.', md)

    # 6. Every editable observation belongs to a single selected image.
    @staticmethod
    def draft(dlg):
        return (dlg.version.text(), dlg.env.text(), dlg.steps.toPlainText(),
                dlg.rule.toPlainText(), dlg.conditions.text(), dlg.expected.toPlainText(),
                dlg.result.toPlainText(), dlg.reviewer.text(), dlg.conclusion.currentData())

    def edit_source(self, dlg, key):
        dlg.version.setText('Version' + key)
        dlg.env.setText('Environment' + key)
        dlg.steps.setPlainText('Step' + key)
        dlg.rule.setPlainText('Policy' + key)
        dlg.conditions.setText('Condition' + key)
        dlg.expected.setPlainText('Expected' + key)
        dlg.result.setPlainText('Result' + key)
        dlg.reviewer.setText('Reviewer' + key)
        select(dlg.conclusion, 'fixed')
        return self.draft(dlg)[:-2] + ('', 'uncertain')

    def test_6_switch_restore_partial_and_cancel(self):
        self.seed()
        self.capture(('FrameA', BLUE), ('FrameB', GREEN))
        old = self.raw()
        dlg = Retest(self.w, self.w.data)
        fresh = self.draft(dlg)
        select(dlg.material, 1)
        a = self.edit_source(dlg, 'A')
        select(dlg.material, 2)
        self.assertEqual(self.draft(dlg), (*fresh[:2], fresh[2] + '\nFrameB', *fresh[3:]))
        dlg.expected.clear()
        dlg.conditions.setText('PartialB')
        b = self.draft(dlg)
        select(dlg.material, 1)
        self.assertEqual(self.draft(dlg), a)
        dlg.material.setCurrentIndex(0)
        self.assertEqual(self.draft(dlg), fresh)
        select(dlg.material, 2)
        self.assertEqual(self.draft(dlg), b)
        dlg.cancel.click()
        self.assertEqual(self.raw(), old)
        self.reopen()
        self.assertEqual(self.draft(Retest(self.w, self.w.data)), fresh)

    def test_6_reimport_and_cancel_picker(self):
        self.seed()
        self.capture(('FrameA', BLUE))
        dlg = Retest(self.w, self.w.data)
        fresh = self.draft(dlg)
        with patch.object(QFileDialog, 'getOpenFileName', side_effect=[
                (self.image_file(GREEN), ''), ('', ''), (self.image_file(IMPORTED), '')]):
            dlg.open.click()
            self.assertEqual(dlg.im.pixelColor(0, 0).name(), GREEN)
            edited = self.edit_source(dlg, 'A')
            signed = self.draft(dlg)
            dlg.open.click()
            self.assertEqual(self.draft(dlg), signed)
            select(dlg.material, 1)
            dlg.material.setCurrentIndex(0)
            self.assertEqual(self.draft(dlg), edited)
            dlg.open.click()
            self.assertEqual(dlg.im.pixelColor(0, 0).name(), IMPORTED)
            self.assertEqual(self.draft(dlg), fresh)

    def test_6_unattached_draft_must_not_seed_selected_candidate(self):
        self.seed()
        self.capture(('FrameA', BLUE))
        dlg = Retest(self.w, self.w.data)
        fresh = self.draft(dlg)
        edited = self.edit_source(dlg, 'Unattached')
        select(dlg.material, 1)
        self.assertEqual(self.draft(dlg), (*fresh[:2], fresh[2] + '\nFrameA', *fresh[3:]))
        dlg.material.setCurrentIndex(0)
        self.assertEqual(self.draft(dlg), edited)


if __name__ == '__main__':
    if '--keep' in sys.argv:
        index = sys.argv.index('--keep')
        KEEP = Path(sys.argv[index + 1]).resolve()
        KEEP.mkdir()
        del sys.argv[index:index + 2]
    unittest.main()
