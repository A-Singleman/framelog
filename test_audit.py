"""Independent v0.2 counterexamples. No real workspaces, windows, or clipboard."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from engine import (QApplication, QColor, QImage, QPainter, compare, flattened,
                    image_bytes, new_case)

APP = QApplication.instance() or QApplication([])
ROOT = Path(__file__).resolve().parent
STAMP = '2026-12-22T08:00:00+08:00'
SCOPE = 'Local QA only'


def solid(w=128, h=96, color='#17303A'):
    im = QImage(w, h, QImage.Format_RGB32)
    im.fill(QColor(color))
    return im


def issue(project='Example A'):
    from workspace import evidence
    data = new_case()
    data.update(project=project, title='Cannot export selected rows',
                environment=SCOPE, version='1.0', category='功能',
                steps='Open a local project.\nSelect row 0042 and press Export.',
                basis_type='requirement', basis='SPEC-X §4', conditions='1.x on Windows',
                expected='Only row 0042', actual='All rows', decision='defect',
                status='Recorded', reviewer='Tester QA', decided_at=STAMP,
                reason='Multiple rows were written to the file.',
                evidence=[evidence(kind='initial', version='1.0', time=STAMP,
                                   source='QA', environment=SCOPE)])
    return data


def subsequent(kind='retest', version='1.1', verdict='persists'):
    from workspace import evidence
    return evidence(kind=kind, version=version, time='2026-12-23T09:00:00+08:00',
                    source='QA', baseline=0, environment=SCOPE, result=(
                        'Only row 0042' if verdict == 'fixed' else 'All rows'),
                    conclusion=verdict, reviewer='Tester QA', steps='Select and export row 0042.',
                    expected='Only row 0042', conditions='1.x on Windows', basis='SPEC-X §4')


def legacy(path: Path, broken=False):
    """Build a v1 fixture with no v2 defaults and no dependency on migration code."""
    a = solid(color='#bb3322')
    b = solid(color='#336655')
    conn = sqlite3.connect(path)
    try:
        with conn:
            conn.execute('CREATE TABLE issues (id INTEGER PRIMARY KEY AUTOINCREMENT, '
                         'body TEXT NOT NULL, a BLOB, b BLOB, updated TEXT NOT NULL)')
            conn.execute('PRAGMA user_version=1')
            for n, project in enumerate(('历史 项目甲', '历史 项目乙'), 1):
                d = dict(project=project, title='原问题 %d' % n, environment=SCOPE,
                         steps='打开项目\n导出', expected='0042', actual='42', note='旧图',
                         marks=[['box', 0.2, 0.3, 0.6, 0.7], ['mask', 0, 0, 0.1, 0.2]],
                         severity='High', status='Verified' if n == 1 else 'Open',
                         threshold=24, sample=False)
                body = '{broken' if broken and n == 2 else json.dumps(d, ensure_ascii=False)
                conn.execute('INSERT INTO issues(body,a,b,updated) VALUES (?,?,?,?)',
                             (body, image_bytes(a), image_bytes(b) if n == 1 else None, STAMP))
        return conn.execute('SELECT * FROM issues ORDER BY id').fetchall()
    finally:
        conn.close()


class BusinessTests(unittest.TestCase):
    def test_cart_acceptance(self):
        from workspace import quantity_check
        cases = json.loads((ROOT / 'handoff/cart_cases.json').read_text(encoding='utf8'))['cases']
        self.assertEqual(len(cases), 10)
        for row in cases:
            with self.subTest(case=row['id']):
                inputs = {k: copy.deepcopy(row[k]) for k in (
                    'before', 'after', 'requested', 'observed_metric', 'rule')}
                result = quantity_check(**inputs)
                self.assertEqual(result['conclusion'], row['expected']['conclusion'])
                self.assertEqual(result['expected_after'], row['expected']['expected_after'])
                self.assertTrue(result['reason'].strip())

    def test_unseen_scale_and_start(self):
        from workspace import quantity_check
        for before, units, factor, expected in (
                (11, 4, 7, 39), (0, 2, 6, 12), (1_000_000, 5, 2, 1_000_010)):
            for offset, verdict in ((0, 'matches'), (-1, 'rule_mismatch'), (1, 'rule_mismatch')):
                with self.subTest(before=before, offset=offset):
                    result = quantity_check(before, expected + offset, units, 'sku_pieces',
                                            dict(ref='LABEL-X', applicable=True, pieces_per_unit=factor))
                    self.assertEqual(result['expected_after'], expected)
                    self.assertEqual(result['conclusion'], verdict)

    def test_unknown_not_a_defect(self):
        from workspace import quantity_check
        rule = dict(ref='LABEL-X', applicable=True, pieces_per_unit=7)
        base = dict(before=11, after=38, requested=4, observed_metric='sku_pieces', rule=rule)
        variations = [dict(before=None), dict(before=-1), dict(before=False), dict(after=None),
                      dict(after=-2), dict(requested=None), dict(requested=True),
                      dict(observed_metric='unknown'), dict(rule=None), dict(rule={})]
        variations.extend(dict(rule={**rule, **change}) for change in [
            dict(ref='  '), dict(ref=None), dict(pieces_per_unit=None), dict(pieces_per_unit=-1),
            dict(pieces_per_unit=0), dict(pieces_per_unit=True), dict(applicable=False),
            dict(applicable=None), dict(applicable='False')])
        for variation in variations:
            with self.subTest(variation=variation):
                out = quantity_check(**{**base, **variation})
                self.assertEqual(out['conclusion'], 'needs_context')
                self.assertIsNone(out['expected_after'])
                self.assertTrue(out['reason'].strip())


class PixelAudit(unittest.TestCase):
    def test_reference_per_pixel_oracle(self):
        # Independent RGB and union calculation. Dimensions cross tile and strip boundaries.
        rng = random.Random(131)
        for width, height, threshold in ((31, 129, 0), (67, 257, 24), (64, 128, 254), (17, 17, 255)):
            with self.subTest(width=width, height=height, threshold=threshold):
                a, b = solid(width, height), solid(width, height)
                changed = visible = 0
                masks = [('mask', 0, 2, 3, 5), ('mask', 2, 0, 7, 3),
                         ('ignore', 3, 2, 4, 8), ('mask', 5, 4, 7, 8)]
                marks = [[mode, x/8, y/8, r/8, k/8] for mode, x, y, r, k in masks]
                for y in range(height):
                    for x in range(width):
                        first = tuple(rng.randrange(256) for _ in range(3))
                        second = first if rng.random() < .8 else tuple(rng.randrange(256) for _ in range(3))
                        a.setPixelColor(x, y, QColor(*first))
                        b.setPixelColor(x, y, QColor(*second))
                        if any((x+1)*8 > l*width and x*8 < r*width and
                               (y+1)*8 > t*height and y*8 < k*height for _, l, t, r, k in masks):
                            continue
                        visible += 1
                        changed += any(abs(u-v) > threshold for u, v in zip(first, second))
                groups = []
                self.assertEqual(compare(a, b, marks, threshold, groups)[1:], (changed, visible))
                self.assertEqual(sum(n for n, _ in groups), changed)

    def test_4k_edge_and_threshold(self):
        im = solid(3840, 2160)
        p = QPainter(im)
        try:
            for i in range(60):
                p.fillRect(0, 35*i, 3840, 34, QColor(40 + 2*i, 100, 175))
                p.drawText(80, 35*i + 23, f'Synthetic order {i:04d}  0/O  1,280.50')
        finally:
            p.end()
        changed = im.copy()
        for delta, count in ((24, 0), (25, 1)):
            with self.subTest(delta=delta):
                changed.setPixelColor(3839, 2159, QColor(23, 48 + delta, 58))
                groups = []
                visual, n, total = compare(im, changed, [], 24, groups)
                self.assertEqual((n, total), (count, 8_294_400))
                self.assertEqual(sum(c for c, _ in groups), count)
                if count:
                    self.assertTrue(groups[0][1].contains(3839, 2159))
                    self.assertEqual(visual.pixelColor(3839, 2159).name(), '#ee4934')

    def test_union_ignore_is_not_privacy(self):
        # Mask union occupies 7/16, ignored rightmost quarter another 4/16.
        a, b = solid(), solid(color='#ffffff')
        marks_a = [['mask', 0, 0, .5, .5], ['ignore', .75, 0, 1, 1]]
        marks_b = [['mask', .25, .25, .75, .75]]
        visual, n, total = compare(a, b, marks_a + marks_b, 24)
        self.assertEqual((n, total), (3840, 3840))
        for point in ((0, 0), (40, 30), (95, 71)):
            self.assertEqual(visual.pixelColor(*point).name(), '#101922')
        self.assertEqual(flattened(a, marks_a).pixelColor(127, 95), a.pixelColor(127, 95))
        self.assertEqual(flattened(b, marks_b).pixelColor(0, 0), b.pixelColor(0, 0))

    def test_full_union_no_comparable_pixels(self):
        a, b = solid(), solid(color='#ffffff')
        both = [['mask', 0, 0, .625, 1], ['mask', .5, 0, 1, 1]]
        visual, n, total = compare(a, b, both, 24)
        self.assertEqual((n, total), (0, 0))
        self.assertEqual(visual.pixelColor(127, 95).name(), '#101922')

    def test_shift_and_review_gate(self):
        from handoff.probe_shift import fixture
        from workspace import evidence, validate_delivery
        d = issue()
        ims = [fixture(0), fixture(112)]
        a = d['evidence'][0]
        a.update(marks=[['mask', .09, .28, .64, .45]], reviewed=True)
        b = evidence(kind='control', version='1.0', time=STAMP, environment=SCOPE, source='QA')
        d['evidence'].append(b)
        with self.assertRaises(ValueError):
            validate_delivery(d, ims)
        b.update(marks=[['mask', .09, .52, .64, .69]])
        with self.assertRaises(ValueError):
            validate_delivery(d, ims)
        b['reviewed'] = True
        validate_delivery(d, ims)
        diff = compare(*ims, a['marks'] + b['marks'], 24)[0]
        for im, e, y in zip(ims, [a, b], [158, 270]):
            im.setText('qa', 'NOT FOR EXPORT')
            self.assertEqual(im.pixelColor(92, y).name(), '#ed3c82')
            out = flattened(im, e['marks'])
            self.assertEqual(out.pixelColor(92, y).name(), '#101922')
            self.assertFalse(out.textKeys())
            self.assertEqual(diff.pixelColor(92, y).name(), '#101922')
        a['reviewed'] = False
        with self.assertRaises(ValueError):
            validate_delivery(d, ims)


class StateTests(unittest.TestCase):
    def test_machine_result_cannot_close(self):
        from workspace import validate_state
        d = issue()
        d.update(status='Verified', decision='matches')
        with self.assertRaises(ValueError):
            validate_state(d)
        d['evidence'].append(subsequent('control', verdict='fixed'))
        with self.assertRaises(ValueError):
            validate_state(d)

    def test_require_new_version_and_human_confirmation(self):
        from workspace import validate_state
        d = issue()
        d['status'] = 'Verified'
        for changes in (dict(version=''), dict(version='1.0'), dict(reviewer=' '),
                        dict(conclusion=''), dict(conclusion='cannot_reproduce'),
                        dict(conclusion='uncertain'), dict(conclusion='persists')):
            with self.subTest(changes=changes):
                d['evidence'][1:] = [{**subsequent(verdict='fixed'), **changes}]
                with self.assertRaises(ValueError):
                    validate_state(d)

    def test_latest_retest_wins(self):
        from workspace import validate_state
        d = issue()
        d['evidence'].extend([subsequent(), subsequent(version='1.2', verdict='fixed')])
        d['status'] = 'Verified'
        validate_state(d)
        d['evidence'].append(subsequent(version='1.3', verdict='persists'))
        with self.assertRaises(ValueError):
            validate_state(d)
        d['status'] = 'Reopened'
        validate_state(d)


class StoreTests(unittest.TestCase):
    def setUp(self):
        from workspace import Store
        self.Store = Store
        self.tmp = tempfile.TemporaryDirectory(prefix='独立 检查 ')
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'cases.sqlite3'

    def open(self):
        store = self.Store(self.path)
        self.addCleanup(store.db.close)
        return store

    def test_projects_reopen_and_history(self):
        store = self.open()
        d = issue()
        d['evidence'].extend([subsequent(), subsequent(version='1.2', verdict='fixed')])
        d['status'] = 'Verified'
        colors = ['#101015', '#212126', '#333338']
        i = store.insert(d, [solid(color=c) for c in colors])
        j = store.insert(issue('Example B'), [solid(color='red')])
        k = store.insert(issue('Example A'), [solid(color='blue')])
        m = store.insert(issue('Example B'), [solid(color='green')])
        for key in (k, m, j, i) * 3:
            old, _ = store.load(key)
            old['note'] = str(key)
            store.save(key, old)
        store.db.close()
        store = self.open()
        for key, project in ((i, 'Example A'), (k, 'Example A'), (j, 'Example B'), (m, 'Example B')):
            current, _ = store.load(key)
            self.assertEqual((current['note'], current['project']), (str(key), project))
        after, images = store.load(i)
        self.assertEqual(after['status'], 'Verified')
        self.assertEqual([ev['conclusion'] for ev in after['evidence'][1:]], ['persists', 'fixed'])
        self.assertEqual([im.pixelColor(20, 20).name() for im in images], colors)
        self.assertEqual([ev['version'] for ev in after['evidence']], ['1.0', '1.1', '1.2'])

    def test_database_lock_blocks_and_recovers(self):
        store = self.open()
        i = store.insert(issue(), [solid()])
        store.db.execute('PRAGMA busy_timeout=50')
        old, _ = store.load(i)
        edit = {**old, 'note': 'Pending edit'}
        other = sqlite3.connect(self.path)
        try:
            other.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):
                store.save(i, edit)
        finally:
            other.rollback()
            other.close()
        self.assertEqual(store.load(i)[0]['note'], old['note'])
        store.save(i, edit)
        self.assertEqual(store.load(i)[0]['note'], 'Pending edit')

    def test_stale_write_rejected(self):
        store = self.open()
        i = store.insert(issue(), [solid()])
        edited, _ = store.load(i)
        store.remove(i)
        with self.assertRaises((sqlite3.DatabaseError, KeyError, ValueError, RuntimeError, OSError)):
            store.save(i, edited)

    def test_migration_backup_reopens_v1(self):
        original = legacy(self.path)
        store = self.open()
        self.assertEqual(len(store.list()), 2)
        first, ims = store.load(1)
        self.assertEqual(first['project'], '历史 项目甲')
        self.assertNotEqual(first['status'], 'Verified')
        self.assertEqual([e['kind'] for e in first['evidence']], ['initial', 'control'])
        self.assertFalse(any(e['reviewed'] for e in first['evidence']))
        self.assertTrue(any(m[0] == 'mask' for m in first['evidence'][0]['marks']))
        self.assertEqual([im.pixelColor(20, 20).name() for im in ims], ['#bb3322', '#336655'])
        store.db.close()
        backups = [p for p in self.path.parent.rglob('*')
                   if p.is_file() and p != self.path and p.read_bytes().startswith(b'SQLite format 3')]
        self.assertTrue(backups, 'Missing independently restorable SQLite backup')
        check = sqlite3.connect(backups[0])
        try:
            self.assertEqual(check.execute('PRAGMA user_version').fetchone(), (1,))
            self.assertEqual(check.execute('PRAGMA quick_check').fetchone(), ('ok',))
            self.assertEqual(check.execute('SELECT * FROM issues ORDER BY id').fetchall(), original)
        finally:
            check.close()
        again = self.open()
        self.assertEqual(len(again.list()), 2)
        self.assertEqual(len(again.load(1)[1]), 2)

    def test_bad_migration_must_rollback(self):
        original = legacy(self.path, broken=True)
        with self.assertRaises((sqlite3.DatabaseError, ValueError, RuntimeError, OSError)):
            self.open()
        check = sqlite3.connect(self.path)
        try:
            self.assertEqual(check.execute('PRAGMA user_version').fetchone(), (1,))
            self.assertEqual(check.execute('SELECT * FROM issues ORDER BY id').fetchall(), original)
        finally:
            check.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
