"""Local RC18 order rehearsal. Explicit test folders with supplied fixtures only."""
from pathlib import Path
import json,sys,traceback,hashlib
from unittest.mock import patch
from zipfile import ZipFile
from PySide6.QtCore import QTimer,Qt
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from engine import VERSION,new_case
from workspace import evidence,approve_owner,pending_reviews,validate_delivery
from android_meta import pixel_hash,environment
from panels import Retest,Review,Delivery
from projects18 import Project,profile,put,history
from dispatch14 import Presentation
from message15 import MessageDialog
from i18n import _select

def run(app,Studio,dest,lang):
    dest.mkdir(exist_ok=False)
    log=(dest/'acceptance.log').open('x',encoding='utf8')
    def say(*args):print(*args,file=log,flush=True)
    say(VERSION,'Frozen',getattr(sys,'frozen',False),lang,app.platformName())
    _select(lang)
    app.setQuitOnLastWindowClosed(False)
    def draw(w,name):
        QTest.qWait(40)
        assert w.grab().save(str(out/(name+'.png')))
    errors=[]
    def trouble(*args):
        traceback.print_exception(*args,file=log)
        errors.append(str(args[1]))
        current=app.activeModalWidget()
        if current:current.reject()
    previous=sys.excepthook
    sys.excepthook=trouble
    def guard():
        box=app.activeModalWidget()
        if isinstance(box,QMessageBox):
            say('unexpected',box.text())
            errors.append(box.text())
            box.reject()
    timer=QTimer()
    timer.timeout.connect(guard)
    timer.start(100)
    def modal(function,cls,fill):
        called=[]
        def execute():
            box=app.activeModalWidget()
            assert isinstance(box,cls),box
            fill(box)
            assert not box.isVisible(),cls
            called.append(True)
        QTimer.singleShot(55,execute)
        function()
        assert called and not errors,errors
    def select(widget,value):
        n=widget.findData(value)
        assert n>=0,value
        widget.setCurrentIndex(n)
    def shot(d,item,retest=False):
        name=item['after' if retest else 'before']
        assert name==Path(name).name and name.endswith('.png')
        image=QImage(str(src/name))
        assert not image.isNull()
        width,height=image.width(),image.height()
        x,y,b,h=item['after_box' if retest else 'box']
        assert 0<=x<x+b<=width and 0<=y<y+h<=height,(x,y,b,h,width,height)
        marks=[['box',x/width,y/height,(x+b)/width,(y+h)/height]]
        build=order['target' if retest else 'initial']
        taken=item['retested' if retest else 'taken']
        e=evidence('capture' if retest else 'initial',version=build,time=taken,marks=marks,
                   environment=order['environment'],pending=retest)
        if 'meta' in item:
            meta=dict(item['after_meta' if retest else 'meta'])
            assert pixel_hash(image)==meta['digest']
            uid=d['evidence'][0]['uid'] if retest else e['uid']
            seed=meta.pop('device_seed')
            env=meta.pop('environment')
            assert env==environment(meta) and build==meta['version_name']+' ('+str(meta['build'])+')'
            meta.update(device=hashlib.sha256((uid+seed).encode()).hexdigest(),issue=i,
                        version=build,primary=uid,taken=taken)
            e.update(android=meta,captured_at=taken,source='Android ADB',environment=env)
            marks.insert(0,['mask',0.,0.,1.,30/height])
        say(name,'original',width,height,pixel_hash(image))
        return image,e
    try:
        root=dest.parent/'inputs18'
        names=[s for s in ['QA-032','QA-033','QA-034'] if (root/s/'order.json').is_file()]
        assert names
        for name in names:
            src=root/name
            order=json.loads((src/'order.json').read_text('utf8'))
            assert order['id']==name
            out=dest/name
            out.mkdir()
            path=out/'trial.sqlite3'
            w=Studio(path,False)
            w.resize(1440,905)
            w.show()
            project=order['project']
            ids=[]
            for i,it in enumerate(order['issues'],2):
                d=new_case()
                im,e=shot(d,it)
                d.update(project=project,environment=e['environment'],title=it['title'],
                         version=order['initial'],steps=it['steps'],basis_type='requirement',
                         basis=it['reference'],expected=it['expected'],actual=it['actual'],
                         impact=it['impact'],action=it['advice'],category=it['category'],severity=it['severity'],
                         status='Recorded',evidence=[e],review_required=True)
                approve_owner(d,'explicit')
                assert w.store.insert(d,[im])==i
                ids.append(i)
                w.open_case(i)
                w.decide_button.click()
                p=w.assessment
                if it['layout']:select(p.layout_choice,it['layout'])
                select(p.verdict,'defect')
                assert not p.reviewer.text()
                p.reviewer.setText('QA Review')
                p.reason.setPlainText('The observed behavior does not meet '+it['reference'].split()[0]+'.')
                if i==2:draw(w,'01-initial')
                p.ok.click()
                assert w.store.current(i)['decision']=='defect'
            put(w.store,project,dict(order_ref=name,scope=order['scope'],version=order['target'],
                platform='Android' if name=='QA-033' else 'Web',language='en',environment=order['environment']))
            for i,it in enumerate(order['issues'],2):
                d,ims=w.store.load(i)
                im,e=shot(d,it,True)
                mobile='android' in e
                if mobile:
                    d['evidence'].append(e)
                    w.store.save(i,d,ims+[im])
                w.open_case(i)
                def fill(b):
                    if mobile:assert b.index==1
                    else:
                        b.attach(im)
                        b.version.setText(order['target'])
                        b.env.setText(d['environment'])
                    if it['layout']:select(b.layout_choice,it['layout'])
                    b.result.setPlainText(it['observed'])
                    b.steps.setPlainText(it['steps'])
                    select(b.conclusion,it['conclusion'])
                    assert not b.reviewer.text()
                    b.reviewer.setText('QA Review')
                    if i==2:draw(b,'02-retest')
                    b.ok.click()
                modal(lambda:w.retest(1 if mobile else None),Retest,fill)
                x=w.store.current(i)
                assert x['status']==('Verified' if it['conclusion']=='fixed' else 'Reopened'),(i,x['status'])
                x['evidence'][-1]['marks']=e['marks']
                w.store.save(i,x)
                w.show_case(i)
                def inspect(box):
                    assert len(box.entries)==2
                    for j in (0,1):
                        box.selector.setCurrentIndex(j)
                        QTest.qWait(18)
                        if i==2 and j==0:draw(box,'03-privacy')
                        box.confirm.click()
                modal(w.review,Review,inspect)
                d,ims=w.store.load(i)
                assert not pending_reviews(d)
                validate_delivery(d,ims)
                assert pixel_hash(ims[1])==pixel_hash(im)
                say('PASS',i,d['status'],it['title'])
            assert w.close()
            w=Studio(path,False)
            w.resize(1440,905)
            w.show()
            w.open_case(2)
            draw(w,'04-board')
            overview=Project(w)
            overview.show()
            draw(overview,'05-project')
            overview.close()
            dlg=Delivery(w,True)
            dlg.show()
            dlg.all_button.click()
            assert set(dlg.selected())==set(ids) and dlg.scope.text()==order['scope']
            dlg.format.setCurrentIndex(3)
            dlg.presentation=Presentation(project,author='QA Review',report_id=name,credit=False,footer='Offline evaluation')
            def see(b):
                draw(b,'06-checks')
                b.reject()
            from preflight18 import Checks
            modal(dlg.check18.click,Checks,see)
            dlg.make.click()
            assert dlg.thread.wait(60000)
            QTest.qWait(130)
            assert dlg.stack.currentIndex()==1,dlg.status.text()
            draw(dlg,'07-preview')
            for filename,button in [('Issues.csv',dlg.csv18),('report.pdf',dlg.pdf_copy),('Package.zip',dlg.save)]:
                with patch.object(dlg,'choose_destination',return_value=str(out/filename)):button.click()
                assert (out/filename).is_file(),filename
            with ZipFile(out/'Package.zip') as pkg:
                for f in ['Issues.csv','report.pdf']:assert pkg.read(f)==(out/f).read_bytes(),f
                for f in ['Executive.pdf','report.md']:(out/f).write_bytes(pkg.read(f))
            draw(w,'08-exported')
            sink=[]
            msg=MessageDialog(w,w.last_delivery,sink.append)
            msg.show()
            draw(msg,'08-delivery')
            msg.send.click()
            assert len(sink)==1,msg.status.text()
            for i,it in enumerate(order['issues'],2):
                if it['conclusion']!='fixed':assert f'FL-{i:04}' in sink[0]
            (out/'Delivery.txt').write_text(sink[0],'utf8')
            assert len(history(w.store.db,project))==3
            assert w.close() and not errors,errors
            say('PASS',name,len(ids),'initial, retest, privacy, restart, 3 files, copy')
        return 0
    except Exception:
        traceback.print_exc(file=log)
        return 1
    finally:
        timer.stop()
        sys.excepthook=previous
        log.close()
