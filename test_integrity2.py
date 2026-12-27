"""RC1 independent review counterexamples. Only local synthetic pixels and data.

Run with -B -X utf8.  Pass --keep to retain an isolated run for the optional
PDF inspection in ../qa/safety/check_packages.py. No desktop or clipboard IO.
"""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from acceptance import draw, select
from capture import Frame
from engine import image_bytes
from framelog import Studio
from panels import Decision, Delivery, Retest, Review
from publication import build
from test_audit import APP, STAMP, issue, solid, subsequent
from workspace import Store, validate_delivery


KEEP = None
INITIAL = ('version', 'environment', 'steps', 'basis_type', 'basis', 'conditions',
           'expected', 'actual', 'quantity', 'decision', 'reason', 'reviewer', 'decided_at')
OPTION = 'Enable new option available only in 1.2.'
ORIGINAL = '#17303a'
FIXED = '#34ae81'
FAIL = '#bf301a'
PRIVATE = '#dc55ab'
MASK = ['mask', .2, .2, .4, .4]


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        if KEEP is None:
            temp = tempfile.TemporaryDirectory(prefix='复测 回归 ')
            self.addCleanup(temp.cleanup)
            self.out = Path(temp.name)
        else:
            self.out = KEEP
        self.path = self.out / (self._testMethodName + '.sqlite3')
        # Never block the offscreen runner on an unexpected validation warning.
        for name in ('exec', 'warning'):
            guard = patch.object(QMessageBox, name, return_value=QMessageBox.No)
            guard.start()
            self.addCleanup(guard.stop)
        self.w = Studio(self.path, False)
        self.w.show()
        self.addCleanup(self.shutdown)
        APP.processEvents()

    def shutdown(self):
        self.w.dirty = False
        self.w.close()
        APP.processEvents()

    def seed(self, verified=False, project='Example A', title=None, color=ORIGINAL):
        d = issue(project)
        if title:
            d['title'] = title
        colors = [color]
        if verified:
            d['evidence'].append(dict(subsequent(verdict='fixed'), time='2026-12-22T09:00:00+08:00'))
            d['status'] = 'Verified'
            colors.append(FIXED)
        owner = self.w.store.insert(deepcopy(d), [solid(color=c) for c in colors])
        self.w.show_case(owner)
        return owner, d

    def raw(self, owner):
        """Read committed JSON and check the complete attachment mapping independently."""
        db = sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)
        try:
            d = json.loads(db.execute('SELECT body FROM issues WHERE id=?', (owner,)).fetchone()[0])
            pics = dict(db.execute('SELECT uid,png FROM pictures WHERE owner=?', (owner,)))
            ids = [e['uid'] for e in d['evidence'] + d['archived']]
            self.assertCountEqual(pics.keys(), ids)
            colors = [QImage.fromData(pics[key]).pixelColor(0, 0).name() for key in ids]
            return d, colors
        finally:
            db.close()

    def reopen(self):
        owner = self.w.current
        self.assertTrue(self.w.close())
        self.w = Studio(self.path, False)
        self.w.show()
        self.w.show_case(owner)
        APP.processEvents()
        d, colors = self.raw(owner)
        self.assertEqual(self.w.data, d)
        self.assertEqual([im.pixelColor(0, 0).name() for im in self.w.images], colors)
        return d

    def check_initial(self, d, original):
        for key in INITIAL:
            self.assertEqual(d[key], original[key], key)
        self.assertEqual(d['evidence'][0]['uid'], original['evidence'][0]['uid'])

    def verify_enabled(self):
        combo = self.w.fields['status']
        return combo.model().item(combo.findData('Verified')).isEnabled()

    def frames(self, *items):
        """Feed the normal frame checklist, leaving the last (unwanted) frame unchecked."""
        self.w.capture()
        dlg = self.w.capture_dialog
        for index, (text, color) in enumerate([*items, ('UncheckedFrame', '#9328ef')], 1):
            marks = [MASK[:]] if color == PRIVATE else []
            dlg.ring.append(Frame(solid(color=color), index, f'2026-12-22T11:00:0{index}+08:00',
                                  'Synthetic', text, marks))
        dlg.review()
        for i in range(len(items) + 1):
            dlg.frames.item(i).setCheckState(Qt.Checked if i < len(items) else Qt.Unchecked)
        self.assertEqual(len(dlg.selected()), len(items))
        return dlg

    def capture(self, *items):
        dlg = self.frames(*items)
        dlg.save_button.click()
        self.assertEqual(dlg.result(), QDialog.Accepted, dlg.status.text())
        APP.processEvents()

    def retest(self, version, step, color, verdict='fixed', candidate=None, cancel=False):
        initial = self.w.data['steps']

        def fill(dlg):
            dlg.show()
            self.assertEqual(dlg.steps.toPlainText(), initial)
            if candidate is None:
                path = self.out / (self._testMethodName + '-' + version + '.png')
                self.assertTrue(solid(color=color).save(str(path)))
                with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
                    dlg.open.click()
                dlg.steps.setPlainText(initial + '\n' + step)
            else:
                # Cycle every source, including direct import, before the final selection.
                for j in reversed(range(dlg.material.count())):
                    dlg.material.setCurrentIndex(j)
                select(dlg.material, candidate)
            self.assertEqual(dlg.steps.toPlainText(), initial + '\n' + step)
            dlg.version.setText(version)
            dlg.reviewer.setText('Synthetic tester')
            dlg.result.setPlainText('Only the requested row was exported.' if verdict == 'fixed'
                                    else 'All rows again.')
            select(dlg.conclusion, verdict)
            (dlg.cancel if cancel else dlg.ok).click()
            self.assertEqual(QDialog.result(dlg), QDialog.Rejected if cancel else QDialog.Accepted)
            return QDialog.result(dlg)

        with patch.object(Retest, 'exec', fill):
            self.w.retest()
        APP.processEvents()
        if not cancel:
            d, colors = self.raw(self.w.current)
            last = d['evidence'][-1]
            self.assertEqual((last['kind'], last['version'], last['steps'], last['conclusion']),
                             ('retest', version, initial + '\n' + step, verdict))
            self.assertEqual(colors[-1], color)
            self.assertFalse(last.get('pending'))
            self.assertEqual(d['status'], {'fixed': 'Verified', 'persists': 'Reopened'}[verdict])
            self.assertEqual(self.verify_enabled(), verdict == 'fixed')

    def delivery(self, name, expected, all_project=False):
        dlg = Delivery(self.w, True)
        dlg.show()
        APP.processEvents()
        if all_project:
            self.assertEqual({dlg.rows.item(j).data(Qt.UserRole) for j in range(dlg.rows.count())},
                             set(expected))
            if set(dlg.selected()) != set(expected):
                dlg.all_button.click()
        self.assertCountEqual(dlg.selected(), expected.keys())
        if KEEP:
            # Preserve the SQLite state at each export, including earlier rounds and
            # the pre-transfer project. The independent reader does not import Qt.
            snapshot = {i: self.raw(i) for i in dlg.selected()}
            with (self.out / (name + '.json')).open('x', encoding='utf8') as out:
                json.dump(snapshot, out, ensure_ascii=False, indent=2)
        dlg.make.click()
        self.assertIsNotNone(dlg.thread)
        self.assertTrue(dlg.thread.wait(12000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        dest = self.out / (name + '.zip')
        with patch.object(dlg, 'choose_destination', return_value=str(dest)):
            dlg.save.click()
        self.assertEqual(dest.read_bytes(), dlg.package)
        with ZipFile(dest) as archive:
            self.assertIsNone(archive.testzip())
            self.assertTrue(archive.read('report.pdf').startswith(b'%PDF-'))
            md = archive.read('report.md').decode('utf8')
            self.assertEqual(md, dlg.md.toPlainText())
            links = re.findall(r'!\[.*?\]\(([^)]+)\)', md)
            self.assertCountEqual(archive.namelist(), ['report.pdf', 'report.md', *links])
            self.assertEqual(set(re.findall(r'FL-(\d+)', md)), {f'{i:04d}' for i in expected})
            shots = {f'FL-{i:04d}/evidence-{j:02d}.png': color for i, colors in expected.items()
                     for j, color in enumerate(colors, 1)}
            self.assertCountEqual([p for p in links if '/evidence-' in p], shots.keys())
            for path, color in shots.items():
                self.assertEqual(QImage.fromData(archive.read(path)).pixelColor(0, 0).name(), color)
            for hidden in ('UncheckedFrame', 'PrivateCandidate', '已补充证据', '测试条件或结果已修改'):
                self.assertNotIn(hidden, md)
            return md

    def test_same_initial_facts_both_routes(self):
        for name in ('direct', 'history'):
            with self.subTest(route=name):
                owner, original = self.seed()
                if name == 'history':
                    self.capture((OPTION, FIXED))
                    before = self.reopen()
                    self.check_initial(before, original)
                    candidate = before['evidence'][1]
                    self.assertTrue(candidate['pending'])
                    self.assertEqual(candidate['steps'], OPTION)
                self.retest('1.2', OPTION, FIXED, candidate=1 if name == 'history' else None)
                d = self.reopen()
                self.check_initial(d, original)
                if name == 'history':
                    last = d['evidence'][1]
                    self.assertEqual((last['uid'], last['captured_at']), (candidate['uid'], candidate['time']))
                md = self.delivery(name, {owner: [ORIGINAL, FIXED]})
                self.assertEqual(md.count(OPTION), 1)
                self.assertLess(md.index('Retest steps'), md.index(OPTION))
                for token in ('Confirmed defect', 'Tester QA', STAMP, 'SPEC-X §4', 'Verified', 'Fixed'):
                    self.assertIn(token, md.replace('\\+', '+'))
                self.assertNotIn('Questions for the client', md)

    def test_cancel_partial_selection_and_multiple_rounds(self):
        owner, original = self.seed()
        before = self.raw(owner)
        self.frames(('CancelledFrame', PRIVATE)).reject()
        self.assertEqual(self.raw(owner), before)
        self.capture(('BetaOption', FIXED), ('AlphaOption', FAIL), ('PrivateCandidate', PRIVATE))
        saved, colors = self.raw(owner)
        self.check_initial(saved, original)
        self.assertEqual(colors, [ORIGINAL, FIXED, FAIL, PRIVATE])
        self.assertTrue(all(e['pending'] for e in saved['evidence'][1:]))
        self.retest('1.1', 'AlphaOption', FAIL, 'persists', 2, cancel=True)
        self.assertEqual(self.raw(owner), (saved, colors))
        md = self.delivery('cancelled', {owner: [ORIGINAL]})
        self.assertNotIn('AlphaOption', md)
        self.assertNotIn('BetaOption', md)
        self.retest('1.1', 'AlphaOption', FAIL, 'persists', 2)
        first = self.reopen()
        self.check_initial(first, original)
        self.assertEqual(first['evidence'][-1]['uid'], saved['evidence'][2]['uid'])
        md = self.delivery('partial', {owner: [ORIGINAL, FAIL]})
        self.assertEqual(md.count('AlphaOption'), 1)
        self.assertNotIn('BetaOption', md)
        self.retest('1.2', 'BetaOption', FIXED, candidate=1)
        final = self.reopen()
        self.check_initial(final, original)
        self.assertEqual([e['uid'] for e in final['evidence']],
                         [saved['evidence'][j]['uid'] for j in (0, 3, 2, 1)])
        self.assertEqual(final['evidence'][2], first['evidence'][-1])
        self.assertTrue(final['evidence'][1]['pending'])
        md = self.delivery('rounds', {owner: [ORIGINAL, FAIL, FIXED]})
        self.assertLess(md.index('AlphaOption'), md.index('BetaOption'))
        for token in ('AlphaOption', 'BetaOption'):
            self.assertEqual(md.count(token), 1)

    def test_first_capture_all_checked_steps_are_initial(self):
        self.capture(('InitialAlpha', ORIGINAL), ('InitialBeta', FIXED))
        d = self.reopen()
        self.assertEqual(d['steps'].splitlines(), ['InitialAlpha', 'InitialBeta'])
        self.assertEqual(len(d['evidence']), 2)
        self.assertTrue(all(not e.get('pending') for e in d['evidence']))

    def test_each_material_keeps_separate_draft_steps(self):
        owner, d = self.seed()
        self.capture(('CandidateAlpha', FAIL), ('CandidateBeta', FIXED))
        saved = self.raw(owner)
        dlg = Retest(self.w, self.w.data)
        dlg.show()
        dlg.steps.setPlainText('DirectDraft')
        for j, name in [(1, 'CandidateAlpha'), (2, 'CandidateBeta')]:
            select(dlg.material, j)
            self.assertEqual(dlg.steps.toPlainText(), d['steps'] + '\n' + name)
            dlg.steps.setPlainText(name + 'Draft')
        dlg.material.setCurrentIndex(0)
        self.assertEqual(dlg.steps.toPlainText(), 'DirectDraft')
        select(dlg.material, 1)
        self.assertEqual(dlg.steps.toPlainText(), 'CandidateAlphaDraft')
        dlg.cancel.click()
        self.assertEqual(self.raw(owner), saved)

    def test_annotating_and_adding_candidates_keep_verification(self):
        owner, original = self.seed(verified=True)
        self.w.tools['mask'].click()
        draw(self.w.board, (.2, .2, .4, .4))
        self.assertTrue(self.w.save())
        self.assertTrue(self.verify_enabled())
        with self.assertRaises(ValueError):
            build([(owner, *self.w.store.load(owner))])

        def review(dlg):
            for _ in dlg.entries:
                dlg.confirm.click()
            return dlg.result()

        with patch.object(Review, 'exec', review):
            self.w.review()
        self.capture(('PrivateCandidate', PRIVATE))
        d = self.reopen()
        self.check_initial(d, original)
        self.assertEqual(d['status'], 'Verified')
        self.assertTrue(self.verify_enabled())
        self.assertTrue(all(e['reviewed'] for e in d['evidence'][:2]))
        self.assertTrue(d['evidence'][2]['pending'])
        self.assertFalse(d['evidence'][2]['reviewed'])
        self.assertIn('Verified', self.delivery('reviewed', {owner: [ORIGINAL, FIXED]}))
        self.w.jump(2)
        self.w.tools['box'].click()
        draw(self.w.board, (.1, .1, .5, .5))
        self.assertTrue(self.w.save())
        d = self.reopen()
        self.assertTrue(any(m[0] == 'box' for m in d['evidence'][2]['marks']))
        self.assertTrue(all(e['reviewed'] for e in d['evidence'][:2]))
        self.assertEqual(d['status'], 'Verified')
        validate_delivery(d, self.w.images)

    def test_changed_steps_need_a_new_human_retest(self):
        owner, original = self.seed(verified=True)
        self.w.fields['steps'].setPlainText(original['steps'] + '\nChangedScenario')
        self.assertEqual(self.w.fields['status'].currentData(), 'Pending')
        self.assertFalse(self.verify_enabled())
        self.assertTrue(self.w.save())
        self.assertFalse(self.verify_enabled())
        d = self.reopen()
        self.assertEqual(d['status'], 'Pending')
        self.assertFalse(self.verify_enabled())
        select(self.w.fields['status'], 'Verified')  # bypass the disabled combo item
        self.w.save()
        self.assertEqual(self.raw(owner)[0]['status'], 'Pending')
        self.w.show_case(owner)
        self.retest('1.2', 'Regression persists', FAIL, 'persists')
        self.reopen()
        self.retest('1.3', 'Regression resolved', FIXED)
        d = self.reopen()
        self.assertEqual(d['status'], 'Verified')
        self.assertEqual([e['conclusion'] for e in d['evidence'][1:]], ['fixed', 'persists', 'fixed'])
        md = self.delivery('reconfirmed', {owner: [ORIGINAL, FIXED, FAIL, FIXED]})
        self.assertIn('ChangedScenario', md)
        self.assertIn('Still failing', md)

    def test_decision_dialog_basis_change_invalidates(self):
        owner, _ = self.seed(verified=True)

        def edit(dlg):
            dlg.basis.setPlainText('Different contract')
            dlg.ok.click()
            self.assertEqual(dlg.result(), QDialog.Accepted)
            return dlg.result()

        with patch.object(Decision, 'exec', edit):
            self.w.decide()
        d = self.reopen()
        self.assertEqual((d['basis'], d['status']), ('Different contract', 'Pending'))
        self.assertFalse(self.verify_enabled())
        self.assertNotIn('Verified', self.delivery('pending', {owner: [ORIGINAL, FIXED]}))

    def test_direct_fact_edits_cannot_authenticate_against_an_old_retest(self):
        owner, _ = self.seed(verified=True)
        old, images = self.w.store.load(owner)
        build([(owner, old, images)])
        edits = dict(steps='New scenario', environment='New environment', version='9.0',
                     expected='All rows', actual='No rows', basis='SPEC-Z', basis_type='customer',
                     conditions='Online only', quantity=dict(before=0, requested=1, after=3,
                     pieces_per_unit=1, observed_metric='sku_pieces', applicable=True))
        for field, value in edits.items():
            changed = dict(deepcopy(old), verification_invalid=False, **{field: value})
            with self.subTest(field=field, boundary='save'):
                with self.assertRaises(ValueError):
                    self.w.store.save(owner, changed)
                self.assertEqual(self.raw(owner)[0], old)
            with self.subTest(field=field, boundary='export'):
                with self.assertRaises(ValueError):
                    validate_delivery(changed, images)
                with self.assertRaises(ValueError):
                    build([(owner, changed, images)])

    def test_round_signature_and_persisted_history_are_immutable(self):
        owner, _ = self.seed(verified=True)
        old, images = self.w.store.load(owner)
        for field in ('version', 'time', 'steps', 'reviewer', 'result', 'expected', 'basis', 'facts'):
            with self.subTest(field=field):
                altered = deepcopy(old)
                last = altered['evidence'][-1]
                if field == 'facts':
                    last.pop(field, None)
                else:
                    last[field] = 'Changed'
                with self.assertRaises(ValueError):
                    build([(owner, altered, images)])
                altered['status'] = 'Pending'
                with self.assertRaises(ValueError):
                    self.w.store.save(owner, altered)
                self.assertEqual(self.raw(owner)[0], old)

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

    def test_old_rc1_unbound_verification_is_preserved_only_as_history(self):
        # Build the two-table RC1 shape independently, including a previously
        # "Verified" row whose steps were edited after its original fixed round.
        self.assertTrue(self.w.close())
        self.path = self.out / 'old unbound.sqlite3'
        d = issue()
        d['steps'] += '\nChangedAfterFix'
        d['status'] = 'Verified'
        d['evidence'].append(dict(subsequent(verdict='fixed'), time='2026-12-22T09:00:00+08:00'))
        body = json.dumps(d, ensure_ascii=False)
        pics = [(17, entry['uid'], image_bytes(solid(color=color)))
                for entry, color in zip(d['evidence'], (ORIGINAL, FIXED))]
        db = sqlite3.connect(self.path)
        try:
            with db:
                db.execute('PRAGMA user_version=2')
                db.execute('CREATE TABLE issues(id INTEGER PRIMARY KEY AUTOINCREMENT, '
                           'body TEXT NOT NULL, a BLOB, b BLOB, updated TEXT NOT NULL)')
                db.execute('CREATE TABLE pictures(owner INTEGER REFERENCES issues(id) ON DELETE CASCADE, '
                           'uid TEXT, png BLOB NOT NULL, PRIMARY KEY(owner,uid))')
                db.execute('INSERT INTO issues VALUES(17,?,NULL,NULL,?)', (body, STAMP))
                db.executemany('INSERT INTO pictures VALUES(?,?,?)', pics)
        finally:
            db.close()
        self.w = Studio(self.path, False)
        self.w.show()
        self.w.show_case(17)
        backup = self.w.store.backup
        self.assertIsNotNone(backup)
        digest = hashlib.sha256(backup.read_bytes()).hexdigest()
        self.assertEqual(backup.with_suffix('.sha256').read_text(encoding='utf8').split()[0], digest)
        db = sqlite3.connect(backup.as_uri() + '?mode=ro', uri=True)
        try:
            self.assertEqual(db.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
            self.assertEqual(db.execute('SELECT body FROM issues').fetchone(), (body,))
            self.assertCountEqual(db.execute('SELECT * FROM pictures').fetchall(), pics)
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='bindings'").fetchone())
        finally:
            db.close()
        restored = self.w.data
        self.assertEqual(restored['status'], 'Pending')
        self.assertEqual(restored['legacy_status_v2'], 'Verified')
        self.assertFalse(self.verify_enabled())
        self.assertEqual(restored['evidence'], d['evidence'])
        self.approve_legacy_issue()
        md = self.delivery('unbound', {17: [ORIGINAL, FIXED]})
        self.assertIn('Pending retest', md)
        self.assertNotIn('Verified', md)
        self.assertIn('Fixed', md)
        self.w.fields['note'].setPlainText('Preserve historical result')
        self.assertTrue(self.w.save())
        persisted = self.reopen()
        self.assertEqual(persisted['status'], 'Pending')
        self.assertIsNone(self.w.store.backup)
        self.retest('1.3', 'ReconfirmedUnderCurrentConditions', FIXED)
        self.assertEqual(self.reopen()['status'], 'Verified')
        self.assertEqual(self.raw(17)[1], [ORIGINAL, FIXED, FIXED])

    def test_commit_failure_retains_checked_frames(self):
        owner, _ = self.seed(verified=True)
        before = self.raw(owner)
        dlg = self.frames(('PrivateCandidate', PRIVATE))
        with patch.object(self.w.store, 'save', side_effect=OSError('simulated full disk')):
            dlg.save_button.click()
        self.assertTrue(dlg.save_button.isEnabled())
        self.assertEqual(self.raw(owner), before)
        self.assertEqual([f.step for f in dlg.selected()], ['PrivateCandidate'])
        dlg.save_button.click()
        self.assertEqual(self.raw(owner)[1], [ORIGINAL, FIXED, PRIVATE])
        self.assertEqual(self.reopen()['status'], 'Verified')

    def test_project_move_is_explicit_and_filtered(self):
        w = self.w
        a, _ = self.seed(project='Example A', title='OnlyAlpha', color='#412047')
        b, _ = self.seed(project='Client B', title='OnlyBeta', color='#135784')
        other, _ = self.seed(project='Client B', title='BetaAgain', color='#148241')
        owner, _ = self.seed(True, title='TransferCase')
        before, colors = self.raw(owner)
        self.assertTrue(w.fields['project'].isReadOnly())
        w.fields['project'].setText('Client B')
        self.assertFalse(w.save())
        self.assertEqual(self.raw(owner), (before, colors))
        w.show_case(owner)
        for project in ('Client B', ''):
            with self.assertRaises(ValueError):
                w.store.save(owner, dict(before, project=project))
        with self.assertRaises(ValueError):
            build([(i, *w.store.load(i)) for i in (a, b)])
        with patch.object(QInputDialog, 'getText', return_value=('Client B', True)):
            with patch.object(w, 'confirm', return_value=False) as confirm:
                w.move_project()
                prompt = confirm.call_args.args[0]
                for text in ('Example A', 'Client B', '2', '1'):
                    self.assertIn(text, prompt)
            self.assertEqual(self.raw(owner), (before, colors))
            md = self.delivery('beforeA', {a: ['#412047'], owner: colors}, True)
            self.assertNotIn('OnlyBeta', md)
            with patch.object(w, 'confirm', return_value=True):
                w.move_project()
        moved = self.reopen()
        self.assertEqual((moved['project'], moved['status']), ('Client B', 'Pending'))
        self.assertFalse(self.verify_enabled())
        self.assertEqual(moved['evidence'], before['evidence'])
        for project, expected in [('Example A', {a}), ('Client B', {owner, b, other})]:
            self.w.search.setText(project)
            APP.processEvents()
            rows = self.w.history
            self.assertEqual({rows.item(i).data(Qt.UserRole) for i in range(rows.count())}, expected)
        self.w.search.clear()
        with self.assertRaises(ValueError):
            self.w.store.save(owner, before)  # late save from the old project
        # RC15 adds a mandatory per-picture review at the destination, even for
        # previously unmarked desktop images. Preserve all original post-move checks.
        from panels import Review
        self.w.show_case(owner)
        gate = Delivery(self.w, True)
        gate.show()
        APP.processEvents()
        self.assertFalse(gate.make.isEnabled())
        self.assertEqual([i for i,_,_ in gate.review_targets], [owner]*len(colors))
        observed = []
        def verify_current(dialog):
            dialog.show()
            APP.processEvents()
            n = dialog.selector.currentIndex()
            observed.append(dialog.images[n].pixelColor(0,0).name())
            dialog.confirm.click()
            dialog.reject()
            return dialog.result()
        with patch.object(Review,'exec',verify_current):
            for index in range(len(colors)):
                self.assertEqual(len(gate.review_targets),len(colors)-index)
                self.assertFalse(gate.make.isEnabled())
                gate.open_review.click()
                APP.processEvents()
        self.assertEqual(observed, colors)
        self.assertTrue(gate.make.isEnabled())
        gate.reject()
        md = self.delivery('afterB', {owner: colors, b: ['#135784'], other: ['#148241']}, True)
        self.assertNotIn('OnlyAlpha', md)
        self.w.show_case(a)
        md = self.delivery('afterA', {a: ['#412047']}, True)
        self.assertNotIn('TransferCase', md)

    def test_delivery_and_capture_reject_concurrently_moved_row(self):
        owner, _ = self.seed()
        frame_dlg = self.frames(('PrivateCandidate', PRIVATE))
        preview = Delivery(self.w, True)
        self.assertEqual(preview.selected(), [owner])
        second = Store(self.path)
        try:
            second.transfer(owner, 'Example A', 'Client B')
        finally:
            second.db.close()
        preview.prepare()
        if preview.thread is not None:
            self.assertTrue(preview.thread.wait(12000))
            APP.processEvents()
            self.assertTrue(preview.thread.error)
            self.assertIsNone(preview.thread.result)
        self.assertEqual(preview.stack.currentIndex(), 0)
        frame_dlg.save_button.click()
        self.assertEqual(self.raw(owner)[1], [ORIGINAL])
        self.assertEqual(self.raw(owner)[0]['project'], 'Client B')
        self.assertTrue(frame_dlg.save_button.isEnabled())


if __name__ == '__main__':
    if '--keep' in sys.argv:
        sys.argv.remove('--keep')
        root = Path(__file__).resolve().parents[1] / 'qa' / 'safety'
        root.mkdir(parents=True, exist_ok=True)
        KEEP = Path(tempfile.mkdtemp(prefix='run-', dir=root))
        print(KEEP, flush=True)
    unittest.main(verbosity=2)
