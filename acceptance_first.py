"""Opt-in offline Windows rehearsal. Only synthetic PNGs and a fresh folder.
No ADB, desktop or system clipboard access. This invokes the ordinary forms.
"""
import sys,traceback,time,re
from datetime import datetime,timedelta,timezone
from chronology10 import problem
from zipfile import ZipFile
from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtGui import QPainter,QColor,QImage,QFont
from PySide6.QtWidgets import QMessageBox
from acceptance import click,select
from adb5 import Shot,Device,Target
from android_meta import snapshot,append_capture
from engine import image_bytes, VERSION
from i18n import _select,init_language,tr
from outcomes import resolve,gap_text
from panels import Delivery,Retest
from publication import summary
from timeline6 import Timeline


def image(code,wide,failed=False):
    w,h=(640,360) if wide else (360,640)
    im=QImage(w,h,QImage.Format_RGB32)
    im.fill(QColor('#f5f7fa'))
    p=QPainter(im)
    try:
        p.fillRect(0,0,w,60,QColor('#142c49'))
        p.setPen(QColor('white'))
        p.setFont(QFont('Segoe UI',13,QFont.DemiBold))
        p.drawText(24,38,'Dispatch   /   Export preview')
        p.setPen(QColor('#244873'))
        p.setFont(QFont('Segoe UI',11))
        p.drawText(24,99,f'Demo build {code}    /    1 row selected')
        p.fillRect(18,122,w-36,141,QColor('white'))
        p.drawText(34,153,'CSV OUTPUT')
        p.setFont(QFont('Consolas',14))
        for j,key in enumerate(('0041','0042','0043') if code==42 or failed else ('0042',)):
            p.drawText(34,188+j*27,key+'    Parcel '+key[-1])
        p.setFont(QFont('Segoe UI',10))
        p.setPen(QColor('#627084'))
        p.drawText(24,h-32,'Synthetic QA fixture')
    finally:p.end()
    target=Target(Device('demo-test-only','device','Test AVD','1','emulator',1),
                  'com.example.dispatch','Test AVD','14','1.0','emulator',str(code),_profile='0',_avd='Lab')
    return Shot(target,image_bytes(im),w,h)


from privacy11 import catalog

def run(app,Studio,out,ui):
    if out.exists():return 2
    out.mkdir(parents=True)
    app.setQuitOnLastWindowClosed(False)
    init_language(out)
    _select(ui)
    errors=[]
    log=(out/'acceptance.log').open('x',encoding='utf8')
    def note(*a):print(*a,file=log,flush=True)
    def trap(*exc):
        errors.append(''.join(traceback.format_exception(*exc)))
        note(errors[-1])
        if app.activeModalWidget():app.activeModalWidget().reject()
    old=sys.excepthook
    sys.excepthook=trap
    def modal(action,kind,check):
        seen=[]
        def do():
            dialog=app.activeModalWidget()
            try:
                assert isinstance(dialog,kind),type(dialog)
                seen.append(dialog)
                check(dialog)
            except Exception:trap(*sys.exc_info())
            finally:
                if dialog and dialog.isVisible():dialog.reject()
        QTimer.singleShot(90,do)
        action()
        QTest.qWait(75)
        assert seen and not errors,errors
    def snap(widget,tag):
        QTest.qWait(65)
        assert widget.grab().save(str(folder/(tag+'.png')))
    def capture(code,wide,minute,failed=False):
        when=f'2026-12-23T10:{minute:02d}:00+08:00'
        if mode in clocks:
            # Deliberately exercise offset conversion and relative bad clocks
            # without setting the host clock or changing a signature.
            when=(base+timedelta(minutes=minute)).isoformat(timespec='milliseconds')
        append_capture(w,snapshot(w.current,w.data),image(code,wide,failed),when)
        QTest.qWait(60)
    def sign(dialog):
        assert dialog.index==index and dialog.version.isReadOnly()
        if history:dialog.intent.setCurrentIndex(1)
        dialog.reviewer.setText('Lab QA B')
        dialog.conditions.setText(tr('Landscape','横屏') if wide else tr('Portrait','竖屏'))
        if wide:
            if index==1:
                assert dialog.step_hint.isVisible() and tr('Initial','初测') in dialog.step_hint.text()
                snap(dialog,'02-check-direction')
                note('Step hint',dialog.step_hint.text())
            dialog.steps.setPlainText(tr('In landscape, select 0042 and tap Export.','横屏下选中 0042 行，点击导出。'))
        else:
            dialog.steps.setPlainText(w.data['steps'])
        assert not dialog.step_hint.isVisible()
        dialog.rule.setPlainText('SPEC-X')
        dialog.expected.setPlainText(tr('Export row 0042 only.','只导出 0042 行。'))
        dialog.result.setPlainText(tr('All three rows were exported.','导出了全部三行。') if failed else
                                   tr('The CSV contains only 0042.','CSV 中只有 0042 行。'))
        select(dialog.conclusion,'persists' if failed else 'fixed')
        if mode in clocks:
            note('Preview',mode,index+1,dialog.intent_tip.accessibleName())
        if mode.startswith('hold-') and stage==2:
            note('Sign preview',mode,dialog.intent_tip.text())
            assert tr('will verify','将变为已验证') in dialog.intent_tip.accessibleName() if mode in ('hold-newer','hold-fresh') else tr('This round only','只记录本轮') in dialog.intent_tip.accessibleName()
            snap(dialog,'04-sign')
        else:snap(dialog,'02-retest' if index==1 else f'02-retest-{index}')
        click(dialog.ok)
        assert hasattr(dialog,'entry')
    def timeline(dialog):
        assert dialog.table.rowCount()==len(events)
        snap(dialog,'04-timeline')
        dialog.reject()
    def export(index):
        dialog=Delivery(w,True)
        dialog.show()
        QTest.qWait(50)
        assert dialog.selected()==[w.current]
        dialog.lang.setCurrentIndex(int(ui=='zh'))
        dialog.format.setCurrentIndex(index)
        dialog.scope.setText(tr('Export of selected rows on Android.','在 Android 上导出选中行。'))
        click(dialog.make)
        for _ in range(400):
            app.processEvents()
            time.sleep(.015)
            if dialog.stack.currentIndex()==1 or dialog.failed:break
        assert not dialog.failed and dialog.stack.currentIndex()==1,dialog.status.text()
        data=dialog.archive.read('report.pdf') if index else dialog.package
        assert dialog.md.toPlainText().strip()==dialog.archive.read('report.md').decode().strip()
        if index!=1:snap(dialog,'06-brief' if index==2 else '05-preview')
        dest=folder/('Dispatch-'+ui+('.zip','.pdf','-brief.pdf')[index])
        dialog.choose_destination=lambda *_:str(dest)
        click(dialog.save)
        QTest.qWait(60)
        assert dest.is_file() and dest.read_bytes()==data
        dialog.close()
        note('PASS preview',dest.name,len(data))
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),ui,app.platformName(),'synthetic Android input')
        bad=(43,True,True)
        other=(44,True,False)
        latest=(45,False,False)
        orders={'split':[bad,other,latest], 'reverse':[bad,latest,other],
                'together':[bad,other,latest,(45,True,False)]}
        holds={
            'hold-queued':('Reopened',41,10,'Reopened',45),
            'hold-history':('Reopened',41,10,'Reopened',45),
            'hold-early':('Reopened',45,1,'Reopened',45),
            'hold-locked':('Pending',46,16,'Pending',45),
            'hold-fresh':('Pending',45,16,'Verified',45),
            'hold-newer':('Pending',46,16,'Verified',46),
            'hold-confirm':('Pending',41,16,'Verified',45),
            'hold-angle':('Pending',45,16,'Pending',45)}
        # Sequence, anomalous round index (0 = none), manual reopen,
        # target build, workflow state, gap and technical eligibility.
        p45=(45,False,False)
        w45=(45,True,False)
        f45=(45,True,True)
        f43=(43,False,True)
        clocks={
            'clock-gap':([p45,f45,w45,p45],3,True,45,'Reopened','',False),
            'no-wide-pass':([p45,f45,p45],0,True,45,'Reopened','',False),
            'both-valid':([p45,f45,w45,p45],0,True,45,'Verified','',True),
            'clock-gap-only':([p45,f45,w45],3,True,45,'Reopened','',False),
            'clock-gap-new':([p45,(46,True,True),(46,True,False),(46,False,False)],3,True,46,'Reopened','',False),
            'future-first':([p45],1,False,45,'Pending','clock',False),
            'future-after-fail':([f43,p45],2,False,43,'Reopened','',False),
            'future-side':([bad,p45,w45],3,False,45,'Reopened','',False),
            'valid-side':([bad,p45,w45],0,False,45,'Verified','',True),
            'valid-after-fail':([f43,p45],0,False,45,'Verified','',True),
            'future-history':([p45],1,False,None,'Pending','history',False),
            'future-held':([p45,p45],2,True,45,'Reopened','',True),
            'future-same':([p45,p45],2,False,45,'Verified','',True),
            'fresh-held':([p45,p45],0,True,45,'Verified','',True)}
        for mode,code,wide,history,status,reason in [
                ('older-first',41,False,False,'Pending','older'),
                ('other-angle',43,True,False,'Pending','direction'),
                ('history-only',41,False,True,'Pending','history'),
                ('newer-first',43,False,False,'Verified',''),
                ('split',45,False,False,'Pending','target'),
                ('reverse',45,False,False,'Pending','target'),
                ('together',45,True,False,'Verified','')]+[(k,v[-1],False,False,v[-2],'') for k,v in holds.items()]+[
                    (k,v[3],False,k=='future-history',v[4],v[5]) for k,v in clocks.items()]:
            base=datetime.now(timezone.utc)-timedelta(hours=2)
            folder=out/mode
            folder.mkdir()
            db=folder/'cases.sqlite3'
            w=Studio(db,False)
            w.resize(1280,720)
            w.show()
            QTest.qWait(80)
            w.fields['project'].setText('Dispatch QA')
            assert w.save()
            capture(42,False,2)
            for name,value in [('title',tr('Export includes unselected rows','导出结果包含未选行')),
                    ('steps',tr('In portrait, select 0042 and tap Export.','竖屏下选中 0042 行，点击导出。')),
                    ('expected',tr('Only row 0042 should export.','只应导出 0042 行。')),
                    ('actual',tr('All three rows are exported.','实际导出了全部三行。'))]:
                w.fields[name].setPlainText(value)
            w.status_choice('Recorded')
            w.touch()
            assert w.persist()
            click(w.decide_button)
            QTest.qWait(70)
            x=w.assessment
            select(x.source,'requirement')
            x.basis.setPlainText('SPEC-X')
            x.conditions.setText(tr('Portrait','竖屏'))
            select(x.verdict,'defect')
            x.reason.setPlainText(tr('The CSV includes rows 0041 and 0043.','CSV 多出了 0041、0043 行。'))
            x.reviewer.setText('Lab QA A')
            click(x.ok)
            QTest.qWait(60)
            assert w.data['decision']=='defect'
            snap(w,'01-initial')
            if mode in clocks:
                from workspace import can_verify
                events,anomaly,hold,*_,eligible=clocks[mode]
                for index,(build,wide,failed) in enumerate(events,1):
                    capture(build,wide,240 if anomaly==index else index+14,failed)
                    w.jump(index)
                    modal(w.retest,Retest,sign)
                    event=w.data['evidence'][index]
                    assert event['conclusion']==('persists' if failed else 'fixed')
                    assert problem(event)==('future' if anomaly==index else '')
                    note('Clock',mode,index+1,event['captured_at'],event['time'],problem(event),w.data['status'],can_verify(w.data))
                    if hold and index==1:
                        assert w.data['status']=='Verified'
                        select(w.fields['status'],'Reopened')
                        app.processEvents()
                        assert w.persist() and w.close()
                        w=Studio(db,False)
                        w.resize(1280,720)
                        w.show()
                        w.show_case(1)
                        assert w.fields['status'].currentData()=='Reopened'
                    if anomaly==index:
                        snap(w,'02-anomaly')
                assert can_verify(w.data)==eligible
                assert w.fields['status'].currentData()==status
            elif mode in holds:
                from outcomes import propose,rounds
                held,second,minute,_,_=holds[mode]
                events=[45,second]
                queued=mode in ('hold-queued','hold-history')
                stage=1
                failed=False
                if queued:capture(second,False,minute)
                capture(45,False,15)
                index=2 if queued else 1
                w.jump(index)
                modal(lambda:w.retest(index),Retest,sign)
                assert w.data['status']=='Verified'
                snap(w,'02-passed')
                if mode=='hold-locked':
                    uid=rounds(w.data)[0]['uid']
                    row=propose(w.data,uid,[uid],'Deliver build 45 only','Lab QA B')
                    w.store.save(w.current,row)
                    w.show_case(1)
                select(w.fields['status'],held)
                app.processEvents()
                assert w.persist() and w.data['status']==held
                before=rounds(w.data)[0].copy()
                assert w.close()
                w=Studio(db,False)
                w.resize(1280,720)
                w.show()
                w.show_case(1)
                assert w.fields['status'].currentData()==held
                snap(w,'03-hold')
                stage=2
                wide=mode=='hold-angle'
                history=mode=='hold-history'
                if not queued:capture(second,wide,minute)
                index=1 if queued else 2
                w.jump(index)
                modal(lambda:w.retest(index),Retest,sign)
                index=2
                expected=held if mode=='hold-confirm' else status
                assert w.fields['status'].currentData()==expected==w.data['status'],(mode,w.data['status'])
                assert rounds(w.data)[0]==before
                snap(w,'04-saved')
                if mode=='hold-confirm':
                    select(w.fields['status'],'Verified')
                    app.processEvents()
                    assert w.persist()
                actions=[x['kind'] for x in w.data['closure_history']]
                assert actions==['hold']+(['kept','confirm'] if mode=='hold-confirm' else ['kept' if status==held else 'release']),(mode,actions)
                assert resolve(w.data).target['android']['build']==str(code)
                note(mode,held,second,status,actions)
            else:
                events=orders.get(mode,[(code,wide,False)])
                for index,(build,wide,failed) in enumerate(events,1):
                    capture(build,wide,build-30 if mode in orders else 10,failed)
                    w.jump(index)
                    modal(w.retest,Retest,sign)
                    event=w.data['evidence'][index]
                    assert event['conclusion']==('persists' if failed else 'fixed')
                    assert tr('landscape','横屏') in event['steps'] if wide else tr('portrait','竖屏') in event['steps']
                    note('Signed',mode,index+1,build,event['steps'],w.data['status'])
                    if mode in orders and index<len(events):assert w.data['status']!='Verified'
            row=w.store.current(w.current)
            assert row['status']==status,(mode,row['status'],status)
            assert w.close()
            w=Studio(db,False)
            w.resize(1280,720)
            w.show()
            w.show_case(1)
            w.jump(index)
            result=resolve(w.data)
            assert result.status==status and result.gap==reason,(mode,result)
            assert row==w.store.current(1)
            if mode in clocks:
                assert (int(result.target['android']['build']) if result.target else None)==code
                assert can_verify(w.data)==eligible
                assert w.fields['status'].currentData()==status
            else:assert (result.target is None)==(code==41)
            assert w.data['reviewer']=='Lab QA A' and w.data['evidence'][1]['reviewer']=='Lab QA B'
            if mode in orders:
                assert result.target['android']['build']=='45'
                assert (len(result.uncovered)==1)==(status=='Pending')
                if result.uncovered:assert result.uncovered[0][1]['android']['build']=='44'
            snap(w,'03-workspace')
            modal(lambda:click(w.round_button),Timeline,timeline)
            note(mode,status,reason,'target',(result.target or {}).get('version'),gap_text(w.data,result,ui))
            (folder/'summary.txt').write_text(summary(1,w.data,ui,forbidden=catalog(w.store,w.data['project'])),'utf8')
            for index in (0,1,2):export(index)
            with ZipFile(folder/('Dispatch-'+ui+'.zip')) as z:
                assert z.testzip() is None
                # Separate Qt writers assign a fresh PDF identifier and wall clock.
                # All non-volatile bytes, including every page and stream, must match.
                def document(b):
                    return re.sub(rb'(?m)^(?:/(?:CreationDate|ModDate|ID) | +<rdf:Description rdf:about="" (?:xmp:CreatorTool|xmpMM:DocumentID)=)[^\n]*$',b'',b)
                assert document(z.read('report.pdf'))==document((folder/('Dispatch-'+ui+'.pdf')).read_bytes())
            assert w.close() and not errors
        note('PASS signed initial defect, retest, reopen, target and 12 exported files')
        note('PASS split, reverse and together, 9 additional exports')
        note('PASS manual closure, 8 workflows and 24 additional exports')
        note('PASS 14 clock scenarios, restart and 42 additional exports')
        return 0
    except Exception:
        note(traceback.format_exc())
        return 1
    finally:
        sys.excepthook=old
        log.close()
