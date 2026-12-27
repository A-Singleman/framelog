"""RC17 lab regressions for compact laptop work areas and initial retests."""
import os
from pathlib import Path
import tempfile
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QSize
from PySide6.QtTest import QTest

from acceptance import synthetic
from acceptance_rc4 import fixture
from framelog import Studio
from i18n import _select, language
from panels import Retest

APP=QApplication.instance() or QApplication([])


class CompactLaptop(unittest.TestCase):
    def setUp(self):
        self.addCleanup(_select,language())
        _select('en')
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.w=Studio(Path(temp.name)/'workspace.sqlite3',False)
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.close)
        self.w.resize(1092,534)
        self.w.show()
        APP.processEvents()

    def test_reach_import_and_assess_at_1366_125_percent(self):
        # Leave 80 logical pixels for the caption and taskbar.
        w=self.w
        self.assertEqual(w.size(),QSize(1092,534))
        for b in (w.openbtn,w.ship,w.record_button,w.lang_button):
            self.assertTrue(b.isVisible())
            self.assertTrue(b.visibleRegion().contains(b.rect().center()))
        QTest.mouseClick(w.record_button,Qt.LeftButton)
        APP.processEvents()
        self.assertIsNotNone(w.assessment)
        self.assertTrue(w.assessment.cancel.visibleRegion().contains(w.assessment.cancel.rect().center()))
        QTest.mouseClick(w.assessment.cancel,Qt.LeftButton)
        self.assertIsNone(w.assessment)

    def test_annotation_toolbar_retains_readable_labels_or_tooltips(self):
        w=self.w
        w.replace(synthetic())
        for width in (1280,1092,1440,1092):
            w.resize(width,534)
            APP.processEvents()
            for key in ('box','mask','ignore'):
                b=w.tools[key]
                self.assertTrue(b.isVisible() and b.toolTip() and b.accessibleName())
                self.assertFalse(b.icon().isNull())
                if b.text():
                    required=b.iconSize().width()+6+b.fontMetrics().horizontalAdvance(b.text())
                    self.assertGreaterEqual(b.width(),required,b.text())
                if width==1440:
                    self.assertTrue(b.text())

    def test_draft_assessment_icon_survives_theme_changes(self):
        w=self.w
        for mode in ('dark','light'):
            self.assertTrue(w.appearance.select(mode))
            APP.processEvents()
            b=w.decide_button
            self.assertTrue(b.isVisible() and b.isEnabled())
            image=b.icon().pixmap(b.iconSize()).toImage()
            tones=[image.pixelColor(x,y).lightness() for x in range(image.width())
                   for y in range(image.height()) if image.pixelColor(x,y).alpha()>80]
            self.assertTrue(tones)
            if mode=='light':
                self.assertLess(min(tones),180)

    def test_initial_retest_without_layout_previews_tested_build(self):
        w=self.w
        i=w.store.insert(fixture(),[synthetic()])
        w.open_case(i)
        dialog=Retest(w,w.data)
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.reject)
        dialog.attach(synthetic(fixed=True))
        dialog.version.setText('1.1')
        dialog.result.setPlainText('ID is 0042')
        dialog.conclusion.setCurrentIndex(dialog.conclusion.findData('fixed'))
        self.assertIn('Testing 1.1',dialog.intent_tip.text())
        self.assertIn('Testing 1.1',dialog.intent_tip.accessibleName())
        dialog.intent.setCurrentIndex(1)
        self.assertNotIn('Testing 1.1',dialog.intent_tip.text())
        self.assertIn('Historical',dialog.intent_tip.text())
