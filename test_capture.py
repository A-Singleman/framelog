"""Isolated checks. No desktop, clipboard or external application is sampled."""
import os
import threading
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest

from capture import CaptureDialog, Frame, Ring, SurfaceError, _Request
from engine import flattened


class CaptureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.saved = []
        self.w = CaptureDialog(None, lambda frames: self.saved.extend(frames) or True)
        self.w.show()
        self.w.hotkey_check.setChecked(False)
        QTest.qWait(40)

    def tearDown(self):
        self.w.close()
        self.app.processEvents()

    def prepare(self, rolling=False):
        self.w.demo_button.click()
        self.w.history_check.setChecked(rolling)
        QTest.qWait(50)
        self.w.start_button.click()
        self.assertEqual(self.w.state, 'live', self.w.status.text())

    def test_explicit_target_and_opt_in(self):
        self.assertFalse(self.w.start_button.isEnabled())
        self.assertFalse(self.w.history_check.isChecked())
        self.prepare()
        self.assertFalse(self.w.ring.frames)
        self.w.demo.add_button.click()
        self.w.mark_button.click()
        self.assertEqual(self.w.state, 'review')
        self.assertEqual(len(self.w.ring.frames), 1)
        self.assertIn('已留图', self.w.step.text())
        self.assertNotIn('点击', self.w.step.text())
        self.w.step.setText('+00:02.4  核对数量')
        self.w.save_button.click()
        self.assertEqual(len(self.saved), 1)
        image, marks, step, iso, source = self.saved[0]
        self.assertFalse(image.isNull())
        self.assertFalse(marks)
        self.assertEqual(step, '+00:02.4  核对数量')
        self.assertIn('T', iso)
        self.assertIn('演练', source)
        self.assertFalse(self.w.ring.frames)
        self.assertIsNone(self.w.preview.frame)

    def test_both_limits(self):
        ring = Ring()
        image = QImage(10, 8, QImage.Format_RGB32)
        image.fill(Qt.white)
        for second in range(46):
            ring.append(Frame(image, second, '', ''))
        self.assertEqual(len(ring.frames), 31)
        self.assertEqual(ring.span, 30)
        self.assertEqual(ring.frames[0].elapsed, 15)
        ring = Ring(640)
        for second in [.01, .25, .89, 1.07]:
            ring.append(Frame(image, second, '', ''))
        self.assertEqual(ring.size, 640)
        self.assertEqual(len(ring.frames), 2)
        self.assertAlmostEqual(ring.span, .18)

    def test_per_frame_masks_remove_and_review(self):
        self.prepare(True)
        QTest.qWait(1100)
        self.w.mark_button.click()
        self.assertGreaterEqual(len(self.w.ring.frames), 3)
        listing = self.w.frames
        listing.setCurrentRow(0)
        listing.item(0).setCheckState(Qt.Checked)
        pad = self.w.preview
        center = pad.rect().center()
        QTest.mousePress(pad, Qt.LeftButton, Qt.NoModifier, center - QPoint(15, 15))
        QTest.mouseRelease(pad, Qt.LeftButton, Qt.NoModifier, center + QPoint(15, 15))
        self.assertEqual(len(pad.frame.marks), 1)
        listing.setCurrentRow(1)
        self.assertFalse(pad.frame.marks)
        self.w.remove_button.click()
        self.assertEqual(len(self.w.ring.frames), listing.count())
        self.w.save_button.click()
        self.assertEqual(len(self.saved), 2)
        image, marks, *_ = self.saved[0]
        masked = flattened(image, marks)
        self.assertEqual(masked.pixelColor(masked.rect().center()).name(), '#101922')
        self.assertFalse(self.saved[1][1])

    def test_close_minimize_and_permission_errors(self):
        self.prepare(True)
        self.w.demo.showMinimized()
        QTest.qWait(360)
        self.assertEqual(self.w.state, 'paused')
        self.w.demo.showNormal()
        QTest.qWait(50)
        self.w.pause_button.click()
        self.assertEqual(self.w.state, 'live')
        with patch.object(self.w, 'validate', side_effect=SurfaceError('拒绝访问')):
            self.w.mark_button.click()
            self.assertEqual(self.w.state, 'paused')
            self.assertIn('拒绝访问', self.w.status.text())
        self.w.pause_button.click()
        self.w.demo.close()
        QTest.qWait(360)
        self.assertEqual(self.w.state, 'paused')
        self.w.stop_button.click()
        self.assertFalse(self.w.ring.frames)
        self.assertFalse(self.saved)

    def test_cancel_no_residue(self):
        self.prepare(True)
        self.w.pause_button.click()
        self.assertFalse(self.w.timer.isActive())
        self.w.pause_button.click()
        self.w.mark_button.click()
        self.assertTrue(self.w.ring.frames)
        self.w.reject()
        self.assertFalse(self.saved)
        self.assertFalse(self.w.ring.frames)
        self.assertIsNone(self.w.preview.frame)
        self.assertFalse(self.w.frames.count())
        self.assertFalse(self.w.timer.isActive())
        self.assertFalse(self.w.registered)

    def test_failed_save_keeps_selection(self):
        self.prepare()
        self.w.mark_button.click()
        self.w.on_accept = lambda _: False
        self.w.save_button.click()
        self.assertEqual(self.w.state, 'review')
        self.assertTrue(self.w.ring.frames)
        self.assertTrue(self.w.isVisible())
        self.w.frames.item(0).setCheckState(Qt.Unchecked)
        self.assertFalse(self.w.save_button.isEnabled())

    def test_reopen_after_cancel_has_no_previous_target(self):
        self.prepare(True)
        self.w.mark_button.click()
        self.w.step.setText('synthetic-only')
        self.w.reject()
        self.w.show()
        QTest.qWait(40)
        self.assertEqual(self.w.state, 'ready')
        self.assertTrue(self.w.start_button.isVisible())
        self.assertFalse(self.w.start_button.isEnabled())
        self.assertFalse(self.w.history_check.isChecked())
        self.assertFalse(self.w.history_check.isEnabled())
        self.assertFalse(self.w.step.text())
        self.assertIsNone(self.w.target)
        self.assertIsNone(self.w.demo)
        self.assertFalse(self.w.ring.frames)

    def test_late_native_result_is_discarded(self):
        started, finish = threading.Event(), threading.Event()

        def delayed(target, cancelled):
            started.set()
            finish.wait(2)
            return (1, 1, bytes(4))

        with patch('capture._pixels', side_effect=delayed):
            pending = _Request(('fixture',), True, .01, '')
            try:
                self.assertTrue(started.wait(1))
                second = _Request(('fixture',), True, .03, '')
                self.assertTrue(second.done.wait(1))
                self.assertIn('未结束', second.result)
                pending.cancel()
            finally:
                finish.set()
            self.assertTrue(pending.done.wait(1))
            self.assertIsNone(pending.result)

    def test_single_frame_must_not_sample_before_mark(self):
        self.prepare(False)
        with patch.object(self.w.demo, 'grab', side_effect=AssertionError('unexpected capture')):
            QTest.qWait(1150)
        self.assertEqual(self.w.state, 'live')
        self.assertFalse(self.w.ring.frames)
        self.w.stop_button.click()
        self.w.trigger()
        self.assertFalse(self.w.timer.isActive())
        self.assertFalse(self.w.ring.frames)
        self.assertFalse(self.saved)


if __name__ == '__main__':
    unittest.main(verbosity=2)
