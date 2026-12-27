"""Opt-in, read-only ADB integration check for the isolated BundleKit lab.
Install and app gestures occur in a separate development-only fixture runner.
No real clipboard, shell command, deployment or user workspace is used here.
"""
from pathlib import Path
from zipfile import ZipFile
import os,sys,time,traceback,json,hashlib
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QMessageBox
from PySide6.QtTest import QTest
from engine import VERSION
from acceptance import click, select, draw
from android_capture import AndroidDialog
from android_meta import pixel_hash
from panels import Retest, Review, Delivery
from workspace import confirmed, validate_delivery
from i18n import init_language,_select
from message15 import MessageDialog

def run(app,Studio,dest,lang):
    if not __debug__ or os.environ.get('FRAMELOG_LIVE19_LAB')!=str(dest) or dest.exists():
        return 2
    dest.mkdir(parents=True)
    log=(dest/'acceptance.log').open('x',encoding='utf8')
    app.setQuitOnLastWindowClosed(False)
    errors=[]
    digests=[]
    name='org.framelog.bundlekit'
    def record(*v):
        print(*v,file=log,flush=True)
    def fail(*args):
        record('ERROR')
        traceback.print_exception(*args,file=log)
        errors.append(str(args[1]))
        if box:=app.activeModalWidget():box.reject()
    def watch():
        if isinstance(box:=app.activeModalWidget(),QMessageBox):
            errors.append(box.text());box.reject()
    def wait(test,watching,seconds=30):
        stop=time.monotonic()+seconds
        while not test():
            assert time.monotonic()<stop,watching()
            app.processEvents()
            time.sleep(.008)
            if errors:raise AssertionError(errors[0])
        QTest.qWait(60)
    def snap(w,label):
        QTest.qWait(80)
        assert w.grab().save(str(dest/(label+'.png')))
    def capture(step):
        d=app.activeModalWidget()
        assert isinstance(d,AndroidDialog)
        def invoke(b):
            click(b)
            wait(lambda:d.worker is None,d.status.text)
        assert d.port.value()==5099
        invoke(d.refresh)
        assert d.devices.count()==2 and not d.devices.currentData(),d.status.text()
        dev=d.devices.itemData(1)
        assert dev.kind=='emulator' and dev.serial=='emulator-5596' and dev.ready
        d.devices.setCurrentIndex(1)
        assert not d.consent.isChecked()
        d.consent.click()
        if step==1:
            invoke(d.foreground)
            assert d.package.text()==name
            snap(d,'01-connected')
            d.package.setText('org.framelog.otherfixture')
            invoke(d.capture)
            assert d.notice.code=='focus' and not d.shot and not d.use.isEnabled()
            snap(d,'02-wrong-app')
            invoke(d.foreground)
        assert d.package.text()==name
        invoke(d.capture)
        assert d.shot is not None,d.status.text()
        s=d.shot
        assert s.target.package==name and s.target.version=='7.'+str(step)
        assert s.target._avd==hashlib.sha256(b'FrameLogLab19Order').hexdigest() and s.target.kind=='emulator'
        assert str(s.target.version_code)==str(70+step) and s.target.android=='11'
        assert (s.width,s.height)==(720,1520)
        from PySide6.QtGui import QImage
        digest=pixel_hash(QImage.fromData(s.png))
        expected=json.loads((dest/f'{step}.ready').read_text('utf8'))
        assert digest==expected['digest'] and expected['units']==step*6
        digests.append(digest)
        record('CAPTURE',name,s.target.version,s.target.version_code,s.target.android,s.width,s.height,digest)
        snap(d,'03-initial' if step==1 else '05-retest')
        invoke(d.use if step==1 else d.retest)
        assert d.result()==1,d.status.text()
        if step==2:QTimer.singleShot(150,sign)
    def sign():
        x=app.activeModalWidget()
        assert isinstance(x,Retest) and x.index==1 and x.version.text()=='7.2 (72)' and x.version.isReadOnly()
        assert x.env.isReadOnly() and not x.reviewer.text()
        x.result.setPlainText('The packing list requests 12 units for two bundles.')
        x.steps.setPlainText(steps)
        select(x.conclusion,'fixed')
        x.reviewer.setText('Packing QA')
        snap(x,'06-sign')
        click(x.ok)
    def review():
        d=app.activeModalWidget()
        assert isinstance(d,Review) and len(d.entries)==2
        for k in (0,1):
            d.selector.setCurrentIndex(k);snap(d,'07-review-'+str(k))
            click(d.confirm)
    prev=sys.excepthook
    sys.excepthook=fail
    watchdog=QTimer()
    watchdog.timeout.connect(watch);watchdog.start(120)
    try:
        record(VERSION,'Frozen',getattr(sys,'frozen',False),lang,app.platformName())
        init_language(dest);_select(lang)
        db=dest/'trial.sqlite3'
        w=Studio(db,False)
        w.resize(1366,820);w.show()
        w.adb_port=5099
        w.fields['project'].setText('BundleKit Mobile')
        assert w.save() and confirmed(w.data)
        steps='1. Open PK-140 in portrait mode.\n2. Tap More once.\n3. Read the quantity to pack for two bundles.'
        for step in (1,2):
            (dest/f'{step}.request').touch()
            wait(lambda:(dest/f'{step}.ready').is_file(),lambda:step,100)
            QTimer.singleShot(150,lambda:capture(step))
            click(w.mobile_button)
            assert not errors and len(w.images)==step,errors
            if step==1:
                for k,v in dict(title='Two bundles still show six units to pack',steps=steps,
                        expected='Two bundles should require 12 loose units.',
                        actual='The counter shows two bundles. The packing list requests only six units.').items():
                    w.fields[k].setPlainText(v)
                w.status_choice('Recorded');w.touch()
                click(w.tools['box']);draw(w.board,(.075,.54,.92,.65))
                assert len(w.board.marks)==1 and w.persist()
                click(w.decide_button);QTest.qWait(120)
                p=w.assessment
                select(p.source,'requirement')
                p.basis.setPlainText('BK-01 requires six units per selected bundle.')
                select(p.verdict,'defect')
                p.reason.setPlainText('The first build omits six units from the packing list.')
                p.reviewer.setText('Packing QA');snap(w,'04-assess')
                click(p.ok);QTest.qWait(120)
                assert w.data['decision']=='defect' and w.data['version']=='7.1 (71)'
                record('SAVED initial defect',w.data['version'])
            else:
                assert w.data['status']=='Verified',w.data['status']
                record('SIGNED retest',w.data['evidence'][1]['version'],w.data['status'])
        assert w.close()
        w=Studio(db,False);w.resize(1366,820);w.show();w.open_case(1);QTest.qWait(100)
        assert w.data['status']=='Verified' and [pixel_hash(im) for im in w.images]==digests
        assert [e['android']['digest'] for e in w.data['evidence']]==digests
        QTimer.singleShot(150,review);w.review();QTest.qWait(100)
        assert not errors,errors
        w.show_case(1)
        validate_delivery(w.data,w.images)
        d=Delivery(w,True);d.show();QTest.qWait(100)
        assert d.selected()==[1]
        d.lang.setCurrentIndex(int(lang=='zh'))
        d.scope.setText('PK-140, one and two bundles in portrait mode on Android 11. No shipment was created.')
        d.format.setCurrentIndex(3);click(d.make)
        wait(lambda:d.stack.currentIndex()==1 or d.failed,d.status.text)
        assert not d.failed,d.status.text()
        snap(d,'08-preview')
        archive=dest/'Package.zip'
        d.choose_destination=lambda *_:str(archive)
        click(d.save);QTest.qWait(100)
        with ZipFile(archive) as z:
            assert not z.testzip()
            md=z.read('report.md').decode('utf8')
            assert 'emulator-5596' not in md and all(v in md for v in ('7.1','7.2','E01','E02','12 units'))
            for path in ['report.pdf','Executive.pdf','Issues.csv','report.md']:
                (dest/path).write_bytes(z.read(path))
        sink=[];m=MessageDialog(w,w.last_delivery,sink.append);m.show();QTest.qWait(120)
        snap(m,'09-delivery');m.send.click()
        assert len(sink)==1,m.status.text()
        (dest/'Delivery.txt').write_text(sink[0],'utf8')
        assert w.close() and not errors,errors
        record('PASS live ADB, isolated emulator, initial, install upgrade, signed retest, restart, review, archive, message')
        return 0
    except Exception:
        traceback.print_exc(file=log)
        return 1
    finally:
        sys.excepthook=prev;watchdog.stop();log.close()
