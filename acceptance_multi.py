"""Opt-in, fresh local workspace. All projects, records and screenshot pixels are synthetic."""
from hashlib import sha256
import json, sys, time, traceback

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from acceptance import click, select
from engine import VERSION, font, flattened, new_case
from i18n import init_language, _select
from outcomes import resolve
from panels import Delivery, Review, Retest
from workspace import Store, evidence, validate_delivery, can_verify

PROJECTS=('Juniper Freight','Windows Calculator','Report Builder','Shipment Tracker',
          'Order Management','Weekly Planner','Calc Windows','Slate Logistics',
          'Test Store','Juniper Cargo','青荷 Freight','青荷 仓储')
SCOPE='Order and shipment preview on Windows x64. Weekly status report.'
TICKET='Client,Reference\nSlate,0042\n'
REVIEWER='QA lab'

def fixture(position,fixed=False):
    """Draw a deterministic local app fixture with a unique account key and a private strip."""
    image=QImage(800,426,QImage.Format_RGB32)
    image.fill(QColor('#edf3f5'))
    p=QPainter(image)
    try:
        p.fillRect(0,0,800,76,QColor('#143e4a'))
        p.setPen(QColor('white'))
        p.setFont(font(25,True))
        p.drawText(35,47,PROJECTS[position])
        p.setFont(font(18))
        p.drawText(667,47,'v1.1' if fixed else 'v1.0')
        p.setPen(QColor('#183441'))
        p.setFont(font(20,True))
        p.drawText(35,126,f'Export preview    /    QA-{position+1:02}')
        p.fillRect(34,148,732,174,QColor('white'))
        p.setFont(font(18))
        p.drawText(60,194,'Order ID                                     Shipment ID')
        p.setPen(QColor('#006c60'))
        p.setFont(font(25,True))
        p.drawText(60,258,f'{42+position:04}')
        p.drawText(390,258,f'{42+position:04}' if fixed else str(42+position))
        p.fillRect(34,342,258,46,QColor('#e38791'))
        p.setPen(QColor('#2b1b1b'))
        p.setFont(font(16))
        p.drawText(51,372,'SYNTHETIC PRIVATE STRIP')
        p.setPen(QColor('#42606a'))
        p.drawText(471,372,'Offline test    /    Windows x64')
    finally:
        p.end()
    return image

def run(app,Studio,out,lang):
    if not __debug__ or out.exists() or lang not in ('en','zh'):return 2
    out.mkdir(parents=True)
    app.setQuitOnLastWindowClosed(False)
    init_language(out)
    _select(lang)
    log=(out/'acceptance.log').open('x',encoding='utf8')
    path=out/'cases.sqlite3'
    ids={}
    captures=[]
    reports=[]
    denials=[]
    prompts=[]
    failures=[]
    started=time.monotonic()
    w=None
    def note(*parts):print(*parts,file=log,flush=True)
    def trap(*parts):
        failures.append(''.join(traceback.format_exception(*parts)))
        note(failures[-1])
        box=app.activeModalWidget()
        if box:box.reject()
    prev=sys.excepthook
    sys.excepthook=trap
    def wait(ms=25):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:
            app.processEvents()
            time.sleep(.005)
        if failures:raise RuntimeError(failures[-1])
    def snap(widget,name):
        wait(50)
        assert widget.isVisible()
        assert widget.grab().save(str(out/(name+'.png')))
        captures.append(name)
        note('FRAME',name)
    def guard():
        box=app.activeModalWidget()
        if isinstance(box,QMessageBox):
            prompts.append(box.text())
            note('MESSAGE',box.text())
            box.accept()
    timer=QTimer()
    timer.timeout.connect(guard)
    timer.start(40)
    def modal(action,kind,fill):
        seen=[]
        def invoke():
            dlg=app.activeModalWidget()
            try:
                assert isinstance(dlg,kind),type(dlg)
                seen.append(kind)
                fill(dlg)
            except Exception:trap(*sys.exc_info())
            finally:
                if dlg and dlg.isVisible():dlg.reject()
        QTimer.singleShot(60,invoke)
        action()
        wait()
        assert seen and not prompts,(seen,prompts)
    def launch():
        window=Studio(path,False)
        window.resize(1300,850)
        window.show()
        wait(90)
        return window
    def record(n):
        if ids:click(w.new_button)
        assert not w.data['project'] and not w.images
        code=f'{42+n:04}'
        project=PROJECTS[n]
        for k,v in [('project',project),('title',f'QA-{n+1:02}  Shipment number loses leading zeros'),
                    ('version','1.0'),('environment','Windows x64')]:
            field=w.fields[k]
            if hasattr(field,'setPlainText'):field.setPlainText(v)
            else:field.setText(v)
        for k,v in [('steps',f'Select order {code}.\nOpen the shipment report.'),('expected',f'Keep all four digits of {code}.'),
                    ('actual',f'The preview shows {42+n}.')]:
            w.fields[k].setPlainText(v)
        select(w.fields['status'],'Recorded')
        click(w.confirm_project)
        assert w.data['owner_project']==project
        w.replace(fixture(n))
        click(w.decide_button)
        wait()
        panel=w.assessment
        select(panel.source,'requirement')
        panel.basis.setPlainText('QA guide, section 4. Shipment IDs have four digits.')
        select(panel.verdict,'defect')
        panel.reason.setPlainText('A truncated ID can prevent shipment lookup.')
        panel.reviewer.setText(REVIEWER)
        if not ids:snap(w,'01-assess')
        click(panel.ok)
        wait()
        assert w.assessment is None
        row=w.store.current(w.current)
        assert row['decision']=='defect' and row['reviewer']==REVIEWER and row['status']=='Recorded',row
        ids[n]=w.current
        note('RECORDED',n,w.current,project)
    def lookup(n):
        w.clear_filters()
        w.find()
        w.search.setText(f'QA-{n+1:02}')
        wait()
        assert w.history.count()==1
        QTest.keyClick(w.search,Qt.Key_Return)
        wait()
        assert w.current==ids[n] and w.data['project']==PROJECTS[n]
    def test(n):
        lookup(n)
        def sign(d):
            d.attach(fixture(n,True))
            d.version.setText('1.1')
            d.env.setText('Windows x64')
            d.result.setPlainText(f'The preview retains {42+n:04}.')
            select(d.conclusion,'fixed')
            d.reviewer.setText(REVIEWER)
            if n==0:snap(d,'02-retest')
            click(d.ok)
        modal(w.retest,Retest,sign)
        assert can_verify(w.data) and w.data['status']=='Verified'
        for j in (0,1):
            w.jump(j)
            click(w.tools['mask'])
            from acceptance import draw
            draw(w.board,(.022,.77,.386,.955))
            assert w.save()
        def check(d):
            for j,e in enumerate(d.entries):
                d.selector.setCurrentIndex(j)
                wait(15)
                im=flattened(d.images[j],e['marks'])
                assert im.pixelColor(138,360).name()=='#101922',e['marks']
                if n==0 and j==1:snap(d,'03-redactions')
                click(d.confirm)
            d.accept()
        modal(w.review,Review,check)
        d,ims=w.store.load(w.current)
        validate_delivery(d,ims)
        assert len(ims)==2 and resolve(d).status=='Verified'
        note('VERIFIED',n,w.current,d['project'],[e['number'] for e in d['evidence']])
    def switch(n,illustrate=False):
        w.clear_filters()
        selector=w.project_switch
        index=selector.findData(PROJECTS[n])
        assert index>0,PROJECTS[n]
        selector.setCurrentIndex(index)
        wait()
        assert w.current==ids[n] and w.data['owner_project']==PROJECTS[n]
        assert w.history.count()==1 and w.history.item(0).data(Qt.UserRole)==ids[n]
        w.jump(0)
        assert w.timeline.currentIndex()==0
        if illustrate:snap(w,'04-initial')
        assert w.proof_button.isEnabled()
        click(w.proof_button)
        wait()
        assert w.timeline.currentIndex()==1 and w.board.mode==1 and w.proof_indexes[0]==1
        assert w.images[1]==fixture(n,True)
        if illustrate:snap(w,'05-closure-proof')
        note('SWITCH',n,PROJECTS[n],w.timeline.currentText())
    def add_workspace_project(name):
        # A second connection simulates another editor between preview and commit.
        other=Store(path,False)
        try:
            row=new_case()
            row.update(project=name,title='Independent local record',version='1.0',
                       environment='Windows x64',steps='Open the sample.',actual='Ready',
                       evidence=[evidence()])
            blank=QImage(120,90,QImage.Format_RGB32)
            blank.fill(QColor('#7fa4a8'))
            key=other.insert(row,[blank])
            assert other.current(key)['owner_project']==name
            note('ADDED AFTER PREVIEW',key,name)
        finally:other.db.close()
    def deliver(n,kind,filename,scope=SCOPE,files=(),late='',deny='',tag=''):
        assert not prompts,prompts
        dlg=Delivery(w,True)
        dlg.resize(1150,790)
        dlg.show()
        wait()
        assert w.current==ids[n] and dlg.project==PROJECTS[n]
        assert dlg.selected()==[ids[n]] and dlg.rows.count()==1
        dlg.lang.setCurrentIndex(int(lang=='zh'))
        dlg.format.setCurrentIndex(kind)
        dlg.scope.setText(scope)
        if files:
            # Supply snapshots exactly as the file picker does. Worker must recheck.
            dlg.notes=tuple(files)
            dlg.describe_format()
        if tag=='06-selection':snap(dlg,tag)
        dest=out/filename
        assert not dest.exists()
        try:
            click(dlg.make)
            deadline=time.monotonic()+25
            while dlg.busy and time.monotonic()<deadline:wait(12)
            assert not dlg.busy and not prompts,prompts
            if deny and not late:
                assert dlg.failed and dlg.stack.currentIndex()==0 and not dlg.save.isVisible(),(deny,dlg.status.text())
                assert not dest.exists() and not dlg.thread.result
                message=dlg.status.text()
                if files:
                    # The local picker must identify the exact file. The warning must not
                    # disclose a customer when it is the filename itself that failed.
                    slot='附件 1' if lang=='zh' else 'Attachment 1'
                    name=files[0][0]
                    assert dlg.add_notes.toolTip()==slot+' / '+name
                    assert slot+' / ' in message,message
                    if name=='Windows Calculator.csv':
                        assert 'Windows Calculator' not in message and name not in message,message
                        assert ('文件名' if lang=='zh' else 'File name') in message,message
                        assert ('重命名' if lang=='zh' else 'Rename') in message,message
                        assert ('其他项目' if lang=='zh' else 'Other project') in message,message
                    else:assert name in message,message
                else:
                    assert 'report.pdf' in message and ('测试范围' if lang=='zh' else 'scope') in message.lower(),message
                    if kind==0:assert 'report.md' in message
                if tag:snap(dlg,tag)
                denials.append(dict(case=deny,message=dlg.status.text()))
                note('BLOCKED',deny,dlg.status.text())
                return
            assert not dlg.failed and dlg.stack.currentIndex()==1,(PROJECTS[n],dlg.status.text())
            if tag=='09-attachment':
                dlg.files.setCurrentIndex(dlg.first_note)
                assert files[0][1].decode().strip()==dlg.md.toPlainText().strip()
            if tag and tag!='06-selection':snap(dlg,tag)
            content=dlg.archive.read('report.md').decode()
            assert f'QA-{n+1:02}' in content and PROJECTS[n] in content
            assert not any(f'QA-{j+1:02}' in content for j in ids if j!=n)
            assert not any(other in content for other in PROJECTS if other!=PROJECTS[n])
            assert ('已验证' if lang=='zh' else 'Verified') in content,content[:350]
            assert dlg.archive.testzip() is None
            if not kind:
                for j,entry in enumerate(w.data['evidence']):
                    name=f"FL-{ids[n]:04}/evidence-{entry['number']:02}.png"
                    img=QImage.fromData(dlg.archive.read(name)).convertToFormat(QImage.Format_RGB32)
                    assert img==flattened(fixture(n,bool(j)),entry['marks']),name
                    assert img.pixelColor(135,360).name()=='#101922'
                for name,data in files:assert dlg.archive.read('Supplement/'+name)==data
            if kind==2:assert len(dlg.archive.namelist())==2
            expected=dlg.archive.read('report.pdf') if kind else dlg.package
            pages=len(dlg.thread.pages)
            if late:add_workspace_project(late)
            assert dlg.pdf_copy.isVisible()==(kind==0)
            if kind==0 and (filename.startswith('QA-') or deny):
                pdf=out/filename.replace('.zip','-copy.pdf')
                assert not pdf.exists()
                dlg.choose_destination=lambda *_:str(pdf)
                click(dlg.pdf_copy)
                wait()
                assert dlg.isVisible() and dlg.stack.currentIndex()==1 and not dlg.dest
                if deny:
                    assert len(prompts)==1 and not pdf.exists() and 'Reference.txt' in prompts[0],prompts
                    denials.append(dict(case=deny+' (PDF copy)',message=prompts.pop()))
                    note('BLOCKED',denials[-1]['case'],denials[-1]['message'])
                else:
                    content=dlg.archive.read('report.pdf')
                    assert not prompts and pdf.read_bytes()==content and dlg.package==expected
                    reports.append(dict(name=pdf.name,index=n,project=PROJECTS[n],issue=ids[n],format=1,
                                        pages=pages,sha256=sha256(content).hexdigest()))
                    note('PDF COPY',pdf.name,pages,reports[-1]['sha256'])
            dlg.choose_destination=lambda *_:str(dest)
            click(dlg.save)
            wait()
            if deny:
                assert len(prompts)==1 and not dest.exists() and not dlg.dest,(prompts,dest)
                assert 'Reference.txt' in prompts[0],prompts
                denials.append(dict(case=deny,message=prompts.pop()))
                note('BLOCKED',deny,denials[-1]['message'])
                return
            assert not prompts and dest.read_bytes()==expected and expected
            reports.append(dict(name=filename,index=n,project=PROJECTS[n],issue=ids[n],format=kind,
                                pages=pages,sha256=sha256(expected).hexdigest()))
            note('SAVED',PROJECTS[n],filename,pages,reports[-1]['sha256'])
        finally:
            dlg.close()
            dlg.deleteLater()
            wait(10)
    try:
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        w=launch()
        for n in range(len(PROJECTS)):
            record(n)
            if n%3==2:
                for k in (n-1,n-2,n):test(k)
                if n<11:
                    lookup(n-2)
                    deliver(n-2,0,f'stage-{n+1:02}.zip')
        assert len(w.store.list())==len(PROJECTS)
        w.close()
        wait()
        w=launch()
        lookup(0)
        switch(0,True)
        # One clean snapshot must remain writable if an unrelated name is added.
        deliver(0,0,'after-unrelated.zip',late='Order Monitor',tag='06-selection')
        # New identities appearing *after* the preview must prevent stale delivery.
        deliver(0,0,'blocked-late.zip',files=[('Reference.txt',b'Customer: Cedar Depot')],
                late='Cedar Depot',deny='new customer after preview')
        for j,kind in enumerate((0,1,2)):
            deliver(0,kind,f'blocked-scope-{j}.'+('pdf' if kind else 'zip'),
                    scope='Customer: Report Builder',deny='foreign scope '+str(kind),tag='07-blocked-scope' if j==0 else '')
        for j,(name,text) in enumerate([
            ('Checks.csv',TICKET),('Customer.txt','Switch the project to Slate and back'),
            ('Windows Calculator.csv','Result\nPass'),('Notes.txt','Customer: 青荷 仓储'),
            ('Contact.txt','operator@example.invalid'),('Storage.txt','C:/'+'Users/DEMO_ONLY/sample.csv'),
            ('Formula.csv','Order,Result\n0042,=1+1\n')]):
            deliver(0,0,f'blocked-note-{j}.zip',files=[(name,text.encode())],
                    deny='attachment '+name,tag='08-blocked-alias' if j==0 else '')
        # Alternate dissimilar and related accounts, including mixed-script names.
        for n in (0,7,10,1,6,2,8,4,9,11,3,5):
            switch(n)
            for kind,suffix in enumerate(('full.zip','full.pdf','brief.pdf')):
                attach=[('Check-report.csv',f'QA-{n+1:02},Status\n{42+n:04},Pass\n'.encode())] if kind==0 else []
                tag='09-attachment' if n==10 and kind==0 else '10-brief' if n==5 and kind==2 else ''
                deliver(n,kind,f'QA-{n+1:02}-{suffix}',files=attach,tag=tag)
        w.close()
        wait()
        w=launch()
        for n in reversed(range(len(PROJECTS))):
            lookup(n)
            assert w.data['owner_project']==PROJECTS[n] and can_verify(w.data)
            assert w.images[0]==fixture(n) and w.images[1]==fixture(n,True)
        assert len(w.store.list())==len(PROJECTS)+2
        assert not failures and not prompts
        w.close()
        wait()
        assert len(reports)==52 and len(denials)==12
        audit=dict(projects=PROJECTS,ids=ids,reports=reports,denials=denials,captures=captures,lang=lang)
        with (out/'results.json').open('x',encoding='utf8') as fp:
            json.dump(audit,fp,ensure_ascii=False,indent=2)
        note('PASS 12 client projects, 2 late additions, 40 deliveries + 12 matching PDF copies, 12 denials, proof navigation and restart',round(time.monotonic()-started,2))
        return 0
    except Exception:
        note(traceback.format_exc())
        if w and w.isVisible():w.grab().save(str(out/'failure.png'))
        return 1
    finally:
        timer.stop()
        sys.excepthook=prev
        log.close()
