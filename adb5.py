"""Read-only Android evidence collection from an explicitly selected test device.

The public calls are synchronous and intended for a worker. No screen or
package is read by devices(). ADB screencap is display-wide, so require a
dedicated test device, bracket every capture with window checks and keep the
result in memory for explicit visual review. These checks are not atomic.
"""
from __future__ import annotations

import hashlib
import os
import re
import struct
import subprocess
import threading
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from engine import MAX_PIXELS, image_bytes, normalize


_MESSAGES = {
    'adb': ('Choose adb.exe from a trusted local Android SDK platform-tools folder.',
            '请从本机可信 Android SDK 的 platform-tools 目录选择 adb.exe。'),
    'port': ('Use a local ADB server port between 1 and 65535.',
             '请输入 1 至 65535 之间的本机 ADB 服务端口。'),
    'package': ('Enter the full test app package name, for example com.example.demo.',
                '请填写完整的测试应用包名，例如 com.example.demo。'),
    'offline': ('Device offline. Wait for Android to finish starting, then refresh.',
                '设备离线。请等待 Android 完成启动，再刷新设备。'),
    'unauthorized': ('Authorize USB debugging on the dedicated test device, then refresh.',
                     '请在专用测试设备上允许 USB 调试，然后刷新。'),
    'unsupported': ('Use current Android SDK platform-tools and a device in normal debug mode.',
                    '请使用新版 Android SDK platform-tools，并确认设备处于正常调试模式。'),
    'changed': ('The selected device or connection changed. Refresh and select it again.',
                '所选设备或连接已变化。请刷新并重新选择设备。'),
    'target': ('The app, profile or build changed. Check the target again.',
               '应用、用户空间或版本已变化。请重新核对目标。'),
    'focus': ('Open the selected test app full screen and wait for it to settle, then retry.',
              '请在前台全屏打开指定测试应用，等待界面稳定后重试。'),
    'overlay': ('Close notifications, keyboards, floating windows and split screen, then retry.',
                '请关闭通知、软键盘、悬浮窗与分屏后重试。'),
    'rotation': ('The screen or active window changed during capture. Wait and retry.',
                 '截图过程中屏幕或当前窗口发生变化。请待画面稳定后重试。'),
    'black': ('The screen appears protected or blank. Only capture content the app allows.',
              '画面可能受保护或为黑屏。请仅截取应用允许的内容。'),
    'image': ('Invalid screenshot. Use a screen up to 16 MP and 16,000 pixels per side.',
              '截图无效。请确认屏幕不超过 1600 万像素，单边不超过 16000 像素。'),
    'timeout': ('ADB timed out. Check the connection and refresh.',
                'ADB 响应超时。请检查连接并刷新。'),
    'cancelled': ('Android request cancelled. No screenshot was saved.',
                  'Android 请求已取消，未保存截图。'),
    'failure': ('ADB could not complete the request. Check platform-tools and refresh the device list.',
                'ADB 未能完成请求。请检查 platform-tools 并刷新设备列表。'),
}


class AdbError(Exception):
    """Safe to show in the UI. Never surface raw stderr, device IDs or dumps."""

    def __init__(self, code: str):
        self.code = code
        self.en, self.zh = _MESSAGES[code]
        super().__init__(self.en)

    def message(self, language: str) -> str:
        return self.zh if language.lower().startswith('zh') else self.en


@dataclass(frozen=True, slots=True)
class Device:
    # Serial and transport are local-only. Never use the model as a key.
    serial: str = field(repr=False)
    state: str
    model: str
    transport_id: str = field(repr=False)
    kind: str
    _endpoint: int = field(default=0, repr=False)

    @property
    def ready(self) -> bool:
        return self.state == 'device' and bool(re.fullmatch(r'[1-9][0-9]{0,18}', self.transport_id))


@dataclass(frozen=True, slots=True)
class Target:
    device: Device
    package: str
    model: str
    android: str
    version: str
    kind: str
    version_code: str = ''
    _profile: str = field(default='', repr=False)
    _update: str = field(default='', repr=False)
    _avd: str = field(default='', repr=False)


@dataclass(frozen=True, slots=True)
class Shot:
    target: Target
    png: bytes = field(repr=False)
    width: int
    height: int
    redactions: tuple[tuple[int, int, int, int], ...] = ()


_BIN = 'adb.exe' if os.name == 'nt' else 'adb'
_PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+')
_PNG_LIMIT = MAX_PIXELS * 4 + 1024 * 1024
_TEXT_LIMIT = 2 * 1024 * 1024


def _local(path) -> str:
    try:
        p = Path(path)
        if (not p.is_absolute() or p.name.lower() != _BIN or
                str(p).startswith(('\\\\', '//')) or not p.is_file()):
            return ''
        resolved = p.resolve(strict=True)
        if resolved.name.lower() != _BIN or str(resolved).startswith(('\\\\', '//')):
            return ''
        return str(resolved)
    except (OSError, ValueError, TypeError, RuntimeError):
        return ''


def find_adb() -> str:
    """Locate a local executable without probing devices or searching the CWD."""
    dirs = []
    for key in ('ANDROID_HOME', 'ANDROID_SDK_ROOT', 'LOCALAPPDATA'):
        root = os.environ.get(key)
        if root:
            sdk = Path(root, 'Android', 'Sdk') if key == 'LOCALAPPDATA' else Path(root)
            dirs.append(sdk / 'platform-tools')
    dirs.extend(Path(part.strip('"')) for part in os.environ.get('PATH', '').split(os.pathsep) if part)
    for directory in dirs:
        if found := _local(directory / _BIN):
            return found
    return ''


def _safe(value: str, limit=100) -> str:
    value = value.strip()
    if (value.lower() in ('null', 'unknown', 'none') or len(value) > limit
            or not re.fullmatch(r'[\w. +()/:,@-]*', value)):
        return ''
    return value


def _package(value: str) -> str:
    # Android's shell protocol still interprets arguments on the remote end.
    # Package is the only variable passed to it, so reject non-ID characters.
    if not isinstance(value, str) or len(value) > 255 or not _PACKAGE.fullmatch(value):
        raise AdbError('package')
    return value


def _parse_devices(text: str, endpoint: int) -> list[Device]:
    lines = text.splitlines()
    try:
        start = lines.index('List of devices attached') + 1
    except ValueError:
        raise AdbError('failure') from None
    result = []
    seen_serials, seen_transports = set(), set()
    for line in lines[start:]:
        if not line.strip():
            continue
        cols = line.split()
        if len(cols) < 2 or len(cols[0]) > 256 or not cols[0].isascii() or not cols[0].isprintable():
            raise AdbError('failure')
        serial, state = cols[:2]
        if state not in ('device', 'offline', 'unauthorized', 'recovery', 'bootloader', 'sideload'):
            state = 'unsupported'
        transports = [t[13:] for t in cols[2:] if t.startswith('transport_id:')]
        tid = transports[0] if len(transports) == 1 else ''
        if serial in seen_serials or (tid and tid in seen_transports):
            raise AdbError('changed')
        seen_serials.add(serial)
        seen_transports.add(tid)
        model = next((_safe(t[6:].replace('_', ' ')) for t in cols[2:] if t.startswith('model:')), '')
        kind = ('emulator' if re.fullmatch(r'emulator-[0-9]+', serial) else
                'physical' if any(t.startswith('usb:') for t in cols[2:]) else 'unknown')
        result.append(Device(serial, state, model, tid, kind, endpoint))
    return result


def _run(command, env, timeout, limit, cancelled=None) -> bytes:
    """Bound both output streams and lifetime, even for a stalled server."""
    if cancelled is not None and cancelled.is_set():
        raise AdbError('cancelled')
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    popen = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, shell=False, creationflags=flags,
                             cwd=str(Path(command[0]).parent), env=env)
    overflow = threading.Event()
    out, err = bytearray(), bytearray()

    def read(stream, dest, maximum):
        try:
            with stream:
                while chunk := stream.read1(65536):
                    if len(dest) + len(chunk) > maximum:
                        overflow.set()
                        return
                    dest.extend(chunk)
        except OSError:
            overflow.set()

    readers = [threading.Thread(target=read, args=args, daemon=True)
               for args in ((popen.stdout, out, limit), (popen.stderr, err, 65536))]
    deadline = time.monotonic() + timeout
    try:
        for thread in readers:
            thread.start()
        while popen.poll() is None or any(t.is_alive() for t in readers):
            if cancelled is not None and cancelled.is_set():
                raise AdbError('cancelled')
            if overflow.is_set():
                raise AdbError('failure')
            if time.monotonic() > deadline:
                raise AdbError('timeout')
            for thread in readers:
                thread.join(.01)
            if all(not t.is_alive() for t in readers) and popen.poll() is None:
                time.sleep(.005)
        if overflow.is_set():
            raise AdbError('failure')
    finally:
        if popen.poll() is None:
            popen.kill()
            try:
                popen.wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
    if popen.returncode:
        msg = bytes(err).lower()
        if b'unauthorized' in msg:
            raise AdbError('unauthorized')
        if b'offline' in msg:
            raise AdbError('offline')
        if b'not found' in msg or b'disconnected' in msg or b'no devices' in msg:
            raise AdbError('changed')
        if b'unknown option' in msg:
            raise AdbError('unsupported')
        raise AdbError('failure')
    return bytes(out)


# dumpsys variants used by AOSP differ between Android releases. Only retain
# the current window identity, user and geometry. Never log titles or lists.
_WINDOW = re.compile(r'(?m)^[ \t]*Window #\d+ Window\{([^\r\n}]+)\}:?[ \t]*\r?$')
_CURRENT = re.compile(r'(?m)^[ \t]*mCurrentFocus\s*=\s*([^\r\n]*)')
_FOCUSED = re.compile(r'(?m)^[ \t]*mFocusedApp\s*=\s*([^\r\n]*)')
_COMPONENT = re.compile(r'\bu(\d+)\s+([A-Za-z0-9_.]+)/([A-Za-z0-9_.$]+)')
_FRAME = re.compile(r'\b(?:mFrame|frame)=\[(-?\d{1,6}),(-?\d{1,6})]\[(-?\d{1,6}),(-?\d{1,6})]')
_BAR = re.compile(r'^(?:StatusBar|NavigationBar|Taskbar)(?:\d+)?$')
_SYSTEM = {
    'com.android.systemui', 'com.android.launcher', 'com.android.launcher3',
    'com.android.settings', 'com.android.packageinstaller', 'com.android.permissioncontroller',
    'com.google.android.permissioncontroller',
}


@dataclass(frozen=True)
class _Scene:
    profile: str
    package: str
    window: str
    bars: tuple
    frame: tuple
    rotation: tuple
    size: tuple


def _one(values, failure='focus'):
    found = set(values)
    if len(found) != 1:
        raise AdbError(failure)
    return found.pop()


def _component(value):
    match = _COMPONENT.search(value)
    if not match or not _PACKAGE.fullmatch(match[2]):
        raise AdbError('focus')
    return match[1], match[2]


def _visible(info):
    if re.search(r'\bisVisible(?:\(\))?=true\b', info):
        if re.search(r'\b(?:mHasSurface|isOnScreen)(?:\(\))?=false\b|\bmViewVisibility=0x[48]\b', info):
            raise AdbError('overlay')
        return True
    if re.search(r'\b(?:mHasSurface|isVisible|isOnScreen)(?:\(\))?=false\b', info):
        return False
    if re.search(r'\bmViewVisibility=0x[48]\b|\bmObscured=true\b', info):
        return False
    return bool(re.search(r'\b(?:mHasSurface|isVisible|isOnScreen)(?:\(\))?=true\b', info))


def _bar_bounds(rect, w, h):
    left, top, right, bottom = rect
    left, top, right, bottom = max(0, left), max(0, top), min(w, right), min(h, bottom)
    if (left >= right or top >= bottom or not (
            ((top == 0 or bottom == h) and bottom-top <= h*.2) or
            ((left == 0 or right == w) and right-left <= w*.2))):
        raise AdbError('overlay')
    return left, top, right, bottom


def _check_area(w, h, bars, frame):
    """Require the app to cover every pixel outside the redacted system bars."""
    if not 0 < w <= 16000 or not 0 < h <= 16000 or w*h > MAX_PIXELS:
        raise AdbError('image')
    area = QRegion(QRect(0, 0, w, h))
    for edge in bars:
        l, t, r, b = _bar_bounds(edge, w, h)
        area = area.subtracted(QRegion(QRect(l, t, r-l, b-t)))
    if area.isEmpty() or not frame:
        raise AdbError('overlay')
    l, t, r, b = frame
    if l >= r or t >= b or not area.subtracted(QRegion(QRect(l, t, r-l, b-t))).isEmpty():
        raise AdbError('overlay')
    return area


def _display_bars(displays):
    # The display info and the window list are sampled separately. Use the
    # union for redaction if a system bar became visible between samples.
    for line in displays.splitlines():
        if 'InsetsSource' not in line or not re.search(r'\b(?:mVisible|visible)=true\b', line):
            continue
        kind = re.search(r'\b(?:mType|type)=([A-Za-z_]+)', line)
        if not kind:
            continue
        key = kind[1].lower().replace('_', '').removeprefix('itype')
        if key == 'ime':
            raise AdbError('overlay')
        if key in ('statusbar', 'statusbars', 'navigationbar', 'navigationbars'):
            bounds = _FRAME.search(line)
            if not bounds:
                raise AdbError('overlay')
            yield tuple(map(int, bounds.groups()))


def _scene(windows, displays='') -> _Scene:
    combined = windows + '\n' + displays
    current = _one(_CURRENT.findall(combined))
    token = re.match(r'Window\{([^}]+)\}', current)
    if not token:
        raise AdbError('focus')
    owner = token[1]
    user, package = _component(owner)
    focused = _one(_FOCUSED.findall(combined))
    if _component(focused) != (user, package) or package in _SYSTEM:
        raise AdbError('focus')
    if re.search(r'\b(?:mKeyguardShowing|isKeyguardShowing|mShowingLockscreen|mDreamingLockscreen|'
                 r'mShowingDream|mDisplayFrozen)=true\b', combined):
        raise AdbError('overlay')
    headers = list(_WINDOW.finditer(windows))
    if len(headers) != len(re.findall(r'(?m)^[ \t]*Window #\d+\b', windows)):
        raise AdbError('focus')
    frame = None
    bars = set(_display_bars(displays))
    focused_id = re.search(r'ActivityRecord\{(\S+)', focused)
    for i, start in enumerate(headers):
        name = start[1]
        end = headers[i + 1].start() if i + 1 < len(headers) else len(windows)
        info = windows[start.end():end]
        if not _visible(info):
            continue
        if re.search(r'\bmDisplayId=[1-9]\d*\b', info):
            raise AdbError('overlay')
        win_frame = _FRAME.search(info)
        rect = tuple(map(int, win_frame.groups())) if win_frame else ()
        owner_id = re.search(r'\bmOwnerUid=[^\r\n]+?\bpackage=(\S+)', info)
        if name == owner:
            if frame is not None or (owner_id and owner_id[1] != package):
                raise AdbError('focus')
            activity = re.search(r'\bmActivityRecord=ActivityRecord\{(\S+)', info)
            if activity and (not focused_id or activity[1] != focused_id[1]):
                raise AdbError('focus')
            if re.search(r'\b(?:SECURE|FLAG_SECURE)\b|\bisSecure=true\b', info):
                raise AdbError('black')
            if re.search(r'\b(?:inMultiWindowMode|mInMultiWindowMode|isInMultiWindowMode)=true\b|'
                         r'\bmWindowingMode=(?:split|pinned|multi|freeform)|'
                         r'\bmActivityType=(?:home|recents|assistant|dream)\b', info):
                raise AdbError('overlay')
            frame = rect
            continue
        title = re.sub(r'^\S+\s+u\d+\s+', '', name)
        if _BAR.fullmatch(title):
            if not rect or (owner_id and owner_id[1] != 'com.android.systemui'):
                raise AdbError('overlay')
            bars.add(rect)
        elif (re.fullmatch(r'ScreenDecorOverlay(?:Top|Bottom|Left|Right)?', title)
              and owner_id and owner_id[1] == 'com.android.systemui'):
            continue
        else:
            # Another application, notification shade, keyboard, floating
            # panel or an unfamiliar visible surface. Fail closed.
            raise AdbError('overlay')
    if frame is None:
        raise AdbError('focus')
    rotations = tuple(sorted(set(re.findall(r'\b(?:mRotation|mCurrentRotation)=(?:ROTATION_)?(\d+)', combined))))
    sizes = re.findall(r'\bcur=(\d{1,6})x(\d{1,6})\b', combined)
    size = tuple(map(int, _one(sizes, 'rotation'))) if sizes else ()
    if size:
        _check_area(*size, bars, frame)
    elif not frame or any(rect[2]-rect[0] >= frame[2]-frame[0] and rect[3]-rect[1] >= frame[3]-frame[1]
                          for rect in bars):
        # Older AOSP builds expand StatusBar itself for notifications.
        raise AdbError('overlay')
    identity = owner + ('@' + focused_id[1] if focused_id else '')
    return _Scene(user, package, identity, tuple(sorted(bars)), frame, rotations, size)


def _decode(raw: bytes, scene: _Scene, target: Target) -> Shot:
    # Validate the PNG stream before Qt decodes it. A truncated pipe may
    # otherwise look like a partially valid screenshot.
    if (len(raw) > _PNG_LIMIT or not raw.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR') or
            not raw.endswith(b'\x00\x00\x00\x00IEND\xaeB\x60\x82')):
        raise AdbError('image')
    w, h = struct.unpack_from('>II', raw, 16)
    if not w or not h or max(w, h) > 16000 or w*h > MAX_PIXELS:
        raise AdbError('image')
    if scene.size and scene.size != (w, h):
        raise AdbError('rotation')
    pos = 8
    view = memoryview(raw)
    while pos < len(raw):
        if len(raw) - pos < 12:
            raise AdbError('image')
        length = struct.unpack_from('>I', raw, pos)[0]
        end = pos + 8 + length
        if (end + 4 > len(raw) or zlib.crc32(view[pos+4:end]) != struct.unpack_from('>I', raw, end)[0]
                or (raw[pos+4:pos+8] == b'IEND' and end + 4 != len(raw))):
            raise AdbError('image')
        pos = end + 4
    image = QImage.fromData(raw, 'PNG')
    if image.isNull() or (image.width(), image.height()) != (w, h):
        raise AdbError('image')
    # Keep full native dimensions and source coordinates. Make visible system
    # bars permanently opaque *before* the desktop UI can display this PNG.
    masks = tuple(_bar_bounds(rect, w, h) for rect in scene.bars)
    area = _check_area(w, h, masks, scene.frame)
    center = area.boundingRect()
    # Reject protected/fully dark app surfaces even when the bars are bright.
    if not any(area.contains(QPoint(x, y)) and (pixel := image.pixelColor(x, y)).alpha() > 0
               and pixel.value() > 16
               for x in range(center.left(), center.right()+1, max(1, center.width()//128))
               for y in range(center.top(), center.bottom()+1, max(1, center.height()//128))):
        raise AdbError('black')
    image = normalize(image)
    painter = QPainter(image)
    try:
        for left, top, right, bottom in masks:
            rect = QRect(left, top, right-left, bottom-top)
            painter.fillRect(rect, QColor('#101922'))
    finally:
        painter.end()
    return Shot(target, image_bytes(image), w, h, masks)


class Bridge:
    """Use a single local server and pin *every* device command by transport."""

    def __init__(self, path=None, *, port=5037, env=None):
        if type(port) is not int or not 1 <= port <= 65535:
            raise AdbError('port')
        self.path = _local(path) if path is not None else find_adb()
        self.port = port
        # The server is local. Avoid randomized hash() in persisted provenance.
        self._endpoint = port
        self._cancelled = threading.Event()
        keys = {'PATH', 'SYSTEMROOT', 'WINDIR', 'PATHEXT', 'TMP', 'TEMP', 'HOME', 'USERPROFILE',
                'HOMEDRIVE', 'HOMEPATH', 'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA',
                'ANDROID_USER_HOME', 'ANDROID_SDK_HOME'}
        self._env = {k: v for k, v in os.environ.items() if k.upper() in keys}
        for k, v in (env or {}).items():
            if k.upper() in keys | {'ADB_VENDOR_KEYS'}:
                self._env[k] = str(v)

    def cancel(self):
        """Permanently retire this instance. Only stop its own ADB client."""
        self._cancelled.set()

    def _active(self):
        if self._cancelled.is_set():
            raise AdbError('cancelled')

    def _call(self, *args, device=None, png=False):
        self._active()
        if not self.path:
            raise AdbError('adb')
        command = [self.path, '-P', str(self.port)]
        if device is not None:
            if not device.ready or self._endpoint != device._endpoint:
                raise AdbError('changed')
            command.extend(('-t', device.transport_id))
        command.extend(args)
        try:
            raw = _run(command, self._env, 12 if png else 6, _PNG_LIMIT if png else _TEXT_LIMIT,
                       self._cancelled)
        except FileNotFoundError:
            raise AdbError('adb') from None
        except (OSError, ValueError, RuntimeError):
            raise AdbError('failure') from None
        self._active()
        return raw if png else raw.decode('utf-8', errors='replace').replace('\r', '')

    def devices(self) -> list[Device]:
        return _parse_devices(self._call('devices', '-l'), self._endpoint)

    def _check(self, device):
        if not isinstance(device, Device) or device._endpoint != self._endpoint:
            raise AdbError('changed')
        if not device.ready:
            raise AdbError(device.state if device.state in ('offline', 'unauthorized') else 'unsupported')
        current = next((d for d in self.devices() if d.serial == device.serial), None)
        if current is not None and current.state in ('offline', 'unauthorized'):
            raise AdbError(current.state)
        if current != device:
            raise AdbError('changed')

    def _window(self, device):
        windows = self._call('shell', 'dumpsys', 'window', 'windows', device=device)
        displays = ''
        if not _CURRENT.search(windows) or not _FOCUSED.search(windows):
            displays = self._call('shell', 'dumpsys', 'window', 'displays', device=device)
        return _scene(windows, displays)

    def foreground(self, device: Device) -> str:
        self._check(device)
        scene = self._window(device)
        self._check(device)
        return scene.package

    def _app(self, device, package):
        report = self._call('shell', 'dumpsys', 'package', _package(package), device=device)
        match = re.search(r'(?m)^[ \t]*Package \[' + re.escape(package) + r'\]', report)
        if not match:
            raise AdbError('target')
        body = re.split(r'(?m)^[ \t]*Package \[', report[match.end():], maxsplit=1)[0]
        def get(regex):
            value = re.search(regex, body, re.MULTILINE)
            return _safe(value[1]) if value else ''
        return (get(r'^[ \t]*versionName=([^\n]*)'), get(r'^[ \t]*versionCode=(\d+)'),
                get(r'^[ \t]*lastUpdateTime=([^\n]*)'))

    def _details(self, device):
        def prop(name):
            return _safe(self._call('shell', 'getprop', name, device=device))
        model = prop('ro.product.model') or device.model
        android = prop('ro.build.version.release')
        emulator = prop('ro.kernel.qemu') or prop('ro.boot.qemu')
        kind = 'emulator' if emulator == '1' else device.kind
        # Emulator serials identify a local port, which can be reused by a
        # different AVD. Never retain or display the owner-chosen AVD name.
        name = ''
        if kind == 'emulator':
            name = prop('ro.boot.qemu.avd_name') or prop('ro.kernel.qemu.avd_name')
        avd = hashlib.sha256(name.encode('utf-8')).hexdigest() if name else ''
        return model, android, kind, avd

    def inspect(self, device: Device, package: str) -> Target:
        _package(package)
        self._check(device)
        scene = self._window(device)
        if scene.package != package:
            raise AdbError('focus')
        model, android, kind, avd = self._details(device)
        version, code, update = self._app(device, package)
        current = self._window(device)
        if current.package != package or current.profile != scene.profile:
            raise AdbError('focus')
        self._check(device)
        return Target(device, package, model, android, version, kind, code, scene.profile, update, avd)

    def capture(self, target: Target) -> Shot:
        if not isinstance(target, Target):
            raise AdbError('target')
        device = target.device
        _package(target.package)
        self._check(device)
        if self._details(device) != (target.model, target.android, target.kind, target._avd):
            raise AdbError('changed')
        build = (target.version, target.version_code, target._update)
        if self._app(device, target.package) != build:
            raise AdbError('target')
        before = self._window(device)
        if before.package != target.package or before.profile != target._profile:
            raise AdbError('focus')
        raw = self._call('exec-out', 'screencap', '-p', device=device, png=True)
        after = self._window(device)
        if after != before:
            raise AdbError('rotation')
        if self._app(device, target.package) != build:
            raise AdbError('target')
        self._check(device)
        try:
            shot = _decode(raw, before, target)
        except (OSError, ValueError, RuntimeError, struct.error):
            raise AdbError('image') from None
        self._active()
        return shot
