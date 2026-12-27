"""Opt-in acceptance task. Known JF-027 fixtures only. No Windows clipboard."""
from hashlib import sha256
import json
import sys
import time
import traceback

from PySide6.QtCore import Qt,QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication,QMessageBox,QPlainTextEdit,QDialog,QLabel,QVBoxLayout
from acceptance import click
from i18n import init_language,_select
from identity12 import load_aliases,save_aliases
from panels import Delivery
from engine import VERSION

DIGEST={'en':'6b8946aa2f9aed7aa312e4addc0d5eb480a5c561ab31282d25fad06f06caeed5',
        'zh':'ab0af1638422714710e43218246024bcd4fcc00162c19a48508f2813dcd7a641'}
CLEAN='Windows x64 / Check order history.'
CASES=[('clean',CLEAN),('customer','Compare with Slate Logistics.'),
       ('alias','Follow up with HarborFox.'),('email','Test operator: qa@example.invalid'),
       ('path','Reference C:'+chr(92)+chr(92).join(['Users','Demo','Notes.txt'])),
       ('corrected',CLEAN)]

class LocalBuffer:
    """A recording double. Unexpected clipboard reads/clear calls fail the trial."""
    def __init__(self):
        self.writes=[]
        self.visits=0
        self.value='Existing isolated ticket draft'
    def clipboard(self):
        self.visits+=1
        return self
    def setText(self,value):
        self.writes.append(value)
        self.value=value

def run(app,Studio,out,lang):
    if not __debug__ or out.exists() or lang not in DIGEST:return 2
    src=out.parent/'inputs13'/(lang+'.sqlite3')
    if not src.is_file() or src.stat().st_size>2_000_000:return 2
    raw=src.read_bytes()
    if sha256(raw).hexdigest()!=DIGEST[lang]:return 2
    out.mkdir(parents=True)
    path=out/'cases.sqlite3'
    with path.open('xb') as f:f.write(raw)
    zh=lang=='zh'
    log=(out/'acceptance.log').open('x',encoding='utf8')
    def note(*parts):print(*parts,file=log,flush=True)
    app.setQuitOnLastWindowClosed(False)
    init_language(out)
    _select(lang)
    sink=LocalBuffer()
    frames=[]
    alerts=[]
    cases=[]
    failures=[]
    results=[]
    w=None
    def trap(*args):
        failures.append(''.join(traceback.format_exception(*args)))
        note(failures[-1])
        box=app.activeModalWidget()
        if box:box.reject()
    def wait(ms=20):
        until=time.monotonic()+ms/1000
        while time.monotonic()<until:
            app.processEvents()
            time.sleep(.005)
        if failures:raise RuntimeError(failures[-1])
    def snap(widget,label):
        assert widget.isVisible()
        assert widget.grab().save(str(out/(label+'.png')))
        frames.append(label)
        note('FRAME',label)
    def dismiss():
        box=app.activeModalWidget()
        if isinstance(box,QMessageBox):
            alerts.append(box.text())
            if len(alerts)==2:snap(box,'04-warning')
            box.accept()
    def launch():
        win=Studio(path,False)
        win.resize(1300,850)
        win.show()
        win.open_case(2)
        wait(70)
        assert win.current==2 and win.data['owner_project']=='Juniper Freight'
        assert win.store.current(5)['project']=='Slate Logistics'
        return win
    def ticket(text):
        # Demonstrate the actual buffer value in a local plain-text ticket form.
        draft=QDialog(w)
        draft.setWindowTitle('模拟工单' if zh else 'Simulated ticket')
        layout=QVBoxLayout(draft)
        layout.addWidget(QLabel('模拟工单   /   英文描述   ·   仅本机' if zh else 'Simulated ticket   /   Description   ·   Local only'))
        edit=QPlainTextEdit()
        edit.setPlainText(text)
        edit.setReadOnly(True)
        layout.addWidget(edit)
        draft.resize(910,670)
        draft.show()
        wait(40)
        assert edit.toPlainText()==text
        snap(draft,'03-ticket')
        draft.close()
        draft.deleteLater()
        wait()
    def deliver(case,kind,allowed):
        dialog=Delivery(w,True)
        dialog.resize(1120,760)
        dialog.show()
        wait()
        try:
            assert dialog.selected()==[2] and dialog.project=='Juniper Freight'
            dialog.lang.setCurrentIndex(int(zh))
            dialog.format.setCurrentIndex(kind)
            assert dialog.make.isEnabled()
            click(dialog.make)
            end=time.monotonic()+30
            while dialog.busy and time.monotonic()<end:wait(12)
            assert not dialog.busy
            if not allowed:
                assert dialog.failed and not dialog.thread.result and dialog.stack.currentIndex()==0
                if case=='alias' and kind==0:snap(dialog,'05-blocked-zip')
                return dialog.failed
            assert not dialog.failed and dialog.stack.currentIndex()==1,dialog.status.text()
            archive=dialog.archive
            assert archive.testzip() is None
            md=archive.read('report.md').decode()
            for token in ['Juniper Freight','FL-0002','1.4.2','已验证' if zh else 'Verified']:
                assert token in md,token
            assert all(x not in md for x in ('FL-0005','Slate Logistics','HarborFox','@example.invalid'))
            if kind!=2:
                assert all(f'FL-0002/evidence-{n:02}.png' in archive.namelist() for n in range(1,7))
            else:assert len(archive.namelist())==2
            data=archive.read('report.pdf') if kind else dialog.package
            name=case+('-evidence.zip','-full.pdf','-brief.pdf')[kind]
            dest=out/name
            assert not dest.exists()
            if case=='corrected':snap(dialog,['07-evidence','08-full','09-brief'][kind])
            dialog.choose_destination=lambda *_:str(dest)
            click(dialog.save)
            wait()
            assert dest.read_bytes()==data
            results.append(dict(name=name,sha256=sha256(data).hexdigest(),pages=len(dialog.thread.pages)))
            return ''
        finally:
            dialog.close()
            dialog.deleteLater()
            wait(10)
    previous=sys.excepthook
    timer=QTimer()
    saved=[(cls,cls.__dict__.get('clipboard')) for cls in (QApplication,QGuiApplication)]
    try:
        sys.excepthook=trap
        for cls,_ in saved:cls.clipboard=staticmethod(sink.clipboard)
        assert all(cls.clipboard()==sink for cls,_ in saved)
        sink.visits=0
        timer.timeout.connect(dismiss)
        timer.start(70)
        note(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
        w=launch()
        save_aliases(w.store,'Slate Logistics',['HarborFox'])
        w.close()
        wait()
        w=launch()
        assert load_aliases(w.store)['Slate Logistics']==['HarborFox']
        original=w.store.current(2)
        assert original['status']=='Verified' and len(original['evidence'])==6
        w.jump(0)
        snap(w,'01-initial')
        click(w.proof_button)
        wait()
        assert w.timeline.currentIndex()==5 and tuple(w.proof_indexes)==(5,4)
        for case,body in CASES:
            allowed=body==CLEAN
            field=w.fields['note']
            field.setPlainText(body)
            w.scroll.ensureWidgetVisible(field)
            wait()
            before=(sink.value,sink.visits,len(sink.writes),len(alerts))
            assert w.copy_button.isVisible()
            click(w.copy_button)
            wait()
            record=w.store.current(2)
            assert record['note']==body
            for key in ('project','owner_project','status','reviewer','decided_at','evidence','target_uid'):
                assert record[key]==original[key],key
            message=w.statusText.text()
            if allowed:
                assert len(alerts)==before[3] and len(sink.writes)==before[2]+1 and sink.visits==before[1]+1
                assert ('已复制' if zh else 'copied') in message.lower(),message
                assert all(s in sink.value for s in ('FL-0002',CLEAN,'Status  /  Verified','Target build  /  1.4.2',
                    'Initial version  /  1.4.0','Juniper Freight','E01','E02','E03','E04','E05','E06'))
                assert not any(s in sink.value for s in ('Slate Logistics','HarborFox','@example.invalid','FL-0005'))
                (out/(case+'-ticket.txt')).write_bytes(sink.value.encode())
                if case=='clean':
                    snap(w,'02-copied')
                    ticket(sink.value)
                else:
                    assert sink.value==sink.writes[0]
                    snap(w,'06-corrected')
                warning=''
            else:
                assert (sink.value,sink.visits,len(sink.writes))==before[:3],case
                assert len(alerts)==before[3]+1,case
                assert '已复制' not in message and 'summary copied' not in message.lower(),message
                warning=alerts[-1]
            previews=[deliver(case,kind,allowed) for kind in range(3)]
            if not allowed:
                for msg in [warning,*previews]:
                    assert 'FL-0002' in msg and ('备注' if zh else 'Notes') in msg,msg
                    assert not any(v in msg for v in ('Slate Logistics','HarborFox','@example.invalid','Notes.txt')),msg
            assert len(alerts)==before[3]+int(not allowed)
            note('PASS',case,'single click' if allowed else 'no buffer access',warning,previews)
            cases.append(dict(case=case,allowed=allowed,warning=warning,previews=previews,
                              digest=sha256(sink.value.encode()).hexdigest(),writes=len(sink.writes)))
        w.close()
        wait()
        assert not failures and len(results)==6 and len(alerts)==4 and len(frames)==9
        assert src.read_bytes()==raw
        with (out/'audit.json').open('x',encoding='utf8') as f:
            json.dump(dict(lang=lang,cases=cases,frames=frames,reports=results,original=DIGEST[lang]),f,ensure_ascii=False,indent=2)
        note('PASS ticket, 4 blocked copies, 12 blocked file previews, 2 one-click copies, 6 saved files, unchanged signatures')
        return 0
    except Exception:
        note(traceback.format_exc())
        if w and w.isVisible():w.grab().save(str(out/'failure.png'))
        return 1
    finally:
        timer.stop()
        for cls,old in reversed(saved):
            if old is None:delattr(cls,'clipboard')
            else:cls.clipboard=old
        sys.excepthook=previous
        log.close()
