"""Offline first-launch exercise. Only Qt events in this process and fresh synthetic files."""
from pathlib import Path
import sys
import traceback
from zipfile import ZipFile

from PySide6.QtCore import Qt, QMimeData, QUrl, QTimer, QPointF
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QInputMethodEvent
from PySide6.QtTest import QTest

from acceptance import click, draw, select, synthetic
from engine import VERSION
from example16 import Example
from i18n import init_language, language, tr
from outcomes import resolve
from panels import Delivery
from welcome16 import show_workspace
from workspace import confirmed


def drop(app, board, paths):
    urls = QMimeData()
    urls.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    point = board.rect().center()
    enter = QDragEnterEvent(point, Qt.CopyAction, urls, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(board, enter)
    if not enter.isAccepted():
        return False
    event = QDropEvent(QPointF(point), Qt.CopyAction, urls, Qt.LeftButton, Qt.NoModifier)
    app.sendEvent(board, event)
    return event.isAccepted()


def run(app, Studio, out, ui):
    out = Path(out)
    if out.exists() or not __debug__:
        return 2
    out.mkdir(parents=True)
    log = (out / 'acceptance.log').open('x', encoding='utf8')
    app.setQuitOnLastWindowClosed(False)
    errors = []

    def note(*args):
        print(*args, file=log, flush=True)

    def trap(*args):
        detail = ''.join(traceback.format_exception(*args))
        errors.append(detail)
        note(detail)
        dlg = app.activeModalWidget()
        if dlg:
            dlg.reject()

    def tick(n=65):
        QTest.qWait(n)
        assert not errors, errors

    def snap(widget, name):
        tick()
        assert widget.grab().save(str(out / (name + '.png')))
        note('FRAME', name, widget.width(), widget.height())

    def modal(action, kind, check):
        calls = []

        def handle():
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, kind), type(dialog)
                calls.append(dialog)
                check(dialog)
            except Exception:
                trap(*sys.exc_info())
            finally:
                if dialog and dialog.isVisible():
                    dialog.reject()

        QTimer.singleShot(120, handle)
        action()
        tick()
        assert len(calls) == 1

    def example(dialog):
        assert len(dialog.rows) == 4
        assert [resolve(d).status for d, _ in dialog.rows] == ['Pending', 'Verified', 'Reopened', 'Recorded']
        assert dialog.rows[3][0]['decision'] == 'needs_context'
        snap(dialog, '02-example')
        for j, (d, images) in enumerate(dialog.rows):
            click(dialog.issues.button(j))
            assert d['sample'] and len(images) == (1, 2, 3, 1)[j]
            for i, im in enumerate(images):
                btn = dialog.tabs.button(i)
                assert btn.isVisible() and f'E{i + 1:02}' in btn.text()
                click(btn)
                assert dialog.preview.image == im
        click(dialog.done_button)

    def report(dialog):
        assert dialog.selected() == [w.current] and dialog.rows.count() == 1
        dialog.lang.setCurrentIndex(int(ui == 'zh'))
        dialog.format.setCurrentIndex(0)
        dialog.scope.setText(tr('Leading zeros in the order export.', '订单导出的前导零。'))
        click(dialog.make)
        for _ in range(800):
            tick(20)
            if dialog.stack.currentIndex() == 1 or dialog.failed:
                break
        assert not dialog.failed and dialog.stack.currentIndex() == 1, dialog.status.text()
        md = dialog.archive.read('report.md').decode('utf8')
        assert project in md and title in md
        for d, _ in demo_rows:
            assert d['project'] not in md and d['title'] not in md
        snap(dialog, '04-delivery')
        dest = out / ('first-' + ui + '.zip')
        dialog.choose_destination = lambda *_: str(dest)
        click(dialog.save)
        with ZipFile(dest) as archive:
            assert archive.testzip() is None and archive.read('report.md').decode('utf8') == md
            assert archive.read('report.pdf').startswith(b'%PDF')

    oldhook = sys.excepthook
    sys.excepthook = trap
    try:
        note(VERSION, 'Frozen', bool(getattr(sys, 'frozen', False)), ui, app.platformName())
        assert init_language(out) == 'en'
        path = out / 'cases.sqlite3'
        w = Studio(path, False)
        show_workspace(w)
        tick()
        assert not w.windowIcon().isNull() and not app.windowIcon().isNull()
        assert len(w.store.list()) == 1 and not w.data['project'] and not w.images
        screen = w.screen().availableGeometry()
        note('WORK AREA', screen.getRect(), 'DPR', w.devicePixelRatioF())
        # A reproducible first-run viewport. No host screen capture is used.
        w.showNormal()
        w.resize(1366, 728)
        w.move(screen.x() + 20, screen.y() + 20)
        tick()
        assert language() == 'en'
        if ui == 'zh':
            click(w.lang_button)
            tick()
        assert language() == ui and w.welcome.button.isVisible()
        snap(w, '01-empty')
        assert all(btn.isVisible() for btn in w.board.start_actions)
        assert w.ship.isVisible() and w.openbtn.isVisible() and w.capture_button.isVisible()
        before = w.store.list()
        demo_rows = []

        def inspect(dialog):
            demo_rows.extend(dialog.rows)
            example(dialog)

        modal(lambda: click(w.welcome.button), Example, inspect)
        assert w.store.list() == before and len(demo_rows) == 4
        note('PASS first launch, read-only sample, 4 issues, 7 frames, no workspace changes')
        project = tr('North QA', '北站质检')
        title = tr('Order number loses its leading zeros', '订单编号前导零丢失')
        source = out / '订单 0042 #A.png'
        assert synthetic().save(str(source))
        assert not drop(app, w.board, [source, source])
        assert not w.images and w.store.list() == before
        assert drop(app, w.board, [source])
        tick()
        assert len(w.images) == 1 and not w.welcome.button.isVisible()
        field = w.fields['project']
        field.setFocus()
        if ui == 'zh':
            event = QInputMethodEvent()
            event.setCommitString(project)
            app.sendEvent(field, event)
        else:
            QTest.keyClicks(field, project)
        assert field.text() == project
        QTest.keyClick(field, Qt.Key_Return)
        tick()
        assert confirmed(w.data) and w.data['project'] == project
        for key, value in dict(title=title, version='1.0', environment='Windows 11',
                               steps=tr('Open order 0042.\nPreview the CSV file.', '打开订单 0042。\n预览 CSV 文件。'),
                               expected=tr('ID stays 0042.', '编号保留 0042。'),
                               actual=tr('ID becomes 42.', '编号变成 42。')).items():
            field = w.fields[key]
            (field.setPlainText if hasattr(field, 'setPlainText') else field.setText)(value)
        click(w.tools['box'])
        draw(w.board, (.055, .59, .16, .735))
        tick()
        assert w.board.marks and w.board.marks[0][0] == 'box'
        click(w.record_button)
        tick()
        panel = w.assessment
        select(panel.source, 'requirement')
        panel.basis.setPlainText(tr('CSV-01. Preserve the four-digit order number.', 'CSV-01 要求保留四位订单编号。'))
        select(panel.verdict, 'defect')
        panel.reason.setPlainText(tr('Two digits were dropped.', '丢失了两位数字。'))
        panel.reviewer.setText('Training QA')
        click(panel.ok)
        tick()
        assert w.assessment is None and w.data['decision'] == 'defect'
        snap(w, '03-evidence')
        modal(lambda: click(w.ship), Delivery, report)
        note('PASS local drop, multiple-file refusal, saved owner, signed defect, export, ZIP readback')
        w.showMinimized()
        tick()
        assert w.isMinimized()
        w.showNormal()
        tick()
        assert not w.isMinimized() and not w.isMaximized()
        w.showMaximized()
        tick()
        assert w.isMaximized()
        w.showNormal()
        tick()
        w.resize(min(1120, max(910, screen.width() - 84)), min(680, max(580, screen.height() - 95)))
        # Choose a reachable origin even in Qt's 800-pixel virtual workspace.
        # Unreachable coordinates are separately tested in test_first16.
        w.move(screen.x() + min(24, max(0, screen.width() - w.width() - 8)),
               screen.y() + min(24, max(0, screen.height() - w.height() - 40)))
        tick()
        size, pos = w.size(), w.pos()
        assert w.close()
        tick()
        assert w.window_memory.read() and init_language(out) == ui
        w = Studio(path, False)
        show_workspace(w)
        tick()
        note('RESTORE', size, pos, '->', w.size(), w.pos())
        assert not w.isMaximized() and w.size() == size
        assert (w.pos() - pos).manhattanLength() <= 4
        assert w.data['title'] == title and confirmed(w.data) and len(w.images) == 1
        assert len(w.store.list()) == 1 and w.data['evidence'][0]['marks'][0][0] == 'box'
        assert w.store.db.execute('PRAGMA integrity_check').fetchone() == ('ok',)
        w.showMaximized()
        tick()
        assert w.close()
        tick()
        w = Studio(path, False)
        show_workspace(w)
        tick()
        assert w.isMaximized() and w.data['title'] == title
        assert w.close()
        tick()
        note('PASS normal, minimized, maximized, restart, retained language and SQLite evidence')
        return 0
    except Exception:
        trap(*sys.exc_info())
        return 1
    finally:
        sys.excepthook = oldhook
        log.close()
