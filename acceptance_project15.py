"""Synthetic project review from a real FrameLog window, no desktop or system clipboard access."""
import os
import sys
import traceback
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QColor, QFontDatabase
from PySide6.QtTest import QTest


def run(app, Studio, out, lang):
    from acceptance import synthetic,click
    from acceptance_rc4 import fixture
    from acceptance_studio import digest
    from engine import VERSION,font
    from widgets import ui_font
    from project_review15 import ProjectReview
    from workspace import evidence, pending_reviews
    from publication import build
    import i18n

    if not __debug__ or out.exists():return 2
    out.mkdir()
    db=out/'cases.sqlite3'
    app.setQuitOnLastWindowClosed(False)
    def log(*args):
        with (out/'acceptance.log').open('a',encoding='utf8') as f:print(*args,file=f)
    log(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
    if app.platformName()=='offscreen':
        for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','segoeuib.ttf'):
            QFontDatabase.addApplicationFont(os.path.join(os.environ['WINDIR'],'Fonts',name))
        app.setFont(ui_font(13))

    def wait():
        app.processEvents()
        QTest.qWait(55)
        app.processEvents()
    def frame(d,name):
        wait()
        assert d.isVisible()
        assert d.grab().save(str(out/(name+'.png')))
        log(name, d.index, d.progress.text(), d.selector.currentText())
    def screen(badge,row):
        image=synthetic(badge)
        painter=QPainter(image)
        painter.setFont(font(18,True))
        painter.setPen(QColor('#82214e'))
        painter.drawText(505,388,'LAB ID   /   '+row)
        painter.end()
        return image
    def drag(d):
        view=d.photo.view
        def xy(x,y):return QPoint(round(view.width()*x/800),round(view.height()*y/426))
        QTest.mousePress(view,Qt.LeftButton,Qt.ShiftModifier,xy(490,354))
        QTest.mouseMove(view,xy(762,406))
        QTest.mouseRelease(view,Qt.LeftButton,Qt.ShiftModifier,xy(762,406))
        wait()
        assert d.photo.img.pixelColor(530,380).name()=='#101922'
        assert d.undo.isEnabled() and d.photo.seen
    def review(w,action):
        errors=[]
        attended=[]
        def operate():
            d=app.activeModalWidget()
            try:
                assert isinstance(d,ProjectReview)
                attended.append(True)
                assert d.queue==[(a,0),(a,1),(b,0)]
                action(d)
                assert not d.isVisible()
            except Exception:
                errors.append(traceback.format_exc())
                if d:d.reject()
        QTimer.singleShot(100,operate)
        QTest.keyClick(w,Qt.Key_R,Qt.ControlModifier|Qt.AltModifier)
        assert attended and not errors,errors
        wait()
    def initial(d):
        assert d.index==0
        frame(d,'01-first')
        drag(d)
        frame(d,'02-mask')
        click(d.confirm)
        frame(d,'03-next')
        assert d.index==1
        click(d.skip)
        frame(d,'04-skip')
        assert d.index==2
        drag(d)
        click(d.confirm)
        assert d.index==1
        frame(d,'05-pause')
        click(d.close_button)
    def resume(d):
        assert d.index==1
        frame(d,'06-resume')
        click(d.previous)
        frame(d,'07-previous')
        assert d.index==0 and not d.confirm.isEnabled()
        click(d.next)
        wait()
        drag(d)
        assert not d.entry(0)['reviewed']
        frame(d,'08-recheck')
        click(d.undo)
        frame(d,'09-undo')
        assert not d.entry(0)['reviewed'] and not d.entry(1)['reviewed']
        drag(d)
        click(d.confirm)
        frame(d,'10-last')
        assert d.index==0
        click(d.confirm)
    def open_window():
        window=Studio(db,False)
        window.show()
        window.resize(1280,720)
        wait()
        return window
    try:
        assert i18n.init_language(out)=='en'
        w=open_window()
        if lang=='zh':w.toggle_language()
        assert i18n.language()==lang
        one=fixture()
        one['evidence'].append(evidence(kind='control',version='1.0',environment=one['environment']))
        two=fixture()
        two.update(title='Cart badge shows 3 after adding 1 unit',actual='3',expected='1',
                   basis='CART-02',steps='Reset the cart.\nAdd one unit of SKU 0042.',
                   reason='The displayed count exceeds the quantity added.')
        foreign=fixture()
        foreign['project']='NORTH Labs'
        images=[screen(False,'QA-100'),screen(False,'QA-101'),screen(True,'QA-102')]
        a=w.store.insert(one,images[:2])
        other=w.store.insert(foreign,[synthetic()])
        b=w.store.insert(two,images[2:])
        blocked=w.store.current(other)
        w.open_case(a)
        wait()
        review(w,initial)
        assert len(pending_reviews(w.store.current(a)))==1
        assert not pending_reviews(w.store.current(b))
        assert w.close()
        wait()
        assert i18n.init_language(out)==lang
        w=open_window()
        w.open_case(a)
        wait()
        review(w,resume)
        assert w.close()
        wait()
        w=open_window()
        rows=[(i,*w.store.load(i)) for i in (a,b)]
        assert not any(pending_reviews(r) for _,r,_ in rows)
        assert w.store.current(other)==blocked
        assert [digest(im) for _,_,ims in rows for im in ims]==[digest(im) for im in images]
        assert all(e['reviewed_at'] and e['review_key'] for _,row,_ in rows for e in row['evidence'])
        package=build(rows,lang)
        with ZipFile(BytesIO(package)) as z:
            assert not any('FL-0003' in f for f in z.namelist())
            names=[f for f in z.namelist() if '/evidence-' in f]
            assert len(names)==3
            for name in names:
                img=QImage.fromData(z.read(name))
                assert img.pixelColor(530,380).name()=='#101922'
                assert img.pixelColor(690,390).name()=='#101922'
        (out/'reviewed.zip').write_bytes(package)
        w.close()
        log('PASS 3 images, 2 selected-project issues, 1 foreign issue untouched, skip, restart, undo, recheck and masked delivery')
        return 0
    except Exception:
        log(traceback.format_exc())
        return 1


if __name__=='__main__':
    from framelog import Studio
    from PySide6.QtWidgets import QApplication
    app=QApplication([])
    app.setStyle('Fusion')
    sys.exit(run(app,Studio,Path(sys.argv[1]),sys.argv[2]))
