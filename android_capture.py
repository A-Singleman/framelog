from theme14 import skin, colour
"""Opt-in Android source. Device work runs off the UI thread, commits on the GUI thread."""
from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QDialog, QLabel, QLineEdit, QSpinBox, QFrame, QVBoxLayout,
    QHBoxLayout, QStackedWidget, QWidget, QFileDialog, QSizePolicy)
from adb5 import Bridge, AdbError, find_adb
from android_meta import build_name, append_capture, snapshot, first_mobile, validate_target
from panels import shell, action, horizontal, label, checkbox, divider, Photo, zoom_action, Choice
from workspace import now
from icons import icon
from i18n import tr, language, bind_language, localize


class Task(QThread):
    def __init__(self, owner, fn):
        super().__init__(owner)
        self.fn, self.error, self.value = fn, None, None

    def run(self):
        try:
            self.value = self.fn()
        except (ValueError, AdbError) as exc:
            self.error = exc
        except Exception:
            self.error = AdbError('failure')
        finally:
            self.fn = None


def source_text(kind):
    return {'emulator':tr('Emulator','模拟器'), 'physical':tr('Physical Device','真机')}.get(kind,tr('ADB device','ADB 设备'))


class AndroidDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.lock = snapshot(studio.current,studio.data)
        self.existing = first_mobile(studio.data)
        self.supplement = bool(studio.images)
        self.shot = self.worker = self.retest_index = self.notice = None
        self.step = ''
        self.discard = False
        self.setMinimumSize(740,520)
        shell(self,'Android capture','Android 取证',998,718)
        self.context.setText('FL-%04d   /   %s' % (studio.current, studio.data['project']))
        main = horizontal(self.body,18)
        self.body.setStretchFactor(main,1)
        self.settings = QWidget()
        self.settings.setFixedWidth(342)
        col = QVBoxLayout(self.settings)
        col.setContentsMargins(0,0,0,0)
        col.setSpacing(8)
        main.addWidget(self.settings)
        head = horizontal(col)
        head.addWidget(label('Android Debug Bridge','Android 调试桥','detail'))
        head.addStretch()
        self.locate = action('Choose adb.exe…','选择 adb.exe…',self.choose)
        self.locate.setObjectName('link')
        head.addWidget(self.locate)
        row = horizontal(col)
        self.path = QLineEdit(getattr(studio,'adb_path','') or find_adb())
        self.path.setPlaceholderText('platform-tools / adb.exe')
        self.path.setReadOnly(True)
        self.path.setCursorPosition(len(self.path.text()))
        self.path.setToolTip(self.path.text())
        row.addWidget(self.path,1)
        self.port = QSpinBox()
        self.port.setRange(1,65535)
        self.port.setValue(getattr(studio,'adb_port',5037))
        self.port.setFixedWidth(77)
        self.port.setButtonSymbols(QSpinBox.NoButtons)
        self.port.setAlignment(Qt.AlignCenter)
        self.port.setPrefix(': ')
        row.addWidget(self.port)
        col.addSpacing(5)
        row = horizontal(col)
        row.addWidget(label('Test device','测试设备','detail'))
        row.addStretch()
        self.refresh = action('Refresh devices','刷新设备',self.scan)
        self.refresh.setIcon(icon('retry', colour(self,'#2452c9')))
        self.refresh.setObjectName('link')
        row.addWidget(self.refresh)
        self.devices = Choice()
        self.devices.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.devices.view().setMinimumWidth(405)
        col.addWidget(self.devices)
        self.consent = checkbox('I have permission to test on this device.','我已获准在这台测试设备上取证。')
        col.addWidget(self.consent)
        col.addSpacing(4)
        row = horizontal(col)
        row.addWidget(label('App package','应用包名','detail'))
        row.addStretch()
        self.foreground = action('Read foreground app','读取前台应用',self.read_package)
        self.foreground.setObjectName('link')
        row.addWidget(self.foreground)
        self.package = QLineEdit(self.existing['package'] if self.existing else '')
        self.package.setPlaceholderText('com.example.app')
        self.package.setReadOnly(bool(self.existing))
        self.package.setMaxLength(255)
        self.foreground.setVisible(not self.existing)
        col.addWidget(self.package)
        self.capture = action('Capture screen','截取当前画面',self.take,True)
        self.capture.setIcon(icon('camera','white'))
        col.addWidget(self.capture)
        self.info = QLabel()
        self.info.setTextFormat(Qt.PlainText)
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(60)
        self.info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.info.setObjectName('muted')
        self.info.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        col.addWidget(self.info)
        col.addStretch()
        self.stack = QStackedWidget()
        main.addWidget(self.stack,1)
        empty=QFrame()
        skin(empty,'QFrame { background:#f3f6fa; border-radius:8px } QLabel {background:transparent}')
        self.stack.addWidget(empty)
        body = QVBoxLayout(empty)
        body.setContentsMargins(23,12,23,12)
        body.addStretch()
        header=horizontal(body)
        phone=QLabel()
        phone.setPixmap(icon('phone',colour(self,'#2452c9'),27).pixmap(27,27))
        header.addWidget(phone)
        header.addWidget(label('Capture from Android','从 Android 截图','title'),1)
        body.addSpacing(13)
        self.guide=[]
        for n in range(3):
            line=QLabel()
            line.setWordWrap(True)
            line.setTextFormat(Qt.PlainText)
            line.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            self.guide.append(line)
            body.addWidget(line)
        body.addSpacing(9)
        warning=label('ADB captures the full display. Only test a dedicated emulator or authorized test device. Review the image before saving.',
                      'ADB 会截取整块屏幕。仅使用专用模拟器或已授权的测试机，保存前请核对整张图。','muted')
        warning.setWordWrap(True)
        warning.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        body.addWidget(warning)
        body.addStretch()
        self.photo=Photo()
        self.stack.addWidget(self.photo)
        self.body.addWidget(divider())
        self.status=QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.body.addWidget(self.status)
        foot=horizontal(self.body)
        self.zoom=zoom_action(self.photo)
        foot.addWidget(self.zoom)
        foot.addStretch()
        self.cancel=action('Cancel','取消',self.reject)
        foot.addWidget(self.cancel)
        self.use=action('Save candidate' if self.supplement else 'Save initial evidence',
                        '保存本机候选' if self.supplement else '保存为初测证据',lambda:self.keep(False),not self.supplement)
        foot.addWidget(self.use)
        self.retest=action('Save and retest','保存并复测',lambda:self.keep(True),True)
        foot.addWidget(self.retest)
        self.retest.setVisible(self.supplement and bool(studio.data['version'].strip()))
        self.port.valueChanged.connect(self.reset)
        self.devices.currentIndexChanged.connect(self.changed)
        self.package.textChanged.connect(self.clear_shot)
        self.consent.toggled.connect(self.clear_shot)
        bind_language(self,self.translate)
        self.reset()
        self.translate()

    def translate(self):
        self.port.setToolTip(tr('Local ADB server port','本机 ADB 服务端口'))
        self.port.setAccessibleName(self.port.toolTip())
        self.devices.setAccessibleName(tr('Select a dedicated test device','选择专用的测试设备'))
        self.package.setAccessibleName(tr('Target package','待测应用包名'))
        self.devices.blockSignals(True)
        for i in range(self.devices.count()):
            d=self.devices.itemData(i)
            if d:
                state={'device':tr('Ready','就绪') if d.ready else tr('Unsupported','需更新'),
                       'unauthorized':tr('Unauthorized','未授权'),'offline':tr('Offline','离线')}.get(d.state,tr('Unavailable','不可用'))
                desc=f'{state} · {source_text(d.kind)} · {d.serial}'
            else:
                desc=tr('Select a device','选择设备') if self.devices.count()>1 else tr('Refresh to list devices','刷新以列出设备')
            self.devices.setItemText(i,desc)
            self.devices.setItemData(i,desc+(' · '+d.model if d and d.model else ''),Qt.ToolTipRole)
        self.devices.blockSignals(False)
        self.render()

    def reset(self):
        self.step=''
        self.devices.blockSignals(True)
        self.devices.clear()
        self.devices.addItem('',None)
        self.devices.blockSignals(False)
        self.changed()
        self.translate()

    def choose(self):
        path,_=QFileDialog.getOpenFileName(self,tr('Select a trusted Android SDK tool','选择可信的 Android SDK 工具'),
                                           '', 'Android Debug Bridge (adb.exe)')
        if path:
            self.path.setText(path)
            self.path.setToolTip(path)
            self.reset()

    def changed(self):
        self.consent.setChecked(False)
        if not self.existing:self.package.clear()
        self.clear_shot()

    def clear_shot(self):
        self.shot=None
        self.notice=None
        self.photo.display(QImage(),reset=True)
        self.stack.setCurrentIndex(0)
        self.render()

    def render(self):
        d=self.devices.currentData()
        from html import escape
        self.devices.setToolTip('<qt>'+escape(self.devices.currentText())+'</qt>')
        selected=bool(d and d.ready)
        self.settings.setEnabled(not self.worker)
        self.consent.setEnabled(selected)
        self.foreground.setEnabled(selected and self.consent.isChecked())
        self.capture.setEnabled(selected and self.consent.isChecked() and bool(self.package.text().strip()))
        self.zoom.setVisible(bool(self.shot))
        self.use.setEnabled(bool(self.shot and not self.worker))
        self.retest.setEnabled(bool(self.shot and not self.worker and build_name(self.shot.target)!=self.studio.data['version']))
        self.retest.setToolTip(tr('Retesting requires a different app build.','复测需要与初测不同的应用版本。'))
        self.info.clear()
        steps=(tr('Choose SDK platform-tools / adb.exe, then refresh devices.',
                  '选择 SDK 中 platform-tools 下的 adb.exe，然后刷新设备。'),
               tr('Select the device and confirm permission.','选择测试设备并确认授权。'),
               tr('Open the same app full screen. Close the keyboard and overlays before capture.',
                  '全屏打开同一应用，关闭键盘和悬浮窗后再截图。') if self.existing else
               tr('Open the app full screen. Hide the keyboard, read the foreground package and capture.',
                  '全屏打开应用，收起键盘，读取前台应用包名后截图。'))
        progress=0 if self.devices.count()==1 else (2 if self.consent.isChecked() else 1)
        for n,(line,step) in enumerate(zip(self.guide,steps)):
            line.setText(f'{n+1}   {step}')
            skin(line,('color:#2452c9;font-weight:600' if n==progress else 'color:#415675'))
        if d:
            self.info.setText(source_text(d.kind)+'   ·   '+(d.model or tr('Unknown model','型号未知'))+'\n'+d.serial)
        if self.shot:
            t=self.shot.target
            from timeline6 import direction, orientation
            screen=orientation({'orientation':direction(self.shot.width,self.shot.height)})
            model=t.model or tr('Unknown model','型号未知')
            build=build_name(t) or tr('Unknown build','构建未知')
            self.info.setText(f"{model}\n{source_text(t.kind)}   ·   Android {t.android or '—'}   ·   "
                              +tr('Build  ','构建  ')+build+'\n'
                              +f'{screen}   ·   {self.shot.width} × {self.shot.height} px')
        self.info.setToolTip('<qt>'+escape(self.info.text()).replace('\n','<br>')+'</qt>')
        bad=False
        if self.worker:
            msg=tr('Checking the selected source…','正在核对所选来源…') if not self.discard else tr('Discarding the pending result…','正在放弃本次结果…')
        elif self.notice:
            bad=True
            msg=self.notice.message(language()) if isinstance(self.notice,AdbError) else localize(str(self.notice))
            if self.step in ('capture','retest','save'):
                msg+=tr(' No image added.',' 本次未添加图片。')
        elif not self.path.text():
            bad=True
            msg=tr('ADB not found. Choose adb.exe in your trusted Android SDK platform-tools folder.', '未找到 ADB。请在可信的 Android SDK 的 platform-tools 目录选择 adb.exe。')
        elif self.shot:
            msg=tr('Saved candidates stay local until adopted. Check the device and any sensitive details.',
                   '候选仅保存在本机，明确采用后才能交付。请检查设备及敏感信息。') if self.supplement else tr(
                'This image sets the initial build and environment. Review sensitive details before delivery.',
                '此图会更新初测版本和环境。交付前请检查敏感内容。')
        elif d and not d.ready:
            bad=True
            msg=AdbError(d.state if d.state in ('unauthorized','offline') else 'unsupported').message(language())
        elif selected and self.consent.isChecked():
            if self.package.text().strip():
                msg=tr('Check the app package and keep the app full screen, then capture.',
                       '核对应用包名，保持待测应用全屏显示，然后截取画面。')
            else:
                msg=tr('Read the foreground app or enter its package name.',
                       '请读取前台应用或手动填写应用包名。')
        elif selected:
            msg=tr('Check the model and local ID, then confirm permission. Device IDs stay out of reports.',
                   '请核对型号和本机设备标识，并确认授权。设备标识不会写入报告。')
        elif self.devices.count()>1:msg=tr('Choose a test device. No device is selected automatically.','请选择测试设备，不会自动连接其他设备。')
        elif self.step=='scan':msg=tr('No devices. Start an emulator or connect an authorized test device, then refresh.',
                                         '没有检测到设备。请启动模拟器或连接已授权的测试机，然后刷新。')
        else:msg=tr('Refresh to list devices on this local ADB server.','刷新以查看本机 ADB 服务上的设备。')
        self.status.setText(msg)
        skin(self.status,'color:'+('#9a431f' if bad else '#415675')+';font-size:12px;')
        self.status.setToolTip(msg)

    def selection(self):
        return (self.path.text(),self.port.value(),self.devices.currentData(),self.consent.isChecked(),
                self.package.text().strip())

    def submit(self,step,fn):
        if self.worker:return
        self.initial_selection=self.selection()
        self.step=step
        self.worker=Task(self,fn)
        self.worker.finished.connect(self.complete)
        self.render()
        self.worker.start()

    def valid(self):
        return (not self.studio.dirty and self.lock==snapshot(self.studio.current,self.studio.data)
                and self.lock==snapshot(self.studio.current,self.studio.store.current(self.studio.current)))

    def complete(self):
        task,self.worker=self.worker,None
        task.deleteLater()
        if self.discard:
            super().reject()
            return
        try:
            if task.error:raise task.error
            if self.initial_selection!=self.selection() or not self.valid():raise AdbError('changed')
            if self.step=='scan':
                for dev in task.value:self.devices.addItem('',dev)
                self.path.setText(self.bridge.path)
                self.path.setToolTip(self.bridge.path)
                self.path.setCursorPosition(len(self.bridge.path))
                self.studio.adb_path=self.bridge.path
                self.studio.adb_port=self.port.value()
                self.translate()
            elif self.step=='package':
                self.package.setText(task.value)
            elif self.step=='capture':
                self.shot,self.stamp=task.value
                self.stack.setCurrentIndex(1)
                self.photo.display(QImage.fromData(self.shot.png,'PNG'),reset=True)
            else:
                if not self.shot or self.shot.target!=task.value:raise AdbError('target')
                append_capture(self.studio,self.lock,self.shot,self.stamp)
                if self.step=='retest':self.retest_index=len(self.studio.images)-1
                self.accept()
                return
        except Exception as ex:
            self.clear_shot()
            if isinstance(ex,AdbError) and ex.code in ('offline','changed','unauthorized'):
                # Invalidate the previous permission even for a reconnect to the same model.
                failed_step=self.step
                self.reset()
                self.step=failed_step
            self.notice=AdbError(ex.code) if isinstance(ex,AdbError) else str(ex)
        self.render()

    def scan(self):
        if self.worker:return
        self.reset()
        self.bridge=Bridge(self.path.text(),port=self.port.value())
        self.submit('scan',self.bridge.devices)

    def read_package(self):
        dev=self.devices.currentData()
        if not dev or not self.consent.isChecked() or self.worker:return
        self.package.clear()
        self.clear_shot()
        self.submit('package',lambda:self.bridge.foreground(dev))

    def take(self):
        dev=self.devices.currentData()
        if not dev or not self.consent.isChecked() or self.worker:return
        self.clear_shot()
        package=self.package.text().strip()
        data=self.studio.data
        def work():
            target=self.bridge.inspect(dev,package)
            validate_target(data,target)
            shot=self.bridge.capture(target)
            return shot,now()
        self.submit('capture',work)

    def keep(self,retest):
        if not self.shot or self.worker or not self.consent.isChecked():return
        t=self.shot.target
        if self.selection()!=(self.bridge.path,self.bridge.port,t.device,True,t.package):
            self.clear_shot()
            self.notice=AdbError('changed')
            self.render()
            return
        self.submit('retest' if retest else 'save',lambda:self.bridge.inspect(t.device,t.package))

    def reject(self):
        if self.worker:
            self.discard=True
            self.bridge.cancel()
            self.cancel.setEnabled(False)
            self.render()
            return
        super().reject()

    def closeEvent(self,event):
        if self.worker:
            self.reject()
            event.ignore()
        else:super().closeEvent(event)
