"""Same-prefix switching at logical window sizes and explicit Qt scale factors."""
from pathlib import Path
import os,sys,traceback
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from acceptance_scope16 import issue,solid
from projects18 import Project,put
from i18n import _select
from engine import VERSION
from panels import Delivery
SIZES={1:[(1024,768),(1280,720),(1366,768),(1440,900),(1920,1080)],
       1.25:[(1366,768),(1440,900),(1920,1080),(2560,1440)],
       1.5:[(1920,1080),(2560,1440),(3840,2160)],
       1.75:[(1920,1080),(2560,1440)],2:[(2560,1440),(3840,2160)]}
def run(app,Studio,dest,lang):
    dest.mkdir(parents=True)
    _select(lang)
    log=(dest/'acceptance.log').open('x',encoding='utf8')
    def note(*args):print(*args,file=log,flush=True)
    note(VERSION,'Frozen',getattr(sys,'frozen',False),lang,app.platformName())
    scale=float(os.getenv('QT_SCALE_FACTOR','1'))
    owners=['North America Distribution Platform — '+k for k in ('Production','Sandbox')]
    w=Studio(dest/'demo.sqlite3',False)
    try:
        for j,key in enumerate(owners):
            d=issue(key)
            d['version']='3.'+str(j)
            d['evidence'][0]['version']=d['version']
            w.store.insert(d,[solid(960,600,['#42545d','#29655f'][j])])
            put(w.store,key,dict(client='Harbor Desk',order_ref=f'NA-20{j}'))
        w.open_case(2)
        w.setAttribute(Qt.WA_DontShowOnScreen,True)
        w.show()
        QTest.qWait(70)
        n=0
        for mode in ('light','dark'):
            assert w.appearance.select(mode)
            for px,py in SIZES[scale]:
                width,height=int(px/scale),int(py/scale)
                w.resize(width,height)
                QTest.qWait(50)
                for j,key in enumerate(owners):
                    pick=w.project_switch
                    assert pick.findData(key)>0
                    pick.setCurrentIndex(pick.findData(key))
                    QTest.qWait(60)
                    assert w.data['project']==key==pick.currentData()
                    assert w.data['version']=='3.'+str(j)
                    assert pick.isVisible() and w.board.width()>265 and w.board.height()>140
                    tail=key.split()[-1]
                    note('picker',pick.width(),tail,w.topTitle.text())
                    assert tail in w.topTitle.text()
                    assert pick.width()>pick.fontMetrics().horizontalAdvance(tail)+52
                    tag=f'{mode}-{px}-{py}-{tail}'
                    note(tag,'requested',width,height,'actual',w.width(),w.height(),'picker',pick.width(),'board',w.board.width(),w.board.height(),'DPR',w.devicePixelRatioF())
                    assert w.grab().save(str(dest/(tag+'.png')))
                    if (px,py)==SIZES[scale][0]:
                        dlg=Project(w);dlg.show();QTest.qWait(50)
                        assert dlg.full19.isVisible() and dlg.full19.text()==key
                        dlg.close()
                        dlg=Delivery(w,True);dlg.show();QTest.qWait(50)
                        assert dlg.project==key and key in dlg.context.value and tail in dlg.context.text()
                        assert dlg.grab().save(str(dest/(tag+'-export.png')))
                        dlg.reject()
                    n+=1
        assert w.close()
        note('PASS',n,'project switches')
        return 0
    except Exception:
        traceback.print_exc(file=log)
        return 1
    finally:log.close()
