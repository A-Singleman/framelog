from theme14 import skin, colour
"""Opt-in, window-scoped evidence capture. Never sample the screen or clipboard."""
import ctypes as C
import os
import sys
import threading
import time
from ctypes import wintypes as W
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
from PySide6.QtCore import Qt, Signal, QTimer, QRectF, QSignalBlocker
from PySide6.QtGui import QColor, QImage, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QVBoxLayout, QWidget,
)
from engine import window_area, MAX_PIXELS, flattened, normalize
from i18n import bind_language, localize, set_language, tr, zh
from icons import icon


class SurfaceError(Exception):
    pass


@dataclass
class Frame:
    image: QImage
    elapsed: float
    iso: str
    source: str
    step: str = ''
    marks: list = field(default_factory=list)
    default_step: bool = False

    @property
    def stamp(self):
        ticks = int(self.elapsed * 10)
        return f'+{ticks // 600:02}:{ticks // 10 % 60:02}.{ticks % 10}'

    @property
    def marker(self):
        # A language-neutral event in the issue, rendered by Labels.steps on export.
        return self.stamp + '  ◉'

    def result(self):
        return (QImage(self.image), [m[:] for m in self.marks], self.step.strip() or self.marker,
                self.iso, self.source)


class Ring:
    def __init__(self, limit=128 * 1024 * 1024):
        self.limit = limit
        self.frames = []

    @property
    def size(self):
        return sum(frame.image.sizeInBytes() for frame in self.frames)

    @property
    def span(self):
        return self.frames[-1].elapsed - self.frames[0].elapsed if self.frames else 0

    def append(self, frame):
        if frame.image.sizeInBytes() > self.limit:
            raise SurfaceError('单帧超出缓存限制，请缩小目标窗口')
        self.frames.append(frame)
        while len(self.frames) > 31 or self.span > 30 or self.size > self.limit:
            self.frames.pop(0)


if sys.platform == 'win32':
    # Explicit handle-sized signatures are necessary on x64.
    _user, _gdi, _dwm = C.WinDLL('user32'), C.WinDLL('gdi32'), C.WinDLL('dwmapi')

    def _api(dll, name, result, *args):
        fn = getattr(dll, name)
        fn.restype, fn.argtypes = result, args
        return fn

    _position = _api(_user, 'GetCursorPos', W.BOOL, W.LPPOINT)
    _under = _api(_user, 'WindowFromPoint', W.HWND, W.POINT)
    _root = _api(_user, 'GetAncestor', W.HWND, W.HWND, W.UINT)
    _shell = _api(_user, 'GetShellWindow', W.HWND)
    _desktop = _api(_user, 'GetDesktopWindow', W.HWND)
    _identity = _api(_user, 'GetWindowThreadProcessId', W.DWORD, W.HWND, W.LPDWORD)
    _class = _api(_user, 'GetClassNameW', C.c_int, W.HWND, W.LPWSTR, C.c_int)
    _visible = _api(_user, 'IsWindowVisible', W.BOOL, W.HWND)
    _iconic = _api(_user, 'IsIconic', W.BOOL, W.HWND)
    _client = _api(_user, 'GetClientRect', W.BOOL, W.HWND, W.LPRECT)
    _origin = _api(_user, 'ClientToScreen', W.BOOL, W.HWND, W.LPPOINT)
    _prev = _api(_user, 'GetWindow', W.HWND, W.HWND, W.UINT)
    _bounds = _api(_user, 'GetWindowRect', W.BOOL, W.HWND, W.LPRECT)
    _attribute = _api(_dwm, 'DwmGetWindowAttribute', C.c_long, W.HWND, W.DWORD, C.c_void_p, W.DWORD)
    _affinity = _api(_user, 'GetWindowDisplayAffinity', W.BOOL, W.HWND, W.LPDWORD)
    _register = _api(_user, 'RegisterHotKey', W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
    _unregister = _api(_user, 'UnregisterHotKey', W.BOOL, W.HWND, C.c_int)
    _render = _api(_user, 'PrintWindow', W.BOOL, W.HWND, W.HDC, W.UINT)
    _make_dc = _api(_gdi, 'CreateCompatibleDC', W.HDC, W.HDC)
    _delete_dc = _api(_gdi, 'DeleteDC', W.BOOL, W.HDC)
    _dib = _api(_gdi, 'CreateDIBSection', W.HBITMAP, W.HDC, C.c_void_p, W.UINT,
                C.POINTER(C.c_void_p), W.HANDLE, W.DWORD)
    _select = _api(_gdi, 'SelectObject', W.HANDLE, W.HDC, W.HANDLE)
    _flush = _api(_gdi, 'GdiFlush', W.BOOL)
    _delete = _api(_gdi, 'DeleteObject', W.BOOL, W.HANDLE)


def _windows():
    return sys.platform == 'win32' and QApplication.platformName() == 'windows'


def _target(hwnd):
    pid, kind = W.DWORD(), C.create_unicode_buffer(256)
    tid = _identity(hwnd, C.byref(pid))
    if not tid or not _class(hwnd, kind, len(kind)):
        raise SurfaceError('目标已关闭或无法识别，请重新选择')
    if (hwnd in (_shell(), _desktop()) or kind.value in
            ('Progman', 'WorkerW', 'Shell_TrayWnd', 'Shell_SecondaryTrayWnd', '#32768')):
        raise SurfaceError('不允许选择桌面、任务栏或菜单')
    return hwnd, pid.value, tid, kind.value


def _cloaked(hwnd, unknown=True):
    flag = W.DWORD()
    # DWMWA_CLOAKED. Unknown visibility is treated as unavailable.
    if _attribute(hwnd, 14, C.byref(flag), C.sizeof(flag)) != 0:
        return unknown
    return bool(flag.value)


def _validate(target):
    hwnd = target[0]
    if _target(hwnd) != target:
        raise SurfaceError('目标身份已变化，请重新选择')
    if not _visible(hwnd) or _iconic(hwnd) or _cloaked(hwnd):
        raise SurfaceError('目标已隐藏或最小化，请先恢复窗口')
    protection = W.DWORD()
    if not _affinity(hwnd, C.byref(protection)) or protection.value:
        raise SurfaceError('无法确认捕获权限，请改用手动导入')
    rect, pos = W.RECT(), W.POINT()
    if not _client(hwnd, C.byref(rect)) or not _origin(hwnd, C.byref(pos)):
        raise SurfaceError('无法确定窗口边界')
    w, h = rect.right, rect.bottom
    if min(w, h) < 1 or max(w, h) > 16000 or w * h > MAX_PIXELS:
        raise SurfaceError('目标尺寸无效，请调整到 1600 万像素以内')
    # A conservative overlap check. Read bounds only, never other window titles.
    current = hwnd
    for _ in range(1024):
        current = _prev(current, 3)  # GW_HWNDPREV
        if not current:
            return w, h
        if _visible(current) and not _iconic(current) and not _cloaked(current, unknown=False):
            other = W.RECT()
            if not _bounds(current, C.byref(other)):
                raise SurfaceError('无法确认目标可见，请重试')
            if (pos.x < other.right and pos.x + w > other.left and
                    pos.y < other.bottom and pos.y + h > other.top):
                raise SurfaceError('目标被遮挡，请将两窗口并排放置后继续')
    raise SurfaceError('无法确认窗口顺序，已停止取图')


def _pixels(target, cancelled):
    """Print the chosen client into a new blank DIB. No desktop DC or fallback."""
    w, h = _validate(target)
    dc = _make_dc(None)
    if not dc:
        raise SurfaceError('无法创建图像缓冲')
    bitmap = old = None
    try:
        address = C.c_void_p()
        # Top-down BI_RGB, 32 bpp, one plane (BITMAPINFOHEADER).
        header = (C.c_int32 * 10)(40, w, -h, (32 << 16) | 1)
        bitmap = _dib(dc, C.byref(header), 0, C.byref(address), None, 0)
        if not bitmap or not address.value or not (old := _select(dc, bitmap)):
            raise SurfaceError('无法创建捕获位图')
        C.memset(address, 0, w * h * 4)
        if cancelled.is_set():
            return
        if not _render(target[0], dc, 1) or not _flush():  # PW_CLIENTONLY
            raise SurfaceError('目标不支持窗口取图，请手动导入')
        if cancelled.is_set():
            return
        if _validate(target) != (w, h):
            raise SurfaceError('目标尺寸发生变化，请重新取图')
        pixels = np.ctypeslib.as_array((C.c_uint32 * (w * h)).from_address(address.value))
        pixels |= np.uint32(0xff000000)
        if pixels.min() == pixels.max():
            raise SurfaceError('窗口仅返回单色画面，请手动导入')
        return w, h, pixels.tobytes()
    finally:
        if old:
            _select(dc, old)
        if bitmap:
            _delete(bitmap)
        _delete_dc(dc)


class _Request:
    """One potentially blocking PrintWindow at a time, even if a target hangs."""
    gate = threading.Lock()

    def __init__(self, target, mark, elapsed, iso):
        self.mark, self.elapsed, self.iso = mark, elapsed, iso
        self.started = time.monotonic()
        self.result = None
        self.cancelled = threading.Event()
        self.done = threading.Event()
        self.thread = threading.Thread(target=self.run, args=(target,), daemon=True)
        self.thread.start()

    def run(self, target):
        try:
            if not self.gate.acquire(blocking=False):
                raise SurfaceError('上一次取图未结束，请稍后重试')
            try:
                self.result = _pixels(target, self.cancelled)
            finally:
                self.gate.release()
        except Exception as exc:
            self.result = str(exc)
        finally:
            if self.cancelled.is_set():
                self.result = None
            self.done.set()

    def cancel(self):
        self.cancelled.set()
        self.result = None


def _label(text='', style='', wrap=True):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(wrap)
    if wrap:
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        label.setMinimumWidth(1)
    label.setStyleSheet(style)
    return label


def _button(slot, symbol='', role=''):
    button = QPushButton()
    button.setAutoDefault(False)
    button.setObjectName(role)
    if symbol:
        color = {'primary':'#ffffff', 'soft':'#2857db', 'danger':'#ae341e'}.get(role, '#29354a')
        button.setIcon(icon(symbol, color))
    button.setCursor(Qt.PointingHandCursor)
    button.clicked.connect(slot)
    return button


def _row(layout, *widgets, margins=(0, 0, 0, 0)):
    row = QHBoxLayout()
    row.setContentsMargins(*margins)
    row.setSpacing(8)
    for widget in widgets:
        if widget is None:
            row.addStretch()
        else:
            row.addWidget(widget)
    layout.addLayout(row)
    return row


def _line(layout):
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet('background:#e0e3e8; border:none;')
    layout.addWidget(line)


_HEADING = 'font-size:15px; font-weight:600; color:#1a202b;'
_MUTED = 'color:#5d6573;'
_MONO = 'font-family:Consolas; font-size:13px; color:#4e5d72;'


class Demo(QWidget):
    """Local simulation. No real accounts, forms, or network traffic."""
    def __init__(self, parent=None):
        super().__init__(parent, Qt.Window)
        self.resize(382, 340)
        self.setMinimumWidth(296)
        self.setObjectName('shop')
        self.setStyleSheet('''
            QWidget#shop { background:white; }
            #shop QWidget { color:#183149; font:13px "Segoe UI","Microsoft YaHei UI"; }
            #shop QPushButton { font-weight:600; border:1px solid #d2dce6; border-radius:4px; padding:7px 12px; }
            #shop QPushButton#primary { background:#0b6d5f; color:white; border-color:#0b6d5f; }
            #shop QPushButton#primary:hover { background:#08564c; }
            #shop QPushButton:focus { border-color:#2365cc; }
        ''')
        self.quantity = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.banner = _label('', 'background:#17324b; color:#fff; font-weight:600; padding:13px 18px;')
        layout.addWidget(self.banner)
        body = QVBoxLayout()
        layout.addLayout(body, 1)
        body.setContentsMargins(18, 15, 18, 18)
        body.setSpacing(9)
        self.product = _label('', 'font-size:20px; font-weight:600;', False)
        _row(body, self.product, None, _label('SKU 0042', _MONO, False))
        self.rule = _label('', _MUTED)
        body.addWidget(self.rule)
        self.fixed = QCheckBox()
        body.addWidget(self.fixed)
        self.customer = _label('', 'padding:8px; background:#fcebf0; color:#71324c;')
        body.addWidget(self.customer)
        body.addStretch()
        _line(body)
        self.count = _label('', 'font-size:18px; font-weight:600; color:#115b53;')
        body.addWidget(self.count)
        self.add_button = _button(self.add, role='primary')
        self.clear = _button(self.reset)
        _row(body, self.add_button, self.clear).setStretch(0, 1)
        bind_language(self, self.translate)
        self.translate()

    def translate(self):
        self.setWindowTitle(tr('FrameLog · Demo store', 'FrameLog · 演练商店'))
        self.banner.setText(tr('NORTH   /   Demo   ·   Synthetic data', 'NORTH   /   演练商店   ·   合成样本'))
        self.product.setText(tr('Notebook', '手账本'))
        self.rule.setText(tr('1 unit selected · 1 piece per unit\nNo gifts or promotions.',
                             '已选 1 份，每份 1 件\n无赠品或其他活动。'))
        self.customer.setText(tr('Demo customer', '演练客户') + '   ·   qa@example.invalid')
        self.add_button.setText(tr('Add to cart', '加入购物车'))
        self.fixed.setText(tr('Simulate fixed build', '模拟修复版'))
        self.clear.setText(tr('Reset', '重置'))
        self._count()

    def _count(self):
        self.count.setText(tr(f'Pieces in cart    {self.quantity}', f'购物车内本商品    {self.quantity} 件'))

    def add(self):
        self.quantity += 1 if self.fixed.isChecked() else 3
        self._count()

    def reset(self):
        self.quantity = 0
        self._count()


class _Picker(QPushButton):
    picked = Signal()

    def __init__(self):
        super().__init__()
        self.setAutoDefault(False)
        self.setIcon(icon('capture', '#2857db'))
        self.setObjectName('soft')
        self.setCursor(Qt.CrossCursor)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.isDown():
            self.setDown(False)
            self.picked.emit()
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        # Keep the pick active while dragging outside this button.
        event.accept()


class _StepEdit(QLineEdit):
    composing = False

    def inputMethodEvent(self, event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)


class MaskPad(QWidget):
    """Only a composited preview can be painted. Edits belong to the active frame."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(170, 100)
        self.setFocusPolicy(Qt.StrongFocus)
        undo = QShortcut('Ctrl+Z', self, self.undo)
        undo.setContext(Qt.WidgetShortcut)
        self.setCursor(Qt.CrossCursor)
        self.set_frame(None)

    def set_frame(self, frame):
        self.frame = frame
        self.drag = None
        self.image = flattened(frame.image, frame.marks) if frame else QImage()
        self.update()

    def target(self):
        if self.image.isNull():
            return QRectF()
        size = self.image.size().scaled(self.width()-24, self.height()-24, Qt.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2, (self.height()-size.height())/2,
                      size.width(), size.height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#e9ecf1'))
        if self.frame:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawImage(self.target(), self.image)
            if self.drag is not None:
                painter.fillRect(QRectF(self.drag, self.end).normalized(), QColor('#101922'))
        if self.hasFocus():
            painter.setPen(QColor('#2857db'))
            painter.drawRect(self.rect().adjusted(0,0,-1,-1))
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.target().contains(event.position()):
            self.drag = self.end = event.position()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.end = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.drag is None:
            return
        target = self.target()
        r = QRectF(self.drag, event.position()).normalized().intersected(target)
        self.drag = None
        if r.width() >= 2 and r.height() >= 2:
            self.frame.marks.append([
                'mask', (r.x()-target.x())/target.width(), (r.y()-target.y())/target.height(),
                (r.right()-target.x())/target.width(), (r.bottom()-target.y())/target.height()])
            self.set_frame(self.frame)
            self.changed.emit()
        self.update()

    def undo(self):
        if self.frame and self.frame.marks:
            self.frame.marks.pop()
            self.set_frame(self.frame)
            self.changed.emit()


class CaptureDialog(QDialog):
    HOTKEY = 0x4608

    def __init__(self, parent, on_accept):
        super().__init__(parent)
        self.setModal(False)
        skin(self,'''
            QDialog { background:white; }
            QListWidget { background:#f6f7f9; border:none; border-right:1px solid #dce1e9; }
            QListWidget::item { padding:9px 4px; border:none; border-left:3px solid transparent;
                                border-radius:0; color:#344155; }
            QListWidget::item:hover { background:#edf1fa; }
            QListWidget::item:selected { background:#e4ebff; border-left-color:#2857db; color:#204ec7; }
            QListWidget:focus { border:1px solid #7696ed; }
        ''')
        area = window_area(self)
        self.resize(min(570, area.width()-32), min(518, area.height()-58))
        self.ring, self.on_accept = Ring(), on_accept
        self.state = 'ready'
        self.target = self.demo = self.request = None
        self.registered = self.pending_mark = False
        self.hotkey_unavailable = False
        self.problem = self.target_info = ''
        self.stopped = False
        self.timer = QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.poll)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.symbol = _label(wrap=False)
        self.title = _label('', 'font-size:19px; font-weight:600;', False)
        self.phase = _label('', _MONO, False)
        self.ui_language = _button(self.switch_language, 'globe', 'ghost')
        self.ui_language.setFocusPolicy(Qt.TabFocus)
        _row(layout, self.symbol, self.title, None, self.phase, self.ui_language,
             margins=(19, 10, 13, 10))
        _line(layout)
        self.language_warning = _label('', 'color:#9a431f; background:#fff4ea; padding:8px 19px;')
        self.language_warning.hide()
        layout.addWidget(self.language_warning)
        self.status = _label('', 'color:#9a431f; background:#fff4ea; padding:8px 19px;')
        layout.addWidget(self.status)
        self.pages = QStackedWidget()
        layout.addWidget(self.pages, 1)
        self._controls()
        self._review()
        self.finished.connect(self.shutdown)
        QApplication.instance().aboutToQuit.connect(self.shutdown)
        bind_language(self, self.translate)
        self.translate()

    def page(self):
        page = QWidget()
        self.pages.addWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        return layout

    def _controls(self):
        layout = self.page()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        content = QVBoxLayout(body)
        content.setContentsMargins(20, 14, 20, 10)
        content.setSpacing(8)
        self.source_label = _label('', _HEADING)
        content.addWidget(self.source_label)
        self.pick_button = _Picker()
        self.pick_button.picked.connect(self.pick)
        self.demo_button = _button(self.practice, 'play')
        _row(content, self.pick_button, self.demo_button).setStretch(0, 1)
        self.chosen = _label('', _MUTED)
        content.addWidget(self.chosen)
        content.addSpacing(3)
        _line(content)
        content.addSpacing(2)
        self.mode_label = _label('', _HEADING)
        content.addWidget(self.mode_label)
        self.hotkey_check = QCheckBox()
        self.hotkey_check.setChecked(_windows())
        self.history_check = QCheckBox()
        self.history_check.toggled.connect(self.update_options)
        content.addWidget(self.hotkey_check)
        content.addWidget(self.history_check)
        self.stats = _label('', 'font-size:17px; font-weight:600; color:#2857db; padding:8px 0;')
        content.addWidget(self.stats)
        self.limits = _label('', _MUTED)
        content.addWidget(self.limits)
        content.addStretch()
        self.hint = _label('', 'background:#f5f7fb; padding:10px 19px; color:#374963;')
        layout.addWidget(self.hint)
        self.start_button = _button(self.start, 'play', 'primary')
        self.mark_button = _button(self.trigger, 'camera', 'primary')
        self.pause_button = _button(self.pause_or_resume)
        self.stop_button = _button(self.stop, 'stop', 'danger')
        self.cancel_button = _button(self.reject, role='ghost')
        _line(layout)
        _row(layout, self.stop_button, None, self.cancel_button, self.pause_button,
             self.start_button, self.mark_button, margins=(16, 12, 16, 12))

    def _review(self):
        layout = self.page()
        self.review_stats = _label('', _MUTED)
        self.review_stats.setContentsMargins(17, 9, 17, 0)
        layout.addWidget(self.review_stats)
        self.guide = _label('', _MUTED)
        self.guide.setContentsMargins(17, 4, 17, 10)
        layout.addWidget(self.guide)
        _line(layout)
        self.frames = QListWidget()
        self.frames.setFixedWidth(132)
        self.frames.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        skin(self.frames,'QListWidget {font-family:Consolas; font-size:13px;}')
        self.frames.currentRowChanged.connect(self.select)
        self.frames.itemChanged.connect(self.check_selection)
        self.preview = MaskPad()
        self.preview.changed.connect(self.update_marks)
        line = _row(layout, self.frames, self.preview)
        line.setSpacing(0)
        layout.setStretchFactor(line, 1)
        _line(layout)
        self.remove_button = _button(self.remove, 'trash', 'ghost')
        self.undo_button = _button(self.preview.undo, 'undo', 'ghost')
        self.info = _label('', _MONO)
        _row(layout, self.info, self.undo_button, self.remove_button, margins=(16, 5, 13, 2))
        self.step = _StepEdit()
        self.step.textChanged.connect(self.edit_step)
        self.step_label = _label('', _HEADING, False)
        self.step_label.setBuddy(self.step)
        _row(layout, self.step_label, self.step, margins=(17, 3, 17, 12))
        self.save_button = _button(self.commit, 'check', 'primary')
        self.discard_button = _button(self.stop, role='ghost')
        _line(layout)
        _row(layout, self.discard_button, None, self.save_button, margins=(16, 12, 16, 12))

    def switch_language(self):
        persisted = set_language('en' if zh() else 'zh')
        self.language_warning.setVisible(not persisted)

    def translate(self):
        self.setWindowTitle(tr('FrameLog · Window capture', 'FrameLog · 窗口取证'))
        from panels import language_toggle
        language_toggle(self.ui_language)
        self.language_warning.setText(tr('Language changed for this session only. Could not save the preference.',
                                         '语言仅在本次会话生效。未能保存设置。'))
        self.pick_button.setText(tr('Drag onto a window', '拖到目标窗口后松开'))
        self.pick_button.setToolTip(tr('Drag this button to the target window and release.',
                                       '按住这个按钮，拖至目标窗口后松开。'))
        self.demo_button.setText(tr('Open demo store', '打开演练商店'))
        self.demo_button.setToolTip(tr('Practice with a local, simulated shopping cart.', '用本地模拟购物车演练取证。'))
        self.source_label.setText(tr('Target window', '目标窗口'))
        self.hotkey_check.setText(tr('Enable Ctrl+Shift+F8 during capture only', '仅在取证时启用 Ctrl+Shift+F8 留图'))
        self.history_check.setText(tr('Keep up to 30 seconds of history at about 1 frame/s',
                                      '保留前 30 秒关键帧，每秒约 1 帧'))
        self.history_check.setToolTip(tr('Choose a target first. Changing targets turns off history.',
                                         '请先选择目标。更换目标后会关闭关键帧缓存。'))
        self.start_button.setText(tr('Start capture', '开始取证'))
        self.stop_button.setText(tr('Stop and clear', '停止并清空'))
        self.cancel_button.setText(tr('Cancel', '取消'))
        self.guide.setText(tr('Check frames to save. Drag to redact. Originals stay on this device.',
                              '勾选要保存的帧，逐张拖动遮挡。原图仍会保存在本机。'))
        self.frames.setAccessibleName(tr('Frames to save', '勾选要保存的帧'))
        self.frames.setToolTip(tr('Use ↑ or ↓ to choose a frame and Space to check it.',
                                  '按 ↑ 或 ↓ 切换帧，按空格勾选。'))
        self.preview.setAccessibleName(tr('Redaction preview', '遮挡预览'))
        self.remove_button.setText(tr('Remove frame', '删除此帧'))
        self.undo_button.setText(tr('Undo redaction', '撤销遮挡'))
        self.undo_button.setToolTip(tr('Undo a redaction when the preview has focus   Ctrl+Z',
                                       '预览区聚焦时撤销遮挡   Ctrl+Z'))
        self.step.setPlaceholderText(tr('Describe this step', '补充这一步做了什么'))
        self.step.setAccessibleName(tr('Step for current frame', '当前帧步骤'))
        self.step_label.setText(tr('Step', '步骤'))
        self.discard_button.setText(tr('Discard session', '放弃本次'))
        self.controls()
        if self.state == 'review':
            frame = self.preview.frame
            if frame and frame.default_step and not self.step.composing:
                self.display_step(frame)
            self.check_selection()
            self.update_marks()

    def update_options(self):
        if self.history_check.isChecked():
            text = tr('Frames stay in memory for up to 30 seconds, 31 frames or 128 MiB. Larger windows shorten history.',
                      '仅在内存中保留最近 30 秒，最多 31 帧或 128 MiB。窗口越大，可回看的时间越短。')
        else:
            text = tr('Only a click or the shortcut captures a frame. No history is kept.',
                      '仅在点击留图按钮或按下快捷键时取图，不保留历史帧。')
        self.limits.setText(text + tr(' Stopping, canceling or closing clears the buffer.',
                                      '停止、取消或关闭时清空缓存。'))

    def controls(self):
        ready, live = self.state == 'ready', self.state == 'live'
        paused, review = self.state == 'paused', self.state == 'review'
        self.title.setText({
            'ready': tr('Window capture', '窗口取证'), 'live': tr('Capturing', '正在取证'),
            'paused': tr('Capture paused', '已暂停取证'), 'review': tr('Review frames', '逐帧复核'),
        }[self.state])
        self.phase.setText('01 / 03' if ready else '03 / 03' if review else '02 / 03')
        symbol = 'eye' if review else 'camera' if live else 'capture'
        self.symbol.setPixmap(icon(symbol, '#2857db', 22).pixmap(22, 22))
        self.status.setVisible(bool(self.problem or self.stopped or self.pending_mark))
        if self.problem:
            prefix = tr('Not saved · ', '未保存 · ') if review else tr('Paused · ', '已暂停 · ') if paused else ''
            self.status.setText(prefix + localize(self.problem))
        elif self.pending_mark:
            self.status.setText(tr('Waiting for the target window…', '正在等候目标窗口响应…'))
        else:
            self.status.setText(tr('Stopped. The memory buffer is empty.', '已停止 · 内存缓存已清空') if self.stopped else '')
        if self.target and self.demo:
            self.chosen.setText(tr('Demo store · Test the cart before and after a simulated fix.',
                                   '演练商店 · 合成购物车，可切换模拟修复版。'))
        elif self.target:
            self.chosen.setText(tr('Selected window', '所选窗口') + self.target_info)
        elif _windows():
            self.chosen.setText(tr('No window selected. Only the contents of one window will be captured.',
                                   '尚未指定目标。仅捕获所选窗口的客户区。'))
        else:
            self.chosen.setText(tr('Only the demo is available here. Use Windows for app capture.',
                                   '当前环境仅支持演练。请在 Windows 桌面选取应用窗口。'))
        for widget in (self.pick_button, self.demo_button, self.history_check, self.hotkey_check,
                       self.start_button, self.cancel_button):
            widget.setVisible(ready)
        self.pick_button.setEnabled(ready and _windows())
        self.demo_button.setEnabled(ready)
        self.history_check.setEnabled(ready and self.target is not None)
        self.hotkey_check.setEnabled(ready and _windows())
        self.start_button.setEnabled(ready and self.target is not None)
        self.mode_label.setText(tr('Capture options', '取证选项') if ready else
                                tr('Frame history', '关键帧缓存') if self.history_check.isChecked() else
                                tr('Single frame', '单帧取证'))
        self.update_options()
        if ready:
            hint = tr('Confirm the target and your permission. Keep the window visible.',
                      '请确认目标与取证授权，并保持窗口无遮挡。')
        elif paused:
            hint = tr('Review the frames in memory or resume with an empty buffer. Stop to clear all frames and choose another window.',
                      '可复核现有帧。继续将重新缓存，停止将清空缓存并允许重选目标。')
        elif self.registered:
            hint = tr('Press Ctrl+Shift+F8 or click Capture and review to stop and choose frames.',
                      '按 Ctrl+Shift+F8 或点击「留图并复核」结束采集并选帧。')
        elif self.hotkey_unavailable:
            hint = tr('Shortcut unavailable. Click Capture and review to choose frames.',
                      '快捷键已占用或不可用，请点击「留图并复核」。')
        else:
            hint = tr('Shortcut off. Click Capture and review to choose frames.',
                      '快捷键已关闭，请点击「留图并复核」。')
        self.hint.setText(hint)
        self.mark_button.setVisible(live or paused)
        self.mark_button.setEnabled(live or bool(self.ring.frames))
        self.mark_button.setText(tr('Capture and review', '留图并复核') if live else tr('Review buffer', '复核缓存'))
        self.pause_button.setVisible(live or paused)
        self.pause_button.setText(tr('Pause', '暂停') if live else tr('Resume', '继续'))
        self.stop_button.setVisible(live or paused)
        self.stats.setVisible(live or paused)
        if not ready:
            self.stats_text()

    def practice(self):
        if self.state != 'ready':
            return
        self.stopped, self.problem = False, ''
        self.history_check.setChecked(False)
        if self.demo is None:
            self.demo = Demo(self)
        area = window_area(self)
        # Keep the compact target near the free screen edge and controls beside it.
        self.demo.resize(max(300, min(390, int(area.width() * .27))), self.demo.height())
        right = area.right() - self.demo.width() - 20
        self.demo.move(right, area.top() + min(64, max(0, area.height() - self.demo.height() - 45)))
        self.resize(min(self.width(), max(454, right-area.left()-45)), self.height())
        self.move(max(area.left(), right-self.width()-28),
                  area.top()+min(50, max(0, area.height()-self.height()-45)))
        self.demo.showNormal()
        self.demo.raise_()
        try:
            self.target = _target(int(self.demo.winId())) if _windows() else ('demo',)
        except SurfaceError as err:
            self.target = None
            self.problem = str(err)
        self.controls()

    def pick(self):
        if not _windows() or self.state != 'ready':
            return
        self.stopped, self.problem = False, ''
        self.history_check.setChecked(False)
        self.target = None
        try:
            point = W.POINT()
            if not _position(C.byref(point)):
                raise SurfaceError('无法确定目标位置，请重试')
            candidate = _target(_root(_under(point), 2))  # GA_ROOT
            if candidate[1] == os.getpid():
                raise SurfaceError('请拖到其他程序，或使用演练窗口')
            w, h = _validate(candidate)
            if self.demo:
                self.demo.close()
                self.demo.deleteLater()
                self.demo = None
            self.target = candidate
            self.target_info = f'   ·   {w} × {h} px   ·   HWND {candidate[0]:X}'
        except SurfaceError as err:
            self.problem = str(err)
        self.controls()

    def validate(self):
        if not self.target:
            raise SurfaceError('请先指定目标')
        if self.demo and (not self.demo.isVisible() or self.demo.isMinimized()):
            raise SurfaceError('目标已关闭或最小化，请恢复或停止')
        if _windows():
            _validate(self.target)
        elif not self.demo:
            raise SurfaceError('当前平台仅支持演练，请手动导入')

    def nativeEvent(self, event_type, message):
        if _windows() and self.registered:
            msg = W.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam == self.HOTKEY:
                self.trigger()
                return True, 0
        return super().nativeEvent(event_type, message)

    def start(self):
        if self.state not in ('ready', 'paused'):
            return
        try:
            self.validate()
        except SurfaceError as err:
            self.problem = str(err)
            self.controls()
            return
        if self.state == 'ready':
            self.started = time.monotonic()
        self.state = 'live'
        self.ring.frames.clear()
        self.problem = ''
        if _windows() and self.hotkey_check.isChecked():
            self.registered = bool(_register(int(self.winId()), self.HOTKEY, 0x4006, 0x77))
            if not self.registered:
                self.hotkey_check.setChecked(False)
                self.hotkey_unavailable = True
        self.controls()
        self.mark_button.setFocus()
        self.next_check = time.monotonic() + .2
        self.next_frame = time.monotonic() + 1
        self.timer.start()
        self.stats_text()
        if self.history_check.isChecked():
            self.sample(False)

    def stats_text(self):
        total = len(self.ring.frames)
        span = int(self.ring.span * 10) / 10
        info = tr('1 frame' if total == 1 else f'{total} frames', f'{total} 帧')
        if self.history_check.isChecked():
            info += tr(f'   ·   {span:.1f} s in memory', f'   ·   缓存跨度 {span:.1f} 秒')
        if self.state == 'live':
            duration = time.monotonic() - self.started
            prefix = tr(f'Elapsed {duration:.1f} s', f'会话 +{duration:.1f} 秒')
        else:
            prefix = tr('Capture stopped', '已停止采集')
        text = prefix + '   /   ' + info
        if self.state == 'review':
            self.review_stats.setText(text)
        else:
            self.stats.setText(text)

    def halt(self):
        self.timer.stop()
        if self.registered:
            _unregister(int(self.winId()), self.HOTKEY)
            self.registered = False
        if self.request:
            self.request.cancel()
            self.request = None
        self.pending_mark = False

    def pause(self, reason):
        self.halt()
        self.state = 'paused'
        self.problem = reason
        self.controls()

    def pause_or_resume(self):
        if self.state == 'live':
            self.pause('')
        elif self.state == 'paused':
            self.start()

    def poll(self):
        if self.state != 'live':
            return
        now = time.monotonic()
        if now >= self.next_check:
            self.next_check = now + .2
            self.stats_text()
            try:
                self.validate()
            except SurfaceError as err:
                self.pause(str(err))
                return
        request = self.request
        if request:
            if now - request.started > 2:
                self.pause('窗口响应超时，请改用手动导入')
                return
            if not request.done.is_set():
                return
            self.request = None
            if isinstance(request.result, str):
                self.pause(request.result)
                return
            width, height, bits = request.result
            image = QImage(bits, width, height, 4*width, QImage.Format_RGB32).copy()
            if image.isNull():
                self.pause('取图失败，请手动导入')
                return
            self.add_frame(Frame(image, request.elapsed, request.iso, '指定窗口'), request.mark)
            if self.state != 'live':
                return
        if self.pending_mark:
            self.pending_mark = False
            self.sample(True)
        elif self.history_check.isChecked() and now >= self.next_frame:
            self.next_frame = max(now+.5, self.next_frame+1)
            self.sample(False)

    def trigger(self):
        if self.state == 'paused' and self.ring.frames:
            self.review()
        elif self.state == 'live':
            if self.request:
                self.pending_mark = True
                self.controls()
            else:
                self.sample(True)

    def sample(self, mark):
        try:
            self.validate()
            elapsed = time.monotonic() - self.started
            iso = datetime.now().astimezone().isoformat(timespec='milliseconds')
            if self.demo:
                image = normalize(self.demo.grab().toImage())
                self.add_frame(Frame(image, elapsed, iso, '演练商店 · 合成样本'), mark)
            else:
                self.request = _Request(self.target, mark, elapsed, iso)
        except Exception as err:
            self.pause(str(err))

    def add_frame(self, frame, mark):
        if not frame.step:
            frame.step = frame.marker
            frame.default_step = True
        self.ring.append(frame)
        self.stats_text()
        if mark:
            self.review()

    def review(self):
        self.halt()
        self.state = 'review'
        self.problem = ''
        self.controls()
        self.pages.setCurrentIndex(1)
        # Sampling is over. The review can now use the screen area that had to
        # stay clear for the target, including on scaled or small desktops.
        area = window_area(self).adjusted(14, 12, -14, -44)
        self.setup_geometry = self.geometry()
        if not self.isMaximized():
            size = self.size()
            size.setWidth(min(area.width(), max(860, self.width())))
            size.setHeight(min(area.height(), max(680, self.height())))
            self.resize(size)
            self.move(max(area.left(), min(self.x(), area.right()-self.width())),
                      max(area.top(), min(self.y(), area.bottom()-self.height())))
        for frame in self.ring.frames:
            item = QListWidgetItem(frame.stamp)
            item.setCheckState(Qt.Checked if frame is self.ring.frames[-1] else Qt.Unchecked)
            item.setToolTip(frame.iso)
            self.frames.addItem(item)
        self.frames.setCurrentRow(self.frames.count()-1)
        self.frames.setFocus()
        self.check_selection()
        self.raise_()
        self.activateWindow()

    def select(self, index):
        frame = self.ring.frames[index] if 0 <= index < len(self.ring.frames) else None
        self.preview.set_frame(frame)
        self.display_step(frame)
        self.update_marks()

    def update_marks(self):
        frame = self.preview.frame
        self.undo_button.setEnabled(bool(frame and frame.marks))
        if frame is None:
            self.info.clear()
            return
        width, height = frame.image.width(), frame.image.height()
        self.info.setText(f'{width} × {height} px')
        self.info.setToolTip(tr(f'Redactions · {len(frame.marks)}', f'遮挡数 · {len(frame.marks)}'))

    def display_step(self, frame):
        with QSignalBlocker(self.step):
            if frame and frame.default_step:
                self.step.setText(frame.stamp + tr('  Screenshot captured', '  已留图'))
            else:
                self.step.setText(frame.step if frame else '')

    def edit_step(self, text):
        if self.preview.frame:
            self.preview.frame.default_step = False
            self.preview.frame.step = text

    def selected(self):
        return [frame for i, frame in enumerate(self.ring.frames)
                if self.frames.item(i).checkState() == Qt.Checked]

    def check_selection(self):
        count = len(self.selected())
        self.save_button.setText(tr(f'Save selected ({count})', f'保存勾选帧（{count}）'))
        self.save_button.setEnabled(count > 0)

    def remove(self):
        index = self.frames.currentRow()
        if index < 0:
            return
        self.frames.blockSignals(True)
        self.frames.takeItem(index)
        self.ring.frames.pop(index)
        self.frames.blockSignals(False)
        if not self.ring.frames:
            self.stop()
            return
        self.frames.setCurrentRow(min(index, self.frames.count()-1))
        self.select(self.frames.currentRow())
        self.check_selection()
        self.stats_text()

    def commit(self):
        if self.state != 'review':
            return
        chosen = self.selected()
        if not chosen:
            return
        self.save_button.setEnabled(False)
        try:
            if self.on_accept([frame.result() for frame in chosen]):
                self.accept()
                return
            self.problem = '勾选内容已保留'
        except Exception as err:
            self.problem = str(err) or type(err).__name__
        self.controls()
        self.save_button.setEnabled(True)

    def stop(self):
        self.shutdown()
        self.stopped = True
        self.controls()

    def shutdown(self, *args):
        self.halt()
        if self.state == 'review' and not self.isMaximized():
            self.setGeometry(self.setup_geometry)
        self.state = 'ready'
        self.target = None
        self.history_check.setChecked(False)
        if self.demo:
            self.demo.close()
            self.demo.deleteLater()
            self.demo = None
        self.frames.clear()
        self.preview.set_frame(None)
        self.step.clear()
        self.ring.frames.clear()
        self.pages.setCurrentIndex(0)
        self.target_info = self.problem = ''
        self.hotkey_unavailable = self.stopped = False
        self.controls()

    def closeEvent(self, event):
        super().closeEvent(event)
        if not event.isAccepted():
            return
        # A closed session no longer owns the caller or its window. Let Qt
        # dispose the widget hierarchy in event-loop order, not a later GC.
        parent = self.parentWidget()
        if getattr(parent, 'capture_dialog', None) is self:
            parent.capture_dialog = None
        self.on_accept = None
        self.deleteLater()

    def hideEvent(self, event):
        if self.state == 'live':
            self.pause('取证窗口已隐藏')
        super().hideEvent(event)
