"""ST-029 frozen-app acceptance. Synthetic widgets and in-memory images only."""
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
from stock_fixture14 import BUILDS,PROJECT,VECTORS,ShelfPilot,EXPECTED_FAILURES
from workspace import evidence,can_verify,validate_delivery,pending_reviews

OPERATOR='ST-029 QA'
ENV='North depot / Windows x64 / 900 x 520 logical pixels'
SCOPE=('ST-029. Offline inventory previews only. Three builds, 15 operations and paired controls. '
       'All 90 outcomes are in the attached check matrix. No stock was posted. '
       'On 1.9.2, hold reservations, expired returns, zero counts and pallet planning pending fixes.')
DECISION="""# ShelfPilot 1.9.2 | Four previews need corrections

Do not rely on reservations or expired-return routing until WH-02 and WH-06 are corrected.
Independently verify zero counts and partially filled pallets. WH-02 and WH-12 regressed after
passing in 1.9.1. WH-06 and WH-10 failed on all three builds. Eleven other defect examples
passed on 1.9.2. These results cover only the listed inputs in the North depot simulator.

| Build | Passed, including controls | Failing examples |
| --- | --- | --- |
| 1.9.0 | 15 of 30 | All 15 defect examples |
| 1.9.1 | 26 of 30 | WH-03, WH-06, WH-10 and WH-14 |
| 1.9.2 | 26 of 30 | WH-02, WH-06, WH-10 and WH-12 |

The identical last two totals hide two regressions. Open ST-029-Checks.csv and filter the
Outcome column to Fail for 1.9.2. Its Issue column links the failing inputs to the full
report by ID. E01 is the initial observation. E02 and E03 are the two signed retests.
Control rows have no issue ID. All 45 control rows passed.

## Next check

Use ShelfPilot's inventory sandbox at North depot. Select the indicated build and operation,
enter the listed values in order, then choose Preview. Compare the entire response to
Expected. Recheck all 30 cases on a single patched build. Posting, synchronization,
physical scanners and other warehouses were outside this exercise.
"""
def marks():
    return [['mask',655/900,7/520,883/900,52/520],['box',45/900,388/520,840/900,475/520]]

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
    def check(n,build):
        fixture.build.setCurrentIndex(build)
        fixture.op.setCurrentIndex(n-1)
        spec=VECTORS[n-1]
        note('TEST',n,BUILDS[build])
        for kind,value,expected in [('control',spec.control,spec.control_expected),('example',spec.sample,spec.expected)]:
            fixture.entry.setText(value)
            click(fixture.apply)
            tick(5)
            result=fixture.result.text()
            passed=result==expected
            assert result and passed==(kind=='control' or n not in EXPECTED_FAILURES[build]),(n,build,result)
            im=fixture.grab().toImage()
            assert abs(im.width()/im.height()-900/520)<.01
            source=f'wh-{n:02}-{build}-{kind}.png'
            assert im.save(str(raw/source))
            sources[source]=hashlib.sha256((raw/source).read_bytes()).hexdigest()
            issue='' if kind=='control' else f'FL-{ids[n]:04d}' if n in ids else f'FL-{n+1:04d}'
            matrix.writerow([BUILDS[build],f'WH-{n:02}',spec.area,kind,issue,'Input '+value,'Result '+expected,'Result '+result,'Pass' if passed else 'Fail'])
        return result,im
    def create(n):
        spec=VECTORS[n-1]
        result,im=check(n,0)
        case=new_case()
        case.update(project=PROJECT,version=BUILDS[0],environment=ENV,title=spec.title,
                    steps=f'Open Inventory sandbox at North depot.\nChoose WH-{n:02} / {spec.area}.\nEnter {spec.sample} and click Preview.',
                    expected=spec.expected,actual=result,basis_type='requirement',basis=f'WH-{n:02} / '+spec.policy,
                    severity=spec.severity,status='Recorded',category='Stock control',
                    evidence=[evidence(version=BUILDS[0],environment=ENV,marks=marks())])
        guidance={
            2:('Orders could exceed available stock.','Pause automated reservations.','Check the free balance before each hold.'),
            6:('Expired returns could be resold.','Quarantine expired returns.','Review the expiry date before restocking.'),
            10:('Recorded and physical stock could differ.','Reconcile zero counts manually.','Log zero counts separately.'),
            12:('Space estimates could omit a partial pallet.','Verify capacity before slotting.','Round up each partial pallet.')}
        if n in guidance:
            case['impact'],case['action'],case['workaround']=guidance[n]
        idx=w.store.insert(case,[im])
        assert idx==n+1
        ids[n]=idx
        w.open_case(idx)
        click(w.decide_button)
        tick()
        panel=w.assessment
        assert not panel.reviewer.text()
        select(panel.layout_choice,'wide')
        select(panel.verdict,'defect')
        panel.reason.setPlainText(spec.impact)
        panel.reviewer.setText(OPERATOR)
        if n==2:snap(w,'01-assessment')
        click(panel.ok)
        tick()
        d=w.store.current(idx)
        assert d['reviewer']==OPERATOR and d['decision']=='defect' and d['layout']=='wide'
    def retest(n,b):
        i=ids[n]
        w.open_case(i)
        tick()
        result,im=check(n,b)
        passed=result==VECTORS[n-1].expected
        def fill(box):
            box.attach(im)
            box.version.setText(BUILDS[b])
            box.env.setText(ENV)
            select(box.layout_choice,'wide')
            box.result.setPlainText(result)
            select(box.conclusion,'fixed' if passed else 'persists')
            assert not box.reviewer.text()
            box.reviewer.setText(OPERATOR)
            tick()
            if n==2 and b==2:snap(box,'03-sign-regression')
            click(box.ok)
        modal(w.retest,Retest,fill)
        d=w.store.current(i)
        assert d['status']==('Verified' if passed else 'Reopened'),(n,b,d['status'])
        assert len(d['evidence'])==b+1 and can_verify(d)==passed
        e=d['evidence'][-1]
        assert e['reviewer']==OPERATOR and e['layout']=='wide' and e['result']==result and e['version']==BUILDS[b]
        e['marks']=marks()
        w.store.save(i,d)
        w.show_case(i)
        note('SIGN',i,BUILDS[b],d['status'],e['conclusion'])
        if n==2:snap(w,'02-passed' if b==1 else '04-reopened')
    def review(n):
        i=ids[n]
        w.open_case(i)
        def mark(box):
            assert len(box.entries)==3
            for j,e in enumerate(box.entries):
                box.selector.setCurrentIndex(j)
                tick(14)
                im=flattened(box.images[j],e['marks'])
                assert all(im.pixelColor(int(x*im.width()/900),int(y*im.height()/520)).name()=='#101922'
                           for x in range(667,876,4) for y in range(13,46,3))
                if n==2 and j==2:snap(box,'05-redaction')
                click(box.confirm)
            box.accept()
        modal(w.review,Review,mark)
        d,ims=w.store.load(i)
        assert not pending_reviews(d)
        validate_delivery(d,ims)
        assert all(e['reviewed'] for e in d['evidence'])
        note('REVIEW',i,3)
    def restart():
        nonlocal w
        w.close()
        tick(55)
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1340,870)
        w.show()
        w.open_case(ids[2])
        tick()
        for n,i in ids.items():
            d,ims=w.store.load(i)
            assert len(ims)==len(d['evidence']) and d['project']==PROJECT
            for j,e in enumerate(d['evidence']):
                assert e['version']==BUILDS[j]
                if j:
                    assert e['conclusion']==('persists' if n in EXPECTED_FAILURES[j] else 'fixed')
            assert can_verify(d)==(n not in EXPECTED_FAILURES[j])
        note('PASS restart',j,len(ids))
    def deliver():
        dlg=Delivery(w,True)
        dlg.show()
        tick()
        if set(dlg.selected())!=set(ids.values()):dlg.select_all()
        assert set(dlg.selected())==set(ids.values())
        dlg.lang.setCurrentIndex(0)
        assert dlg.format.count()>=4
        dlg.format.setCurrentIndex(3)
        dlg.scope.setText(SCOPE)
        for filename,data in attachments:note_text(filename,data,dlg.other_names)
        dlg.notes=attachments
        dlg.describe_format()
        snap(dlg,'06-selected')
        click(dlg.make)
        for _ in range(6000):
            app.processEvents()
            time.sleep(.015)
            assert not errors,errors
            if dlg.failed or dlg.stack.currentIndex()==1:break
        assert not dlg.failed and dlg.stack.currentIndex()==1,dlg.status.text()
        assert dlg.thread.executive and dlg.thread.pages
        dlg.files.setCurrentIndex(dlg.first_page)
        snap(dlg,'07-preview')
        dlg.files.setCurrentIndex(dlg.first_page+len(dlg.thread.pages))
        snap(dlg,'08-brief')
        expected=bytes(dlg.package)
        dest=out/'ST-029-Complete.zip'
        dlg.choose_destination=lambda *_:str(dest)
        click(dlg.save)
        tick()
        assert dest.read_bytes()==expected
        with ZipFile(dest) as z:
            assert not z.testzip()
            assert {'report.pdf','report.md','Executive.pdf','Readme.txt','Issues.csv'}<=set(z.namelist())
            for filename,data in attachments:assert z.read('Supplement/'+filename)==data
            assert all(b'@shelfpilot.invalid' not in z.read(f) for f in z.namelist() if f.endswith(('.txt','.md','.csv')))
            for filename in ['report.pdf','Executive.pdf','Issues.csv','Readme.txt','report.md']:
                (out/filename).write_bytes(z.read(filename))
            assert sum('/evidence-' in k for k in z.namelist())==45
            note('PASS one preview',len(dlg.thread.pages),len(dlg.thread.executive),len(z.namelist()),hashlib.sha256(expected).hexdigest())
        dlg.close()
    def close_stalled_warning():
        obj=app.activeModalWidget()
        if isinstance(obj,QMessageBox):
            errors.append(obj.text())
            note('UNEXPECTED',obj.text())
            obj.reject()
    watchdog=QTimer()
    watchdog.timeout.connect(close_stalled_warning)
    watchdog.start(280)
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        fixture=ShelfPilot()
        fixture.show()
        tick(45)
        raw=out/'originals'
        raw.mkdir()
        table=io.StringIO(newline='')
        matrix=csv.writer(table)
        matrix.writerow(['Build','Check','Operation','Variant','Issue','Parameters','Expected','Observed','Outcome'])
        ids={}
        sources={}
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1340,870)
        w.show()
        tick()
        for n in range(1,16):create(n)
        for b in (1,2):
            for n in ids:retest(n,b)
            restart()
        fixture.close()
        for n in ids:review(n)
        restart()
        assert len(sources)==90
        (out/'originals.json').write_text(json.dumps(sources,indent=2),'utf8')
        attachments=(('ST-029-Checks.csv',table.getvalue().encode('utf-8-sig')),('ST-029-Decision.md',DECISION.encode()))
        text=summary(ids[2],w.data,'en',forbidden=catalog(w.store,PROJECT))
        assert '1.9.2' in text and 'Reopened' in text
        (out/'regression.txt').write_text(text,'utf8')
        deliver()
        w.close()
        tick()
        note('PASS 90 checks including 45 controls, 15 issues, 30 retests, 11 verified, 2 persistent, 2 regressed')
        return 0
    except Exception:
        trap(*sys.exc_info())
        return 1
    finally:
        watchdog.stop()
        sys.excepthook=oldhook
        log.close()
