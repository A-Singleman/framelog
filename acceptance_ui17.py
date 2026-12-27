"""Opt-in Windows surface checks. Synthetic images, local modal interaction, no desktop capture."""
import json
from pathlib import Path
import sys
import traceback
from zipfile import ZipFile
from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QInputMethodEvent, QTextLayout
from PySide6.QtWidgets import (QApplication, QAbstractButton, QDialog, QFileDialog, QLabel,
                               QMessageBox, QPlainTextEdit, QScrollArea)
from PySide6.QtTest import QTest
from acceptance import synthetic, draw
from engine import VERSION
from message15 import MessageDialog
from panels import Delivery, Retest
from project_review15 import ProjectReview
from i18n import init_language, language
from workspace import confirmed, pending_reviews

# Simulate maximized work areas in logical pixels. Reserve space for taskbar and caption.
DISPLAYS = {1: ((1280,720),(1366,768),(1920,1080)),
            1.25: ((1366,768),(1920,1080),(2560,1440)),
            1.5: ((1920,1080),(2560,1440),(3840,2160)),
            1.75: ((2560,1440),), 2: ((3840,2160),)}

def client(px, py, scale):
    return QSize(int(px/scale), int(py/scale)-80)


def fonts(widget, text):
    """Shape actual UI strings with fallback. Record font names and reject missing glyphs."""
    names=set()
    for line in text.splitlines():
        if not line.strip():
            continue
        layout=QTextLayout(line,widget.font())
        layout.beginLayout()
        row=layout.createLine()
        row.setLineWidth(100000)
        layout.endLayout()
        runs=layout.glyphRuns()
        assert runs and '\ufffd' not in line and '\u25a1' not in line,line
        for run in runs:
            assert 0 not in run.glyphIndexes(),(line,run.rawFont().familyName())
            names.add(run.rawFont().familyName())
    return names


def run(folder, lang, scale):
    scale=float(scale)
    root=Path(folder).resolve()
    if not __debug__ or root.exists() or scale not in DISPLAYS or lang not in ('en','zh'):
        return 2
    root.mkdir(parents=True)
    from __main__ import Studio
    app=QApplication.instance()
    app.setQuitOnLastWindowClosed(False)
    path=root/'cases.sqlite3'
    frames=[]
    errors=[]
    seen=set()
    log=(root/'acceptance.log').open('x',encoding='utf8')
    def note(*a):print(*a,file=log,flush=True)

    def wait(ms=35):
        app.processEvents()
        QTest.qWait(ms)
        assert not errors, errors

    def trap(*args):
        issue=''.join(traceback.format_exception(*args))
        errors.append(issue)
        note(issue)
        for obj in (app.activePopupWidget(),app.activeModalWidget()):
            if obj:obj.close()

    def guard():
        obj=app.activeModalWidget()
        if isinstance(obj,QMessageBox):
            errors.append(obj.text())
            obj.reject()

    def shot(obj,tag):
        wait()
        assert obj.isVisible()
        pix=obj.grab()
        assert pix.save(str(root/(tag+'.png')))
        data=dict(tag=tag,size=[obj.width(),obj.height()],pixels=[pix.width(),pix.height()],
                  dpr=obj.devicePixelRatioF())
        frames.append(data)
        note('FRAME',data)
        for field in obj.findChildren(QAbstractButton):
            if field.isVisible() and field.text():
                key=(field.font().toString(),field.text())
                if key not in seen:
                    names=fonts(field,field.text())
                    seen.add(key)
                    if field.toolTip():fonts(field,field.toolTip())

    def hit(b,p=None):
        p=p if p is not None else b.rect().center()
        name=(type(b).__name__,b.objectName(),b.isVisible(),b.isEnabled())
        assert b.isVisible() and b.isEnabled(),name
        assert b.visibleRegion().contains(p),(name,p,b.visibleRegion().boundingRect())
        top=b.window()
        pos=b.mapTo(top,p)
        target=top.childAt(pos)
        assert top.rect().contains(pos) and (target is b or b.isAncestorOf(target) or top is b),(name,pos,type(target).__name__)
        return p

    def tap(b,p=None):
        wait(20)
        QTest.mouseClick(b,Qt.LeftButton,Qt.NoModifier,hit(b,p))
        wait(35)

    def scroll(field):
        parent=field.parentWidget()
        while parent:
            if isinstance(parent,QScrollArea):
                parent.ensureWidgetVisible(field,4,10)
                wait()
            parent=parent.parentWidget()

    def enter(field,value):
        scroll(field)
        tap(field.viewport() if isinstance(field,QPlainTextEdit) else field)
        assert not field.isReadOnly()
        field.selectAll()
        e=QInputMethodEvent()
        e.setCommitString(value)
        app.sendEvent(field,e)
        wait()
        assert (field.toPlainText() if isinstance(field,QPlainTextEdit) else field.text())==value

    def choose(box,index):
        scroll(box)
        assert index>=0
        tap(box,QPoint(box.width()-12,box.height()//2))
        view=box.view()
        idx=box.model().index(index,box.modelColumn())
        view.scrollTo(idx)
        wait(460)
        point=view.visualRect(idx).center()
        target=view.viewport()
        assert target.isVisible() and target.rect().contains(point)
        QTest.mouseMove(target,point)
        wait(25)
        QTest.mouseClick(target,Qt.LeftButton,Qt.NoModifier,point)
        wait()
        assert box.currentIndex()==index,(box.currentText(),box.currentIndex(),index)

    def load(button,image,name):
        dest=root/('North QA · 本机模拟 0042 '+'Shelf 241-'*4)/('进货管理 #0042-'+name+'.png')
        dest.parent.mkdir(exist_ok=True)
        assert image.save(str(dest))
        old=QFileDialog.getOpenFileName
        files=[]
        def pick(*_):
            files.append(dest)
            return str(dest),''
        try:
            QFileDialog.getOpenFileName=staticmethod(pick)
            tap(button)
        finally:
            QFileDialog.getOpenFileName=staticmethod(old)
        assert files==[dest]

    def modal(button,kind,inspect,point=None):
        seen_dialog=[]
        def act():
            d=app.activeModalWidget()
            try:
                assert isinstance(d,kind),type(d)
                inspect(d)
                seen_dialog.append(True)
            except Exception:trap(*sys.exc_info())
            finally:
                if d and d.isVisible():d.reject()
        QTimer.singleShot(140,act)
        tap(button,point)
        assert seen_dialog==[True]

    def assess(second):
        title='Cart count triples' if second else 'CSV drops leading zeros'
        values={'title':title,'steps':'Add one 0042 notebook.' if second else 'Open order 0042. Preview CSV.',
                'expected':'Badge shows 1.' if second else 'ID is 0042.',
                'actual':'Badge shows 3.' if second else 'ID is 42.'}
        if not second: values.update(version='1.0',environment='Windows x64 · local')
        for k,v in values.items():enter(w.fields[k],v)
        wait(610)
        assert w.store.current(w.current)['title']==title
        shot(w,'06-second' if second else '04-facts')
        tap(w.record_button)
        p=w.assessment
        choose(p.source,p.source.findData('requirement'))
        enter(p.basis,'Count only the pieces added.' if second else 'CSV-01 requires four-digit order IDs.')
        choose(p.verdict,p.verdict.findData('defect'))
        enter(p.reason,'The count exceeds the units added.' if second else 'Two zeros were dropped.')
        enter(p.reviewer,'Team QA')
        if not second:shot(w,'05-assess')
        tap(p.ok)
        assert not w.assessment and w.data['decision']=='defect' and w.data['reviewer']=='Team QA'

    def review(d,first):
        checked=[]
        while d.isVisible():
            wait()
            assert d.confirm.isEnabled() and d.photo.seen
            checked.append(d.queue[d.index])
            if first and len(checked)==1:
                tap(d.mask)
                view=d.photo.view
                a=QPoint(round(view.width()*.05),round(view.height()*.86))
                b=QPoint(round(view.width()*.4),round(view.height()*.93))
                QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,hit(view,a))
                QTest.mouseMove(view,hit(view,b))
                QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,b)
                wait()
                assert d.photo.img.pixelColor(100,380).name()=='#101922'
                if d.mask.isChecked():tap(d.mask)
            shot(d,('07-privacy-' if first else '10-privacy-')+str(len(checked)))
            tap(d.confirm)
            assert len(checked)<=3
        assert set(checked)==({(1,0),(2,0)} if first else {(1,0),(1,1)})
        note('REVIEWED',checked)

    def retest(d):
        choose(d.material,d.material.findData(1))
        assert d.index==1
        enter(d.version,'1.1')
        enter(d.result,'CSV contains 0042.')
        choose(d.conclusion,d.conclusion.findData('fixed'))
        enter(d.reviewer,'Team QA')
        assert d.intent_tip.text().startswith(('Testing 1.1','本次测试 1.1')),d.intent_tip.text()
        shot(d,'10-sign')
        tap(d.ok)

    def deliver(d):
        tap(d.all_button)
        assert set(d.selected())=={1,2}
        choose(d.format,3)
        if d.lang.currentIndex():choose(d.lang,0)
        enter(d.scope,'Offline store. CSV and cart quantity, builds 1.0 and 1.1.')
        shot(d,'11-selection')
        tap(d.make)
        for _ in range(800):
            wait(25)
            if d.failed or d.stack.currentIndex()==1:break
        assert not d.failed and d.stack.currentIndex()==1,d.status.text()
        shot(d,'11-review')
        dest=root/'North-QA.zip'
        d.choose_destination=lambda *_:str(dest)
        tap(d.save)
        with ZipFile(dest) as z:
            assert z.testzip() is None and z.read('Executive.pdf').startswith(b'%PDF')
            md=z.read('report.md').decode('utf8')
            assert all(t in md for t in ('FL-0001','FL-0002','CSV drops leading zeros','Cart count triples','1.1'))
        note('EXPORTED',dest.name)

    def copy_message():
        receiver=[]
        def submit(d):
            d.writer=receiver.append
            assert d.language.currentIndex()==0
            shot(d,'12-copy')
            tap(d.send)
        def menu():
            try:
                m=w.copy_menu
                assert m.isVisible()
                action=m.actions()[2]
                assert ('delivery message' if lang=='en' else '交付消息') in action.text()
                shot(m,'12-menu')
                modal(m,MessageDialog,submit,m.actionGeometry(action).center())
            except Exception:trap(*sys.exc_info())
        QTimer.singleShot(140,menu)
        tap(w.copy_more)
        wait(210)
        assert len(receiver)==1 and 'verified fixes for 1 of the 2' in receiver[0] and '1 item remains open' in receiver[0]
        (root/'note-en.txt').write_text(receiver[0],encoding='utf8')

    def launch():
        d=Studio(path,False)
        d.resize(1280,665)
        d.show()
        wait(100)
        return d

    def entry():
        name='North QA Store · 本机模拟'
        enter(w.fields['project'],name)
        scroll(w.confirm_project)
        tap(w.confirm_project)
        assert confirmed(w.data) and w.data['project']==name
        shot(w,'01-project')
        load(w.openbtn,synthetic(),'initial')
        assert len(w.images)==1
        shot(w,'02-import')
        tap(w.tools['box'])
        draw(w.board,(.06,.58,.16,.73))
        wait()
        assert w.board.marks[0][0]=='box'
        shot(w,'03-mark')
        assess(False)
        tap(w.next_case)
        assert w.data['project']==name and w.data['version']=='1.0'
        assert w.current==2 and not w.images and not w.data['title']
        load(w.openbtn,synthetic(badge=True),'cart')
        assess(True)
        modal(w.project_check,ProjectReview,lambda d:review(d,True))
        assert not any(pending_reviews(w.store.current(j)) for j in (1,2))
        item=next(w.history.item(i) for i in range(w.history.count()) if w.history.item(i).data(Qt.UserRole)==1)
        tap(w.history.viewport(),w.history.visualItemRect(item).center())
        assert w.current==1
        tap(w.addref)
        load(w.openbtn,synthetic(fixed=True),'fixed')
        shot(w,'08-fix')
        tap(w.tabs[4])
        assert w.board.mode==4 and len(w.images)==2
        shot(w,'09-compare')
        modal(w.retest_button,Retest,retest)
        assert w.data['status']=='Verified' and w.data['evidence'][1]['version']=='1.1'
        modal(w.project_check,ProjectReview,lambda d:review(d,False))
        assert not any(pending_reviews(w.store.current(j)) for j in (1,2))
        modal(w.ship,Delivery,deliver)
        copy_message()

    def inspect_modal(d):
        d.resize(min(1040,w.width()-16),min(770,w.height()-10))
        wait(65)
        assert d.height()<=w.height() and d.width()<=w.width(),(d.size(),w.size())
        scroll(d.result)
        bar=d.area.verticalScrollBar()
        bar.setValue(bar.maximum())
        wait()
        hit(d.result.viewport())
        hit(d.open)
        hit(d.reviewer)
        shot(d,label+'-retest')
        tap(d.cancel)

    def inspect_export(d):
        d.resize(min(1040,w.width()-16),min(770,w.height()-10))
        wait(65)
        assert d.height()<=w.height() and d.width()<=w.width(),(d.size(),w.size())
        for field in (d.format,d.lang,d.all_button):
            hit(field)
        assert d.make.visibleRegion().contains(d.make.rect().center())
        shot(d,label+'-export')
        d.reject()

    guard_timer=QTimer()
    guard_timer.timeout.connect(guard)
    guard_timer.start(65)
    hook=sys.excepthook
    sys.excepthook=trap
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        assert init_language(root)=='en'
        w=launch()
        if lang=='zh':tap(w.lang_button)
        assert language()==lang
        note('FONT',sorted(fonts(w.lang_button,'FrameLog · 订单编号 / 保存到本机 · 简体中文 · QA 0042')))
        assert w.appearance.mode=='system'
        if scale==1:
            entry()
            expected=w.store.list()
            assert w.close()
            wait()
            assert init_language(root)==lang
            w=launch()
            assert w.store.list()==expected and len(expected)==2
            assert w.store.db.execute('PRAGMA integrity_check').fetchone()==('ok',)
            shot(w,'13-restart')
            note('WORKFLOW 13 steps, 2 issues, signed retest, 4 image reviews, English ZIP, isolated copy, restart')
            tap(w.new_button)
        assert not w.images and not w.data['project']
        # Exercise every target using a real widget tree unconstrained by the host monitor.
        w.hide()
        w.setAttribute(Qt.WA_DontShowOnScreen,True)
        w.show()
        wait()
        project='North QA · 进货与门店管理 · Warehouse Operations · Western sales and distribution'
        enter(w.fields['project'],project)
        scroll(w.confirm_project)
        tap(w.confirm_project)
        load(w.openbtn,synthetic(),'scale')
        enter(w.fields['version'],'1.0')
        enter(w.fields['title'],'CSV drops leading zeros · 导出编号 0042')
        wait(650)
        assert confirmed(w.data) and w.data['project']==project
        note('HOST work area',w.screen().availableGeometry().size(),'requested Qt scale',scale,'actual DPR',w.devicePixelRatioF())
        for mode in ('light','dark'):
            assert w.appearance.select(mode)
            for px,py in DISPLAYS[scale]:
                label=f'{mode}-{px}x{py}'
                desired=client(px,py,scale)
                w.resize(desired)
                wait(90)
                assert w.size()==desired,(desired,w.size())
                assert w.board.width()>300 and w.board.height()>150,(w.board.size(),desired)
                assert w._framelog_dark==(mode=='dark')
                for field in (w.openbtn,w.ship,w.retest_button,w.project_check,w.next_case,w.lang_button,w.copy_more):
                    hit(field)
                for key in ('box','mask','ignore'):
                    tool=w.tools[key]
                    hit(tool)
                    assert tool.toolTip()
                    if tool.text():
                        required=tool.fontMetrics().horizontalAdvance(tool.text())+tool.iconSize().width()+6
                        assert tool.width()>=required,(tool.text(),tool.width(),required)
                scroll(w.fields['actual'])
                hit(w.fields['actual'].viewport())
                scroll(w.fields['project'])
                hit(w.fields['project'])
                shot(w,label)
                tap(w.record_button if w.record_button.isVisible() else w.decide_button)
                assert w.assessment
                scroll(w.assessment.reason)
                hit(w.assessment.reason.viewport())
                shot(w,label+'-assess')
                tap(w.assessment.cancel)
                assert w.assessment is None
                modal(w.retest_button,Retest,inspect_modal)
                modal(w.ship,Delivery,inspect_export)
                note('VIEWPORT',label,'desired client',desired,'board',w.board.size())
        assert w.close()
        assert init_language(root)==lang
        (root/'frames.json').write_text(json.dumps(frames,indent=2),'utf8')
        note('PASS',len(frames),'frames',len(seen),'rendered button labels',len(DISPLAYS[scale])*2,'display/theme combinations')
        return 0
    except Exception:
        note(traceback.format_exc())
        return 1
    finally:
        guard_timer.stop()
        sys.excepthook=hook
        log.close()


if __name__=='__main__':
    from framelog import Studio
    from widgets import ui_font
    application=QApplication([])
    application.setStyle('Fusion')
    application.setFont(ui_font(13))
    sys.exit(run(*sys.argv[1:]))
