"""Long, explicit rehearsal using only new synthetic workspaces and test windows."""
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import time

from engine import *
from panels import Delivery
from workspace import evidence
from acceptance import click, synthetic


def exercise(Studio,out,wait,record):
    w=Studio(out/'volume.sqlite3',False)
    w.resize(1270,750)
    w.show()
    wait(160)
    for duration in (5,45):
        click(w.capture_button)
        cap=w.capture_dialog
        click(cap.demo_button)
        wait(160)
        cap.hotkey_check.setChecked(False)
        cap.history_check.setChecked(True)
        click(cap.start_button)
        assert cap.state=='live',cap.status.text()
        click(cap.demo.add_button)
        start=time.perf_counter()
        while time.perf_counter()-start<duration:
            wait(80)
            assert cap.state=='live',cap.status.text()
            assert cap.ring.span<=30 and cap.ring.size<=128*1024**2 and len(cap.ring.frames)<=31
        click(cap.mark_button)
        assert cap.state=='review'
        record(f'T08 {duration}s: span={cap.ring.span:.2f} frames={len(cap.ring.frames)} bytes={cap.ring.size}')
        assert min(duration-.5,28)<=cap.ring.span<=min(30,duration+1)
        assert cap.grab().save(str(out/f'history-{duration}.png'))
        if duration==5:
            click(cap.save_button)
            assert len(w.images)==1
        else:
            cap.reject()
            assert len(w.images)==1
        assert not cap.timer.isActive() and not cap.registered and not cap.ring.frames
    w.close()
    w=Studio(out/'batch.sqlite3',False)
    w.show()
    wait(160)
    start=time.perf_counter()
    selected=[1,4,5,6,9,12,15,16,20,22,25,30]
    for i in range(1,31):
        d=new_case()
        d.update(project='Offline acceptance',version='1.0',environment='Windows · Qt',
                 title=f'Order ID 0042 / row-{i:03}',category='CSV',steps='Load the local orders.\nRead ID and total.',
                 actual='ID is 42, amount 1,280.50, reference 0/O.',reason='Confirm expected identifier width.',
                 note='\n'.join(f'Line {j:02} 合成订单 0042  1,280.50  0/O' for j in range(1,51)) if i%5==0 else 'QA only.',
                 evidence=[evidence(version='1.0')])
        im=synthetic()
        im.setPixelColor(0,0,QColor(i,22,33))
        ims=[im]
        if i%2==0:
            d['evidence'].append(evidence('control',version='1.0'))
            ims.append(synthetic(fixed=True))
        if i==1:w.store.save(1,d,ims)
        else:assert w.store.insert(d,ims)==i
    w.show_case(1)
    record(f'T09 created 30 records in {time.perf_counter()-start:.3f}s')
    delivery=Delivery(w,True)
    delivery.show()
    wait()
    assert delivery.rows.count()==30
    for j in range(30):
        row=delivery.rows.item(j)
        row.setCheckState(Qt.Checked if row.data(Qt.UserRole) in selected else Qt.Unchecked)
    assert delivery.selected()==selected
    delivery.lang.setCurrentIndex(1)
    assert delivery.grab().save(str(out/'batch-selection.png'))
    times=[]
    heartbeat=QTimer()
    heartbeat.setInterval(16)
    heartbeat.timeout.connect(lambda:times.append(time.perf_counter()))
    heartbeat.start()
    start=time.perf_counter()
    times.append(start)
    click(delivery.make)
    while delivery.stack.currentIndex()!=1:
        wait(15)
        assert time.perf_counter()-start<30,delivery.status.text()
        assert not delivery.thread.error,delivery.thread.error
    elapsed=time.perf_counter()-start
    heartbeat.stop()
    times.append(time.perf_counter())
    peak=max(b-a for a,b in zip(times,times[1:]))
    assert delivery.grab().save(str(out/'batch-preview.png'))
    delivery.choose_destination=lambda *_:str(out/'batch.zip')
    click(delivery.save)
    with ZipFile(out/'batch.zip') as z:
        assert not z.testzip()
        md=z.read('report.md').decode()
        (out/'batch.pdf').write_bytes(z.read('report.pdf'))
        for i in range(1,31):
            included=i in selected
            assert (f'FL-{i:04}' in md)==included
            path=f'FL-{i:04}/evidence-01.png'
            assert (path in z.namelist())==included
            if included:
                assert QImage.fromData(z.read(path)).pixelColor(0,0).red()==i
        assert 'Line 50' in md and '1,280.50' in md and '0/O' in md
    record(f'T09 Qt 30 -> {selected}; {elapsed:.3f}s, {len(delivery.package)} bytes, {len(times)-2} ticks max gap {1000*peak:.1f}ms')
    w.close()
    wait(150)
    w=Studio(out/'pixel.sqlite3',False)
    w.show()
    wait(100)
    a=synthetic().scaled(3840,2160,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
    a.setPixelColor(3839,2159,QColor(2,3,4))
    b=a.copy()
    b.setPixelColor(3839,2159,QColor(26,3,4))
    w.replace(a)
    w.switch(1)
    w.replace(b)
    w.switch(3)
    for threshold,count in [(24,0),(23,1)]:
        w.limit.setValue(threshold)
        for _ in range(700):
            wait(10)
            if not w.board.pending:break
        assert w.board.ratio==(count,8294400),w.board.ratio
    click(w.nextzone)
    assert w.board.zones[0][1].contains(3839,2159)
    assert w.board.focusIndex==0
    assert w.grab().save(str(out/'4k-final-pixel.png'))
    w.close()
    record('T05 actual board 4K final pixel: threshold 24=0, 23=1, denominator=8294400, located')

    continuous(Studio,out,wait,record)


def continuous(Studio,out,wait,record):
    """Run through controls available in the frozen build, in a fresh fixture only."""
    from acceptance import select
    from panels import Retest, Decision
    from copy import deepcopy
    import sqlite3

    target=out/'复测与归属 #2.sqlite3'
    w=Studio(target,False)
    w.resize(1280,720)
    w.show()
    wait(150)
    def submit(cls,invoke,fill):
        errors=[]
        def enter():
            dialog=QApplication.activeModalWidget()
            try:
                assert isinstance(dialog,cls)
                fill(dialog)
                click(dialog.ok)
            except Exception as err:
                errors.append(err)
                if dialog:dialog.reject()
        QTimer.singleShot(80,enter)
        invoke()
        if errors:raise errors[0]
        wait()

    w.fields['project'].setText('Export QA')
    w.fields['version'].setText('1.0')
    w.fields['environment'].setText('Windows x64 / fixture')
    for n in range(1,21):
        if n>1:
            click(w.next_case)
            assert not w.images and not any(w.data[k] for k in ('steps','title','reviewer','actual','history'))
            assert w.data['project']=='Export QA'
        w.fields['title'].setPlainText(f'Export preview loses zeros in row {n:02}')
        w.fields['steps'].setPlainText(f'Open sheet {n:02} and select order 0042.\nPreview the CSV.')
        w.fields['actual'].setPlainText('Preview displays 42 instead of 0042.')
        if n!=20:select(w.fields['status'],'Recorded')
        im=synthetic()
        im.setPixelColor(0,0,QColor(n,11,12))
        w.replace(im)
        assert w.save() and w.current==n
    w.open_case(1)
    def judgment(d):
        select(d.source,'requirement')
        d.basis.setPlainText('CSV-7: Four-place order IDs preserve leading zeros in preview.')
        d.expected.setPlainText('0042')
        select(d.verdict,'defect')
        d.reviewer.setText('Export QA (synthetic)')
    submit(Decision,w.decide,judgment)
    initial={k:w.data[k] for k in ('steps','decision','reviewer','decided_at','basis','version','actual','expected')}
    assert initial['decision']=='defect'
    w.capture()
    cap=w.capture_dialog
    cap.hotkey_check.setChecked(False)
    step='Enable Preserve ID, introduced in 1.2.'
    assert cap.on_accept([(synthetic(),[],'LOCAL-DISCARD', '2026-12-21T12:10:00','Synthetic'),
                          (synthetic(fixed=True),[],step, '2026-12-21T12:11:00','Synthetic')])
    cap.accept()
    assert w.data['steps']==initial['steps']
    def finish(d):
        d.material.setCurrentIndex(2)
        assert d.steps.toPlainText()==initial['steps']+'\n'+step
        d.version.setText('1.2')
        d.result.setPlainText('0042')
        d.reviewer.setText('Retest QA (synthetic)')
        select(d.conclusion,'fixed')
        d.area.ensureWidgetVisible(d.material)
        wait(60)
        assert d.grab().save(str(out/'selected-frame.png'))
    submit(Retest,w.retest,finish)
    assert w.data['status']=='Verified'
    assert all(w.data[k]==v for k,v in initial.items())
    assert w.fields['project'].isReadOnly()
    assert w.grab().save(str(out/'verified-history.png'))
    assert w.close()
    w=Studio(target,False)
    w.show()
    w.open_case(1)
    assert all(w.data[k]==v for k,v in initial.items())
    assert w.data['status']=='Verified' and w.data['evidence'][-1]['steps'].endswith(step)
    assert len(w.store.list())==20
    d=Delivery(w,True)
    d.show()
    wait()
    assert d.selected()==[1]
    click(d.all_button)
    assert d.selected()==list(range(1,20))
    d.include_drafts.setChecked(True)
    click(d.all_button)
    assert d.selected()==list(range(1,21))
    assert ('草稿' in d.status.text() or 'draft' in d.status.text().lower()) and '20' in d.quantity.text()
    assert '1 / 1' in d.status.text()
    assert d.grab().save(str(out/'draft-alert.png'))
    click(d.make)
    for _ in range(600):
        wait(25)
        if d.stack.currentIndex()==1 or d.make.isEnabled():break
    assert d.stack.currentIndex()==1,d.status.text()
    d.choose_destination=lambda *_:str(out/'continuous.zip')
    click(d.save)
    with ZipFile(out/'continuous.zip') as z:
        assert z.testzip() is None
        md=z.read('report.md').decode()
        assert 'LOCAL-DISCARD' not in md and 'Preserve ID' in md and 'Verified' in md
        assert md.count('Please confirm the applicable rule')==1 and '功能' not in md
        assert len([v for v in z.namelist() if '/evidence-' in v])==21
        for i in range(1,21):
            assert QImage.fromData(z.read(f'FL-{i:04}/evidence-01.png')).pixelColor(0,0).red()==i
        (out/'continuous.pdf').write_bytes(z.read('report.pdf'))
    brief=Delivery(w,False)
    brief.show()
    brief.format.setCurrentIndex(2)
    click(brief.all_button)
    assert brief.selected()==list(range(1,20))
    click(brief.make)
    for _ in range(600):
        wait(25)
        if brief.stack.currentIndex()==1 or brief.make.isEnabled():break
    assert brief.stack.currentIndex()==1,brief.status.text()
    assert brief.first_page==1 and len(brief.thread.pages)<len(d.thread.pages)
    body=brief.archive.read('report.md').decode()
    assert 'FL-0020' not in body and 'LOCAL-DISCARD' not in body and '.png' not in body
    assert all(f'FL-{i:04}' in body for i in range(1,20))
    assert brief.grab().save(str(out/'brief-preview.png'))
    brief.choose_destination=lambda *_:str(out/'management.pdf')
    click(brief.save)
    assert (out/'management.pdf').read_bytes()==brief.archive.read('report.pdf')
    record(f'Brief preview saved without attachments for 19 selected issues in {len(brief.thread.pages)} pages')
    w.fields['steps'].appendPlainText('Changed initial condition')
    assert w.save() and w.data['status']=='Pending'
    status=w.fields['status']
    assert not status.model().item(status.findData('Verified')).isEnabled()
    assert w.close()
    with sqlite3.connect(target) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()==('ok',)
        assert db.execute('PRAGMA user_version').fetchone()==(5,)
    db.close()
    record('RC4 PASS 20 sequential cases, partial frame, initial signatures, draft gate, 21 images, verified invalidation, v5')
