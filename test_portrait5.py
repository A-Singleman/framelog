"""Regression checks for RC5. Synthetic workspaces only, with no OS clipboard access."""
from io import BytesIO
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from framelog import Studio
from i18n import _select, language
from publication import build, render_preview
from portrait5 import drag, portrait
from test_audit import issue, solid


APP=QApplication.instance() or QApplication([])


class PortraitTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(_select,language())
        _select('en')
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def studio(self):
        w=Studio(Path(self.folder.name)/'test.sqlite3',False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(910,580)
        w.show()
        APP.processEvents()
        return w

    def fixture(self):
        w=self.studio()
        w.replace(portrait())
        APP.processEvents()
        return w,w.board

    def test_empty_mouse_enter_space_tab_and_localization(self):
        with patch.object(Studio,'paste') as paste, patch.object(Studio,'capture') as capture, \
             patch.object(QFileDialog,'getOpenFileName',return_value=('','')) as chooser:
            w=self.studio()
            b=w.board
            a,c,g=b.start_actions
            self.assertTrue(all(btn.isVisible() for btn in (a,c,g)))
            self.assertEqual(a.accessibleName(),'Import image')
            for btn,mock in ((a,chooser),(c,paste),(g,capture)):
                self.assertTrue(btn.geometry().contains(b.childAt(btn.geometry().center()).geometry()))
                self.assertEqual(btn.focusPolicy(),Qt.StrongFocus)
                QTest.mouseClick(btn,Qt.LeftButton)
                self.assertEqual(mock.call_count,1)
                QTest.keyClick(btn,Qt.Key_Return)
                QTest.keyClick(btn,Qt.Key_Space)
                self.assertEqual(mock.call_count,3)
            a.setFocus()
            QTest.keyClick(a,Qt.Key_Tab)
            self.assertIs(w.focusWidget(),c)
            _select('zh')
            self.assertEqual([x.text() for x in (a,c,g)],['导入图片','粘贴截图','窗口取证'])
            # Original independent review hit the label by sending a canvas event directly.
            pos=QPoint(b.width()//2-90,(b.height()-101-84)//2+101+14)
            QTest.mouseClick(b,Qt.LeftButton,Qt.NoModifier,pos)
            self.assertEqual(chooser.call_count,4)
            self.assertFalse(w.images)

    def test_empty_action_target_switch_and_locked_assessment(self):
        with patch.object(Studio,'capture') as capture:
            w=self.studio()
            w.edit_assessment()
            for action in w.board.start_actions:
                self.assertFalse(action.isEnabled())
            w.board.start_actions[2].click()
            capture.assert_not_called()
            w.exit_assessment()
            w.replace(solid())
            self.assertFalse(any(x.isVisible() for x in w.board.start_actions))
            w.add_control()
            APP.processEvents()
            self.assertEqual([x.isVisible() for x in w.board.start_actions],[True,True,False])
            self.assertFalse(w.zoom.isVisible())

    def test_fit_and_width_follow_canvas_without_crossing_image_edges(self):
        w,b=self.fixture()
        for width,height in ((910,580),(1280,720),(1440,900)):
            w.resize(width,height)
            APP.processEvents()
            b.fit()
            self.assertAlmostEqual(b.target().height(),b.height()-44)
            self.assertTrue(w.zoom.text().startswith('Fit'))
            self.assertAlmostEqual(float(w.zoom.text().split()[-1][:-1]),b.pixel_ratio()*100,delta=.1)
            w.width_button.click()
            self.assertAlmostEqual(b.target().width(),b.width()-44)
            self.assertTrue(b.reading_bar.isVisible())
            self.assertAlmostEqual(b.target().top(),22)
            QTest.keyClick(b,Qt.Key_End)
            self.assertAlmostEqual(b.target().bottom(),b.height()-22)
            QTest.keyClick(b,Qt.Key_Home)
            self.assertAlmostEqual(b.target().top(),22)
            QTest.keyClick(b,Qt.Key_PageDown)
            self.assertLess(b.target().top(),0)
            b.reading_bar.setValue(b.reading_bar.maximum())
            self.assertAlmostEqual(b.target().bottom(),b.height()-22)
            QTest.keyClick(b,Qt.Key_0)
            self.assertFalse(b.reading_bar.isVisible())

    def test_actual_pixels_not_capped_at_ten_times_fit(self):
        w,b=self.fixture()
        for dpr in (1.,1.25,1.5,2.):
            with patch.object(b,'devicePixelRatioF',return_value=dpr):
                w.pixels_button.click()
                self.assertEqual(b.view,'pixel')
                self.assertEqual(b.pixel_ratio(),1.)
                self.assertIn('100%',w.zoom.text())
                self.assertAlmostEqual(b.target().width()*dpr,1440)
                self.assertAlmostEqual(b.target().height()*dpr,3120)
                self.assertAlmostEqual(b.target().x()*dpr,round(b.target().x()*dpr))
                if dpr==1:self.assertGreater(b.zoom,10)
                b.scale(1.25)
                self.assertAlmostEqual(b.pixel_ratio(),1.25)

    def test_actual_pixels_match_widget_raster_on_this_display(self):
        w,b=self.fixture()
        b.actual_pixels()
        for width in (910,1280,1440):
            w.resize(width,720)
            APP.processEvents()
            rect=b.target()
            dpr=b.devicePixelRatioF()
            x,y=round(-rect.x()*dpr),round(-rect.y()*dpr)
            raster=b.grab().toImage().convertToFormat(QImage.Format_RGB32)
            raster.setDevicePixelRatio(1)
            # Exclude focus borders and margins. This check also detects smoothing
            # or a fractional-pixel offset at 125% and 150% Windows scaling.
            area=raster.rect().adjusted(10,10,-10,-10)
            source=b.shown(0)
            area=area.intersected(source.rect().translated(-x,-y))
            self.assertFalse(area.isEmpty())
            self.assertEqual(raster.copy(area),source.copy(area.translated(x,y)))

    def test_scroll_then_pan_at_width_and_zoom_around_cursor(self):
        w,b=self.fixture()
        b.fit_width()
        pt=QPointF(b.width()*.4,b.height()*.6)
        def wheel(step,mods):
            ev=QWheelEvent(pt,pt,QPoint(),QPoint(0,step),Qt.NoButton,mods,Qt.NoScrollPhase,False)
            QApplication.sendEvent(b,ev)
        wheel(-120,Qt.NoModifier)
        self.assertEqual(b.view,'width')
        self.assertGreater(b.reading_bar.value(),0)
        anchor=(pt-b.target().topLeft())/b.view_ratio()
        wheel(120,Qt.ControlModifier)
        self.assertEqual(b.view,'manual')
        after=(pt-b.target().topLeft())/b.view_ratio()
        self.assertAlmostEqual((anchor-after).manhattanLength(),0)
        old=b.target().top()
        QTest.mousePress(b,Qt.RightButton,Qt.NoModifier,QPoint(100,50))
        QTest.mouseMove(b,QPoint(100,90))
        QTest.mouseRelease(b,Qt.RightButton,Qt.NoModifier,QPoint(100,90))
        self.assertAlmostEqual(b.target().top()-old,40)

    def test_zoom_area_is_not_a_mark_and_escape_restores_current_tool(self):
        w,b=self.fixture()
        w.tool('mask')
        QTest.keyClick(b,Qt.Key_Z)
        self.assertTrue(b.area_mode)
        self.assertEqual(b.tool,'mask')
        QTest.keyClick(b,Qt.Key_Escape)
        self.assertFalse(b.area_mode)
        b.choose_area()
        before=b.view_ratio()
        drag(b,460,1430,980,1720)
        self.assertGreater(b.view_ratio(),before)
        self.assertFalse(b.marks or b.undo_stack)
        self.assertFalse(b.area_mode)
        self.assertEqual(b.tool,'mask')
        drag(b,534,1505,905,1656)
        self.assertTrue(b.marks)
        m=b.marks[0]
        self.assertEqual(m[0],'mask')
        for n,wanted,axis in zip(m[1:],(534,1505,905,1656),(1440,3120)*2):
            self.assertAlmostEqual(n*axis,wanted,delta=1./b.view_ratio())
        self.assertEqual(b.shown(0).pixelColor(700,1600).name(),'#101922')
        self.assertEqual(b.ims[0].pixelColor(700,1600).name(),'#dc55ab')
        w.undo.click()
        self.assertFalse(b.marks)
        self.assertTrue(w.data['review_required'])
        w.redo.click()
        self.assertEqual(b.marks[0],m)

    def test_toolbar_and_language_keep_same_crop_and_sidebar_across_assessment(self):
        w,b=self.fixture()
        w.zoom.options['width'].trigger()
        APP.processEvents()
        before=b.width()
        w.detail_toggle.click()
        APP.processEvents()
        self.assertGreater(b.width(),before)
        self.assertFalse(w.form.isVisible())
        self.assertAlmostEqual(b.target().top(),22)
        w.edit_assessment()
        APP.processEvents()
        self.assertTrue(w.form.isVisible())
        self.assertGreaterEqual(w.zoom.width(),w.zoom.fontMetrics().horizontalAdvance(w.zoom.text())+22)
        self.assertIn('1440',w.res.text())
        self.assertTrue('Masks 0' in w.res.text() or 'Redacted 0' in w.res.text())
        self.assertIn('Ignored 0',w.res.toolTip())
        w.exit_assessment()
        APP.processEvents()
        self.assertFalse(w.form.isVisible())
        w.zoom.options['fit'].trigger()
        w.zoom.options['pixel'].trigger()
        self.assertEqual(b.view,'pixel')
        old=b.target()
        _select('zh')
        self.assertEqual(b.target(),old)
        self.assertIn('适应宽度',w.zoom.options['width'].text())
        self.assertIn('100%',w.zoom.text())
        w.new()
        APP.processEvents()
        self.assertTrue(w.form.isVisible())
        self.assertFalse(w.detail_toggle.isChecked())

    def test_rotation_and_round_switch_do_not_reuse_mark_or_pending_drag(self):
        w,b=self.fixture()
        b.actual_pixels()
        w.tool('box')
        drag(b,603,1500,850,1630)
        APP.processEvents()
        self.assertTrue(w.focus_mark.isVisible())
        w.focus_mark.click()
        self.assertGreater(b.zoom,1.)
        self.assertEqual(len(b.marks),1)
        w.add_control()
        w.replace(solid(1560,720,'#337780'))
        APP.processEvents()
        self.assertEqual(b.mode,1)
        self.assertEqual(b.view,'fit')
        self.assertFalse(w.width_button.isVisible() or w.tabs[3].isEnabled())
        self.assertFalse(b.marks)
        w.tool('mask')
        QTest.mousePress(b,Qt.LeftButton,Qt.NoModifier,b.rect().center())
        self.assertEqual(b.drag,'mask')
        w.jump(0)
        QTest.mouseRelease(b,Qt.LeftButton,Qt.NoModifier,b.rect().center()+QPoint(20,22))
        self.assertEqual([m[0] for m in b.marks],['box'])
        w.jump(1)
        self.assertFalse(b.marks)
        w.switch(4)
        self.assertTrue(not b.grab().isNull() and not w.zoom.isVisible())
        self.assertNotEqual(b.ims[0].size(),b.ims[1].size())

    def test_resizing_cancels_uncommitted_redaction(self):
        w,b=self.fixture()
        w.tool('mask')
        b.fit_width()
        QTest.mousePress(b,Qt.LeftButton,Qt.NoModifier,b.rect().center())
        b.scale(1.25)
        self.assertEqual(b.view,'width')
        w.resize(1180,670)
        APP.processEvents()
        QTest.mouseRelease(b,Qt.LeftButton,Qt.NoModifier,b.rect().center()+QPoint(38,20))
        self.assertFalse(b.marks)
        self.assertAlmostEqual(b.target().width(),b.width()-44)


class PortraitReportTests(unittest.TestCase):
    def check_report(self,boxes,language='en'):
        data=issue()
        data['evidence'][0].update(marks=[['mask',.33,.43,.67,.56],*boxes],reviewed=True)
        pages=[]
        result=build([(1,data,[portrait()])],language,preview=pages)
        positions=[]
        with ZipFile(BytesIO(result)) as archive:
            for page_no,page in enumerate(pages):
                for command in page[1:]:
                    if command[0]!='image':continue
                    _,x,y,w,h,path=command
                    self.assertLess(y+h,page[0][1]-120)
                    self.assertLess(x+w,page[0][0]-70)
                    self.assertGreater(x,70)
                    for prior,xx,yy,ww,hh in positions:
                        self.assertTrue(prior!=page_no or x+w<=xx or xx+ww<=x or y+h<=yy or yy+hh<=y)
                    positions.append((page_no,x,y,w,h))
                    pixels=QImage.fromData(archive.read(path))
                    self.assertFalse(pixels.isNull())
                    if 'evidence' in path:
                        self.assertEqual((pixels.width(),pixels.height()),(1440,3120))
                        self.assertEqual(pixels.pixelColor(720,1570).name(),'#101922')
                self.assertFalse(render_preview(page,archive).isNull())
        self.assertEqual(len(positions),len(boxes)+1)
        return positions

    def test_enlarged_detail_and_source_share_page_in_both_languages(self):
        for code in ('zh','en'):
            for loc in (.015,.44,.92):
                full,detail=self.check_report([['box',.2,loc,.79,loc+.055]],code)
                self.assertEqual(full[0],detail[0])
                self.assertGreater(detail[1],full[1]+full[3])
                self.assertGreater(detail[3],full[3])

    def test_tall_or_many_annotations_paginate_without_overlap(self):
        positions=self.check_report([['box',.05,.01,.95,.94]]*3)
        self.assertGreater(len(set(x[0] for x in positions)),1)


if __name__=='__main__':
    unittest.main()
