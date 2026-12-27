"""RC5 privacy review regressions. Synthetic images, independent temporary workspaces."""
from contextlib import ExitStack
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QImage, QKeyEvent
from PySide6.QtWidgets import QInputDialog, QMessageBox
from PySide6.QtTest import QTest

from acceptance import draw
from framelog import Studio
import i18n
from panels import Delivery, Photo, Retest, Review, zoom_action
from publication import build
from test_audit import APP, issue, solid
from workspace import Store, confirmed, evidence, pending_reviews, validate_delivery


PINK = '#db4093'
MASK = ['mask', .3, .3, .7, .7]


class RedactionGate(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='privacy5-')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root/'privacy.sqlite3'
        hooks = ExitStack()
        self.addCleanup(hooks.close)
        self.addCleanup(i18n._select, i18n.language())
        hooks.enter_context(patch.object(i18n,'_preference',self.root/'.framelog-language'))
        self.warning = hooks.enter_context(patch('panels.warning'))
        i18n._select('en')
        self.w = self.open()
        self.addCleanup(self.shutdown)
        self.clean = self.w.store.insert(issue('NORTH'),[solid()])
        self.foreign = self.w.store.insert(issue('NORTH Labs'),[solid()])
        self.id = self.w.store.insert(issue('NORTH'),[solid(640,360,PINK)])
        self.w.open_case(self.id)

    def open(self):
        w = Studio(self.path,False)
        w.resize(1280,720)
        w.show()
        APP.processEvents()
        return w

    def shutdown(self):
        w = self.w
        self.assertTrue(w.close())
        w.deleteLater()
        APP.sendPostedEvents(w,QEvent.DeferredDelete)

    def restart(self):
        self.w.open_case(self.clean)
        self.shutdown()
        self.w = self.open()
        self.w.open_case(self.clean)

    def chooser(self, batch=True):
        d = Delivery(self.w,True)
        d.show()
        APP.processEvents()
        self.assertNotIn(self.foreign,d.meta)
        self.assertEqual(d.selected(),[self.w.current])
        if batch:
            d.all_button.click()
            self.assertEqual(d.selected(),[self.clean,self.id])
        return d

    def generated(self,d):
        self.assertTrue(d.make.isEnabled())
        d.make.click()
        self.assertTrue(d.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(d.stack.currentIndex(),1,d.thread.error)

    def blocked(self, d, labels=('E01',)):
        APP.processEvents()
        self.assertFalse(d.make.isEnabled())
        self.assertTrue(d.review_bar.isVisible())
        self.assertTrue(d.open_review.isEnabled())
        self.assertEqual(d.review_picker.count(),len(labels))
        self.assertEqual([key for i,uid,key in d.review_targets],list(labels))
        for n,label in enumerate(labels):
            self.assertIn(f'FL-{self.id:04}',d.review_picker.itemText(n))
            self.assertIn(label,d.review_picker.itemText(n))
        for fmt in (0,1,2):
            d.format.setCurrentIndex(fmt)
            d.prepare()
            self.assertIsNone(d.thread)
            self.assertEqual(d.stack.currentIndex(),0)
            self.assertIsNone(d.dest)
        d.format.setCurrentIndex(0)
        self.assertFalse(d.save.isVisible())
        d.write()
        self.assertIsNone(d.dest)

    def masked(self):
        self.w.tool('mask')
        draw(self.w.board,MASK[1:])
        self.assertTrue(self.w.persist())
        self.assertTrue(self.w.store.current(self.id)['review_required'])

    def review(self,d, *, confirm=True, expected=0):
        seen=[]
        def show(dlg):
            seen.append(dlg.selector.currentIndex())
            self.assertIn(f'FL-{self.id:04}',dlg.context.value)
            self.assertFalse(any(e.get('pending') for e in dlg.entries))
            if confirm:
                dlg.check()
            dlg.reject()
        with patch.object(Review,'exec',show):
            d.open_review.click()
        self.assertEqual(seen,[expected])
        self.warning.assert_not_called()
        APP.processEvents()

    def readback(self, d, color):
        self.generated(d)
        p = self.root/(str(self.w.store.current(self.id)['revision'])+'.zip')
        d.choose_destination = lambda *_:str(p)
        d.save.click()
        with ZipFile(p) as z:
            image = QImage.fromData(z.read(f'FL-{self.id:04}/evidence-01.png'))
            self.assertEqual(image.pixelColor(320,180).name(),color)
            self.assertNotIn(f'FL-{self.foreign:04}',z.read('report.md').decode())

    def test_clean_single_fast_path_then_mask_on_single(self):
        d = self.chooser(False)
        self.assertFalse(d.review_bar.isVisible())
        self.generated(d)
        d.close()
        self.masked()
        d=self.chooser(False)
        self.blocked(d)
        self.review(d,confirm=False)
        self.blocked(d)
        self.review(d)
        self.assertTrue(self.w.data['evidence'][0]['reviewed'])
        self.assertFalse(self.w.dirty)
        self.assertEqual(self.w.data,self.w.store.current(self.id))
        self.readback(d,'#101922')
        self.w.undo.click()
        self.assertEqual(self.w.board.marks,[])
        self.assertTrue(self.w.persist())
        self.blocked(self.chooser(False))

    def test_batch_after_clear_and_restart_then_confirm_unredacted(self):
        self.masked()
        d = self.chooser()
        self.review(d)
        d.close()
        with patch.object(self.w,'confirm',return_value=True):
            self.w.clearbtn.click()
        QTest.qWait(850)
        self.assertFalse(self.w.dirty)
        self.restart()
        row = self.w.store.current(self.id)
        self.assertTrue(row['review_required'])
        self.assertEqual(row['evidence'][0]['marks'],[])
        self.assertNotIn('reviewed_at',row['evidence'][0])
        self.assertNotIn('review_key',row['evidence'][0])
        d = self.chooser()
        self.blocked(d)
        d.lang.setCurrentIndex(1)
        d.scope.setText('Synthetic scope')
        d.ui_language.click()
        self.assertIn('简体中文',d.ui_language.text())
        self.assertIn('English',d.ui_language.text())
        self.assertEqual(d.lang.currentIndex(),1)
        self.blocked(d)
        self.review(d)
        self.assertEqual(d.selected(),[self.clean,self.id])
        self.assertEqual(self.w.current,self.clean)
        self.assertEqual(d.scope.text(),'Synthetic scope')
        self.readback(d,PINK)

    def test_reverse_before_save_then_reopen(self):
        self.w.tool('mask')
        draw(self.w.board,MASK[1:])
        self.w.undo.click()
        self.assertFalse(self.w.board.marks)
        self.restart()
        d = self.chooser()
        self.blocked(d)
        self.review(d)
        self.readback(d,PINK)

    def test_draw_wait_undo_reopen_without_historical_mark(self):
        self.w.tool('mask')
        draw(self.w.board,MASK[1:])
        QTest.qWait(850)
        self.assertFalse(self.w.dirty)
        self.w.undo.click()
        QTest.qWait(850)
        self.assertFalse(self.w.dirty)
        self.restart()
        self.blocked(self.chooser())

    def test_archiving_other_formal_image_and_filtering_candidate(self):
        row,ims=self.w.store.load(self.id)
        row['evidence'].extend([evidence('capture',pending=True),evidence('control',marks=[MASK])])
        self.w.store.save(self.id,row,ims+[solid(),solid()])
        self.w.open_case(self.id)
        self.w.jump(2)
        with patch.object(self.w,'confirm',return_value=True):
            self.w.drop_image()
        self.restart()
        row,ims=self.w.store.load(self.id)
        self.assertEqual([e['kind'] for e in row['evidence']],['initial','capture'])
        self.assertEqual(row['archived'][0]['marks'],[MASK])
        self.assertTrue(row['review_required'])
        d=self.chooser()
        self.blocked(d)
        self.review(d)
        self.assertFalse(self.w.store.current(self.id)['evidence'][1]['reviewed'])
        self.readback(d,PINK)

    def test_jump_to_later_image_preserves_number_after_retirement(self):
        self.masked()
        w=self.w
        for n in range(2):
            w.add_control()
            w.replace(solid())
        with patch.object(w,'confirm',return_value=True):
            w.jump(1)
            w.drop_image()
        d=self.chooser()
        self.blocked(d,('E01','E03'))
        d.review_picker.setCurrentIndex(1)
        self.review(d,expected=1)
        self.blocked(d)
        self.review(d)
        self.generated(d)
        self.assertIn(f'FL-{self.id:04}/evidence-03.png',d.archive.namelist())
        self.assertNotIn(f'FL-{self.id:04}/evidence-02.png',d.archive.namelist())

    def test_multi_issue_review_queue_changes_only_chosen_image(self):
        self.masked()
        w=self.w
        w.open_case(self.clean)
        w.tool('mask')
        draw(w.board,MASK[1:])
        self.assertTrue(w.persist())
        d=self.chooser()
        self.assertEqual([i for i,uid,key in d.review_targets],[self.clean,self.id])
        d.review_picker.setCurrentIndex(1)
        self.review(d)
        self.assertEqual([i for i,uid,key in d.review_targets],[self.clean])
        self.assertTrue(w.store.current(self.id)['evidence'][0]['reviewed'])
        self.assertFalse(w.store.current(self.clean)['evidence'][0]['reviewed'])
        self.assertFalse(d.make.isEnabled())

    def test_direct_bundle_and_loader_cannot_bypass_single(self):
        self.masked()
        row,ims=self.w.store.load(self.id)
        for lang in ('en','zh'):
            for brief in (True,False):
                for data in (ims,lambda:ims):
                    with self.assertRaisesRegex(ValueError,'FL-0004.*E01'):
                        build([(self.id,row,data)],lang,brief=brief)

    def test_removed_flag_or_detached_edit_cannot_reuse_a_review(self):
        self.masked()
        d=self.chooser()
        self.review(d)
        row,ims=self.w.store.load(self.id)
        row['evidence'][0]['marks'].clear()
        with self.assertRaisesRegex(ValueError,'E01'):
            validate_delivery(row,ims)
        row.pop('review_required')
        with self.assertRaisesRegex(ValueError,'E01'):
            build([(self.id,row,ims)])
        self.w.store.save(self.id,row)
        self.assertTrue(row['review_required'])
        self.assertFalse(row['evidence'][0]['reviewed'])
        self.assertNotIn('reviewed_at',row['evidence'][0])
        row.pop('review_required')
        self.w.store.save(self.id,row)
        with self.assertRaisesRegex(ValueError,'E01'):
            validate_delivery(*self.w.store.load(self.id))

    def test_never_open_a_former_clients_review(self):
        self.masked()
        self.restart()
        d=self.chooser()
        self.blocked(d)
        self.w.store.transfer(self.id,'NORTH','NORTH Labs')
        with patch.object(Review,'exec') as dialog:
            d.open_review.click()
            dialog.assert_not_called()
        self.warning.assert_called_once()
        self.assertTrue(pending_reviews(self.w.store.current(self.id)))
        self.assertFalse(d.make.isEnabled())

    def test_moving_unselected_anchor_stops_pending_review(self):
        self.masked()
        self.restart()
        d=self.chooser()
        d.rows.item(0).setCheckState(Qt.Unchecked)
        self.assertEqual(d.selected(),[self.id])
        self.w.store.transfer(self.clean,'NORTH','NORTH Labs')
        with patch.object(Review,'exec') as modal:
            d.open_review.click()
            modal.assert_not_called()
        self.warning.assert_called_once()
        self.assertFalse(d.make.isEnabled())

    def test_holding_ctrl_enter_does_not_confirm_the_next_image(self):
        self.masked()
        self.w.add_control()
        self.w.replace(solid())
        dlg=Review(self.w,self.w.data['evidence'],self.w.images,0)
        dlg.show()
        dlg.note.setFocus()
        APP.processEvents()
        QTest.keyClick(dlg.note,Qt.Key_Return,Qt.ControlModifier)
        self.assertEqual(dlg.selector.currentIndex(),1)
        repeat=QKeyEvent(QEvent.KeyPress,Qt.Key_Return,Qt.ControlModifier,'\r',True,2)
        APP.sendEvent(dlg.note,repeat)
        APP.processEvents()
        self.assertTrue(dlg.isVisible())
        self.assertFalse(dlg.entries[1]['reviewed'])
        self.assertEqual([name for uid,name in pending_reviews(self.w.data)],['E02'])
        dlg.close()

    def test_rename_while_reviewing_cancels_consent(self):
        self.masked()
        self.restart()
        d=self.chooser()
        def move(dlg):
            self.w.store.transfer(self.id,'NORTH','NORTH Labs')
            dlg.check()
        with patch.object(Review,'exec',move):
            d.open_review.click()
        self.warning.assert_called_once()
        self.assertTrue(pending_reviews(self.w.store.current(self.id)))
        self.assertFalse(d.make.isEnabled())

    def test_locked_db_does_not_approve_or_enable_preview(self):
        import sqlite3
        self.masked()
        d=self.chooser(False)
        blocker=sqlite3.connect(str(self.path))
        try:
            blocker.execute('BEGIN IMMEDIATE')
            with patch.object(Review,'exec',lambda dlg:dlg.check()):
                d.open_review.click()
            self.warning.assert_called_once()
        finally:
            blocker.rollback()
            blocker.close()
        self.blocked(d)
        self.assertFalse(self.w.store.current(self.id)['evidence'][0]['reviewed'])
        self.assertFalse(self.w.data['evidence'][0]['reviewed'])
        self.warning.reset_mock()
        self.review(d)
        self.readback(d,'#101922')

    def test_late_save_same_revision_rewrite_rejected(self):
        self.masked()
        self.restart()
        d=self.chooser()
        self.review(d)
        self.generated(d)
        db=self.w.store.db
        altered=self.w.store.current(self.id)
        altered['evidence'][0]['marks'].clear()
        with db:
            db.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(altered),self.id))
        path=self.root/'stale.zip'
        d.choose_destination=lambda *_:str(path)
        d.save.click()
        self.warning.assert_called_once()
        self.assertIsNone(d.dest)
        self.assertFalse(path.exists())

    def test_unsaved_overlay_change_cannot_save_an_old_preview(self):
        d=self.chooser()
        self.generated(d)
        self.w.tool('mask')
        draw(self.w.board,MASK[1:])
        self.assertTrue(self.w.dirty)
        path=self.root/'stale.zip'
        d.choose_destination=lambda *_:str(path)
        d.save.click()
        self.warning.assert_called_once()
        self.assertIsNone(d.dest)
        self.assertFalse(path.exists())

    def test_synthetic_mobile_source_switch_does_not_share_build_or_signature(self):
        # Exercise the form with synthetic source metadata, without calling ADB.
        from adb5 import Device, Shot, Target
        from android_meta import append_capture, snapshot
        from engine import image_bytes
        w=self.w
        model=issue('Synthetic mobile project')
        model['evidence']=[]
        i=w.store.insert(model,[])
        w.open_case(i)
        device=Device('local-transport-never-shown','device','LAB_MODEL','8','emulator')
        for n,(width,height,build) in enumerate(((360,640,'41'),(640,360,'42'),(360,640,''))):
            t=Target(device,'com.example.synthetic','LAB_MODEL','13','1.0' if build else '',
                     'emulator',build)
            shot=Shot(t,image_bytes(solid(width,height,PINK)),width,height)
            append_capture(w,snapshot(i,w.data),shot,f'2026-12-23T14:00:0{n}+08:00')
        dlg=Retest(w,w.data)
        dlg.show()
        APP.processEvents()
        self.assertEqual(dlg.material.count(),3)
        dlg.material.setCurrentIndex(1)
        self.assertEqual(dlg.version.text(),'1.0 (42)')
        self.assertTrue(dlg.version.isReadOnly() and dlg.env.isReadOnly())
        self.assertIn('640×360',dlg.material.currentText())
        self.assertIn('640×360',dlg.env.text())
        self.assertIn('com.example.synthetic',dlg.material.toolTip())
        self.assertNotIn(device.serial,dlg.material.toolTip())
        dlg.reviewer.setText('Simulation QA')
        dlg.material.setCurrentIndex(2)
        self.assertEqual(dlg.reviewer.text(),'')
        self.assertEqual(dlg.version.text(),'')
        self.assertFalse(dlg.version.isReadOnly())
        self.assertIn('360×640',dlg.env.text())
        dlg.version.setText('User-provided build')
        dlg.material.setCurrentIndex(0)
        self.assertFalse(dlg.env.isReadOnly())
        dlg.material.setCurrentIndex(2)
        self.assertEqual(dlg.version.text(),'User-provided build')
        dlg.material.setCurrentIndex(1)
        dlg.ui_language.click()
        self.assertIn('模拟器',dlg.material.currentText())
        self.assertIn('1.0 (42)',dlg.material.currentText())
        self.assertEqual(dlg.version.text(),'1.0 (42)')
        dlg.reviewer.setText('Simulation QA')
        dlg.result.setPlainText('Order still missing')
        dlg.conclusion.setCurrentIndex(dlg.conclusion.findData('persists'))
        dlg.ok.click()
        self.warning.assert_not_called()
        self.assertEqual(dlg.entry['android'],w.data['evidence'][1]['android'])
        self.assertEqual(dlg.entry['environment'],w.data['evidence'][1]['environment'])
        self.assertEqual(dlg.entry['version'],'1.0 (42)')
        self.assertEqual(dlg.entry['captured_at'],w.data['evidence'][1]['time'])
        self.assertEqual(dlg.entry['uid'],w.data['evidence'][1]['uid'])
        dlg.deleteLater()

    def mobile_shot(self, *, device_seed=1, code='42', app='com.example.demo',
                    serial='synthetic-local-only', transport='1', avd='Profile A', color=PINK):
        from adb5 import Device, Shot, Target
        from engine import image_bytes
        dev=Device(serial,'device','Lab A',transport,'emulator',device_seed)
        target=Target(dev,app,'Lab A','14','1.0','emulator',code,_profile='0',_avd=avd)
        return Shot(target,image_bytes(solid(360,640,color)),360,640)

    def append_shot(self,shot):
        from android_meta import append_capture, snapshot
        w=self.w
        ordinal=len(w.images)
        append_capture(w,snapshot(w.current,w.data),shot,f'2026-12-23T10:02:0{ordinal}+08:00')

    def mobile_issue(self):
        w=self.w
        d=issue('NORTH')
        d['evidence']=[]
        i=w.store.insert(d,[])
        w.open_case(i)
        self.append_shot(self.mobile_shot())
        return i

    def test_replace_mobile_primary_clears_the_old_app_and_version(self):
        i=self.mobile_issue()
        w=self.w
        original=w.data['evidence'][0]['uid']
        with patch.object(w,'confirm',return_value=True):
            w.replace(solid(240,360,'#31a162'))
        w.open_case(i)
        self.assertEqual(w.data['archived'][0]['uid'],original)
        self.assertEqual(w.data['archived'][0]['android']['package'],'com.example.demo')
        self.assertNotIn('android',w.data['evidence'][0])
        for key in ('environment','version'):
            self.assertEqual(w.data[key],'')
            self.assertEqual(w.data['evidence'][0][key],'')
            self.assertEqual(w.fields[key].text(),'')
            self.assertFalse(w.fields[key].isReadOnly())
        with self.assertRaises(ValueError):
            build([(i,*w.store.load(i))])
        w.fields['version'].setText('User-entered version')
        w.fields['environment'].setText('Manual reference')
        self.assertTrue(w.save())
        self.append_shot(self.mobile_shot(app='com.other.app',serial='other',color='#3985b1'))
        with patch.object(w,'confirm',return_value=True):
            w.adopt()
        with ZipFile(BytesIO(build([(i,*w.store.load(i))]))) as z:
            text=z.read('report.md').decode()
            self.assertIn('com.other.app',text)
            self.assertIn('Manual reference',text)
            self.assertNotIn('com.example.demo',text)

    def test_replace_mobile_candidate_never_borrows_primary_build(self):
        i=self.mobile_issue()
        w=self.w
        self.append_shot(self.mobile_shot(code='43',color='#13669c'))
        uid=w.data['evidence'][1]['uid']
        with patch.object(w,'confirm',return_value=True):
            w.replace(solid(200,240,'#ff5588'))
        w.open_case(i)
        self.assertEqual(w.data['archived'][0]['uid'],uid)
        replacement=w.data['evidence'][1]
        self.assertTrue(replacement['pending'])
        self.assertNotIn('android',replacement)
        self.assertNotEqual(replacement['uid'],uid)
        with ZipFile(BytesIO(build([(i,*w.store.load(i))]))) as z:
            self.assertNotIn(f'FL-{i:04}/evidence-02.png',z.namelist())
        w.jump(1)
        with patch.object(w,'confirm',return_value=True):
            w.adopt()
        d=w.store.current(i)
        self.assertEqual(d['evidence'][1]['kind'],'control')
        self.assertEqual(d['evidence'][1]['version'],'')
        self.assertEqual(d['evidence'][1]['environment'],'')
        self.assertEqual(d['evidence'][0]['version'],'1.0 (42)')

    def test_manual_related_image_does_not_copy_android_identity(self):
        i=self.mobile_issue()
        w=self.w
        for mode in ('case','reuse','steps'):
            with self.subTest(mode=mode):
                w.open_case(i)
                if mode=='case':
                    w.image_case(solid(),'Import')
                else:
                    w.new_related(steps=mode=='steps')
                    w.replace(solid())
                self.assertNotEqual(w.current,i)
                self.assertTrue(confirmed(w.data))
                self.assertEqual(w.data['project'],'NORTH')
                self.assertEqual(w.data['version'],'')
                self.assertEqual(w.data['environment'],'')
                self.assertEqual(w.data['evidence'][0]['version'],'')
                self.assertEqual(w.data['evidence'][0]['environment'],'')
                self.assertNotIn('android',w.data['evidence'][0])
                self.assertNotIn('com.example.demo',json.dumps(w.data))
        self.assertEqual(w.store.current(i)['evidence'][0]['android']['package'],'com.example.demo')

    def test_manual_retest_cannot_inherit_android_environment(self):
        self.mobile_issue()
        w=self.w
        dlg=Retest(w,w.data)
        dlg.attach(solid(320,240,'#179365'))
        self.check_manual_retest(dlg)

    def test_replaced_candidate_retest_cannot_inherit_android_environment(self):
        self.mobile_issue()
        w=self.w
        self.append_shot(self.mobile_shot(code='43',color='#13669c'))
        with patch.object(w,'confirm',return_value=True):
            w.replace(solid(320,240,'#179365'))
        self.append_shot(self.mobile_shot(code='44',color='#17729d'))
        dlg=Retest(w,w.data)
        dlg.material.setCurrentIndex(2)
        self.assertTrue(dlg.env.isReadOnly())
        self.assertIn('com.example.demo',dlg.env.text())
        dlg.material.setCurrentIndex(1)
        self.check_manual_retest(dlg)

    def check_manual_retest(self,dlg):
        self.assertEqual(dlg.env.text(),'')
        self.assertFalse(dlg.env.isReadOnly())
        self.assertFalse(dlg.version.isReadOnly())
        dlg.version.setText('2.0')
        dlg.result.setPlainText('Synthetic retest unexpected')
        dlg.reviewer.setText('Lab QA')
        dlg.conclusion.setCurrentIndex(dlg.conclusion.findData('persists'))
        dlg.ok.click()
        self.warning.assert_called_once()
        self.assertFalse(hasattr(dlg,'entry'))
        self.warning.reset_mock()
        dlg.env.setText('Manual test rig')
        dlg.ok.click()
        self.warning.assert_not_called()
        self.assertEqual(dlg.entry['environment'],'Manual test rig')
        self.assertNotIn('android',dlg.entry)
        self.assertNotIn('com.example.demo',json.dumps(dlg.entry))
        dlg.deleteLater()

    def test_second_bridge_or_same_model_cannot_claim_first_source(self):
        i=self.mobile_issue()
        self.restart()
        w=self.w
        w.open_case(i)
        d=w.store.current(i)
        for change in ({'device_seed':2}, {'device_seed':2,'transport':'9'}, {'app':'com.other.app'},
                       {'avd':'Profile B'}, {'serial':'same-model-another-serial'}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.append_shot(self.mobile_shot(code='43',**change))
            self.assertEqual(w.store.current(i),d)
            self.assertEqual(len(w.images),1)

    def test_same_package_upgrade_retest_binds_new_code_and_old_screen(self):
        i=self.mobile_issue()
        self.restart()
        w=self.w
        w.open_case(i)
        first=w.store.current(i)['evidence'][0]
        self.append_shot(self.mobile_shot(code='43',color='#13669c'))
        candidate=w.store.current(i)['evidence'][1]
        def sign(dialog):
            self.assertEqual(dialog.index,1)
            self.assertEqual(dialog.version.text(),'1.0 (43)')
            self.assertTrue(dialog.version.isReadOnly())
            dialog.reviewer.setText('Simulation QA')
            dialog.result.setPlainText('Order still missing')
            dialog.conclusion.setCurrentIndex(dialog.conclusion.findData('persists'))
            dialog.ok.click()
            return dialog.isHidden() and hasattr(dialog,'entry')
        with patch.object(Retest,'exec',sign):
            w.retest()
        self.warning.assert_not_called()
        w.open_case(i)
        d=w.store.current(i)
        self.assertEqual(d['evidence'][0],first)
        retest=d['evidence'][1]
        self.assertEqual(retest['kind'],'retest')
        self.assertEqual(retest['android'],candidate['android'])
        self.assertEqual(retest['uid'],candidate['uid'])
        self.assertEqual(retest['number'],2)
        self.assertEqual(retest['android']['device'],first['android']['device'])
        self.assertEqual(retest['version'],'1.0 (43)')
        with ZipFile(BytesIO(build([(i,*w.store.load(i))]))) as z:
            text=z.read('report.md').decode()
            self.assertNotIn('synthetic-local-only',text)
            self.assertNotIn(first['android']['device'],text)
            for n,color in ((1,PINK),(2,'#13669c')):
                data=z.read(f'FL-{i:04}/evidence-{n:02}.png')
                self.assertEqual(QImage.fromData(data).pixelColor(180,320).name(),color)

    def assert_copy_fails_closed(self,i):
        w=self.w
        original=w.store.current(i)
        # A voluntary review before a later concurrent redaction cannot
        # count as approval for this recovered copy.
        dlg=Review(w,w.data['evidence'],w.images,0)
        dlg.check()
        w.touch()
        self.assertTrue(w.persist())
        self.assertTrue(w.data['evidence'][0]['reviewed'])
        other=Store(self.path)
        try:
            saved=other.current(i)
            saved['evidence'][0]['marks']=[MASK]
            other.save(i,saved)
        finally:
            other.db.close()
        w.fields['title'].setPlainText('My concurrent edits')
        with patch.object(QMessageBox,'warning',return_value=QMessageBox.Ok):
            self.assertFalse(w.save())
        with patch.object(w,'confirm',return_value=True):
            w.save_copy()
            clone=w.current
            self.assertNotEqual(clone,i)
            self.assertFalse(confirmed(w.data))
            self.assertTrue(w.save())
        w.open_case(self.clean)
        w.open_case(clone)
        self.assertTrue(confirmed(w.data))
        self.assertEqual(w.data['title'],'My concurrent edits')
        self.assertEqual(w.data['project'],original['project'])
        self.assertEqual(w.store.current(i)['evidence'][0]['marks'],[MASK])
        self.assertFalse(w.data['evidence'][0]['reviewed'])
        self.assertNotIn('reviewed_at',w.data['evidence'][0])
        self.assertTrue(pending_reviews(w.data))
        with self.assertRaisesRegex(ValueError,'E01'):
            build([(clone,*w.store.load(clone))])
        self.id=clone
        export=self.chooser(False)
        self.blocked(export)
        self.review(export)
        self.generated(export)
        self.assertEqual(export.selected(),[clone])
        self.assertEqual(w.store.current(i)['evidence'][0]['marks'],[MASK])

    def test_recovered_desktop_copy_requires_new_privacy_review(self):
        self.assert_copy_fails_closed(self.id)

    def test_recovered_mobile_copy_requires_new_privacy_review(self):
        self.assert_copy_fails_closed(self.mobile_issue())

    def test_unmasked_android_transfer_requires_destination_review(self):
        w=self.w
        self.id=self.mobile_issue()
        self.assertFalse(pending_reviews(w.data))
        with patch.object(w,'confirm',return_value=True), patch.object(
                QInputDialog,'getText',return_value=('MOBILE DESTINATION',True)):
            w.move_project()
        self.assertEqual(w.data['owner_project'],'MOBILE DESTINATION')
        self.assertTrue(pending_reviews(w.data))
        self.restart()
        w=self.w
        w.open_case(self.id)
        with self.assertRaisesRegex(ValueError,'E01'):
            build([(self.id,*w.store.load(self.id))])
        d=self.chooser(False)
        self.blocked(d)
        self.review(d)
        self.generated(d)
        self.assertEqual(d.selected(),[self.id])
        self.assertIn('MOBILE DESTINATION',d.md.toPlainText())
        self.assertNotIn('NORTH',d.md.toPlainText())


class PreviewReading(unittest.TestCase):
    """Review and delivery previews share the same physical-pixel viewer."""
    def setUp(self):
        self.viewer=Photo()
        self.button=zoom_action(self.viewer)
        self.addCleanup(self.viewer.deleteLater)
        self.addCleanup(self.button.deleteLater)
        self.addCleanup(self.viewer.close)
        self.viewer.resize(512,300)
        self.viewer.show()
        APP.processEvents()

    def test_width_reading_and_actual_pixels(self):
        photo=self.viewer
        im=solid(1440,3120,PINK)
        photo.display(im)
        APP.processEvents()
        self.assertEqual(photo.mode,'fit')
        self.assertTrue(self.button.isEnabled())
        self.assertNotIn('100%',self.button.text())
        self.assertLessEqual(photo.view.height(),photo.viewport().height())
        self.button.options['width'].trigger()
        APP.processEvents()
        self.assertEqual(photo.mode,'width')
        self.assertEqual(photo.horizontalScrollBar().maximum(),0)
        self.assertGreater(photo.verticalScrollBar().maximum(),0)
        self.assertGreater(photo.view.width(),photo.viewport().width()-21)
        QTest.keyClick(photo,Qt.Key_End)
        self.assertEqual(photo.verticalScrollBar().value(),photo.verticalScrollBar().maximum())
        QTest.keyClick(photo,Qt.Key_Home)
        self.assertEqual(photo.verticalScrollBar().value(),0)
        QTest.mouseClick(photo.view,Qt.LeftButton)
        APP.processEvents()
        self.assertTrue(photo.zoomed)
        self.assertEqual(photo.view.pixmap().size(),im.size())
        self.assertEqual(photo.view.pixmap().devicePixelRatioF(),photo.devicePixelRatioF())
        self.assertEqual(photo.pixel_ratio,1.)
        self.assertIn('100%',self.button.text())
        self.assertGreater(photo.verticalScrollBar().value(),0)
        photo.display(im,reset=True)
        self.assertEqual(photo.verticalScrollBar().value(),0)
        self.assertEqual(photo.horizontalScrollBar().value(),0)
        QTest.keyClick(photo,Qt.Key_0)
        APP.processEvents()
        self.assertEqual(photo.mode,'fit')
        self.assertFalse(photo.zoomed)
        self.assertEqual(photo.verticalScrollBar().maximum(),0)
        QTest.keyClick(photo,Qt.Key_W)
        self.assertEqual(photo.mode,'width')
        QTest.keyClick(photo,Qt.Key_1)
        self.assertTrue(photo.zoomed)
        photo.display(QImage())
        self.assertFalse(self.button.isEnabled())
        self.assertTrue(photo.view.pixmap().isNull())

    def test_extreme_portrait_never_allocates_unbounded_scaled_image(self):
        photo=self.viewer
        im=solid(1,16000)
        photo.display(im)
        photo.fit_width()
        APP.processEvents()
        self.assertTrue(photo.zoomed)
        self.assertEqual(photo.view.pixmap().size(),im.size())
        self.assertIn('1:1',self.button.text())


if __name__=='__main__':
    unittest.main(verbosity=2)
