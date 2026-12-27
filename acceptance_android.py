"""Opt-in Windows QA for the isolated Pocket Pick AVD. Never controls a device."""
import json,os,sys,time,traceback
from pathlib import Path
from zipfile import ZipFile
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import QMessageBox
from PySide6.QtTest import QTest
from acceptance import click, select, draw
from android_capture import AndroidDialog
from i18n import _select, init_language, language, tr
from panels import Delivery, Review, Retest
from workspace import confirmed, validate_delivery
from android_meta import pixel_hash

from privacy11 import catalog

def run(app,Studio,out,ui):
    if os.environ.get('FRAMELOG_POCKET_LAB')!=str(out) or out.exists():return 2
    conflict=os.environ.get('FRAMELOG_ROTATION_LAB')==str(out)
    package='org.framelog.rotation' if conflict else 'org.framelog.pocket'
    directions={'start':False,'fixed':False,'wide':True,'mixed':True,'portrait':False,
                'patched':False,'patchedwide':True,'rotate':True,'resize':False}
    builds={'fixed':1,'wide':1,'mixed':1,'portrait':1,'patched':2,'patchedwide':2}
    order=('start','mixed','portrait','patched','patchedwide') if conflict else ('start','rotate','resize','fixed','wide')
    out.mkdir(parents=True)
    log=(out/'acceptance.log').open('x',encoding='utf8')
    app.setQuitOnLastWindowClosed(False)
    frames=[]
    errors=[]
    def record(*text):
        print(*text,file=log,flush=True)
    def exception(t,v,tb):
        errors.append(''.join(traceback.format_exception(t,v,tb)))
        record(errors[-1])
        if dlg:=app.activeModalWidget():dlg.reject()
    old=sys.excepthook
    sys.excepthook=exception
    def wait(ms=70):
        end=time.monotonic()+ms/1000
        while time.monotonic()<end:
            app.processEvents()
            time.sleep(.007)
        if errors:raise AssertionError(errors[0])
    def until(test,msg,seconds=35):
        end=time.monotonic()+seconds
        while not test():
            wait(18)
            if time.monotonic()>=end:raise AssertionError(msg())
    def stage(name):
        (out/(name+'.request')).touch()
        until(lambda:(out/(name+'.ready')).exists(),lambda:name,60)
        record('Fixture',name)
    def snap(w,name):
        wait(125)
        dest='%02d-%s.png'%(len(frames)+1,name)
        assert w.grab().save(str(out/dest))
        frames.append(dest)
        record(dest)
    def modal(trigger,kind,use):
        seen=[]
        def check():
            x=app.activeModalWidget()
            try:
                assert isinstance(x,kind),type(x)
                seen.append(x)
                use(x)
            except Exception:
                errors.append(traceback.format_exc())
                record(errors[-1])
                if x:x.reject()
        QTimer.singleShot(150,check)
        trigger()
        wait()
        assert seen
    def camera(d,step):
        assert d.port.value()==5089
        def action(btn):
            click(btn)
            until(lambda:d.worker is None,lambda:d.status.text())
            wait()
        action(d.refresh)
        assert d.devices.count()==2 and d.devices.currentData() is None,d.status.text()
        dev=d.devices.itemData(1)
        assert dev.serial=='emulator-5590' and dev.kind=='emulator' and dev.ready
        d.devices.setCurrentIndex(1)
        click(d.consent)
        if step=='start':
            snap(d,'authorized')
            d.package.setText('org.framelog.wrong')
            action(d.capture)
            assert d.shot is None and not d.use.isEnabled() and d.notice.code=='focus',d.status.text()
            snap(d,'wrong-app-blocked')
            action(d.foreground)
        assert d.package.text()==package,d.status.text()
        action(d.capture)
        assert d.shot is not None,d.status.text()
        s=d.shot
        build=builds.get(step,0)
        assert s.target.package==package and s.target.version==f'1.{build}' and str(s.target.version_code)==str(build+1)
        assert (s.width,s.height)==((1080,1920) if step=='resize' else (1520,720) if directions[step] else (720,1520))
        record('Real Android',s.target.android,s.target.kind,s.target.model,s.target.package,s.target.version,s.target.version_code,s.width,s.height)
        snap(d,step+'-preview')
        if step=='resize':
            d.devices.setCurrentIndex(0)
            assert d.shot is None and not d.use.isEnabled()
            d.reject()
            return
        if step=='start':
            click(d.ui_language);wait()
            assert d.shot==s and language()!=ui
            click(d.ui_language);wait()
            assert d.shot==s and language()==ui
        action(d.retest if step in builds else d.use)
        assert d.result()==1,d.status.text()
        if step in builds:QTimer.singleShot(150,sign)
    def sign():
        x=app.activeModalWidget()
        try:
            assert isinstance(x,Retest),type(x)
            index=order.index(step) if conflict else (3 if step=='wide' else 2)
            build=builds[step]
            assert x.index==index and x.version.text()==f'1.{build} ({build+1})' and x.version.isReadOnly(),x.version.text()
            assert x.env.isReadOnly() and not x.reviewer.text()
            x.result.setPlainText(tr('The label preview still shows 42.','标签预览仍显示 42。') if step=='mixed'
                                  else tr('The label preview shows 0042.','标签预览显示 0042。'))
            angle=tr('Landscape','横屏') if directions[step] else tr('Portrait','竖屏')
            if directions[step]:
                x.steps.appendPlainText(tr('Rotate to landscape and check the ID again.','旋转至横屏，再核对一次编号。'))
            x.conditions.setText(('Pocket Pick · Android 11 · ' if conflict else 'Pocket Pick 1.1 · Android 11 · ')+angle)
            select(x.conclusion,'persists' if step=='mixed' else 'fixed')
            x.reviewer.setText('Lab QA · C' if build==2 else 'Lab QA · B')
            snap(x,'sign-retest')
            click(x.ok)
        except Exception:
            errors.append(traceback.format_exc())
            if x:x.reject()
    def mark(w,wide=False):
        wait()
        x=w.board
        click(w.tools['box'])
        draw(x,(.55,.419,.84,.558) if wide else (.075,.448,.60,.53))
        click(w.tools['mask'])
        draw(x,(.53,.765,.989,.925) if wide else (.025,.726,.93,.838))
        wait()
        assert w.persist() and len(x.marks)==2,x.marks
        snap(w,'landscape' if wide else 'annotated')
    def review(x):
        for j in range(len(w.images)):
            assert x.selector.currentIndex()==j
            snap(x,'review-E0'+str(j+1))
            click(x.confirm)
    def export(label,expected,count):
        nonlocal w
        assert w.close()
        wait()
        w=Studio(out/'cases.sqlite3',False);w.resize(1280,720);w.show();wait()
        entries=w.data['evidence']
        assert w.data['status']==expected and [e['number'] for e in entries]==list(range(1,count+1))
        record('Reopened database',label,'status',w.data['status'],'with',count,'evidence images')
        if conflict:
            from timeline6 import Timeline
            w.jump(1 if label=='Conflict' else count-1);wait()
            assert w.round_button.isVisible() and w.device_info.isVisible()
            info=w.device_info
            assert info.entry['uid']==entries[w.index]['uid']
            labels=[info.device,info.model,info.build,info.screen]
            assert all(label.isVisible() for label in labels)
            # The device type can move between adjacent rows as the layout adapts.
            # Require each exact value in the visible panel, independent of line breaks.
            parts=[part.strip() for label in labels for part in label.text().split('·')]
            assert 'Android 11' in parts and 'E%02d'%(w.index+1) in parts,parts
            assert 'Android SDK built for x86_64' in parts and tr('Emulator','模拟器') in parts,parts
            assert tr('Landscape','横屏') in parts and '1520 × 720 px' in parts,parts
            assert tr('Build  ','构建  ')+entries[w.index]['version'] in parts,parts
            if label=='Conflict':assert 'E02' in w.round_description.text()
            click(info.more);wait()
            assert info.package.isVisible() and info.package.text()==package and info.package.isReadOnly()
            record('Device panel',info.device.text(),info.model.text(),info.build.text(),info.screen.text(),info.package.text())
            record('Result',w.round_heading.text(),w.round_description.text())
            snap(w,label+'-workspace')
            click(info.more);wait()
            def timeline(t):
                assert t.table.rowCount()==count-1
                assert t.open_ids==({entries[1]['uid']} if label=='Conflict' else set())
                snap(t,label+'-timeline')
                t.reject()
            modal(lambda:click(w.round_button),Timeline,timeline)
        for im,e in zip(w.images,entries):
            assert pixel_hash(im)==e['android']['digest']
            record(e['kind'],e['version'],e['number'],im.size().toTuple(),e['android']['digest'])
        d=Delivery(w,True)
        d.show();wait()
        assert not d.make.isEnabled() and d.review_picker.count()==count
        snap(d,'privacy-block')
        modal(lambda:click(d.open_review),Review,review)
        assert d.make.isEnabled()
        d.close();wait()
        w.show_case(1)
        validate_delivery(w.data,w.images)
        # Exercise summary generation without accessing the operator's clipboard.
        from publication import summary
        for lang in ('en','zh'):
            (out/(label+'-'+lang+'-summary.txt')).write_text(summary(1,w.data,lang,forbidden=catalog(w.store,w.data['project'])),'utf8')
        for format_index in ((0,1,2) if conflict else (0,2)):
            brief=format_index==2
            d=Delivery(w,True)
            d.show();wait()
            assert d.selected()==[1]
            d.lang.setCurrentIndex(int(ui=='zh'))
            scope={'Conflict':tr('Pocket Pick · Label preview in portrait and landscape, Android builds 1.0 and 1.1.',
                                 'Pocket Pick · 核对 1.0 和 1.1 的标签预览，复测 1.1 竖屏与横屏。'),
                   'Resolved':tr('Pocket Pick · Retest both orientations in Android builds 1.1 and 1.2 against the 1.0 defect.',
                                 'Pocket Pick · 以 Android 版 1.0 为初测，复测 1.1 和 1.2 横竖屏。')}
            d.scope.setText(scope.get(label) or tr('Pocket Pick · Label preview in portrait and landscape, Android builds 1.0 and 1.1.',
                               'Pocket Pick · 核对 Android 版 1.0 的横竖屏标签预览，并用 1.1 逐项复测。'))
            d.format.setCurrentIndex(format_index)
            click(d.make)
            until(lambda:d.stack.currentIndex()==1 or d.failed,lambda:d.status.text())
            assert not d.failed,d.status.text()
            if format_index!=1:snap(d,'brief' if brief else 'report')
            dest=out/(label+'-'+ui+('.zip','-standalone.pdf','-brief.pdf')[format_index])
            assert d.md.toPlainText().strip()==d.archive.read('report.md').decode('utf8').strip()
            preview=d.archive.read('report.pdf') if format_index else d.package
            d.choose_destination=lambda *_:str(dest)
            click(d.save);wait()
            assert dest.is_file() and dest.read_bytes()==preview
            record('Preview bytes match',dest.name)
            if format_index==0:
                with ZipFile(dest) as z:
                    assert not z.testzip()
                    for suffix in ('md','pdf'):dest.with_suffix('.'+suffix).write_bytes(z.read('report.'+suffix))
                    assert all(dev not in z.read('report.md') for dev in [b'emulator-5586',b'emulator-5588',b'emulator-5590'])
        assert w.close()
        if conflict:
            from shutil import copyfile
            copyfile(out/'cases.sqlite3',out/(label+'.sqlite3'))
    try:
        record('Frozen',bool(getattr(sys,'frozen',False)),ui,app.platformName())
        init_language(out)
        _select(ui)
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1280,720)
        w.show()
        wait()
        w.adb_port=5089
        assert not confirmed(w.data)
        click(w.mobile_button)
        assert not confirmed(w.data) and not w.images
        w.fields['project'].setText('Pocket Pick Lab')
        assert w.save() and confirmed(w.data)
        for step in order:
            stage(step)
            modal(lambda:click(w.mobile_button),AndroidDialog,lambda d:camera(d,step))
            if step=='start':
                assert w.data['version']=='1.0 (1)' and len(w.images)==1
                for k,text in {
                    'title':tr('Print preview drops leading zeros from label IDs','打印预览丢失标签编号的前导零'),
                    'steps':tr('Open Pocket Pick. Find label ID 0042 for Ceramic cup.\nTap Preview label once.\nRead the ID in Print preview.',
                               '打开 Pocket Pick，找到 Ceramic cup 的标签编号 0042。\n点一次 Preview label。\n查看 PRINT PREVIEW 下的编号。'),
                    'actual':tr('The preview shows 42.','预览显示 42。'),
                    'expected':tr('The preview should keep all four digits and display 0042.','预览应保留四位数字，显示 0042。')}.items():
                    w.fields[k].setPlainText(text)
                w.status_choice('Recorded')
                w.touch()
                mark(w)
                click(w.decide_button);wait()
                x=w.assessment
                select(x.source,'requirement')
                x.basis.setPlainText(tr('LBL-04 · Keep all four digits in portrait and landscape.','LBL-04 · 竖屏和横屏均须保留四位标签编号。') if conflict
                                     else tr('LBL-04 · Label IDs must keep all four digits.','LBL-04 · 标签编号必须保留四位数字。'))
                x.conditions.setText('Pocket Pick 1.0 · Android 11')
                select(x.verdict,'defect')
                x.reason.setPlainText(tr('Preview removed the two leading zeros.','预览删除了最前面的两个零。'))
                x.reviewer.setText('Lab QA · A')
                snap(w,'initial-assessment')
                click(x.ok); wait()
                assert w.data['decision']=='defect'
            if step=='rotate':
                assert len(w.images)==2 and w.data['evidence'][1].get('pending')
                mark(w,True)
                modal(w.adopt,QMessageBox,lambda x:click(x.button(QMessageBox.Yes)))
                assert w.data['evidence'][1]['kind']=='control'
            if step=='resize':
                assert len(w.images)==2 and w.data['status']=='Recorded'
            if step=='fixed':
                assert w.data['status']=='Verified' and len(w.images)==3
                click(w.tabs[1]);wait()
                w.apply_initial_marks();wait()
                assert w.persist() and len(w.board.marks)==2
                click(w.tabs[3]);wait(350)
                snap(w,'differences')
            if step=='wide':
                assert w.data['status']=='Verified' and len(w.images)==4
                click(w.tabs[1]);wait()
                mark(w,True)
            if conflict and step in builds:
                expected='Verified' if step=='patchedwide' else 'Reopened'
                record(step,'overall',w.data['status'],'expected',expected)
                assert w.data['status']==expected and len(w.images)==order.index(step)+1
                click(w.tabs[1]);wait()
                mark(w,directions[step])
                if step in ('portrait','patchedwide'):
                    export('Conflict' if step=='portrait' else 'Resolved',expected,len(w.images))
                    if step=='portrait':
                        w=Studio(out/'cases.sqlite3',False)
                        w.resize(1280,720)
                        w.show();wait()
                        w.adb_port=5089
                        assert w.data['status']=='Reopened'
        if not conflict:export('PocketPick','Verified',4)
        (out/'frames.json').write_text(json.dumps(frames),'utf8')
        record('PASS Android device to report and brief')
        return 0
    except Exception:
        record(traceback.format_exc())
        return 1
    finally:
        sys.excepthook=old
        log.close()
