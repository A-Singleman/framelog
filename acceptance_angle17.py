"""RC17 native exercise. Never touches a live device or the OS clipboard.

A separate workspace per case makes it possible to check the exported files
individually. Case 16 uses three records in the same project and one export.
"""
import json
import sys
import traceback
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from acceptance_scope16 import issue, solid, subsequent
from android_meta import environment, pixel_hash
from engine import VERSION
from i18n import init_language, _select
from message15 import MessageDialog
from outcomes import apply
from panels import Delivery
from publication import summary
from timeline6 import Timeline
from workspace import approve_owner, fact_digest

PF = (45, 'portrait', 'persists')
LF = (45, 'landscape', 'persists')
PP = (45, 'portrait', 'fixed')
LP = (45, 'landscape', 'fixed')
STEPS = {
    '01': [PF, LP], '02': [LF, PP], '02-pin': [LF, PP], '02-auto': [LF, PP],
    '03': [LP], '04': [PP, LP], '05': [PF, LF], '06': [PF, PP], '07': [PP, PF],
    '08': [(44, 'portrait', 'fixed'), LP],
    '09': [LF, PP], '10': [LF, PP], '11': [LP, PF], '12': [PF, PP],
    '13': [PP], '13-b': [LP], '14': [LF, (45, 'portrait', 'cannot_reproduce')],
    '15': [PP, LP]
}
MIX = ('01', '02', '04')


def fixture(key, owner):
    d = issue('Print Lab')
    d.update(conditions='Both orientations' if key.startswith('13') else 'Portrait',
             steps='Export selected rows in portrait mode.', revision=5,
             expected='Export only the selected row.', closure_review_uid='')
    approve_owner(d, 'explicit')
    rows = [(42, 'portrait', ''), *STEPS[key]]
    images = []
    for n, (build, side, verdict) in enumerate(rows):
        dims = (90, 160) if side == 'portrait' else (160, 90)
        image = solid(*dims, '#%02x3561' % (42 + n))
        images.append(image)
        captured = f'2026-12-23T10:{10+n:02}:00+08:00'
        if key == '12' and n == 2:
            captured = '2026-12-23T11:03:00+08:00'  # one minute AFTER its signature
        if key == '11' and n:
            # Reverse signature order while retaining the same capture times by direction as 01.
            captured = f'2026-12-23T10:{13-n:02}:00+08:00'
        version = f'1.0 ({build})'
        a = dict(issue=owner, primary=d['evidence'][0]['uid'],
                 device='SYNTH-PRIVATE-' + ('B' if key == '13-b' else 'A'),
                 package='org.framelog.report', kind='emulator',
                 model='Demo B' if key == '13-b' else 'Demo A', android='14',
                 version_name='1.0', build=str(build), version=version,
                 width=dims[0], height=dims[1], system_bars=0,
                 digest=pixel_hash(image), taken=captured)
        if n:
            e = subsequent(version=version, verdict=verdict)
            e.update(time=f'2026-12-23T11:{n:02}:00+08:00', conditions=side.title(),
                     orientation=side, intent='current', steps=f'Export selected rows in {side} mode.',
                     basis=d['basis'], expected='Only selected rows', reviewer=f'Tester {n}')
            if verdict == 'cannot_reproduce':
                e['result'] = 'The behavior was not reproducible during the check.'
            d['evidence'].append(e)
        else:
            d.update(version=version, environment=environment(a), decided_at='2026-12-23T10:10:30+08:00')
            e = d['evidence'][0]
            e.update(time=captured)
        e.update(version=version, number=n+1, android=a, captured_at=captured,
                 source='Android ADB', environment=environment(a), reviewed=True)
        if n:
            e['facts'] = fact_digest(d, e)
    apply(d)
    return d, images


def insert(w, key, idx):
    d, images = fixture(key, idx)
    if key == '13':
        from copy import deepcopy
        # Same package and build but a different device may not be attached.
        other, pics = fixture('13-b', idx)
        mix = deepcopy(d)
        last = other['evidence'][-1]
        last['android']['primary'] = d['evidence'][0]['uid']
        last['number'] = 3
        last['facts'] = fact_digest(mix, last)
        mix['evidence'].append(last)
        apply(mix)
        assert mix['status'] != 'Verified'
        try:
            w.store.insert(mix, images + pics[-1:])
        except ValueError as err:
            assert 'Android' in str(err), err
        else:
            raise AssertionError('Cross-device insert accepted')
    if key == '15':
        # Explicitly reopen a verified issue, then sign an unrelated direction.
        later = d['evidence'].pop()
        apply(d)
        assert w.store.insert(d, images[:-1]) == idx
        current = w.store.current(idx)
        assert current['status'] == 'Verified'
        current['status'] = 'Reopened'
        w.store.save(idx, current)
        current = w.store.current(idx)
        current['evidence'].append(later)
        w.store.save(idx, current, images)
        current = w.store.current(idx)
        assert [x['kind'] for x in current['closure_history']] == ['hold', 'kept']
        for item in current['evidence']:
            item['reviewed'] = True  # inspected synthetic swatches
        w.store.save(idx, current)
    else:
        assert w.store.insert(d, images) == idx


def sign(w, path, action):
    def perform(t):
        t.show()
        t.edit.click()
        if action == 'restore':
            t.auto.click()
        else:
            t.target.setCurrentIndex(t.target.findData(w.data['evidence'][-1]['uid']))
            if action == 'exclude':
                t.table.item(0, 0).setCheckState(Qt.Unchecked)
        t.reason.setText({'restore':'Cover both again', 'exclude':'Portrait pilot only',
                          'pin':'Check both orientations on build 45'}[action])
        t.reviewer.setText('Lead')
        t.confirm.click()
        QTest.qWait(20)
        assert t.save.isEnabled(), t.impact.toPlainText()
        (path / (action + '.txt')).write_text(t.impact.toPlainText(), 'utf8')
        assert t.grab().save(str(path / (action + '.png')))
        t.save.click()
        return t.result()
    with patch.object(Timeline, 'exec', perform):
        w.round_details()
    scope = w.store.current(w.current)['scope_history'][-1]
    assert bool(scope.get('auto')) == (action == 'restore')
    assert bool(scope.get('excluded')) == (action == 'exclude')


def inspect_case(w, idx, ui, path, shots):
    w.open_case(idx)
    QTest.qWait(15)
    row = w.store.current(idx)
    record = dict(status=row['status'], selected=w.fields['status'].currentData(),
                  board=w.round_heading.text() + '\n' + w.round_description.text(),
                  ticket=summary(idx,row,ui,compact=True), full=summary(idx,row,ui))
    if shots:
        assert w.grab().save(str(path/'board.png'))
    t = Timeline(w, row)
    t.show()
    QTest.qWait(15)
    record['timeline'] = [t.badge.text(), t.target_label.text(),
                          t.warning.text() if t.warning.isVisible() else '']
    record['table'] = [[t.table.item(j,k).text() for k in range(7)] for j in range(t.table.rowCount())]
    if shots:
        assert t.grab().save(str(path/'timeline.png'))
    t.edit.click()
    QTest.qWait(15)
    record['preview'] = t.impact.toPlainText()
    if shots:
        assert t.grab().save(str(path/'preview.png'))
    t.reject()
    t.deleteLater()
    (path/f'FL-{idx:04}.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),'utf8')
    assert w.store.current(idx) == row
    return record


def deliver(app, w, path, ui, ids):
    dialog = Delivery(w, True)
    dialog.show()
    if len(ids)>1 and set(dialog.selected()) != set(ids):
        dialog.select_all()
    assert set(dialog.selected()) == set(ids)
    dialog.format.setCurrentIndex(3)
    dialog.lang.setCurrentIndex(int(ui=='zh'))
    assert dialog.make.isEnabled(), dialog.status.text()
    dialog.make.click()
    assert dialog.thread.wait(45000)
    app.processEvents()
    QTest.qWait(30)
    assert dialog.stack.currentIndex() == 1, dialog.status.text()
    dest = path/'delivery.zip'
    with patch.object(dialog, 'choose_destination', return_value=str(dest)):
        dialog.save.click()
    assert dest.exists()
    sink = []
    message = MessageDialog(w, w.last_delivery, sink.append)
    message.show()
    QTest.qWait(15)
    from PySide6.QtWidgets import QStyle,QStyleOptionComboBox
    language=message.language
    opt=QStyleOptionComboBox()
    language.initStyleOption(opt)
    rectangle=language.style().subControlRect(QStyle.CC_ComboBox,opt,QStyle.SC_ComboBoxEditField,language)
    assert all(language.fontMetrics().horizontalAdvance(language.itemText(i))<=rectangle.width()-6
               for i in range(language.count())),rectangle
    assert message.grab().save(str(path/'message.png'))
    message.send.click()
    assert len(sink)==1, message.status.text()
    (path/'message.txt').write_text(sink[0], 'utf8')
    message.close()
    dialog.close()
    return sink[0]


def run(APP, Studio, q, ui):
    if q.exists() or not __debug__ or ui not in ('en','zh'):
        return 2
    q.mkdir(parents=True)
    init_language(q)
    _select(ui)
    APP.setQuitOnLastWindowClosed(False)
    log = (q/'acceptance.log').open('x', encoding='utf8')
    def say(*items):
        print(*items,file=log,flush=True)
    say(VERSION, 'Frozen',getattr(sys,'frozen',False),ui,APP.platformName())
    errors = []
    previous = sys.excepthook
    def trap(*args):
        errors.append(''.join(traceback.format_exception(*args)))
        say(errors[-1])
        if modal := APP.activeModalWidget():
            modal.reject()
    sys.excepthook = trap
    try:
        for test in [*STEPS,'16']:
            path = q/test
            path.mkdir()
            cases = MIX if test=='16' else [test]
            ids = list(range(2,2+len(cases)))
            db = path/'trial.sqlite3'
            w = Studio(db,False)
            w.show()
            for idx, key in zip(ids,cases):
                insert(w,key,idx)
            w.show_case(2)
            if test in ('02-pin','02-auto','09','10'):
                sign(w,path,'exclude' if test in ('09','10') else 'pin')
            if test in ('02-auto','10'):
                sign(w,path,'restore')
            if test=='13':
                say('Rejected cross-device merge before save')
            w.close()
            w.deleteLater()
            QTest.qWait(15)
            w = Studio(db,False)
            w.show()
            for idx in ids:
                info = inspect_case(w,idx,ui,path,idx==2)
                assert info['selected']==info['status'], info
                say(test,idx,info['status'],info['board'].replace('\n',' / '))
            note = deliver(APP,w,path,ui,ids)
            for idx in ids:
                assert f'FL-{idx:04}' in note
            say(*[line for line in note.splitlines() if line.startswith('FL-')])
            serial = 'SYNTH-PRIVATE-'
            assert serial not in note
            w.close()
            w.deleteLater()
            assert not errors,errors
        say('PASS angle UI, scope previews, restarts, tickets, deliveries and isolated copies')
        return 0
    except Exception:
        traceback.print_exc(file=log)
        return 1
    finally:
        sys.excepthook = previous
        log.close()
