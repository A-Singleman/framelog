"""Reproducible desktop visual behaviours using only synthetic local workspaces."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QPlainTextEdit,QMessageBox
from PySide6.QtGui import QPalette
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from framelog import Studio
from i18n import _select,language
from theme14 import colour

APP=QApplication.instance() or QApplication([])

class VisualStation18(TestCase):
    def setUp(self):
        self.addCleanup(_select,language())
        _select('en')
        work=TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.w=w=Studio(Path(work.name)/'sample.sqlite3',False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.show()
        w.activateWindow()
        APP.processEvents()

    def test_title_view_is_plain_text_with_live_uncommitted_data(self):
        w=self.w
        value='<b>Delta</b> & Beta · 订单编号'+(' PX-48 缺失第一位'*30)
        w.fields['title'].setPlainText(value)
        self.assertIn('&lt;b&gt;',w.fields['title'].toolTip())
        self.assertEqual(w.title_reader.shortcut.key().toString(),'F2')
        got=[]
        def inspect():
            widget=APP.activeModalWidget()
            if not widget:return
            try:
                field=widget.findChild(QPlainTextEdit,'readTitle')
                if field:got.append((field.toPlainText(),field.isReadOnly()))
            finally:
                widget.close()
        QTimer.singleShot(20,w,inspect)
        QTest.keyClick(w,Qt.Key_F2)
        self.assertEqual(got,[(value,True)])
        self.assertEqual(w.fields['title'].toPlainText(),value)

    def test_theme_switch_preserves_single_and_wrapped_title_height(self):
        w=self.w
        w.resize(1280,665)
        title=w.fields['title']
        w.proof_button.show()
        for text in ('CSV drops leading zeros','Order number 042 — 缺失前导零 '*8):
            title.setPlainText(text)
            APP.processEvents()
            w.fit_title()
            APP.processEvents()
            expected=title.height()
            self.assertIn(expected,(33,55))
            for theme in ('light','dark','system'):
                self.assertTrue(w.appearance.select(theme))
                APP.processEvents()
                self.assertEqual(title.height(),expected,theme)
                self.assertGreaterEqual(title.viewport().height(),title.fontMetrics().height())
                self.assertEqual(title.toPlainText(),text)

    def test_note_disclosure_preserves_delivery_text_and_reveals_presence(self):
        w=self.w
        self.assertTrue(w.notes_toggle.isChecked())
        w.fields['note'].setPlainText('Preserve AS-17')
        w.notes_toggle.click()
        self.assertTrue(w.fields['note'].isHidden())
        self.assertIn('Included in report',w.notes_toggle.text())
        _select('zh')
        self.assertIn('含交付内容',w.notes_toggle.text())
        self.assertTrue(w.persist())
        self.assertEqual(w.store.current(w.current)['note'],'Preserve AS-17')
        w.notes_toggle.click()
        self.assertTrue(w.fields['note'].isVisible())
        self.assertEqual(w.fields['note'].toPlainText(),'Preserve AS-17')

    def test_failed_saves_do_not_appear_as_saved(self):
        w=self.w
        for lang in ('en','zh'):
            _select(lang)
            w.fields['title'].setPlainText('Test save '+lang)
            self.assertEqual(w.saved.property('saveMode'),'editing')
            with patch.object(w.store,'save',side_effect=OSError('not writable')),patch.object(QMessageBox,'warning'):
                self.assertFalse(w.persist())
            self.assertEqual(w.saved.property('saveMode'),'error')
            self.assertTrue(w.dirty)
            self.assertTrue(w.persist())
            self.assertEqual(w.saved.property('saveMode'),'saved')
            self.assertFalse(w.dirty)

    def test_disclosure_has_a_readable_hint_at_minimum_width(self):
        w=self.w
        w.resize(910,580)
        w.fields['note'].setPlainText('Sample note')
        w.notes_toggle.click()
        for lang in ('en','zh'):
            _select(lang)
            APP.processEvents()
            button=w.notes_toggle
            self.assertTrue(button.toolTip() and button.accessibleName())
            self.assertGreaterEqual(button.width(),button.fontMetrics().horizontalAdvance(button.text())+24)

    def test_assessment_status_and_phrases_fit_a_narrow_details_pane(self):
        w=self.w
        for lang in ('en','zh'):
            _select(lang)
            for width in (1366,910,1092,1920,1440):
                w.resize(width,640)
                APP.processEvents()
                self.assertEqual(w.judgement.text(),w.judgement.value,(lang,width))
                self.assertFalse(w.phrases.isHidden())
                self.assertGreaterEqual(w.phrases.width(),w.phrases.fontMetrics().horizontalAdvance(w.phrases.text())+8)

    def test_dark_and_light_usable_severity_ink_and_wide_rails(self):
        w=self.w
        w.resize(1920,1080)
        APP.processEvents()
        self.assertGreater(w.side.width(),300)
        self.assertGreater(w.form.width(),340)
        self.assertGreater(w.board.width(),970)
        for mode in ('light','dark'):
            self.assertTrue(w.appearance.select(mode))
            APP.processEvents()
            from PySide6.QtGui import QColor
            def light(c):
                rgb=QColor(colour(w,c)).getRgbF()[:3]
                linear=[x/12.92 if x<=.04045 else ((x+.055)/1.055)**2.4 for x in rgb]
                return sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))
            for key in ('#435163','#9d4b09','#ad352a','#0f8563','#2452c9'):
                a,b=sorted([light(key),light('#e4ebff')])
                self.assertGreaterEqual((b+.05)/(a+.05),4.5,(mode,key))

