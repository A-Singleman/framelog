"""Synthetic native scope review. Separate workspace and message receiver only."""
import sys, traceback
from unittest.mock import patch
from PySide6.QtTest import QTest
from engine import VERSION, QImage, QColor, new_case
from i18n import init_language, _select
from workspace import approve_owner, fact_digest
from outcomes import apply
from panels import Delivery
from message15 import MessageDialog
STAMP = '2026-12-22T08:00:00+08:00'
SCOPE = 'Local QA only'


def solid(w=128, h=96, color='#17303A'):
    im = QImage(w, h, QImage.Format_RGB32)
    im.fill(QColor(color))
    return im


def issue(project='Example A'):
    from workspace import evidence
    data = new_case()
    data.update(project=project, title='Cannot export selected rows',
                environment=SCOPE, version='1.0', category='功能',
                steps='Open a local project.\nSelect row 0042 and press Export.',
                basis_type='requirement', basis='SPEC-X §4', conditions='1.x on Windows',
                expected='Only row 0042', actual='All rows', decision='defect',
                status='Recorded', reviewer='Tester QA', decided_at=STAMP,
                reason='Multiple rows were written to the file.',
                evidence=[evidence(kind='initial', version='1.0', time=STAMP,
                                   source='QA', environment=SCOPE)])
    return data


def subsequent(kind='retest', version='1.1', verdict='persists'):
    from workspace import evidence
    return evidence(kind=kind, version=version, time='2026-12-23T09:00:00+08:00',
                    source='QA', baseline=0, environment=SCOPE, result=(
                        'Only row 0042' if verdict == 'fixed' else 'All rows'),
                    conclusion=verdict, reviewer='Tester QA', steps='Select and export row 0042.',
                    expected='Only row 0042', conditions='1.x on Windows', basis='SPEC-X §4')


def order(required='compact', *, legacy=False):
    d = issue('Depot QA')
    d.update(version='1.4.0', revision=2, conditions='One selection', severity='Critical')
    if legacy:
        d.update(conditions='Compact layout',environment='Desktop / Compact')
    else:
        d.update(layout=required)
    approve_owner(d,'explicit')
    d['evidence'][0].update(number=1,version=d['version'],reviewed=True)
    return d


def add(d, layout, verdict='fixed', *, legacy=False, version='1.4.1', changed=''):
    e = subsequent(version=version,verdict=verdict)
    j = len(d['evidence'])+1
    e.update(number=j,orientation='landscape',reviewed=True,steps=changed or d['steps'],
             conditions='One selection',intent='current',
             imported_at=f'2026-12-23T08:{j:02}:00+08:00',time=f'2026-12-23T09:{j:02}:00+08:00')
    if legacy:
        e.update(conditions=layout.title()+' layout',environment='Desktop / '+layout.title())
    else:
        e.update(layout=layout)
    e['facts']=fact_digest(d,e)
    d['evidence'].append(e)
    apply(d)
    return e


def pictures(d):
    return [solid(960 if e.get('layout')=='wide' or e['conditions']=='Wide layout' else 680,670,
                  f'#10{j+4:02}52') for j,e in enumerate(d['evidence'])]



def run(APP,Studio,q,ui):
    if q.exists() or not __debug__:return 2
    q.mkdir(parents=True)
    init_language(q)
    _select(ui)
    APP.setQuitOnLastWindowClosed(False)
    log=(q/'acceptance.log').open('x',encoding='utf8')
    import builtins
    def print(*args):builtins.print(*args,file=log,flush=True)
    print(VERSION,'Frozen',getattr(sys,'frozen',False),ui,APP.platformName())
    terms=('Compact failed (E02)','Wide passed (E03)','excluded') if ui=='en' else ('窄屏失败（E02）','宽屏通过（E03）','已排除')
    bad='Compact not tested' if ui=='en' else '窄屏未测'
    errors=[]
    old=sys.excepthook
    def trap(*args):
        errors.append(''.join(traceback.format_exception(*args)))
        print(errors[-1])
        if modal:=APP.activeModalWidget():modal.reject()
    sys.excepthook=trap
    try:
        for name in ['ui-both','ui-wide']:
         path=q/name;path.mkdir()
         w=Studio(path/'trial.sqlite3',False);w.show()
         d=order('wide' if name=='ui-wide' else 'both')
         add(d,'compact','persists')
         u=add(d,'wide')['uid']
         idx=w.store.insert(d,pictures(d))
         row=w.store.current(idx)
         print(name,idx,row['status'])
         from timeline6 import Timeline
         from PySide6.QtCore import Qt
         w.show_case(idx);QTest.qWait(90)
         def sign(t):
          t.show();t.edit.click();QTest.qWait(70)
          if t.auto.isChecked():t.auto.click()
          t.target.setCurrentIndex(t.target.findData(u))
          for j,(_,entry) in enumerate(t.rows):
           if entry['uid']!=u:t.table.item(j,0).setCheckState(Qt.Unchecked)
          QTest.qWait(30)
          if name=='ui-both':t.override_initial.click()
          t.reason.setText('Wide pilot only');t.reviewer.setText('Pilot lead')
          t.confirm.click();QTest.qWait(40)
          t.grab().save(str(path/'sign.png'))
          print('save',t.save.isEnabled(),t.inputs(),t.impact.toPlainText()[:360])
          assert t.save.isEnabled()
          assert all(k in t.impact.toPlainText() for k in terms)
          (path/'preview.txt').write_text(t.impact.toPlainText(),'utf8')
          t.save.click();return t.result()
         with patch.object(Timeline,'exec',sign):w.round_details()
         assert w.store.current(idx)['status']=='Verified'
         w.close();QTest.qWait(40)
         w=Studio(path/'trial.sqlite3',False);w.show();w.open_case(idx);QTest.qWait(90)
         assert w.store.current(idx)['scope_history'][-1]['excluded']==[d['evidence'][1]['uid']]
         w.grab().save(str(path/'reopen.png'))
         print('after',w.store.current(idx)['status'])
         w.show_case(idx);QTest.qWait(70)
         for lang in [ui]:
          dlg=Delivery(w,True);dlg.show();QTest.qWait(40)
          dlg.format.setCurrentIndex(3);dlg.lang.setCurrentIndex(int(lang=='zh'))
          assert dlg.make.isEnabled(),dlg.status.text()
          dlg.make.click();assert dlg.thread.wait(20000);APP.processEvents();QTest.qWait(50)
          assert dlg.stack.currentIndex()==1,dlg.status.text()
          dest=path/(lang+'.zip')
          with patch.object(dlg,'choose_destination',return_value=str(dest)):dlg.save.click()
          assert dest.exists()
          saved=w.last_delivery
          out=[]
          note=MessageDialog(w,saved,out.append);note.show();QTest.qWait(30);note.send.click();QTest.qWait(20)
          assert out==[saved.compose(lang)]
          (path/(lang+'.txt')).write_text(out[0],encoding='utf8')
          print(name,lang,out[0].split('\n\n')[2])

          from publication import summary
          for key,txt in [('ticket',summary(idx,w.store.current(idx),lang,compact=True)),
                          ('full',summary(idx,w.store.current(idx),lang)),('note',out[0])]:
           assert all(k in txt for k in terms) and bad not in txt,(key,txt)
           (path/(key+'.txt')).write_text(txt,encoding='utf8')
          note.grab().save(str(path/'message.png'))
          note.close();dlg.close()
         w.close()
         assert not errors,errors
         print('PASS scoped',name,ui)

        print('PASS scope UI, reload, summaries, package and isolated delivery message')
        return 0
    except Exception:
        traceback.print_exc(file=log)
        return 1
    finally:
        sys.excepthook=old
        log.close()
