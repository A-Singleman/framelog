"""Opt-in local ParcelDesk acceptance with the synthetic order fixture only.
Exercises the actual forms, application persistence and export previews.
"""
from pathlib import Path
import sys,json,traceback,time,hashlib,shutil
from PySide6.QtWidgets import QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from acceptance import select,click
from engine import new_case,VERSION,flattened
from workspace import evidence,now,validate_delivery,can_verify,pending_reviews
from layout11 import layout_of,missing_layouts
from outcomes import resolve
from panels import Retest,Review,Delivery
from timeline6 import Timeline
from publication import summary
from i18n import init_language,_select

from privacy11 import catalog

def run(app,Studio,out,lang):
    src=out.parent/'inputs11'
    if out.exists() or not (src/'order11.json').is_file():return 2
    out.mkdir(parents=True)
    app.setQuitOnLastWindowClosed(False)
    init_language(out)
    _select(lang)
    log=(out/'acceptance.log').open('x',encoding='utf8')
    def note(*args):print(*args,file=log,flush=True)
    errors=[]
    orig=sys.excepthook
    def trap(*args):
        errors.append(''.join(traceback.format_exception(*args)))
        note(errors[-1])
        if app.activeModalWidget():app.activeModalWidget().reject()
    sys.excepthook=trap
    def wait(ms=45):
        QTest.qWait(ms)
        assert not errors,errors
    def snap(widget,name):
        wait(65)
        assert widget.grab().save(str(out/(name+'.png')))
        note(name)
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
        QTimer.singleShot(95,handle)
        action()
        wait()
        assert seen
    def image(k):
        frame=QImage(str(src/(k+'.png')))
        assert frame.height()==670 and frame.width() in (680,960),k
        return frame
    def marks(k):
        im=image(k)
        a,b=im.width(),im.height()
        x,y,r,s=(555,173,748,393) if k.endswith('-10') else (19,444,a-19,654)
        return [['mask',85/a,98/b,375/a,123/b],['box',x/a,y/b,r/a,s/b]]
    def create(n,single=False):
        title,level,basis,steps,expected,actual,impact,checks,b=order['cases'][n]
        keys=[f'{b}-{j:02}' for j in ([3] if single else checks)]
        d=new_case()
        d.update(project=order['project'],title=title,version=f'1.4.{b}',environment='Windows x64 / Qt 96 dpi',
                 steps='Reset. '+steps,actual=actual,expected=expected,basis_type='requirement',
                 basis=basis,severity=level,status='Recorded',note='Offline simulation.' if single else order['retained_notes'][n])
        d['evidence']=[evidence('initial' if ix==0 else 'control',version=d['version'],
                      environment=d['environment']+' / '+obs[k]['layout'],marks=marks(k),note=obs[k]['layout']+' / '+actual)
                       for ix,k in enumerate(keys)]
        if not single:d.update(layout=order['layout'][n],decision='defect',reviewer=operator,decided_at=now(),reason=impact)
        idx=w.store.insert(d,[image(k) for k in keys])
        if single:
            w.open_case(idx)
            click(w.decide_button)
            wait()
            panel=w.assessment
            select(panel.layout_choice,'compact')
            select(panel.verdict,'defect')
            panel.reason.setPlainText(impact)
            panel.reviewer.setText(operator)
            snap(w,'01-requirement')
            from privacy11 import reviewer_email
            if reviewer_email(operator):
                assert panel.sign_notice.isVisible() and not panel.ok.isEnabled()
                assert panel.reviewer.text()==operator and not w.store.current(idx).get('reviewer')
                from PySide6.QtCore import Qt
                QTest.mouseClick(panel.ok,Qt.LeftButton)
                wait()
                assert w.assessment is panel and not w.store.current(idx).get('reviewer')
                snap(w,'01-reviewer-blocked')
                return None
            click(panel.ok)
            wait()
            assert w.assessment is None and w.store.current(idx)['layout']=='compact'
        return idx
    def test(idx,n,b,j,expected,tag=''):
        w.show_case(idx)
        wait()
        key=f'{b}-{j:02}'
        layout=obs[key]['layout'].lower()
        failed=n==0 and b==1 and j==3
        def fill(x):
            x.attach(image(key))
            x.version.setText(f'1.4.{b}')
            x.env.setText('Windows x64 / Qt 96 dpi')
            select(x.layout_choice,layout)
            x.result.setPlainText(order['cases'][n][5] if failed else order['passed'][n])
            select(x.conclusion,'persists' if failed else 'fixed')
            x.reviewer.setText(operator)
            wait()
            if tag:snap(x,tag)
            click(x.ok)
            assert x.entry['layout']==layout
        modal(w.retest,Retest,fill)
        d=w.store.current(idx)
        note('signed',idx,key,layout,d['status'],expected,missing_layouts(d))
        assert d['status']==expected,(key,d['status'],expected)
        d['evidence'][-1]['marks']=marks(key)
        w.store.save(idx,d)
        w.show_case(idx)
        assert can_verify(d)==(expected=='Verified')
    def review(idx,tag=''):
        w.show_case(idx)
        def check(x):
            for j,e in enumerate(x.entries):
                x.selector.setCurrentIndex(j)
                wait(30)
                im=flattened(x.images[j],e['marks'])
                assert all(im.pixelColor(a,b).name()=='#101922' for a in range(89,367,2) for b in range(100,121,2))
                if tag and not j:snap(x,tag)
                x.confirm.click()
            x.accept()
        modal(w.review,Review,check)
        d,ims=w.store.load(idx)
        assert not pending_reviews(d)
        validate_delivery(d,ims)
    def restart(idx,state):
        nonlocal w
        db=w.path
        w.close()
        wait(70)
        w=Studio(db,False)
        w.resize(1300,850)
        w.show()
        w.open_case(idx)
        wait(95)
        assert w.data['status']==state and resolve(w.data).status==state
        note('reopened',idx,state)
    def export(ids,kind,name,tag='',notes=False):
        dlg=Delivery(w,True)
        dlg.show()
        wait()
        if len(ids)>1:dlg.select_all()
        assert set(dlg.selected())==set(ids),dlg.selected()
        dlg.lang.setCurrentIndex(int(lang=='zh'))
        dlg.format.setCurrentIndex(kind)
        if len(ids)>1:dlg.scope.setText(order['scope_'+lang])
        if notes:
            from privacy11 import note_text
            try:note_text('Checks.csv',(src/'Checks.csv').read_bytes(),dlg.other_names)
            except ValueError as err:note('PASS original checklist refused',err)
            else:raise AssertionError('Other tenant in JF-20')
            dlg.notes=tuple((f,(src/lang/f).read_bytes()) for f in ('JF-027-Decision.md','JF-027-Checks.csv'))
            if kind==3:
                # Complete format uses a single ZIP with a separately reviewed reading guide.
                # Preserve the original RC13 comparison files for the legacy export.
                guide_name,raw=dlg.notes[0]
                if lang=='zh':raw=raw.replace('内部复核'.encode(),'验收建议'.encode())
                before,after=(('Start with the three-page brief. Open the evidence archive for steps and marked screenshots.',
                               'Start with Executive.pdf. Open report.pdf for steps and marked screenshots.') if lang=='en'
                              else ('先看三页简报，再按编号查看证据包中的原始失败、操作步骤和已遮挡截图。',
                                    '先看 Executive.pdf，再按编号查看 report.pdf 中的原始失败、操作步骤和已遮挡截图。'))
                assert raw.count(before.encode())==1
                suffix=('The date above is the date of the original decision note. The report date identifies this replay. Evidence times refer to imports. Review times identify sign-off.'
                        if lang=='en' else '以上日期为原始决策说明日期，报告日期对应本次复演。证据时间记录导入，复核时间记录签署。')
                dlg.notes=((guide_name,raw.replace(before.encode(),after.encode())+b'\n'+suffix.encode()+b'\n'),dlg.notes[1])
            dlg.describe_format()
        if tag and notes:snap(dlg,tag+'-files')
        click(dlg.make)
        for _ in range(1400):
            app.processEvents()
            time.sleep(.015)
            assert not errors,errors
            if dlg.failed or dlg.stack.currentIndex()==1:break
        assert not dlg.failed and dlg.stack.currentIndex()==1,dlg.status.text()
        if notes:
            assert dlg.first_page-dlg.first_note==(4 if kind==3 else 2)
            if kind==3:
                assert {'Readme.txt','Issues.csv','Executive.pdf'}<=set(dlg.archive.namelist())
                assert dlg.thread.executive and dlg.thread.pages
                dlg.files.setCurrentIndex(dlg.executive_start)
                snap(dlg,tag+'-executive')
                dlg.files.setCurrentIndex(dlg.first_note+2)
                assert 'FL-0002' in dlg.md.toPlainText() and 'FL-0005' not in dlg.md.toPlainText()
                snap(dlg,tag+'-issues')
            for i in (0,1):
                dlg.files.setCurrentIndex(dlg.first_note+i)
                assert 'JF-' in dlg.md.toPlainText()
                if i==0:snap(dlg,tag+'-review')
            dlg.files.setCurrentIndex(dlg.first_page)
        if tag:snap(dlg,tag)
        expected=dlg.archive.read('report.pdf') if kind in (1,2) else dlg.package
        dest=out/name
        dlg.choose_destination=lambda *_:str(dest)
        click(dlg.save)
        wait()
        assert dest.read_bytes()==expected
        note('PASS',dest.name,len(dlg.thread.pages),'pages',len(dlg.thread.checked),'files',hashlib.sha256(expected).hexdigest())
        dlg.close()
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        order=json.loads((src/'order11.json').read_text('utf8'))
        obs=json.loads((src/'observed.json').read_text('utf8'))
        operator=order['operator']
        w=Studio(out/'narrow.sqlite3',False)
        w.resize(1300,850)
        w.show()
        wait()
        idx=create(0,True)
        if idx is None:
            from privacy11 import reviewer_email
            assert reviewer_email(operator)
            assert not (out/'wide-only.txt').exists() and not (out/'wide-only.zip').exists()
            note('PASS reviewer email blocked before signing. No signature, summary or package written.')
            return 0
        test(idx,0,1,2,'Pending','02-wide-first')
        restart(idx,'Pending')
        snap(w,'03-pending')
        review(idx)
        restart(idx,'Pending')
        shutil.copyfile(out/'narrow.sqlite3',out/'wide-only.sqlite3')
        (out/'wide-only.txt').write_text(summary(idx,w.data,lang,forbidden=catalog(w.store,w.data['project'])),'utf8')
        export([idx],0,'wide-only.zip','04-pending-report')
        export([idx],2,'wide-only.pdf')
        def scope(t):
            t.edit.click()
            wait()
            if t.result_now.scope:t.auto.click()
            else:
                assert t.override_initial.isVisible() and not t.override_initial.isChecked()
                t.override_initial.click()
            assert not t.save.isEnabled()
            t.reason.setText('Wide pilot only' if not t.result_now.scope else 'Restore both launch paths')
            t.reviewer.setText(operator)
            t.confirm.click()
            if not t.result_now.scope:snap(t,'05-explicit-scope')
            click(t.save)
        modal(w.round_details,Timeline,scope)
        restart(idx,'Verified')
        assert w.data['scope_history'][-1]['override_initial']
        export([idx],2,'limited.pdf')
        modal(w.round_details,Timeline,scope)
        restart(idx,'Pending')
        test(idx,0,1,3,'Reopened','06-narrow-fails')
        restart(idx,'Reopened')
        snap(w,'07-open')
        review(idx)
        export([idx],2,'still-open.pdf')
        test(idx,0,2,2,'Reopened')
        test(idx,0,2,3,'Verified','08-compact-fixed')
        restart(idx,'Verified')
        snap(w,'09-verified')
        w.close()
        wait()
        w=Studio(out/'cases.sqlite3',False)
        w.resize(1300,850)
        w.show()
        wait()
        ids=[create(i) for i in range(3)]
        other=new_case()
        other.update(project=order['other_project'],title='Independent tenant control',version='1.4.2',
                     environment='Windows',steps='Select 0042',actual='Separate tenant',
                     evidence=[evidence(marks=marks('2-20'))])
        oid=w.store.insert(other,[image('2-20-control')])
        assert oid==5 and ids==[2,3,4]
        for b in (1,2):
            for n,i in enumerate(ids):
                checks=order['cases'][n][7]
                if n==0 and b==1:checks=list(reversed(checks))
                for index,j in enumerate(checks):
                    expected='Pending' if len(checks)>1 and not index else 'Verified'
                    if n==0 and b==1 and j==3:expected='Reopened'
                    test(i,n,b,j,expected,'10-partial' if n==0 and b==2 and index==0 else '')
            if b==1:ids.append(create(3))
        for i in ids:review(i,'11-review' if i==ids[0] else '')
        restart(ids[0],'Verified')
        assert all(w.store.current(i)['status']=='Verified' for i in ids)
        snap(w,'12-target')
        export(ids,2,'JF-027-Brief.pdf','13-brief')
        export(ids,0,'JF-027-Evidence.zip','14-evidence')
        export(ids,1,'JF-027-Evidence.pdf')
        export(ids,0,'JF-027-Supplemented.zip','15-supplement',True)
        export(ids,3,'JF-027-Complete.zip','16-complete',True)
        w.close()
        wait()
        note('PASS JF-027 wide first, narrow failed, explicit adjustment and reset, all four findings, privacy, restart and delivery')
        return 0
    except Exception:
        trap(*sys.exc_info())
        return 1
    finally:
        sys.excepthook=orig
        log.close()
