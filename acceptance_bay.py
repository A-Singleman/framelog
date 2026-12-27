"""Opt-in, offline BR-028. Only pinned synthetic images. Never use a system clipboard."""
import csv
import hashlib
import shutil
import sys
import time
import traceback
from io import StringIO
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication,QImage
from PySide6.QtWidgets import QApplication,QMessageBox,QDialog
from PySide6.QtTest import QTest
import i18n
from acceptance import draw,click,select
from acceptance_ticket import LocalBuffer
from coverage7 import layout_results
from engine import VERSION,flattened
from panels import Retest,Delivery,Review
from workspace import validate_delivery,pending_reviews

CASES={
'capacity':('BR-01  Preview accepts 9 people for an 8-seat room','High','No more than 8 seats per reservation.','A group could arrive without enough seats.'),
'conflict':('BR-02  Overlapping reservation appears available','High','Block any overlap with the 10:00 to 11:00 reservation.','Two groups could be offered the same room.'),
'price':('BR-03  90-minute preview quotes $30 instead of $45','High','Charge $15 per 30-minute block.','The preview understates the price by $15.')}
DIGEST='aaf971f9192adbed737831085487002801343650800885090c510975d574e8b9'
PICTURES='297de43e45aca579e75aa2d98fc80e2169a8e3a0f54736c8336ccf289f3bdb3f'

def run(app,Studio,out,lang):
    if not __debug__ or out.exists() or lang not in ('en','zh'):return 2
    src=out.parent
    def read(path):
        if not path.is_file() or path.stat().st_size>1000000:raise ValueError('Expected BR-028 test data')
        return path.read_bytes()
    checks=read(src/'checks.csv')
    if hashlib.sha256(checks).hexdigest()!=DIGEST:return 2
    rows={z['Check']:z for z in csv.DictReader(StringIO(checks.decode('utf-8-sig')))}
    assert len(rows)==48
    imgs={k:read(src/'screens'/(k+'.png')) for k in sorted(rows)}
    if hashlib.sha256(b''.join(imgs.values())).hexdigest()!=PICTURES:return 2
    out.mkdir(parents=True)
    app.setQuitOnLastWindowClosed(False)
    if app.platformName()=='offscreen':
        from PySide6.QtGui import QFontDatabase
        from framelog import ui_font
        for font in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','segoeuib.ttf'):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
        app.setFont(ui_font(13))
    i18n.init_language(out)
    i18n._select(lang)
    zh=lang=='zh'
    log=(out/'acceptance.log').open('x',encoding='utf8')
    def note(*args):print(*args,file=log,flush=True)
    errors=[]
    original=sys.excepthook
    def trap(*args):
        errors.append(''.join(traceback.format_exception(*args)))
        note(errors[-1])
        if app.activeModalWidget():app.activeModalWidget().reject()
    def guard():
        b=app.activeModalWidget()
        if isinstance(b,QMessageBox):errors.append(b.text());b.reject()
    timer=QTimer()
    timer.timeout.connect(guard)
    def wait(ms=40):
        QTest.qWait(ms)
        assert not errors,errors
    def snap(widget,name):
        wait()
        assert widget.grab().save(str(out/(name+'.png')))
        note('FRAME',name)
    def modal(action,kind,drive):
        seen=[]
        def handle():
            box=app.activeModalWidget()
            try:
                assert isinstance(box,kind),type(box)
                seen.append(box)
                drive(box)
            except Exception:trap(*sys.exc_info())
            finally:
                if box and box.isVisible():box.reject()
        QTimer.singleShot(100,handle)
        action()
        wait()
        assert seen
    ids={}
    db=out/'cases.sqlite3'
    def launch():
        win=Studio(db,False)
        win.resize(1300,850);win.show();win.activateWindow();wait(110)
        return win
    def mark():
        j=len(w.images)-1
        w.jump(j);wait(35)
        width=w.images[j].width()
        assert w.images[j].height()==550
        click(w.tools['mask']);draw(w.board,(18/width,78/550,336/width,119/550))
        click(w.tools['box']);draw(w.board,(.025,401/550,.974,471/550))
        assert w.save()
        e=w.store.current(w.current)['evidence'][j]
        assert len(e['marks'])==2,e['marks']
    def create(k):
        if ids:w.new_related()
        row=rows['0-compact-'+k]
        title,lvl,rule,harm=CASES[k]
        if not ids:
            w.fields['project'].setText('BayRoom');click(w.confirm_project)
        assert w.data['owner_project']=='BayRoom'
        w.fields['version'].setText('2.3.0');w.fields['environment'].setText('Windows x64')
        steps='Open Juniper Room.\nSelect {Start}, {Minutes} minutes, {Seats} seats.\nClick Check reservation.'.format(**row)
        for name,val in [('title',title),('steps',steps),('expected',row['Expected']),('actual',row['Actual'])]:
            field=w.fields[name]
            (field.setPlainText if hasattr(field,'setPlainText') else field.setText)(val)
        if k=='price':
            w.fields['impact'].setPlainText('The compact view understates the 90-minute quote by $15.' if lang=='en' else '窄屏的 90 分钟报价少计了 15 美元。')
            w.fields['action'].setPlainText('Check compact quotes manually until both layouts pass.' if lang=='en' else '两种布局通过前，请人工核对窄屏报价。')
        select(w.fields['severity'],lvl)
        path=src/'screens'/(row['Check']+'.png')
        assert read(path)==imgs[row['Check']]
        w.import_image(str(path));mark()
        w.record_assessment();wait()
        panel=w.assessment;select(panel.layout_choice,'both');select(panel.source,'requirement')
        panel.basis.setPlainText('BR-028. '+rule);select(panel.verdict,'defect');panel.reason.setPlainText(harm)
        panel.reviewer.setText('QA-28')
        if k=='price':snap(w,'01-initial')
        click(panel.ok);wait(60)
        assert w.assessment is None
        ids[k]=w.current;note('INITIAL',k,w.current,w.store.current(w.current)['status'])
    def sign(k,b,layout,tag=''):
        idx=ids[k];w.show_case(idx);wait(55)
        row=rows[f'{b}-{layout}-{k}']
        def fill(x):
            x.attach(QImage.fromData(imgs[row['Check']]))
            x.version.setText(row['Build']);x.env.setText('Windows x64');select(x.layout_choice,layout)
            x.result.setPlainText(row['Actual']);select(x.conclusion,'persists' if row['Result']=='FAIL' else 'fixed')
            x.reviewer.setText('QA-28');wait(35)
            if tag:snap(x,tag)
            click(x.ok)
            assert QDialog.result(x)==1
        modal(w.retest,Retest,fill)
        wait(70);mark()
        d=w.store.current(idx);note(row['Check'],row['Result'],d['status'],layout_results(d))
        assert d['evidence'][-1]['layout']==layout
        return d['status']
    def check(x):
        for j,e in enumerate(x.entries):
            x.selector.setCurrentIndex(j);wait(45);im=flattened(x.images[j],e['marks'])
            assert im.pixelColor(110,96).name()=='#101922'
            if w.current==3 and j==3 and db.name=='cases.sqlite3':snap(x,'07-privacy')
            click(x.confirm)
        x.accept();assert QDialog.result(x)==1
    def reopen(b):
        for k,idx in ids.items():
            w.open_case(idx);wait(60)
            d=w.store.current(idx);assert w.data['status']==d['status']
            note('REOPEN',b,k,d['status'],layout_results(d))
            expected='Reopened' if k==('capacity' if b==1 else 'price') else 'Verified'
            assert d['status']==expected
            if k=='price':snap(w,'02-resolved' if b==1 else '06-reopened')
    def verify_one(k,tag,expected):
        w.show_case(ids[k]);wait(60)
        modal(w.review,Review,check)
        data,ims=w.store.load(ids[k])
        assert not pending_reviews(data)
        validate_delivery(data,ims)
        assert layout_results(data,lang='en')==expected
        note('MATRIX',tag,layout_results(data,lang='en'),layout_results(data,lang='zh'))
        for key,button in [('full',w.copy_button),('short',w.ticket_button)]:
            prior=len(sink.writes);click(button);wait()
            assert len(sink.writes)==prior+1
            text=sink.writes[-1]
            assert expected in text and 'Initial observation' in text
            assert 'desk-19' not in text
            if key=='short':assert len(text.splitlines())<=9
            (out/(tag+'-'+key+'.txt')).write_text(text,encoding='utf8')
            note('TICKET',tag,key,len(text.splitlines()))
    def export(tag,kind):
        dlg=Delivery(w,True);dlg.resize(1190,800);dlg.show();wait(60)
        if set(dlg.selected())!=set(ids.values()):dlg.select_all()
        assert set(dlg.selected())==set(ids.values())
        dlg.lang.setCurrentIndex(int(zh));dlg.format.setCurrentIndex(kind)
        dlg.scope.setText('BR-028 / Offline booking preview. Compact 690 px and wide 984 px. No live booking or payment.' if not zh else
                          'BR-028 / 离线预约预览。窄屏 690 像素、宽屏 984 像素。未实际预约或支付。')
        if kind==3:
            from dispatch14 import Presentation
            dlg.presentation=Presentation(dlg.project,title='预约预览回归验证' if zh else 'Booking preview regression review',
                 client='BayRoom',author='QA-28',team='Reservations QA',issued='2026-12-26',credit=False)
            dlg.notes=(('BR-028-Checks.csv',checks),)
            dlg.describe_format()
        click(dlg.make)
        for _ in range(1600):
            app.processEvents();time.sleep(.015)
            if dlg.failed or dlg.stack.currentIndex()==1:break
        assert not dlg.failed and dlg.stack.currentIndex()==1,dlg.status.text()
        wait(80);snap(dlg,tag)
        if kind==0:
            full=out/'BR-028-Full.pdf'
            dlg.choose_destination=lambda *_:str(full);click(dlg.pdf_copy);wait(45)
            assert full.read_bytes()==dlg.archive.read('report.pdf')
        if kind==3:
            assert dlg.archive.read('Supplement/BR-028-Checks.csv')==checks
            for name in ('Executive.pdf','Issues.csv','Readme.txt'):assert dlg.archive.read(name)
        dest=out/(tag+('.pdf' if kind==2 else '.zip'))
        expected=dlg.archive.read('report.pdf') if kind==2 else dlg.package
        dlg.choose_destination=lambda *_:str(dest);click(dlg.save);wait(45)
        assert dest.read_bytes()==expected
        note('SAVED',lang,dest.name,len(dlg.thread.pages),'pages');dlg.close()
    sink=LocalBuffer()
    saved=[(cls,cls.__dict__.get('clipboard')) for cls in (QApplication,QGuiApplication)]
    w=None
    try:
        sys.excepthook=trap
        for cls,_ in saved:cls.clipboard=staticmethod(sink.clipboard)
        assert all(cls.clipboard()==sink for cls,_ in saved)
        timer.start(40)
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        note('48 checks',DIGEST,'screens',PICTURES)
        w=launch()
        for k in CASES:create(k)
        assert ids==dict(capacity=1,conflict=2,price=3)
        for b in (1,2):
            for k in CASES:
                for n,layout in enumerate(('compact','wide')):
                    focus=k=='price' and b==2
                    state=sign(k,b,layout,('03-regression' if not n else '05-wide') if focus else '')
                    if not n:assert state!='Verified'
                    if focus and not n:snap(w,'04-failed')
            w.close();wait(75)
            if b==1:shutil.copyfile(db,out/'stage1.sqlite3')
            w=launch();reopen(b)
        for k in CASES:verify_one(k,k,'Compact '+('failed' if k=='price' else 'passed')+' (E04) · Wide passed (E05)')
        for tag,kind in [('BR-028-Evidence',0),('BR-028-Brief',2),('BR-028-Handover',3)]:export(tag,kind)
        w.close();wait(80)
        db=out/'reverse.sqlite3'
        shutil.copyfile(out/'stage1.sqlite3',db)
        w=launch();ids={'price':3}
        for state,layout,tag,expected in [('Pending','wide','untested','Compact not tested · Wide passed (E04)'),
                                        ('Reopened','compact','reverse','Compact failed (E05) · Wide passed (E04)')]:
            assert sign('price',2,layout)==state
            verify_one('price',tag,expected)
            snap(w,'control-'+tag)
            # Keep the original FL-0003 number; only send the selected client issue.
            export('BR-028-'+tag,2)
        assert len(sink.writes)==10 and not errors
        note('PASS BR-028 48 checks, 3 initial findings, 12 signed retests, 2 controls, privacy, tickets, reports, complete package')
        return 0
    except Exception:
        note(traceback.format_exc())
        return 1
    finally:
        if w:w.close()
        timer.stop()
        for cls,old in reversed(saved):
            if old is None:delattr(cls,'clipboard')
            else:cls.clipboard=old
        sys.excepthook=original
        log.close()
