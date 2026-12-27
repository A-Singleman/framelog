"""Offline UI, workspace preference and language-boundary checks on synthetic data."""
import ast
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

import i18n
from capture import CaptureDialog, SurfaceError
from canvas import Board
from i18n import bind_language, init_language, language, localize, set_language, tr, zh
from publication import Labels


class LocaleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.pref = self.root / '.framelog-language'
        self.addCleanup(i18n._select, language())
        self.addCleanup(setattr, i18n, '_preference', i18n._preference)
        init_language(self.root)

    def test_workspace_isolation_and_default(self):
        self.assertEqual((language(), zh(), tr('File','文件')), ('en', False, 'File'))
        self.assertFalse(self.pref.exists())
        self.assertTrue(set_language('zh'))
        self.assertEqual(self.pref.read_bytes(), b'zh')
        self.assertEqual(init_language(self.root / 'different'), 'en')
        self.assertEqual(init_language(self.root), 'zh')
        self.assertEqual(tr('File','文件'), '文件')
        self.assertTrue(set_language('en'))
        self.assertEqual(init_language(self.root), 'en')
        self.pref.write_bytes(b'\xff\xfe')
        self.assertEqual(init_language(self.root), 'en')
        with self.assertRaises(ValueError):
            set_language('invalid')
        self.assertEqual(self.pref.read_bytes(), b'\xff\xfe')

    def test_session_language_even_when_preference_cannot_be_saved(self):
        self.pref.mkdir()
        self.assertFalse(set_language('zh'))
        self.assertTrue(zh())
        self.assertTrue(self.pref.is_dir())
        self.assertEqual(init_language(self.root), 'en')

    def test_callback_lifetime(self):
        calls = []
        widget = QWidget()
        bind_language(widget, lambda: calls.append(language()))
        self.assertFalse(calls)
        set_language('zh')
        set_language('zh')
        self.assertEqual(calls, ['zh'])
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        set_language('en')
        self.assertEqual(calls, ['zh'])

    def test_standard_context_menu_language(self):
        for context in ('QLineEdit', 'QWidgetTextControl'):
            set_language('zh')
            self.assertIn('复制', QCoreApplication.translate(context, '&Copy'))
            set_language('en')
            self.assertEqual(QCoreApplication.translate(context, '&Copy'), '&Copy')

    def test_translated_diagnostics_preserve_file_names_and_issue_ids(self):
        self.assertEqual(localize('FL-0002   请补充标题、初测截图'),
                         'FL-0002   Missing fields · title, initial screenshot')
        self.assertIn('E01, E22',localize('有多图遮挡，请逐图预览并确认。待复核图 E01、E22'))
        self.assertIn('cross-reference', localize('PDF 导航生成失败（交叉引用表），请检查报告与 Qt 版本'))
        self.assertIn('Observed 30', localize('0 + 10 × 3 = 30，实际 30。'))
        self.assertEqual(localize('无法绘制图片 已取消.png'), 'Cannot draw image 已取消.png')
        self.assertEqual(localize("[WinError 5] 拒绝访问。: '已取消.png'"),
                         "[WinError 5] Access is denied.: '已取消.png'")
        self.assertEqual(localize('我的记录 报告已取消'), '我的记录 报告已取消')
        self.assertEqual(localize('请补充已取消的订单'), '请补充已取消的订单')
        set_language('zh')
        self.assertEqual(localize('PNG encoding failed'), 'PNG 编码失败')
        self.assertEqual(localize("[Errno 13] Permission denied: 'Added.png'"),
                         "[Errno 13] 权限不足: 'Added.png'")

    def test_core_literal_errors_have_english_copy(self):
        for source in ['capture', 'workspace', 'provenance', 'engine', 'publication', 'canvas',
                       'pdf_navigation', 'reports']:
            file = Path(__file__).with_name(source+'.py')
            for node in ast.walk(ast.parse(file.read_text(encoding='utf-8-sig'))):
                if not isinstance(node, ast.Raise) or not isinstance(node.exc, ast.Call):
                    continue
                for value in node.exc.args:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        self.assertNotRegex(localize(value.value), r'[\u4e00-\u9fff]',
                                            f'{source}.py line {node.lineno}')

    def demo(self):
        native = patch('capture._windows', return_value=False)
        native.start()
        self.addCleanup(native.stop)
        self.saved = []
        w = CaptureDialog(None, lambda frames: self.saved.extend(frames) or True)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.show()
        w.hotkey_check.setChecked(False)
        w.demo_button.click()
        QTest.qWait(25)
        self.assertIsNotNone(w.demo)
        return w

    def test_capture_language_switch_leaves_selection_marks_and_focus_alone(self):
        w = self.demo()
        w.history_check.setChecked(True)
        w.start_button.click()
        w.demo.add_button.click()
        set_language('zh')
        self.assertEqual((w.state, w.demo.quantity), ('live', 3))
        self.assertTrue(w.history_check.isChecked())
        self.assertEqual(w.mark_button.text(), '留图并复核')
        w.mark_button.click()
        self.assertEqual(w.state, 'review')
        QTest.qWait(20)
        w.frames.setCurrentRow(0)
        w.frames.item(0).setCheckState(Qt.Checked)
        frame = w.preview.frame
        p = w.preview.rect().center()
        QTest.mousePress(w.preview, Qt.LeftButton, Qt.NoModifier, p - QPoint(10,10))
        QTest.mouseRelease(w.preview, Qt.LeftButton, Qt.NoModifier, p + QPoint(10,10))
        self.assertEqual(len(frame.marks), 1)
        raw = '已取消  /  révision  /  试运行 0042'
        w.step.setFocus()
        w.step.setText(raw)
        w.step.setSelection(2, 6)
        selected = w.step.selectedText()
        snapshot = frame.image.cacheKey()
        set_language('en')
        self.app.processEvents()
        self.assertEqual(w.title.text(), 'Review frames')
        self.assertEqual(w.frames.currentRow(), 0)
        self.assertEqual(len(w.selected()), 2)
        self.assertEqual(frame.image.cacheKey(), snapshot)
        self.assertEqual(len(frame.marks), 1)
        self.assertTrue(w.step.hasFocus())
        self.assertEqual(w.step.text(), raw)
        self.assertEqual(w.step.selectedText(), selected)
        w.frames.setCurrentRow(1)
        self.assertIn('Screenshot captured', w.step.text())
        w.save_button.click()
        self.assertEqual(self.saved[0][2], raw)
        self.assertTrue(self.saved[1][2].endswith('  ◉'))
        self.assertIn('已留图', Labels('zh').steps(self.saved[1][2]))
        self.assertIn('Screenshot captured', Labels('en').steps(self.saved[1][2]))

    def test_only_whole_generated_capture_lines_translate(self):
        notes = '客户已留图。\r\n+01:03.4  ◉ Notes\r\n+12:43.7  已留图，检查客户编号\r\n'
        data = notes + '+00:00.0  ◉\r\n+12:54.0  已留图'
        self.assertEqual(Labels('en').steps(data),
                         notes + '+00:00.0  Screenshot captured\r\n+12:54.0  Screenshot captured')
        self.assertEqual(Labels('zh').steps(data), notes + '+00:00.0  已留图\r\n+12:54.0  已留图')

    def test_capture_pause_failure_retry_and_cancel(self):
        w = self.demo()
        w.start_button.click()
        with patch.object(w, 'validate', side_effect=SurfaceError('拒绝访问')):
            w.mark_button.click()
        self.assertIn('Access denied', w.status.text())
        self.assertEqual(w.state, 'paused')
        self.assertFalse(w.timer.isActive())
        set_language('zh')
        self.assertIn('拒绝访问', w.status.text())
        w.pause_button.click()
        w.mark_button.click()
        with patch.object(w, 'on_accept', side_effect=OSError('系统找不到指定的路径。')):
            w.save_button.click()
        self.assertIn('未保存', w.status.text())
        set_language('en')
        self.assertIn('cannot find the path', w.status.text())
        self.assertTrue(w.save_button.isEnabled())
        self.assertEqual(len(w.selected()), 1)
        w.discard_button.click()
        self.assertIsNone(w.target)
        self.assertIsNone(w.preview.frame)
        self.assertFalse(w.ring.frames)
        self.assertEqual(self.saved, [])

    def board(self):
        board = Board()
        self.addCleanup(board.deleteLater)
        self.addCleanup(board.close)
        board.resize(510, 270)
        board.show()
        self.app.processEvents()
        a = QImage(320, 180, QImage.Format_RGB32)
        a.fill(Qt.white)
        b = a.copy()
        b.setPixelColor(42, 12, Qt.black)
        b.setPixelColor(300, 160, Qt.black)
        board.reset([a,b], [['mask', .1, .05, .2, .15]], 0, [])
        return board

    def test_board_split_side_and_language_keep_redactions_and_view(self):
        board = self.board()
        board.setmode(2)
        QTest.keyClick(board, Qt.Key_Right)
        self.assertAlmostEqual(board.divider, .55)
        board.scale(1.5)
        set_language('zh')
        self.assertEqual((board.mode, board.zoom), (2, 1.5))
        self.assertAlmostEqual(board.divider, .55)
        self.assertIn('分隔线', board.accessibleDescription())
        board.resize(230, 142)
        board.setmode(4)
        self.assertFalse(board.grab().isNull())
        self.assertEqual(board.shown(0).pixelColor(42,12).name(), '#101922')
        set_language('en')
        self.assertEqual(board.accessibleName(), 'Side by side')
        self.assertEqual(board.shown(0).pixelColor(42,12).name(), '#101922')
        self.assertEqual(board.ims[0].pixelColor(42,12).name(), '#ffffff')

    def test_board_pixel_comparison_and_localized_failure(self):
        board = self.board()
        board.setmode(3)
        self.assertFalse(board.shown(3).isNull())
        self.assertEqual(board.ratio[0], 1)
        board.next_change()
        self.assertEqual(board.focusIndex, 0)
        set_language('zh')
        self.assertEqual(board.accessibleName(), '像素差异')
        self.assertEqual(board.focusIndex, 0)
        self.assertEqual(board.ratio[0], 1)
        board.invalidate()
        with patch('canvas.compare', side_effect=ValueError('需要两张尺寸相同的截图')):
            self.assertTrue(board.shown(3).isNull())
        self.assertFalse(board.grab().isNull())
        set_language('en')
        self.assertIn('same size', localize(board.failure))
        board.invalidate()
        self.assertFalse(board.shown(3).isNull())


if __name__ == '__main__':
    unittest.main(verbosity=2)
