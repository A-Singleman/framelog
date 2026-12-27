"""Android help, recovery and identity checks. Local synthetic bridge only."""
import os,time,unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch
os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtWidgets import QApplication,QWidget
from PySide6.QtTest import QTest
from PySide6.QtCore import QCoreApplication,QEvent
from engine import new_case
from workspace import approve_owner
from android_capture import AndroidDialog
import adb5,i18n
from test_adb5 import Script, PACKAGE, DEVICES
app=QApplication.instance() or QApplication([])
class Android19(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n._select,i18n.language())
        i18n._select('en')
        self.fake=Script()
        self.enterContext(patch.object(adb5,'_local',return_value='test-platform/adb.exe'))
        self.enterContext(patch.object(adb5,'_run',side_effect=self.fake))
        self.studio=w=QWidget()
        w.adb_port=6107;w.current=2;w.dirty=False;w.images=[];w.adb_path='test-platform/adb.exe'
        w.data=dict(new_case(),revision=1,project='Sky Passage')
        approve_owner(w.data,'explicit')
        w.store=SimpleNamespace(current=lambda i:deepcopy(w.data))
        self.d=AndroidDialog(w)
        self.d.show()
        app.processEvents()
    def finish(self):
        until=time.monotonic()+5
        while self.d.worker and time.monotonic()<until:
            QTest.qWait(12)
        self.assertIsNone(self.d.worker)
    def tearDown(self):
        self.d.reject();self.finish()
        self.studio.deleteLater()
        QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
        app.processEvents()
    def choose(self):
        d=self.d
        d.scan();self.finish()
        d.devices.setCurrentIndex(1)
        d.consent.setChecked(True)
        d.package.setText(PACKAGE)
        return d
    def test_no_adb_and_empty_device_list_bilingual(self):
        d=self.d
        d.path.clear();d.reset()
        self.assertIn('ADB not found',d.status.text())
        self.assertFalse(d.capture.isEnabled())
        d.path.setText('test-platform/adb.exe')
        with patch.object(adb5.Bridge,'devices',return_value=[]):
            d.scan();self.finish()
        self.assertIn('No devices',d.status.text())
        i18n._select('zh');d.translate()
        self.assertIn('刷新',d.status.text())
        self.assertIn('选择',d.guide[1].text())
        self.assertFalse(d.consent.isEnabled())
    def test_two_models_unauthorized_offline_do_not_grant_consent(self):
        with patch.object(adb5.Bridge,'devices',return_value=adb5._parse_devices(DEVICES,6107)):
            d=self.d
            d.scan();self.finish()
        self.assertIsNone(d.devices.currentData())
        for j,state in [(1,'Emulator'),(5,'Device'),(4,'Unauthorized'),(3,'Offline')]:
            d.devices.setCurrentIndex(j)
            self.assertIn(state,d.devices.currentText())
            if j==5:self.assertIn('Physical',d.devices.currentText())
            self.assertFalse(d.consent.isChecked())
            self.assertFalse(d.capture.isEnabled())
            if j>2 and j<5:self.assertFalse(d.consent.isEnabled())
            else:
                self.assertIn('Test Phone',d.info.text())
                d.consent.click()
    def test_disconnected_preview_cannot_survive_reconnect(self):
        d=self.choose()
        d.take();self.finish()
        self.assertTrue(d.use.isEnabled())
        with patch.object(adb5.Bridge,'inspect',side_effect=adb5.AdbError('offline')):
            d.keep(False);self.finish()
        self.assertIsNone(d.shot)
        self.assertFalse(d.consent.isChecked())
        self.assertIsNone(d.devices.currentData())
        self.assertFalse(d.use.isEnabled())
        self.assertIn('offline',d.status.text().lower())
        self.assertIn('No image added',d.status.text())
        d.scan();self.finish()
        d.devices.setCurrentIndex(1)
        self.assertFalse(d.consent.isChecked())
        self.assertFalse(d.use.isEnabled())
    def test_overlay_retry_keeps_saved_record_untouched(self):
        d=self.choose();before=deepcopy(self.studio.data)
        with patch.object(adb5.Bridge,'capture',side_effect=adb5.AdbError('overlay')):
            d.take();self.finish()
        self.assertIn('No image added',d.status.text())
        self.assertFalse(d.use.isEnabled())
        d.take();self.finish()
        self.assertIsNotNone(d.shot)
        self.assertEqual(self.studio.data,before)
        self.assertFalse(self.studio.images)
