"""Opt-in, isolated portrait exercise. Use synthetic images and widget-only captures."""
import math
from pathlib import Path
import sys
import traceback
from zipfile import ZipFile
from PySide6.QtCore import QPointF, QRect, QSize, QTimer, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QFontDatabase
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QLineEdit
from engine import VERSION
from i18n import init_language, set_language
from panels import Review
from publication import build
from workspace import confirmed, pending_reviews


def portrait():
    im = QImage(1440, 3120, QImage.Format_RGB32)
    im.fill(QColor('#edf1f9'))
    im.setText('Description', 'HIDDEN-SYNTHETIC')
    p = QPainter(im)
    try:
        text = QFont('Segoe UI')
        text.setPixelSize(48)
        p.setFont(text)
        p.fillRect(0, 0, 1440, 236, QColor('#182f48'))
        p.setPen(Qt.white)
        p.drawText(82, 143, 'CATALOG    /    Synthetic preview')
        for n in range(1, 10):
            y = 300*n
            p.fillRect(45,y,1350,260,QColor('white'))
            p.setPen(QColor('#17274b'))
            p.drawText(96,y+140, f'Product  {n:02}')
            p.drawText(1150,y+140, 'Qty  1')
            if n == 5:
                p.fillRect(550,1520,340,120,QColor('#dc55ab'))
                p.setPen(Qt.white)
                p.drawText(611,1598,'PRIVATE')
            else:
                p.setPen(QColor('#257054'))
                p.drawText(621,y+140,'Ready')
    finally:
        p.end()
    return im


def drag(board, x1, y1, x2, y2):
    r = board.target()
    z = r.width()/board.base().width()
    start = (r.topLeft()+QPointF(x1*z,y1*z)).toPoint()
    end = (r.topLeft()+QPointF(x2*z,y2*z)).toPoint()
    assert board.rect().contains(start) and board.rect().contains(end), (r,start,end)
    QTest.mousePress(board,Qt.LeftButton,Qt.NoModifier,start)
    QTest.mouseMove(board,end)
    QTest.mouseRelease(board,Qt.LeftButton,Qt.NoModifier,end)


def run(app, Studio, out, lang):
    out=Path(out)
    out.mkdir(parents=True,exist_ok=False)
    log=(out/'portrait.log').open('x',encoding='utf8')
    def write(*parts):
        print(*parts,file=log,flush=True)
    def shot(win,name):
        QTest.qWait(65)
        assert win.grab().save(str(out/(lang+'-'+name+'.png')))
    def activate(button):
        assert button.isVisible() and button.isEnabled(),button
        QTest.mouseClick(button,Qt.LeftButton)
        QTest.qWait(45)

    try:
        write('version',VERSION,lang,app.platformName(),'packaged',getattr(sys,'frozen',False))
        app.setQuitOnLastWindowClosed(False)
        if app.platformName()=='offscreen':
            for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','consola.ttf'):
                QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+name)
        init_language(out)
        assert set_language(lang)
        w=Studio(out/'synthetic.sqlite3',False)
        w.resize(1280,720)
        w.show()
        QTest.qWait(80)
        board=w.board
        source=out/'input.png'
        assert portrait().save(str(source))
        actions=board.start_actions
        assert all(a.isVisible() and a.focusPolicy()==Qt.StrongFocus for a in actions)
        requests=[]
        # The only test substitution is the chooser's local path. The clicked
        # row invokes the production import and image decoding path.
        def choose(*args):
            requests.append(True)
            return (str(source) if len(requests)==2 else ''),''
        original=QFileDialog.getOpenFileName
        QFileDialog.getOpenFileName=staticmethod(choose)
        try:
            activate(actions[0])
            shot(w,'empty')
            assert len(requests)==1 and not w.images
            QTest.keyClick(actions[0],Qt.Key_Return)
            QTest.qWait(90)
        finally:
            QFileDialog.getOpenFileName=original
        assert len(requests)==2 and len(w.images)==1 and w.images[0].size()==QSize(1440,3120)
        assert all(not a.isVisible() for a in actions)
        write('PASS empty row mouse and Enter, imported',w.images[0].size())
        for key,value in dict(project='Catalog QA',title='Item 05 shows a private label instead of Ready',
                              version='1.0',environment='Synthetic portrait PNG / no device',
                              steps='Open the product list.\nScroll to product 05.',
                              actual='Product 05 has a private label.',expected='Ready').items():
            field=w.fields[key]
            (field.setText if isinstance(field,QLineEdit) else field.setPlainText)(value)
        w.status_choice('Recorded')
        assert w.save() and confirmed(w.data)
        for width,height in [(910,580),(1280,720),(1440,900)]:
            w.resize(width,height)
            QTest.qWait(65)
            QTest.keyClick(board,Qt.Key_0)
            QTest.qWait(45)
            assert board.view=='fit'
            r=board.target()
            assert r.width()<r.height() and r.height()<=board.height()
            write('requested',width,height,'actual',w.width(),w.height(),'DPR',board.devicePixelRatioF(),
                  'fit',w.zoom.text(),r)
            shot(w,f'{width}-fit')
            activate(w.width_button)
            r=board.target()
            assert abs(r.width()-board.width()+44)<1e-5 and abs(r.top()-22)<1e-5
            write('width',w.zoom.text(),r)
            shot(w,f'{width}-width')
            QTest.keyClick(board,Qt.Key_End)
            assert abs(board.target().bottom()-board.height()+22)<1.e-5
            QTest.keyClick(board,Qt.Key_Home)
            assert abs(board.target().top()-22)<1.e-5
            QTest.keyClick(board,Qt.Key_0)
            activate(w.pixels_button)
            r=board.target()
            assert math.isclose(r.width()*board.devicePixelRatioF(),1440,abs_tol=1e-6)
            assert '100%' in w.zoom.text()
            write('actual pixels',w.zoom.text(),r)
            shot(w,f'{width}-pixels')
        w.resize(1280,720)
        QTest.qWait(75)
        QTest.keyClick(board,Qt.Key_0)
        old=board.width()
        activate(w.detail_toggle)
        assert not w.form.isVisible() and board.width()>old
        activate(w.width_button)
        shot(w,'reading')
        activate(w.detail_toggle)
        assert w.form.isVisible()
        QTest.keyClick(board,Qt.Key_0)
        activate(w.area_button)
        assert board.area_mode
        drag(board,435,1445,1005,1690)
        QTest.qWait(60)
        assert board.view=='manual' and not board.area_mode and not board.marks
        write('selection',w.zoom.text(),board.target())
        shot(w,'local')
        activate(w.tools['mask'])
        drag(board,526,1501,914,1659)
        assert board.marks[-1][0]=='mask'
        shot(w,'redacted')
        QTest.keyClick(board,Qt.Key_0)
        activate(w.tools['box'])
        drag(board,49,1430,1391,1750)
        QTest.qWait(90)
        assert len(board.marks)==2 and board.marks[1][0]=='box'
        assert w.persist() and pending_reviews(w.data)
        shot(w,'marked')
        activate(w.focus_mark)
        assert board.view=='manual' and board.zoom>1
        shot(w,'detail')
        assert board.shown(0).pixelColor(700,1570).name()=='#101922'
        write('mask and annotation',board.marks,'crop',w.detail.img.size())
        checked=[]
        def review():
            dlg=app.activeModalWidget()
            if not isinstance(dlg,Review):
                if dlg:dlg.reject()
                return
            shot(dlg,'review')
            checked.append(True)
            QTest.mouseClick(dlg.confirm,Qt.LeftButton)
        QTimer.singleShot(140,review)
        activate(w.inspect)
        assert checked and not pending_reviews(w.data)
        key=w.current
        assert w.close()
        w.deleteLater()
        QTest.qWait(55)
        w=Studio(out/'synthetic.sqlite3',False)
        w.show()
        QTest.qWait(65)
        assert w.current==key and confirmed(w.data) and not pending_reviews(w.data)
        package=build([(key,w.data,w.images)],lang)
        archive=out/(lang+'.zip')
        archive.write_bytes(package)
        with ZipFile(archive) as z:
            assert z.testzip() is None
            stem=f'FL-{key:04d}/'
            full=z.read(stem+'evidence-01.png')
            crop=z.read(stem+'detail-01-01.png')
            assert b'HIDDEN-SYNTHETIC' not in full+crop
            assert QImage.fromData(full).pixelColor(700,1570).name()=='#101922'
            assert QImage.fromData(crop).size()==w.detail.img.size()
            (out/(lang+'.pdf')).write_bytes(z.read('report.pdf'))
            write('PASS reopened, reviewed and exported',z.namelist())
        assert w.close()
        w.deleteLater()
        QTest.qWait(55)
        return 0
    except BaseException:
        traceback.print_exc(file=log)
        return 1
    finally:
        log.close()
