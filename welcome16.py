"""Opt-in example and local, bounded desktop window placement."""
import json
from pathlib import Path

from PySide6.QtCore import QEvent, QIODevice, QObject, QRect, QSaveFile, Qt
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QPushButton

from i18n import bind_language, tr
from icons import icon


def placement(saved, screens, minimum):
    """Map workspace-local offsets to the current work area, in logical pixels.

    Only a still-connected display may be reused. Off-screen windows and
    excessive dimensions are clamped, with room left for the Windows frame.
    """
    if not screens:
        return None
    if not (isinstance(saved, dict) and isinstance(saved.get('screen'), str)
            and type(saved.get('maximized')) is bool
            and all(type(saved.get(k)) is int and abs(saved[k]) < 100000
                    for k in ('x', 'y', 'w', 'h')) and min(saved['w'], saved['h']) > 0):
        return None
    screen = next((s for s in screens if s[0] == saved['screen']), screens[0])
    name, area = screen
    if area.isEmpty():
        return None
    width = min(max(saved['w'], minimum.width()), max(area.width() - 20, minimum.width()))
    height = min(max(saved['h'], minimum.height()), max(area.height() - 54, minimum.height()))
    x = max(0, min(saved['x'], area.width() - width - 8))
    y = max(0, min(saved['y'], area.height() - height - 40))
    return name, QRect(area.x() + x, area.y() + y, width, height), saved['maximized']


class WindowMemory:
    def __init__(self, studio):
        self.studio = studio
        self.path = Path(studio.path).parent / '.framelog-window'

    def read(self):
        try:
            if self.path.is_symlink() or self.path.stat().st_size > 2048:
                return None
            return json.loads(self.path.read_text('utf8'))
        except (OSError, ValueError, RecursionError):
            return None

    def save(self):
        window = self.studio
        rect = window.normalGeometry()
        screen = window.screen()
        if not screen or not rect.isValid() or self.path.is_symlink():
            return False
        work = screen.availableGeometry()
        # QWidget.pos() is the outer corner, normalGeometry() is the client area.
        # Use frame offsets on maximized/minimized close to restore a usable title bar.
        delta = window.geometry().topLeft() - window.pos()
        pos = rect.topLeft() - work.topLeft() - delta
        data = dict(screen=screen.name(), x=pos.x(), y=pos.y(),
                    w=rect.width(), h=rect.height(), maximized=window.isMaximized())
        payload = json.dumps(data).encode('ascii')
        dest = QSaveFile(str(self.path))
        return (dest.open(QIODevice.WriteOnly) and dest.write(payload) == len(payload)
                and dest.commit())


def show_workspace(studio):
    """Only the desktop entry point restores bounds. Lab runners choose their own viewport."""
    studio.window_memory = WindowMemory(studio)
    QApplication.setWindowIcon(studio.windowIcon())
    primary = QApplication.primaryScreen()
    screens = [primary] + [s for s in QApplication.screens() if s != primary]
    sizes = [(s.name(), s.availableGeometry()) for s in screens]
    saved = placement(studio.window_memory.read(), sizes, studio.minimumSize())
    if saved:
        name, rect, maximized = saved
        studio.setScreen(next(s for s in screens if s.name() == name))
        studio.resize(rect.size())
        studio.move(rect.topLeft())
    else:
        area = primary.availableGeometry()
        maximized = area.width() < 1420 or area.height() < 955
        studio.resize(min(1440, area.width() - 20), min(900, area.height() - 54))
    if maximized:
        studio.showMaximized()
    else:
        studio.show()


class Welcome(QObject):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.board = studio.board
        self.last = self.board.start_actions[-1]
        self.button = QPushButton(self.board)
        self.button.setObjectName('link')
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.clicked.connect(self.explore)
        self.shortcut = QShortcut(QKeySequence('F1'), studio)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.explore)
        studio.hot.append(self.shortcut)
        self.last.installEventFilter(self)
        self.board.installEventFilter(self)
        bind_language(self.button, self.translate)
        self.translate()

    def translate(self):
        text = tr('Explore sample project', '查看示例项目')
        self.button.setText(text + '    F1')
        self.button.setAccessibleName(text)
        self.button.setToolTip(tr('Explore four read-only examples without adding anything to your workspace.',
                                  '查看四条只读示例，不会在当前工作区写入数据。'))
        self.arrange()

    def arrange(self):
        rect = self.last.geometry()
        top = rect.bottom() + 8
        self.button.setGeometry(rect.left(), top, rect.width(), 30)
        self.button.setVisible(not self.last.isHidden() and self.board.mode == 0 and
                               self.board.base().isNull() and top + 32 <= self.board.height())

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj == self.last and kind == QEvent.EnabledChange:
            self.button.setEnabled(self.last.isEnabled())
        if kind in (QEvent.Resize, QEvent.Move, QEvent.Show, QEvent.Hide):
            if obj == self.last and kind == QEvent.Hide:
                self.button.hide()
            else:
                self.arrange()
        if obj == self.board and kind in (QEvent.DragEnter, QEvent.Drop):
            # A multi-file drop used to silently discard all but the first image.
            # Compare views do not have an unambiguous import destination.
            urls = event.mimeData().urls()
            issue = ''
            if self.board.mode >= 2:
                issue = tr('Select an image tab before dropping a screenshot.',
                           '请先切换到单张证据，再拖入截图。')
            elif len(urls) != 1 or not urls[0].isLocalFile() or urls[0].host():
                issue = tr('Drop one local screenshot at a time.', '请每次拖入一张本地截图。')
            if issue:
                self.board.dropping = False
                self.board.update()
                self.studio.feedback(issue)
                event.ignore()
                return True
        return False

    def explore(self):
        from example16 import Example
        from panels import warning
        try:
            dialog = Example(self.studio)
            try:
                dialog.exec()
            finally:
                dialog.deleteLater()
        except Exception as exc:
            warning(self.studio, tr('Could not open the sample. ', '无法打开示例。') + str(exc))


def attach(studio):
    badge = QIcon()
    for size in (16, 24, 32, 48, 64, 96, 128, 256):
        badge.addPixmap(icon('logo', size=size).pixmap(size, size))
    studio.setWindowIcon(badge)
    studio.welcome = Welcome(studio)
    from visual18 import install
    install(studio)
