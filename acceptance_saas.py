"""SA-030 frozen-app acceptance. Synthetic widgets and in-memory images only."""
import csv,hashlib,io,json,sys,time,traceback
from pathlib import Path
from zipfile import ZipFile
from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox
from acceptance import click,select
from engine import VERSION,flattened,new_case
from i18n import init_language,_select
from panels import Delivery,Review,Retest
from privacy11 import catalog,note_text
from publication import summary

from saas_fixture15 import BUILDS,PROJECT,VECTORS,Queuebird,FAILS,GUIDE
from message15 import MessageDialog
from coverage7 import layout_results
from workspace import evidence,validate_delivery,pending_reviews

OPERATOR='QA 30'
ENV='Windows / local support queue'
SCOPE='SA-030 simulation. Queuebird 4.2.0–4.2.2. Support operations and toolbar visibility only. No live messages or server permissions tested. Please confirm whether held tickets count as active.'
def marks(compact):
    w=680 if compact else 960
    return [['mask',(w-268)/w,6/540,(w-10)/w,59/540],['box',22/w,374/540,590/w,467/540]]

def run(app,Studio,out,lang):
    out=Path(out)
    if out.exists() or not __debug__:return 2
    out.mkdir(parents=True)
    app.setQuitOnLastWindowClosed(False)
    if app.platformName()=='offscreen':
        from PySide6.QtGui import QFontDatabase
        from framelog import ui_font
        for font in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','segoeuib.ttf'):
            QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
        app.setFont(ui_font(13))
    init_language(out)
    _select(lang)
    log=(out/'acceptance.log').open('x',encoding='utf8')
    def note(*args):print(*args,file=log,flush=True)
    errors=[]
    oldhook=sys.excepthook
    def trap(*args):
        s=''.join(traceback.format_exception(*args))
        errors.append(s)
        note(s)
        box=app.activeModalWidget()
        if box:box.reject()
    sys.excepthook=trap
    def tick(n=18):
        QTest.qWait(n)
        assert not errors,errors
    def snap(obj,stem):
        tick(50)
        assert obj.grab().save(str(out/(stem+'.png')))
        note('FRAME',stem)
    def modal(action,kind,fill):
        selected=[]
        def handle():
            dlg=app.activeModalWidget()
            try:
                assert isinstance(dlg,kind),type(dlg)
                selected.append(dlg)
                fill(dlg)
            except Exception:trap(*sys.exc_info())
            finally:
                if dlg and dlg.isVisible():dlg.reject()
        QTimer.singleShot(78,handle)
        action()
        tick()
        assert len(selected)==1
    def check(n,b):
        compact=n==9 and b==0
        title,severity,area,rule,*tests=VECTORS[n-1]
        for variant,(value,expected) in enumerate(tests):
            actual,im=fixture.check(n,b,value,compact)
            filename=f'case-{n:02}-{variant}-{b}.png'
            assert im.save(str(raw/filename))
            sources[filename]=hashlib.sha256((raw/filename).read_bytes()).hexdigest()
            outcome='Clarify' if expected is None else 'Pass' if actual==expected else 'Fail'
            assert (outcome=='Fail')==(not variant and n in FAILS[b]),(n,b,variant,actual,expected)
            table.writerow([f'Q-{n:02}-{variant}',BUILDS[b],area,'Compact' if compact else 'Wide',
                            value or '(empty)',expected if expected else 'Awaiting client definition',
                            actual,outcome,'' if variant else f'FL-{n+1:04}'])
            if not variant:observation=(actual,im,outcome,compact)
        return observation
    def create(n):
        actual,im,_,compact=check(n,0)
        title,severity,area,rule,(sample,expected),*_=VECTORS[n-1]
        case=new_case()
        case.update(project=PROJECT,version=BUILDS[0],environment=ENV,title=title,
            steps=(f'Open Queuebird / Simulation workspace on the indicated build.\nSelect {area}.'+
                   (' Use Compact (680 x 540).' if n==9 else '')+
                   ('\nType the letters TAB (simulates one tab) and click Run preview.' if n==3 else
                    f'\nEnter {sample} and click Run preview.')),
            expected=expected or 'Awaiting confirmation of the active queue rule.',actual=actual,
            severity=severity,category='Support workflow',basis_type='requirement' if expected else 'customer',
            basis=f'Q-{n:02} / '+rule,status='Recorded',
            evidence=[evidence(version=BUILDS[0],environment=ENV,marks=marks(compact))])
        if n in GUIDE:case['impact'],case['action'],case['workaround']=GUIDE[n]
        i=w.store.insert(case,[im])
        assert i==n+1
        ids[n]=i
        w.open_case(i)
        click(w.decide_button)
        tick()
        panel=w.assessment
        assert not panel.reviewer.text()
        select(panel.layout_choice,'both' if n==9 else 'wide')
        verdict='defect' if expected else 'needs_context'
        select(panel.verdict,verdict)
        panel.reason.setPlainText(f'Returned {actual} instead of {expected}.' if expected else title)
        panel.reviewer.setText(OPERATOR)
        if n==1:snap(w,'01-sign')
        click(panel.ok)
        tick()
        assert w.store.current(i)['decision']==verdict
        assert w.store.current(i)['reviewer']==OPERATOR
    def retest(n,b):
        actual,im,outcome,compact=check(n,b)
        if outcome=='Clarify':return
        i=ids[n]
        w.open_case(i)
        def fill(box):
            box.attach(im)
            box.version.setText(BUILDS[b])
            box.env.setText(ENV)
            select(box.layout_choice,'wide')
            if n==9:
                box.steps.setPlainText('Open Queuebird / Simulation workspace on the indicated build.\n'
                    f'Select {VECTORS[n-1][2]}. Use Wide (960 x 540).\nEnter NORTH-1098 and click Run preview.')
            box.result.setPlainText(actual)
            select(box.conclusion,'fixed' if outcome=='Pass' else 'persists')
            assert not box.reviewer.text()
            box.reviewer.setText(OPERATOR)
            if n==1 and b==2:snap(box,'02-fails-again')
            click(box.ok)
        modal(w.retest,Retest,fill)
        doc=w.store.current(i)
        assert doc['status']==('Pending' if n==9 else 'Verified' if outcome=='Pass' else 'Reopened'),(n,b,doc['status'])
        e=doc['evidence'][-1]
        assert e['result']==actual and e['reviewer']==OPERATOR and e['version']==BUILDS[b]
        e['marks']=marks(compact)
        w.store.save(i,doc)
        w.show_case(i)
        if n==9:
            assert 'Compact not tested' in layout_results(doc,lang='en')
            if b==2:snap(w,'03-missing')
        note('SIGN',i,BUILDS[b],doc['status'],e['conclusion'])
    def review(n):
        i=ids[n]
        w.open_case(i)
        def confirm(box):
            for j,e in enumerate(box.entries):
                box.selector.setCurrentIndex(j)
                tick(22)
                im=flattened(box.images[j],e['marks'])
                assert im.pixelColor(im.width()-182,24).name()=='#101922'
                if n==1 and j==2:snap(box,'04-check')
                click(box.confirm)
            box.accept()
        modal(w.review,Review,confirm)
        doc,images=w.store.load(i)
        validate_delivery(doc,images)
        assert not pending_reviews(doc)
        assert all(e['reviewed'] for e in doc['evidence'])
    def deliver():
        dlg=Delivery(w,True)
        dlg.show()
        tick()
        if set(dlg.selected())!=set(ids.values()):dlg.select_all()
        assert set(dlg.selected())==set(ids.values())
        dlg.lang.setCurrentIndex(0)
        dlg.format.setCurrentIndex(3)
        dlg.scope.setText(SCOPE)
        dlg.notes=(('SA-030-Checks.csv',buf.getvalue().encode('utf-8-sig')),
                   ('SA-030-Context.txt',b'Local simulation only. No customer data. Cases Q-01 to Q-11 each include two controls. For Q-03 type the letters TAB to simulate a tab. Import Input, Expected and Observed columns as text to preserve 0042. Q-11 has an initial screenshot only. Later checks are supplemental observations, not signed retests. The sample queue has four tickets: 102 Open North, 103 Done West, 104 Open West and 105 Hold North. Check Q-09 in Compact on 4.2.2. The active volume policy for Hold is awaiting confirmation.'))
        dlg.describe_format()
        snap(dlg,'05-delivery')
        click(dlg.make)
        note("prepared",dlg.busy,dlg.failed,dlg.status.text())
        for _ in range(4500):
            app.processEvents()
            time.sleep(.015)
            assert not errors,errors
            if dlg.failed or dlg.stack.currentIndex()==1:break
        assert not dlg.failed and dlg.stack.currentIndex()==1,dlg.status.text()
        assert len(dlg.risk_ids)==6,dlg.risk_ids
        assert len(dlg.mask_files)==31,len(dlg.mask_files)
        dlg.pairs.click()
        snap(dlg,'06-preview')
        dlg.to_open.click()
        dlg.to_masks.click()
        assert 'evidence' in dlg.files.currentText()
        snap(dlg,'07-proof')
        dlg.to_pdf.click()
        assert dlg.short_preview
        snap(dlg,'08-brief')
        dest=out/'SA-030-Complete.zip'
        dlg.choose_destination=lambda *_:str(dest)
        click(dlg.save)
        tick()
        assert dest.read_bytes()==dlg.package
        with ZipFile(dest) as z:
            assert not z.testzip()
            for name in ['Executive.pdf','report.pdf','Issues.csv','Readme.txt','report.md']:
                assert 'queuebird.invalid' not in z.read(name).decode('utf8','ignore')
                (out/name).write_bytes(z.read(name))
        note('PACKAGE',len(dlg.thread.pages),len(dlg.thread.executive),hashlib.sha256(dest.read_bytes()).hexdigest())
        dlg.close()
        sink=[]
        editor=MessageDialog(w,w.last_delivery,sink.append)
        editor.show()
        tick()
        editor.editor.setPlainText('simulated@queuebird.invalid')
        click(editor.send)
        assert not sink and editor.isVisible()
        snap(editor,'09-blocked')
        editor.editor.setPlainText(w.last_delivery.compose('en'))
        assert 'Not copied' not in editor.status.text()
        snap(editor,'09-message')
        click(editor.send)
        assert len(sink)==1 and '5 of the 11' in sink[0] and '6 items remain open' in sink[0] and '3 that failed again' in sink[0],sink
        (out/'Delivery.txt').write_text(sink[0],'utf8')
        editor=MessageDialog(w,w.last_delivery,sink.append)
        editor.show()
        editor.language.setCurrentIndex(1)
        snap(editor,'10-message-zh')
        click(editor.send)
        assert len(sink)==2 and '尚未解决 6 条' in sink[-1]
        (out/'Delivery-zh.txt').write_text(sink[1],'utf8')
        texts=[]
        for i in ids.values():
            text=summary(i,w.store.current(i),'en',forbidden=catalog(w.store,PROJECT),compact=True)
            assert 'queuebird.invalid' not in text
            texts.append(text)
        (out/'Tickets.txt').write_text('\n\n'.join(texts),'utf8')
        note('PASS review and bilingual guarded local copies')
    def guard():
        box=app.activeModalWidget()
        if isinstance(box,QMessageBox):
            note('UNEXPECTED',box.text())
            errors.append(box.text())
            box.reject()
    watchdog=QTimer()
    watchdog.timeout.connect(guard)
    watchdog.start(240)
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        fixture=Queuebird()
        fixture.show()
        raw=out/'originals'
        raw.mkdir()
        sources={}
        ids={}
        buf=io.StringIO(newline='')
        table=csv.writer(buf)
        table.writerow(['Case','Build','Area','Layout','Input','Expected','Observed','Result','Issue'])
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1366,768)
        w.show()
        tick()
        for n in range(1,12):create(n)
        for b in (1,2):
            for n in ids:retest(n,b)
        fixture.close()
        (out/'sources.json').write_text(json.dumps(sources,indent=2),'utf8')
        assert len(sources)==99
        for n in ids:review(n)
        w.close()
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1366,768)
        w.show()
        w.open_case(ids[1])
        tick()
        deliver()
        w.close()
        note('PASS SA-030 simulation, 33 cases x 3, 10 defects, 1 question, 20 signed retests, 3 regressions, 1 persistent, 1 missing compact')
        return 0
    except Exception:
        trap(*sys.exc_info())
        return 1
    finally:
        watchdog.stop()
        sys.excepthook=oldhook
        log.close()
