"""Opt-in desktop matrix. Only the pinned BR-028 synthetic file is accepted."""
import sys,os,traceback,hashlib,json
from PySide6.QtCore import QTimer,Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QComboBox
from PySide6.QtTest import QTest

def digest(im):
    v=im.convertToFormat(QImage.Format_RGBA8888)
    assert not v.isNull()
    return hashlib.sha256(v.constBits()).hexdigest()

def run(app,Studio,out,lang):
    from panels import Retest,Delivery,Review,Decision
    from timeline6 import Timeline
    from dispatch14 import Presentation,PresentationDialog
    from theme14 import MODES
    from engine import VERSION
    from publication import summary
    import i18n
    if not __debug__ or out.exists():return 2
    src=out.parent/'studio-input.sqlite3'
    if not src.is_file() or src.stat().st_size>30_000_000:return 2
    raw=src.read_bytes()
    if hashlib.sha256(raw).hexdigest()!='2bae258c215466e9ebe290012b1517b1d304e0315eb65165f393807e90cf4710':return 2
    out.mkdir()
    db=out/'cases.sqlite3'
    db.write_bytes(raw)
    app.setQuitOnLastWindowClosed(False)
    def log(*a):
        with (out/'acceptance.log').open('a',encoding='utf8') as f:print(*a,file=f)
    log(VERSION,'Frozen',bool(getattr(sys,'frozen',False)),lang,app.platformName())
    if app.platformName()=='offscreen':
        from PySide6.QtGui import QFontDatabase
        from widgets import ui_font
        for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','segoeuib.ttf'):
            QFontDatabase.addApplicationFont(os.path.join(os.environ['WINDIR'],'Fonts',name))
        app.setFont(ui_font(13))
    frames=[]
    def wait():
        app.processEvents()
        QTest.qWait(24)
        app.processEvents()
    def take(widget,name):
        wait()
        pix=widget.grab()
        assert pix.save(str(out/(name+'.png')))
        info=(name,widget.width(),widget.height(),pix.width(),pix.height(),widget.devicePixelRatioF())
        log(*info);frames.append(info)
    def panel(dialog,name):
        dialog.show();take(dialog,name);dialog.reject()
    try:
        assert i18n.init_language(out)=='en'
        w=Studio(db,False)
        assert w.appearance.mode=='system'
        w.show();w.resize(1280,720);w.open_case(3);w.jump(3)
        if lang=='zh':w.toggle_language()
        wait()
        assert i18n.language()==lang
        def facts():
            w.board.cache.clear()
            return [digest(im) for im in w.images]+[digest(w.board.shown(n)) for n in (0,1,3)]+[hashlib.sha256(summary(3,w.data).encode()).hexdigest()]
        reference=facts()
        log('pixels, rendered evidence, difference and ticket',reference)
        full=os.environ.get('QT_SCALE_FACTOR','1')=='1'
        for mode in MODES:
            changes=[]
            def settings():
                dlg=app.activeModalWidget()
                try:
                    box=dlg.findChild(QComboBox,'themePicker')
                    for field in dlg.findChildren(QComboBox):
                        assert field.width()>=field.fontMetrics().horizontalAdvance(field.currentText())+56
                    box.setCurrentIndex(MODES.index(mode))
                    box.activated.emit(box.currentIndex())
                    if full:take(dlg,'settings-'+mode)
                    changes.append(w.appearance.mode)
                except Exception:log(traceback.format_exc())
                finally:
                    if dlg:dlg.reject()
            if full:
                QTimer.singleShot(60,settings)
                w.settings()
                assert changes==[mode],changes
            else:assert w.appearance.select(mode)
            assert facts()==reference
            # A native top-level cannot exceed this monitor's work area.
            # Record that surface too, then exercise exact client geometries
            # using Qt's real widget tree without window-manager constraints.
            w.resize(1280,720)
            take(w,mode+'-native')
            w.hide()
            w.setAttribute(Qt.WA_DontShowOnScreen,True)
            w.show()
            for x,y in ((910,680),(1280,720),(1366,768),(1920,1080),(2560,1440)):
                w.resize(x,y)
                take(w,mode+'-'+str(x))
                assert w.width()==x and w.height()==y,(x,y,w.width(),w.height())
                key=w.next_key
                assert key.isVisible() and key.text()=='Ctrl+Shift+N'
                assert key.width()>=key.fontMetrics().horizontalAdvance(key.text()),(key.width(),key.fontMetrics().horizontalAdvance(key.text()))
                assert w.side.rect().contains(key.mapTo(w.side,key.rect().bottomRight()))
                assert w.board.height()>=220 and w.board.width()>=380
                if x in (910,1366):
                    assert w.form.isHidden()==(x==910)
                    assert w.board.view_ratio()>(.59 if x==910 else .73)
                    caption=w.timeline.caption()
                    assert all(t in caption for t in ('E04','2.3.2',
                        '隐私已核' if lang=='zh' else 'Privacy checked')),caption
                    assert ('仍有问题' in caption or '失败' in caption) if lang=='zh' else (
                        'Still failing' in caption or 'Failed' in caption),caption
                    assert w.ticket_button.text() and w.copy_button.text()
                    log('readability',x,round(w.board.view_ratio()*100,2),caption)
            w.hide()
            w.setAttribute(Qt.WA_DontShowOnScreen,False)
            w.resize(1440,900)
            w.show();wait()
            if full and mode!='system':
                take(w,mode+'-price')
                w.focus_button.click()
                assert w.focus_canvas and not w.form.isVisible() and not w.side.isVisible()
                w.switch(3);take(w,mode+'-diff')
                w.switch(4);take(w,mode+'-compare')
                w.switch(1);w.focus_button.click()
                assert w.form.isVisible() and w.side.isVisible()
                for name,button in (('copy',w.copy_more),('workspace',w.mode_button)):
                    menu=button.menu()
                    menu.popup(button.mapToGlobal(button.rect().bottomLeft()))
                    take(menu,mode+'-'+name+'-menu')
                    assert len(menu.actions())>=(3 if name=='copy' else 4)
                    menu.close()
                for j,name in ((1,'focus'),(2,'compare'),(3,'entry'),(0,'standard')):
                    w.mode_button.menu().actions()[j].trigger()
                    assert w.workspace_mode==name
                    if name!='standard':take(w,mode+'-mode-'+name)
                    if name=='compare':assert w.board.mode==4
                    if name=='entry':assert w.queue_shortcut.isVisible()
                w.business_button.click()
                take(w,mode+'-business')
                assert w.business_section.isVisible()
                assert all(w.fields[key].isVisible() for key in ('impact','action','workaround'))
                w.business_button.click()
                w.scroll.verticalScrollBar().setValue(0)
                assert facts()==reference
                retest=Retest(w,w.data)
                retest.show()
                take(retest,mode+'-retest')
                assert retest.steps.blockCount()==3
                assert retest.steps.verticalScrollBar().maximum()==0
                retest.reject()
                panel(Decision(w,w.data),mode+'-decision')
                panel(Timeline(w,w.data,3),mode+'-timeline')
                panel(Review(w,w.data['evidence'],w.images,3,True),mode+'-review')
                d=Delivery(w,True)
                d.format.setCurrentIndex(3)
                d.show();take(d,mode+'-delivery')
                details=PresentationDialog(d,Presentation(d.project))
                details.show();take(details,mode+'-details')
                date_pixels=details.issued.grab().toImage()
                width,height=date_pixels.width(),date_pixels.height()
                bg=date_pixels.pixelColor(width//2,height//2).lightness()
                assert (bg<110)==(mode=='dark'),(mode,bg)
                assert max(abs(date_pixels.pixelColor(x,y).lightness()-bg)
                           for x in range(width//3) for y in range(height//3,2*height//3))>85
                details.reject()
                d.reject()
        assert facts()==reference
        w.close()
        assert i18n.init_language(out)==lang
        w=Studio(db,False)
        assert w.appearance.mode=='dark' and w._framelog_dark
        w.show();w.open_case(3);w.jump(3);wait()
        assert facts()==reference
        w.close()
        (out/'frames.json').write_text(json.dumps(frames,indent=2),'utf8')
        log('PASS',len(frames),'frames, restart persisted, no pixel or summary changes')
        return 0
    except Exception:
        log(traceback.format_exc())
        return 1
