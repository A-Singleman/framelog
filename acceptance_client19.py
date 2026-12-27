"""Frozen Windows acceptance with isolated fixture, file picker and copy receiver."""
from pathlib import Path
import sys,traceback
from unittest.mock import patch
from zipfile import ZipFile
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtTest import QTest
from acceptance_scope16 import issue,order,add,pictures
from engine import VERSION
from i18n import _select
from projects18 import Project,put,profile
from clients19 import ident,linked,rename
from panels import Delivery
from preflight18 import Checks
from dispatch14 import Presentation
from message15 import MessageDialog

def run(app,Studio,dest,lang):
    dest.mkdir(parents=True)
    file=(dest/'acceptance.log').open('x',encoding='utf8')
    def log(*args):print(*args,file=file,flush=True)
    log(VERSION,'Frozen',getattr(sys,'frozen',False),lang,app.platformName())
    _select(lang)
    app.setQuitOnLastWindowClosed(False)
    errors=[]
    tick=QTimer()
    def watch():
        m=app.activeModalWidget()
        if isinstance(m,QMessageBox):
            errors.append(m.text());m.reject()
    tick.timeout.connect(watch);tick.start(70)
    def grab(b,n):
        QTest.qWait(40)
        assert b.grab().save(str(dest/(n+'.png')))
    def open_project(i,name,tag,cid=None):
        w.show_case(i)
        v=Project(w);v.show()
        v.tabs.setCurrentIndex(1)
        if cid:
            v.picker.setCurrentIndex(v.picker.findData(cid))
            assert v.inputs['client'].text()==name
        else:v.inputs['client'].setText(name)
        v.inputs['order_ref'].setText(tag)
        v.keep.click()
        assert profile(w.store.db,v.owner)['order_ref']==tag
        grab(v,'project-'+tag)
        v.close()
        return ident(w.store.db,v.owner)
    def preview(title,language,save=True):
        w.show_case(3)
        dlg=Delivery(w,True);dlg.show()
        dlg.retests18.click()
        assert set(dlg.selected())=={3,4}
        dlg.lang.setCurrentIndex(int(language=='zh'))
        dlg.format.setCurrentIndex(3)
        dlg.presentation=Presentation(dlg.project,client='Lunar Coast')
        dlg.scope.setText('Selected rows in the desktop export')
        def click():
            panel=app.activeModalWidget()
            if isinstance(panel,Checks):
                grab(panel,'ready-'+title)
                if panel.preview.isVisible():panel.preview.click()
                else:errors.append('blocked checks');panel.reject()
        QTimer.singleShot(80,click)
        dlg.check18.click()
        assert dlg.thread and dlg.thread.wait(45000),errors
        QTest.qWait(100)
        assert dlg.stack.currentIndex()==1,dlg.failed
        grab(dlg,'preview-'+title)
        if not save:return dlg
        for ext,button in [('csv',dlg.csv18),('pdf',dlg.pdf_copy),('zip',dlg.save)]:
            target=dest/(title+'.'+ext)
            with patch.object(dlg,'choose_destination',return_value=str(target)):button.click()
            assert target.exists(),errors
        with ZipFile(dest/(title+'.zip')) as z:
            assert z.testzip()==None and len(z.namelist())==11,z.namelist()
            assert z.read('Issues.csv')==(dest/(title+'.csv')).read_bytes()
            assert z.read('report.pdf')==(dest/(title+'.pdf')).read_bytes()
            assert all(n in z.namelist() for n in ('Executive.pdf','report.md'))
            text=z.read('report.md').decode()
            for v in ['Lunar Coast','FL-0003','FL-0004']:assert v in text
            for v in ['Marble Desk','FL-0005','A-11','PrivateMaple']:assert v not in text
        for length in (0,1):
            sink=[]
            msg=MessageDialog(w,w.last_delivery,sink.append)
            msg.show();msg.length19.setCurrentIndex(length)
            msg.send.click()
            assert len(sink)==1 and 'FL-0003' in sink[0],msg.status.text()
            (dest/(title+str(length)+'.txt')).write_text(sink[0],'utf8')
        class Sink:
            def setText(self,text):received.append(text)
        received=[]
        with patch.object(QApplication,'clipboard',return_value=Sink()):
            w.copy_md(True);w.copy_md(False)
        assert len(received)==2 and all('FL-0003' in t and 'Marble Desk' not in t for t in received),errors
        log('PASS',title,language,'11 entries, PDF and CSV bytes, executive, Markdown, two messages, both summaries')
    try:
        path=dest/'clients.sqlite3'
        w=Studio(path,False);w.show()
        for j in range(4):
            d=order()
            if j in (1,2):add(d,'compact','fixed' if j==2 else 'persists')
            if j==3:d=issue('Marble Desk')
            assert w.store.insert(d,pictures(d))==2+j
        baseline=w.store.list()
        preview('before',lang)
        main=open_project(5,'Lunar Coast','A-11')
        preview('after',lang)
        assert main and open_project(2,'Lunar Coast','A-10',main)==main
        put(w.store,'Marble Desk',dict(client='Lunar Coast',order_ref='A-11',notes='PrivateMaple'),client_id=main)
        assert w.store.list()==baseline
        assert w.close()
        w=Studio(path,False);w.show()
        assert linked(w.store.db,main)==['Depot QA','Marble Desk']
        preview('linked-en','en')
        preview('linked-zh','zh')
        previous=w.last_delivery
        d=preview('before-rename',lang,False)
        rename(w.store,main,'Lunar Coast','Coastal Studio')
        for button in [d.pdf_copy,d.csv18,d.save]:
            with patch.object(d,'choose_destination',return_value=str(dest/'prohibited')),patch('panels.warning') as warn:
                button.click()
                assert warn.called
        assert not list(dest.glob('prohibited*'))
        d.close()
        sink=[]
        try:previous.copy(w,'Draft',sink.append)
        except ValueError:pass
        else:raise AssertionError('stale message')
        assert sink==[] and w.store.list()==baseline
        assert w.close() and not errors,errors
        log('PASS second order, explicit link, reopen, client rename, stale PDF/ZIP/CSV and copy blocked, unchanged issues')
        return 0
    except Exception:
        traceback.print_exc(file=file)
        return 1
    finally:
        tick.stop();file.close()
