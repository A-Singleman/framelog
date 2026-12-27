"""Packaged black-box checks. Every window and image belongs to a new synthetic workspace."""
from pathlib import Path
import time,sys
from zipfile import ZipFile
from PySide6.QtTest import QTest
from engine import *
from workspace import evidence,confirmed
from panels import Delivery,Retest,Review
from i18n import language,init_language,set_language
from acceptance import synthetic,click,select,draw


def fixture(n=0):
    d=new_case()
    d.update(project='NORTH',version='1.0',environment='Windows x64 / Offline',title='CSV preview drops leading zeros',
             steps='Open order 0042.\nSelect Export CSV.\nRead the ID column.',actual='The preview shows 42.',
             expected='The preview should show 0042.',status='Recorded',decision='defect',reviewer='Simulation QA',
             decided_at='2026-12-22T10:30:00+08:00',basis_type='requirement',basis='EXPORT-2',conditions='Raw CSV',
             reason='The four-character identifier must retain both leading zeros.',severity='High',
             evidence=[evidence('initial',version='1.0',environment='Windows x64 / Offline')])
    if n:d['title']=['','Coupon applied twice','Search clears the cart','Filter excludes new orders','Preview omits tax'][n]
    return d


def verify(Studio,out,wait,record):
    lang=language()
    target=out/'ownership'
    target.mkdir()
    for mode in ('close','history','explicit','close-fast','history-fast'):
        path=target/(mode+'.sqlite3')
        w=Studio(path,False)
        w.resize(1170,700)
        w.show()
        wait(60)
        client=w.store.insert(fixture(),[synthetic()])
        w.new()
        i=w.current
        assert (client,i)==(2,3)
        pink=QImage(128,96,QImage.Format_RGB32)
        pink.fill(QColor('#dc55ab'))
        w.replace(pink)
        for k,v in dict(title='NORTH Labs - isolated issue',steps='Synthetic test',actual='Private sample',environment='Local',version='1.0').items():
            x=w.fields[k]
            if isinstance(x,QLineEdit):x.setText(v)
            else:x.setPlainText(v)
        w.status_choice('Recorded')
        assert w.save()
        field=w.fields['project']
        field.setFocus()
        QTest.keyClicks(field,'NORTH')
        if not mode.endswith('fast'):
            wait(850)
            assert w.store.current(i)['project_draft'] and not confirmed(w.data)
        else:assert w.delay.isActive()
        if mode.startswith('history'):
            item=next(w.history.item(a) for a in range(w.history.count()) if w.history.item(a).data(Qt.UserRole)==client)
            QTest.mouseClick(w.history.viewport(),Qt.LeftButton,Qt.NoModifier,w.history.visualItemRect(item).center())
            assert w.current==client
        elif mode=='explicit':
            QTest.keyClicks(field,' Labs')
            from PySide6.QtWidgets import QApplication
            def log_focus(phase):
                active=QApplication.activeWindow()
                holder=QApplication.focusWidget()
                ready=active is w and holder is field and field.hasFocus()
                record(f'Ctrl+S {lang} {phase} active-workspace={active is w} '
                       f'project-focus={field.hasFocus()} widget={type(holder).__name__} '
                       f'confirmed={bool(confirmed(w.data))} ready={ready}')
                return ready
            if not log_focus('before-activation'):
                w.activateWindow()
                field.setFocus()
                wait(150)
            assert log_focus('before-key'), 'Shortcut not sent without project focus'
            QTest.keyClick(field,Qt.Key_S,Qt.ControlModifier)
            log_focus('after-key')
            assert confirmed(w.data) and w.data['owner_project']=='NORTH Labs'
        assert w.close()
        w.deleteLater()
        wait(25)
        w=Studio(path,False)
        w.show()
        w.show_case(i)
        wait(50)
        assert w.fields['project'].isReadOnly()==(mode=='explicit')
        assert w.fields['project'].text()==('NORTH Labs' if mode=='explicit' else 'NORTH')
        assert bool(w.data.get('project_draft'))==(mode!='explicit')
        assert w.images[0].pixelColor(0,0).name()=='#dc55ab'
        assert w.grab().save(str(target/(mode+'-reopen.png')))
        w.open_case(client)
        for brief in (False,True):
            d=Delivery(w,True)
            d.show()
            wait(40)
            assert list(d.meta)==[client] and d.selected()==[client]
            d.include_drafts.setChecked(True)
            d.select_all()
            assert d.selected()==[]
            d.select_all()
            assert d.selected()==[client]
            if brief:d.format.setCurrentIndex(2)
            d.lang.setCurrentIndex(int(lang=='en'))
            assert language()==lang
            if mode=='close':
                click(d.ui_language)
                assert language()!=lang and d.lang.currentIndex()==int(lang=='en')
                click(d.ui_language)
                assert d.selected()==[client] and language()==lang
            click(d.make)
            started=time.monotonic()
            while d.stack.currentIndex()!=1:
                wait(20)
                assert time.monotonic()-started<30,d.status.text()
            assert d.grab().save(str(target/(mode+('-brief' if brief else '-full')+'.png')))
            dst=target/(mode+('-brief.pdf' if brief else '.zip'))
            d.choose_destination=lambda *_:str(dst)
            click(d.save)
            assert dst.exists() and dst.stat().st_size>2000
            if brief:assert dst.read_bytes()==d.archive.read('report.pdf')
            else:
                with ZipFile(dst) as z:
                    assert not z.testzip() and 'FL-0002/evidence-01.png' in z.namelist()
                    assert not any('FL-0003' in n for n in z.namelist())
                    text=z.read('report.md').decode()
                    assert 'FL-0002' in text and not any(t in text for t in ('FL-0003','NORTH Labs','Private sample'))
            d.close()
            d.deleteLater()
        record(f'RC4 {lang} {mode} pending={mode!="explicit"} client=2 excluded=3 opposite template ZIP + brief OK')
        assert w.close()
        w.deleteLater()
        wait(30)


def layouts(app,Studio,out,expect):
    import traceback
    out.mkdir(parents=True,exist_ok=False)
    app.setQuitOnLastWindowClosed(False)
    root=out.parent/'settings'
    root.mkdir(exist_ok=True)
    log=(out/'layout.log').open('x',encoding='utf-8')
    def report(*args):print(*args,file=log,flush=True)
    def shot(win,tag):
        QTest.qWait(90)
        pix=win.grab()
        assert pix.save(str(out/(language()+'-'+tag+'.png')))
        report(language(),tag,win.width(),win.height(),pix.width(),pix.height(),win.devicePixelRatioF())
    try:
        configured=init_language(root)
        report('startup',configured,app.platformName(),VERSION,getattr(sys,'frozen',False))
        assert configured==(expect or 'en')
        w=Studio(out/'synthetic.sqlite3',False)
        w.resize(1280,720)
        w.show()
        shot(w,'empty')
        project=w.fields['project']
        project.setFocus()
        QTest.keyClicks(project,'NORTH')
        click(w.lang_button)
        assert language()!=configured and project.text()=='NORTH' and project.hasFocus()
        QTest.qWait(680)
        assert not confirmed(w.store.current(1)) and not project.isReadOnly()
        click(w.lang_button)
        for i in (4,3,2,1,0):key=w.store.insert(fixture(i),[synthetic()])
        w.open_case(key)
        w.add_control()
        w.replace(synthetic(fixed=True))
        w.jump(0)
        w.tool('box')
        draw(w.board,(.06,.57,.23,.73))
        assert w.persist()
        for lang in ('en','zh'):
            if language()!=lang:click(w.lang_button)
            for width,height in ((910,580),(1280,720),(1440,900)):
                w.setMinimumSize(910,580)
                w.resize(width,height)
                QTest.qWait(100)
                if w.size()!=QSize(width,height):
                    shot(w,'constrained'+str(width))
                    report('Windows constrained the window. Rendering at requested minimum for a second check.')
                    w.setMinimumSize(width,height)
                    w.resize(width,height)
                shot(w,'studio'+str(width))
                assert w.width()==width and w.height()==height
                assert w.board.width()>310 and w.board.height()>85
                assert all(b.isVisible() and b.width()>36 for b in w.tabs)
                assert all(w.rect().contains(b.mapTo(w,b.rect().center())) for b in (w.ship,w.decide_button,w.new_button,w.inspect,w.retest_button))
                click(w.decide_button)
                assert w.assessment
                shot(w,'assessment'+str(width))
                click(w.assessment.cancel)
            w.setMinimumSize(910,580)
            w.resize(1280,720)
            w.jump(1)
            shot(w,'selected')
            click(w.lang_button)
            assert w.timeline.currentIndex()==1
            click(w.lang_button)
            w.jump(0)
            w.search.setText('Untitled fixture 888')
            shot(w,'filter')
            assert w.outside.isVisible() and w.current==key
            w.search.clear()
            for tag,d in [('retest',Retest(w,w.data)),('review',Review(w,w.data['evidence'],w.images,0)),('delivery',Delivery(w,True))]:
                d.show()
                shot(d,tag)
                if tag=='delivery':
                    click(d.make)
                    started=time.monotonic()
                    while d.stack.currentIndex()!=1:
                        QTest.qWait(40)
                        assert time.monotonic()-started<30,d.status.text()
                    shot(d,'preview')
                d.reject()
                d.deleteLater()
            click(w.capture_button)
            shot(w.capture_dialog,'capture')
            w.capture_dialog.close()
            def prefs():
                dlg=app.activeModalWidget()
                shot(dlg,'settings')
                dlg.reject()
            QTimer.singleShot(90,prefs)
            click(w.settings_button)
        if language()==configured:click(w.lang_button)
        assert (root/'.framelog-language').read_text(encoding='ascii')==language()
        assert w.close()
        report('PASS next startup',language())
        return 0
    except Exception:
        report(traceback.format_exc())
        return 1
    finally:log.close()
