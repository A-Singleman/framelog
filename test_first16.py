"""Desktop first run. Work only with disposable Qt workspaces, never the real clipboard."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QRect, QSize, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from acceptance_first16 import drop
from example16 import Example, examples, screenshot
from framelog import Studio
from i18n import _select, language
from outcomes import resolve, valid_facts
from welcome16 import placement, WindowMemory

APP = QApplication.instance() or QApplication([])


class PlacementTests(unittest.TestCase):
    screens = [('main', QRect(0, 0, 1366, 728)), ('left', QRect(-1920, -55, 1920, 1040))]
    minimum = QSize(910, 580)
    good = dict(screen='left', x=60, y=30, w=1280, h=720, maximized=False)

    def test_negative_origin_is_a_real_monitor(self):
        result = placement(self.good, self.screens, self.minimum)
        self.assertEqual(result, ('left', QRect(-1860, -25, 1280, 720), False))

    def test_unplugged_display_and_changed_dpi_do_not_strand_title_bar(self):
        saved = dict(self.good, x=7000, y=-200, w=3000, h=1900, maximized=True)
        name, rect, maximized = placement(saved, self.screens[:1], self.minimum)
        self.assertEqual(name, 'main')
        self.assertTrue(maximized)
        self.assertTrue(self.screens[0][1].contains(rect.adjusted(0, 0, 8, 40)))
        self.assertGreaterEqual(rect.width(), self.minimum.width())
        self.assertGreaterEqual(rect.height(), self.minimum.height())

    def test_invalid_settings_never_escape_or_start_minimized(self):
        for saved in (None, [], {}, dict(self.good, maximized=1), dict(self.good, x=10 ** 100),
                      dict(self.good, y='1'), dict(self.good, h=-1), dict(self.good, screen=123)):
            self.assertIsNone(placement(saved, self.screens, self.minimum))
        self.assertIsNone(placement(self.good, [], self.minimum))

    def test_very_small_display_prioritizes_title_bar(self):
        result = placement(self.good, [('small', QRect(0, 0, 800, 520))], self.minimum)
        self.assertEqual(result[1], QRect(0, 0, 910, 580))


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(_select, language())
        _select('en')
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / 'cases.sqlite3'

    def window(self):
        w = Studio(self.path, False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1366, 728)
        w.show()
        APP.processEvents()
        return w

    def test_opt_in_real_outcomes_without_demo_rows(self):
        w = self.window()
        before = w.store.list()
        self.assertEqual(len(before), 1)
        self.assertFalse(before[0][1]['sample'])
        for lang in ('en', 'zh'):
            _select(lang)
            rows = examples()
            self.assertEqual([len(imgs) for d, imgs in rows], [1, 2, 3, 1])
            self.assertEqual([resolve(d).status for d, _ in rows],
                             ['Pending', 'Verified', 'Reopened', 'Recorded'])
            self.assertEqual(rows[3][0]['decision'], 'needs_context')
            self.assertEqual([e['conclusion'] for e in rows[2][0]['evidence']], ['', 'fixed', 'persists'])
            for d, images in rows:
                self.assertTrue(d['sample'])
                for i, e in enumerate(d['evidence']):
                    self.assertEqual(e['number'], i + 1)
                    if i:
                        self.assertTrue(valid_facts(d, e))
                        self.assertTrue(e['reviewer'])
            self.assertNotEqual(rows[2][1][1], rows[2][1][2])
        self.assertEqual(w.store.list(), before)
        self.assertEqual(w.store.db.execute('SELECT count(*) FROM pictures').fetchone(), (0,))

    def test_dialog_uses_current_selection_on_every_click(self):
        w = self.window()
        w.fields['project'].setText('Training draft')
        dialog = Example(w)
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.close)
        dialog.show()
        APP.processEvents()
        self.assertEqual(dialog.issues.checkedId(), 2)
        self.assertEqual(dialog.tabs.checkedId(), 2)
        self.assertLessEqual(dialog.minimumSizeHint().height(), 580)
        for j in (3, 2, 1, 0, 2):
            dialog.issues.button(j).click()
            d, images = dialog.rows[j]
            for i in range(3):
                button = dialog.tabs.button(i)
                self.assertEqual(button.isVisible(), i < len(images))
                if i < len(images):
                    button.click()
                    self.assertEqual(dialog.preview.image, images[i])
                    self.assertIn(f'E{i+1:02}', button.text())
        self.assertEqual(w.fields['project'].text(), 'Training draft')

    def test_link_does_not_cover_import_or_capture(self):
        w = self.window()
        self.assertEqual(w.welcome.shortcut.key().toString(), 'F1')
        for lang in ('en', 'zh'):
            _select(lang)
            self.assertIn('sample' if lang == 'en' else '示例', w.welcome.button.text())
            for width, height in ((1366, 728), (1024, 640), (910, 580), (1440, 900)):
                w.resize(width, height)
                APP.processEvents()
                button = w.welcome.button
                if width >= 1366:
                    self.assertTrue(button.isVisible())
                if button.isVisible():
                    self.assertTrue(w.board.rect().contains(button.geometry()))
                    self.assertFalse(any(button.geometry().intersects(x.geometry())
                                         for x in w.board.start_actions))
        w.edit_assessment()
        self.assertFalse(w.welcome.shortcut.isEnabled())
        self.assertFalse(w.welcome.button.isEnabled())
        w.exit_assessment()
        self.assertTrue(w.welcome.button.isEnabled())

    def test_repeated_drag_and_cancelled_browse_leave_the_original_untouched(self):
        w = self.window()
        self.assertFalse(w.windowIcon().isNull())
        im = screenshot(2, 0)
        path = self.folder / '截图 # 0042.png'
        self.assertTrue(im.save(str(path)))
        self.assertFalse(drop(APP, w.board, [path, path]))
        self.assertFalse(w.images)
        self.assertIn('one local', w.statusText.text())
        self.assertTrue(drop(APP, w.board, [path]))
        self.assertEqual(w.images, [im])
        self.assertFalse(w.welcome.button.isVisible())
        before = w.store.list()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=('', '')) as chooser:
            w.browse()
            chooser.assert_called_once()
        with patch.object(w, 'confirm', return_value=False) as question:
            drop(APP, w.board, [path])
            question.assert_called_once()
        self.assertEqual(w.store.list(), before)
        self.assertEqual(w.images, [im])

    def test_window_settings_are_bounded_local_and_recoverable(self):
        w = self.window()
        memory = WindowMemory(w)
        self.assertEqual(memory.path.parent, self.folder)
        self.assertIsNone(memory.read())
        memory.path.write_bytes(b'{' + b' ' * 3000)
        self.assertIsNone(memory.read())
        memory.path.write_bytes(b'{')
        self.assertIsNone(memory.read())
        w.resize(1010, 631)
        w.move(15, 25)
        APP.processEvents()
        self.assertTrue(memory.save())
        saved = memory.read()
        self.assertEqual((saved['x'], saved['y'], saved['w'], saved['h']), (15, 25, 1010, 631))
        self.assertFalse(saved['maximized'])
        self.assertEqual(set(saved), {'screen', 'x', 'y', 'w', 'h', 'maximized'})

    def test_drop_in_compare_cannot_replace_evidence(self):
        w = self.window()
        path = self.folder / 'initial.png'
        self.assertTrue(screenshot(1, 0).save(str(path)))
        w.replace(screenshot(2, 0))
        w.add_control()
        w.replace(screenshot(2, 1))
        w.switch(2)
        before = w.store.list()
        self.assertFalse(drop(APP, w.board, [path]))
        self.assertEqual(w.store.list(), before)
        self.assertIn('image tab', w.statusText.text())
