"""Opt-in RC5 acceptance, only fresh workspaces, synthetic images and our own windows."""
import sqlite3
import sys
import time
import traceback
from zipfile import ZipFile

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QMessageBox

from acceptance import click, draw, synthetic
from acceptance_rc4 import fixture
from i18n import language
from panels import Delivery, Review
from workspace import pending_reviews


def verify_redactions(Studio, out, wait, record):
    root = out/'privacy'
    root.mkdir()
    lang = language()
    path = root/'cases.sqlite3'
    app = QApplication.instance()
    log = (root/'checks.log').open('x',encoding='utf8')

    def event(*message):
        text = ' '.join(map(str,message))
        print(text,file=log,flush=True)
        record('RC5 privacy '+text)

    def snapshot(w,name):
        db = sqlite3.connect(str(root/(name+'.sqlite3')))
        try:
            w.store.db.backup(db)
        finally:
            db.close()

    def window():
        w = Studio(path,False)
        w.resize(1280,720)
        w.show()
        wait(50)
        return w

    def close(w):
        assert w.close()
        w.deleteLater()
        wait(20)

    def shot(widget,name):
        assert widget.grab().save(str(root/(name+'.png')))

    def modal(trigger,kind,action):
        # Act on our own modal only. Do not press keys on a global window.
        failures=[]
        seen=[]
        def respond():
            obj=app.activeModalWidget()
            try:
                assert isinstance(obj,kind),repr(type(obj))
                seen.append(True)
                action(obj)
            except Exception:
                failures.append(traceback.format_exc())
                if obj and isinstance(obj,kind):obj.reject()
        QTimer.singleShot(0 if kind==QMessageBox else 55,respond)
        trigger()
        assert seen and not failures,failures
        wait(20)

    def pink():
        image=QImage(640,360,QImage.Format_RGB32)
        image.fill(QColor('#db4093'))
        return image

    def draw_mask(w):
        click(w.tools['mask'])
        draw(w.board,(.3,.3,.7,.7))
        wait(850)
        assert not w.dirty and any(m[0]=='mask' for m in w.board.marks)

    def delivery(w,bulk):
        d=Delivery(w,bulk)
        d.resize(960,645)
        d.show()
        wait(30)
        assert d.selected()==[w.current] and list(d.meta)==[clean,owner]
        if bulk:
            assert w.current==clean
            # The unmarked single issue can proceed without an extra step.
            assert not d.review_bar.isVisible() and d.make.isEnabled()
            d.include_drafts.setChecked(True)
            click(d.all_button)
            assert d.selected()==[clean,owner]
        else:
            assert w.current==owner
        d.lang.setCurrentIndex(int(lang=='zh'))
        return d

    def blocked(d,stage,labels):
        assert d.review_bar.isVisible() and not d.make.isEnabled()
        assert d.review_picker.count()==len(labels)
        for n,name in enumerate(labels):
            text=d.review_picker.itemText(n)
            assert 'FL-0004' in text and name in text
        for index in (0,1,2):
            d.format.setCurrentIndex(index)
            assert not d.make.isEnabled()
            d.prepare()
            assert d.thread is None and d.dest is None and d.stack.currentIndex()==0
        d.format.setCurrentIndex(0)
        assert not d.save.isVisible()
        d.write()
        assert d.dest is None
        event(stage,'blocked before consent',d.selected(),labels,'ZIP, full PDF, brief')

    def preview(d,kind):
        d.format.setCurrentIndex(kind)
        click(d.make)
        deadline=time.monotonic()+25
        while d.stack.currentIndex()!=1:
            wait(20)
            assert not d.failed and time.monotonic()<deadline,d.status.text()

    def save(d,kind,name):
        preview(d,kind)
        dest=root/name
        assert not dest.exists()
        d.choose_destination=lambda *_:str(dest)
        click(d.save)
        assert dest.exists()
        if kind:
            assert dest.read_bytes()==d.archive.read('report.pdf')
            if kind==2:assert sorted(d.archive.namelist())==['report.md','report.pdf']
        else:
            with ZipFile(dest) as z:
                assert z.testzip() is None
                assert f'FL-{owner:04}/evidence-01.png' in z.namelist()
                assert not any('FL-0003' in name for name in z.namelist())
        d.deleteLater()
        wait(20)

    def run_stage(w,stage):
        w.open_case(clean)
        close(w)
        w=window()
        w.open_case(clean)
        row=w.store.current(owner)
        labels=['E01','E02'] if stage=='derived' else ['E01']
        assert row['review_required']
        assert [name for uid,name in pending_reviews(row)]==labels
        assert not any(e['reviewed'] for e in row['evidence'])
        assert bool(row['evidence'][0]['marks'])==(stage in ('masked','derived'))
        snapshot(w,stage+'-blocked')
        d=delivery(w,True)
        blocked(d,stage,labels)
        shot(d,stage+'-gate')
        d.close()
        d.deleteLater()
        w.open_case(owner)
        single=delivery(w,False)
        blocked(single,stage,labels)
        single.close()
        single.deleteLater()
        w.open_case(clean)
        d=delivery(w,True)
        assert not d.make.isEnabled()
        modal(lambda:click(d.open_review),Review,lambda dialog:dialog.reject())
        assert not d.make.isEnabled() and pending_reviews(w.store.current(owner))
        if len(labels)>1:d.review_picker.setCurrentIndex(1)
        def inspect(dialog):
            assert not any(e.get('pending') for e in dialog.entries)
            assert dialog.selector.currentIndex()==len(labels)-1
            assert 'FL-0004' in dialog.context.value
            shot(dialog,stage+'-review')
            for _ in labels:
                click(dialog.confirm)
            assert not dialog.isVisible()
        modal(lambda:click(d.open_review),Review,inspect)
        assert d.make.isEnabled() and not d.review_bar.isVisible()
        assert d.selected()==[clean,owner] and w.current==clean
        assert not pending_reviews(w.store.current(owner))
        snapshot(w,stage+'-reviewed')
        save(d,0,stage+'.zip')
        save(delivery(w,True),2,stage+'-brief.pdf')
        w.open_case(owner)
        save(delivery(w,False),1,stage+'-single.pdf')
        event(stage,'approved after explicit review',labels,'saved ZIP / full PDF / brief')
        return w

    event(lang,app.platformName(),'frozen',getattr(sys,'frozen',False))
    w=window()
    clean=w.store.insert(fixture(1),[synthetic()])
    foreign=fixture(2)
    foreign.update(project='NORTH Labs',title='PRIVATE-LABS')
    assert w.store.insert(foreign,[synthetic()])==3
    target=fixture()
    target['title']='SYNTHETIC MASK CHECK'
    owner=w.store.insert(target,[pink()])
    assert (clean,owner)==(2,4)
    w.open_case(owner)
    wait(55)
    draw_mask(w)
    w=run_stage(w,'masked')

    # Keep an already rendered batch open. A mark change made after rendering
    # must revoke this preview even if the original anchor issue was unaffected.
    w.open_case(clean)
    stale=delivery(w,True)
    preview(stale,0)
    w.open_case(owner)
    click(w.tools['mask'])
    draw(w.board,(.1,.1,.2,.2))
    wait(60)
    modal(lambda:click(w.clearbtn),QMessageBox,lambda dialog:click(dialog.button(QMessageBox.Yes)))
    wait(850)
    assert not w.dirty and not w.board.marks
    w.open_case(clean)
    stale_path=root/'blocked-old-preview.zip'
    stale.choose_destination=lambda *_:str(stale_path)
    def dismiss(dialog):
        assert dialog.icon()==QMessageBox.Warning
        shot(dialog,'stale-preview')
        click(dialog.button(QMessageBox.Ok))
    modal(lambda:click(stale.save),QMessageBox,dismiss)
    assert not stale_path.exists() and stale.dest is None
    stale.close()
    stale.deleteLater()
    event('old preview blocked after clearing masks')
    w=run_stage(w,'cleared')

    draw_mask(w)
    click(w.undo)
    wait(850)
    assert not w.dirty and not w.board.marks
    w=run_stage(w,'undo')

    # Keep the same issue and original. Detail views and a difference image
    # must use the redacted pixels as well as the two full-size attachments.
    for j in (0,1):
        if j:
            w.add_control()
            w.replace(pink())
        w.jump(j)
        wait(45)
        draw_mask(w)
        click(w.tools['box'])
        draw(w.board,(.24,.24,.76,.76))
        assert w.persist()
    w=run_stage(w,'derived')
    close(w)
    assert language()==lang
    event('PASS four review cycles, original retained, no stale write')
    log.close()
