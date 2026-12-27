"""Synthetic ADB protocol tests. No device, ADB server or desktop is accessed."""
from dataclasses import replace
import os
import struct
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
import adb5


PACKAGE = 'org.example.orders'
MODEL = 'Test Phone'
DEVICES = '''List of devices attached
emulator-5554 device product:sdk model:Test_Phone device:generic transport_id:4
emulator-5556 device product:sdk model:Test_Phone device:generic transport_id:5
usb-demo-1 offline transport_id:6
usb-demo-2 unauthorized usb:1-1 transport_id:7
usb-demo-3 device usb:1-2 model:Test_Phone transport_id:8
127.0.0.1:6000 device model:Wireless_Test transport_id:9
'''
VERSION = '''Packages:
  Package [org.example.orders] (7ca5):
    versionCode=19 minSdk=23 targetSdk=30
    versionName=1.3.2-beta
    lastUpdateTime=2026-12-23 05:21:42
'''


def window_dump(w=360, h=780, *, package=PACKAGE, user=0, token='2fec', extra='', split=False):
    component = f'u{user} {package}/.HomeActivity'
    window = f'Window{{{token} {component}}}'
    nav = f'[0,{h-42}][{w},{h}]' if w < h else f'[{w-42},0][{w},{h}]'
    focus = (f'  mCurrentFocus={window}\n'
             f'  mFocusedApp=AppWindowToken{{8ac token=Token{{cfe ActivityRecord{{aa {component} t25}}}}}}\n'
             f'  Display: mDisplayId=0 init=360x780 cur={w}x{h}\n'
             f'  mRotation=ROTATION_{0 if w < h else 90}\n')
    windows = f'''WINDOW MANAGER WINDOWS (dumpsys window windows)
{extra}
  Window #4 Window{{e2c u0 InputMethod}}:
    mHasSurface=false isVisible=false
  Window #3 Window{{8da u0 StatusBar}}:
    mDisplayId=0
    mHasSurface=true mFrame=[0,0][{w},28] last=[0,0][{w},28]
    isVisible=true
  Window #2 Window{{8df u0 NavigationBar0}}:
    mDisplayId=0
    mHasSurface=true
    Frames: parent=[0,0][{w},{h}] display=[0,0][{w},{h}] frame={nav}
    isVisible=true
  Window #1 {window}:
    mDisplayId=0 mHasSurface=true isReadyForDisplay()=true
    mAttrs=ty=BASE_APPLICATION
    mFrame=[0,0][{w},{h}]
    isOnScreen=true
    isVisible=true
  Window #0 Window{{1ae u0 org.example.other/.OtherActivity}}:
    mDisplayId=0 mHasSurface=false
    isVisible=false
'''
    return (windows, focus) if split else (windows + focus, '')


def png(w=360, h=780, color='#49a3eb'):
    image = QImage(w, h, QImage.Format_RGBA8888)
    image.fill(color)
    image.setText('Author', 'SYNTHETIC-PRIVATE-TAG')
    image.setPixelColor(3, 5, Qt.white)
    image.setPixelColor(w-6, h-5, Qt.red)
    return adb5.image_bytes(image)


class Script:
    """Synthetic typed responses. Reject requests outside the read-only protocol."""

    def __init__(self):
        self.devices = DEVICES
        self.windows, self.displays = window_dump()
        self.props = {'ro.product.model': MODEL, 'ro.build.version.release': '11',
                      'ro.kernel.qemu': '1', 'ro.boot.qemu': '',
                      'ro.boot.qemu.avd_name': 'Virtual_Test_A', 'ro.kernel.qemu.avd_name': ''}
        self.package = VERSION
        self.png = png()
        self.calls = []
        self.after_screenshot = None
        self.tid = '4'
        self.port = '6107'

    def __call__(self, command, env, timeout, limit, cancelled=None):
        assert isinstance(command, list)
        assert command[:3] == ['test-platform/adb.exe', '-P', self.port]
        args = tuple(command[3:])
        self.calls.append(args)
        assert 0 < timeout <= 12
        if args == ('devices', '-l'):
            return self.devices.encode()
        assert args[:2] == ('-t', self.tid), args
        action = args[2:]
        if action == ('exec-out', 'screencap', '-p'):
            if self.after_screenshot:
                self.after_screenshot()
            return self.png
        if action[:2] == ('shell', 'getprop'):
            assert len(action) == 3
            return self.props[action[2]].encode()
        return {('shell', 'dumpsys', 'window', 'windows'): self.windows,
                ('shell', 'dumpsys', 'window', 'displays'): self.displays,
                ('shell', 'dumpsys', 'package', PACKAGE): self.package}[action].encode()

    @property
    def captures(self):
        return sum('screencap' in args for args in self.calls)


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.script = Script()
        self.enterContext(patch.object(adb5, '_local', return_value='test-platform/adb.exe'))
        self.enterContext(patch.object(adb5, '_run', side_effect=self.script))
        self.bridge = adb5.Bridge('test-platform/adb.exe', port=6107)
        self.rows = self.bridge.devices()
        self.device = self.rows[0]

    def fail_with(self, code, operation, *args):
        with self.assertRaises(adb5.AdbError) as raised:
            operation(*args)
        error = raised.exception
        self.assertEqual(error.code, code)
        self.assertTrue(error.message('en').isascii())
        self.assertFalse(error.message('zh-CN').isascii())
        self.assertNotIn(self.device.serial, error.en + error.zh)
        self.assertNotIn(PACKAGE, error.en + error.zh)

    def test_explicit_selection_no_device_poll_side_effects(self):
        self.assertEqual(self.script.calls, [('devices', '-l')])
        self.assertEqual([d.state for d in self.rows],
                         ['device', 'device', 'offline', 'unauthorized', 'device', 'device'])
        self.assertEqual(self.rows[0].model, self.rows[1].model)
        self.assertEqual(self.rows[0].kind, 'emulator')
        self.assertEqual(self.rows[4].kind, 'physical')
        self.assertEqual(self.rows[5].kind, 'unknown')
        self.assertNotIn(self.rows[0].serial, repr(self.rows))
        self.script.devices = 'List of devices attached\n\n'
        self.assertEqual(self.bridge.devices(), [])
        self.fail_with('changed', self.bridge.foreground, self.device)
        self.assertEqual(self.script.captures, 0)

    def test_bad_states_unsupported_server_and_duplicate_transport(self):
        self.fail_with('offline', self.bridge.inspect, self.rows[2], PACKAGE)
        self.fail_with('unauthorized', self.bridge.foreground, self.rows[3])
        self.script.devices = DEVICES.replace('transport_id:4', '')
        old = self.bridge.devices()[0]
        self.assertFalse(old.ready)
        self.fail_with('unsupported', self.bridge.foreground, old)
        self.script.devices = DEVICES.replace('transport_id:4', 'transport_id:5')
        self.fail_with('changed', self.bridge.devices)
        self.script.devices = DEVICES.replace('emulator-5554', 'emulator-5556')
        self.fail_with('changed', self.bridge.devices)
        self.script.devices = 'daemon disconnected'
        self.fail_with('failure', self.bridge.devices)
        self.assertEqual(self.script.captures, 0)

    def test_unauthorized_or_changed_server_cannot_reuse_selected_target(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        self.script.devices = DEVICES.replace('device product', 'unauthorized product')
        self.fail_with('unauthorized', self.bridge.capture, target)
        other = adb5.Bridge('test-platform/adb.exe', port=6111)
        self.fail_with('changed', other.capture, target)
        self.assertEqual(self.script.captures, 0)

    def test_no_variable_command_syntax_or_unscoped_calls(self):
        for bad in ('', 'com.example;foo', 'org.ex/.App', 'org.example --all', '-d',
                    'com.app\n', 'org.example.0', 'org.test|other', 'android', 'a.' + 'q'*255):
            self.fail_with('package', self.bridge.inspect, self.device, bad)
        for port in (True, 0, -1, 65536, '5037 --help', None):
            with self.assertRaises(adb5.AdbError):
                adb5.Bridge('adb.exe', port=port)
        bad = replace(self.device, transport_id='4 -d')
        self.fail_with('unsupported', self.bridge.foreground, bad)
        self.assertEqual(self.script.calls, [('devices', '-l')])

    def test_only_selected_transport_and_app_are_read(self):
        self.script.tid = '5'
        second = self.rows[1]
        self.script.windows, self.script.displays = window_dump(split=True)
        self.assertEqual(self.bridge.foreground(second), PACKAGE)
        self.assertFalse(any('package' in call for call in self.script.calls))
        target = self.bridge.inspect(second, PACKAGE)
        self.assertEqual((target.model, target.android, target.version, target.version_code),
                         (MODEL, '11', '1.3.2-beta', '19'))
        self.assertEqual(self.script.captures, 0)
        self.assertEqual(self.bridge.capture(target).target.device, second)
        self.assertEqual(self.script.captures, 1)

    def test_missing_optional_metadata_and_unsafe_model_are_not_invented(self):
        self.script.props.update({'ro.product.model': '<body>spoof',
                                  'ro.build.version.release': 'unknown'})
        self.script.package = VERSION.replace('1.3.2-beta', 'null')
        target = self.bridge.inspect(self.device, PACKAGE)
        self.assertEqual((target.model, target.android, target.version), (MODEL, '', ''))
        self.script.package = VERSION.replace(PACKAGE, 'org.example.other')
        self.fail_with('target', self.bridge.inspect, self.device, PACKAGE)

    def test_portrait_landscape_and_reinspection_retain_native_pixels(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        for w, h in ((360, 780), (780, 360), (1080, 1920), (1440, 3120)):
            with self.subTest(w=w, h=h):
                self.script.png = png(w, h)
                self.script.windows, _ = window_dump(w, h, token='ab03')
                shot = self.bridge.capture(target)
                self.assertEqual((shot.width, shot.height), (w, h))
                self.assertEqual(len(shot.redactions), 2)
                image = QImage.fromData(shot.png)
                self.assertEqual(image.pixelColor(3, 5).name(), '#101922')
                self.assertEqual(image.pixelColor(w-6, h-5).name(), '#101922')
                self.assertEqual(image.pixelColor(w//2, h//2).name(), '#49a3eb')
                self.assertEqual(image.text('Author'), '')
                self.assertNotIn(b'SYNTHETIC-PRIVATE-TAG', shot.png)

    def test_wrong_app_user_or_mismatched_focus_is_never_captured(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        for dump in (window_dump(package=PACKAGE+'x')[0], window_dump(user=10)[0],
                     window_dump()[0].replace('mCurrentFocus=', 'mCurrentFocus=null\n'),
                     window_dump()[0].replace('aa u0 org.example.orders/', 'aa u0 org.other/')):
            self.script.windows = dump
            self.fail_with('focus', self.bridge.capture, target)
        self.assertEqual(self.script.captures, 0)

    def test_visible_overlay_keyboard_and_split_screen_rejected(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        for title in ('NotificationShade', 'InputMethod', 'Toast', 'org.other/.Home'):
            extra = f'  Window #5 Window{{aaaa u0 {title}}}:\n    mHasSurface=true isVisible=true'
            self.script.windows = window_dump(extra=extra)[0]
            self.fail_with('overlay', self.bridge.capture, target)
        self.script.windows = window_dump()[0].replace('[360,28]', '[360,780]')
        self.fail_with('overlay', self.bridge.capture, target)
        self.script.windows = window_dump()[0].replace('ty=BASE_APPLICATION', 'ty=BASE_APPLICATION FLAG_SECURE')
        self.fail_with('black', self.bridge.capture, target)
        self.assertEqual(self.script.captures, 0)

    def test_disconnected_reconnected_and_wrong_build_before_capture(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        for dump in (DEVICES.replace('transport_id:4', 'transport_id:17'),
                     DEVICES.replace('emulator-5554', 'emulator-6666'),
                     'List of devices attached\n'):
            self.script.devices = dump
            self.fail_with('changed', self.bridge.capture, target)
        self.script.devices = DEVICES
        self.script.props['ro.build.version.release'] = '12'
        self.fail_with('changed', self.bridge.capture, target)
        self.script.props['ro.build.version.release'] = '11'
        for key in ('19', '1.3.2-beta', '05:21:42'):
            self.script.package = VERSION.replace(key, '08')
            self.fail_with('target', self.bridge.capture, target)
        self.assertEqual(self.script.captures, 0)

    def test_no_result_on_inflight_app_window_rotation_or_device_change(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        changed = (
            ('rotation', 'windows', window_dump(package='org.other')[0]),
            ('rotation', 'windows', window_dump(token='aa32')[0]),
            ('rotation', 'windows', window_dump(780, 360)[0]),
            ('target', 'package', VERSION.replace('19', '20')),
            ('changed', 'devices', DEVICES.replace('transport_id:4', 'transport_id:14')),
            ('offline', 'devices', DEVICES.replace('device product', 'offline product')),
        )
        for code, attr, value in changed:
            with self.subTest(code=code, attr=attr):
                original = getattr(self.script, attr)
                self.script.after_screenshot = lambda: setattr(self.script, attr, value)
                self.fail_with(code, self.bridge.capture, target)
                setattr(self.script, attr, original)
        self.assertEqual(self.script.captures, len(changed))

    def test_same_emulator_port_and_model_different_avd_is_rejected(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        self.assertTrue(target._avd)
        self.assertNotIn('Virtual_Test_A', repr(target) + target._avd)
        self.script.props['ro.boot.qemu.avd_name'] = 'Virtual_Test_B'
        self.fail_with('changed', self.bridge.capture, target)
        self.script.props['ro.boot.qemu.avd_name'] = ''
        self.fail_with('changed', self.bridge.capture, target)
        self.assertEqual(self.bridge.inspect(self.device, PACKAGE)._avd, '')
        self.script.props['ro.kernel.qemu.avd_name'] = 'Virtual_Test_A'
        self.assertEqual(self.bridge.inspect(self.device, PACKAGE), target)
        self.assertEqual(self.script.captures, 0)

    def test_cancelled_bridge_never_returns_or_requests_another_image(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        self.script.after_screenshot = self.bridge.cancel
        self.fail_with('cancelled', self.bridge.capture, target)
        self.fail_with('cancelled', self.bridge.capture, target)
        self.fail_with('cancelled', self.bridge.devices)
        self.assertEqual(self.script.captures, 1)

    def test_non_png_truncation_crc_corruption_dimensions_and_black_screen(self):
        target = self.bridge.inspect(self.device, PACKAGE)
        original = self.script.png
        for sample in (b'', b'error', original[:-1], original + b'noise',
                       original[:16]+struct.pack('>I', 90000)+original[20:],
                       original[:56]+bytes([original[56] ^ 1])+original[57:]):
            self.script.png = sample
            self.fail_with('image', self.bridge.capture, target)
        self.script.png = png(780, 360)
        self.fail_with('rotation', self.bridge.capture, target)
        for color in ('#000000', '#080808', Qt.transparent):
            self.script.png = png(color=color)
            self.fail_with('black', self.bridge.capture, target)

    def test_missing_tool_no_server_redirect_or_raw_errors(self):
        with patch.object(adb5, '_local', return_value=''):
            self.fail_with('adb', adb5.Bridge('missing').devices)
        env = {'ADB_SERVER_SOCKET': 'tcp:test:55', 'ANDROID_SERIAL': 'other',
               'ANDROID_ADB_SERVER_PORT': '6050', 'ADB_TRACE': 'all', 'HOME': 'fixture'}
        with patch.dict(os.environ, env):
            bridge = adb5.Bridge('test-platform/adb.exe', port=6107, env=env)
            self.assertEqual(bridge._env['HOME'], 'fixture')
            self.assertFalse((set(env) - {'HOME'}) & set(bridge._env))
        with patch.object(adb5, '_run', side_effect=OSError('synthetic private path')):
            self.fail_with('failure', self.bridge.devices)


if __name__ == '__main__':
    unittest.main()
