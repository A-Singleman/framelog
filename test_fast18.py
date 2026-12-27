"""RC18 workflow contracts. Exercise controls and the SQLite side effects together."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
import i18n, fast18
from test_audit import APP,solid
from framelog import Studio
from panels import Retest
from workspace import confirmed,pending_reviews, now


class BatchEntry(unittest.TestCase):
    def setUp(self):
        self.tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(QApplication,'clipboard',side_effect=AssertionError('clipboard')))
        self.enterContext(patch.object(i18n,'_preference',None))
        self.addCleanup(i18n._select,i18n.language())
        self.warning=self.enterContext(patch('panels.warning'))
        self.assertEqual(i18n.init_language(Path(self.tmp)),'en')
        self.w=w=Studio(Path(self.tmp)/'batch.sqlite3',False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(1410,872)
        w.show()
        APP.processEvents()
        w.fields['project'].setText('Almond preview')
        w.fields['environment'].setText('Win QA')
        w.fields['version'].setText('1.0')
        self.assertTrue(w.save() and confirmed(w.data))
        self.a=w.current
        self.files=[]
        for i in range(4):
            p=Path(self.tmp)/f'{i}.png'
            self.assertTrue(solid(420 if i<3 else 421,240,f'#75906{i}').save(str(p)))
            self.files.append(str(p))

    def queue(self):
        w=self.w
        with patch.object(QFileDialog,'getOpenFileNames',return_value=(self.files,'')):
            w.batch_entry.click()
        APP.processEvents()
        self.assertEqual(self.a,w.current)
        self.assertEqual(len(w.images),1)
        w.board.remember()
        w.board.marks.extend([['box',0.1,0.2,0.5,0.6],['mask',0.7,0.7,0.9,0.9]])
        w.board.change()
        w.fields['title'].setPlainText('Filter selection resets')

    def test_blank_title_repeated_click_keeps_queue_in_place(self):
        w=self.w
        self.queue()
        w.quick_draft.click()
        self.assertNotEqual(w.current,self.a)
        self.assertEqual(w.store.current(self.a)['status'],'Draft')
        self.assertEqual(w.data['title'],'')
        self.assertEqual(len(w.import_queue['images']),2)
        i=w.current
        w.quick_draft.click()
        self.assertEqual(i,w.current)
        self.assertEqual(len(w.import_queue['images']),2)
        self.assertFalse(w.data['reviewer'] or w.data['decided_at'])
        self.assertEqual(w.data['decision'],'needs_context')
        self.assertFalse(w.data['evidence'][0]['reviewed'])
        self.assertFalse(w.board.marks)
        self.assertNotEqual(w.data['evidence'][0]['uid'],w.store.current(self.a)['evidence'][0]['uid'])

    def test_failed_write_stays_on_draft_and_can_retry(self):
        self.queue()
        w=self.w
        with patch.object(w.store,'save',side_effect=OSError('test-only')),patch.object(QMessageBox,'warning') as flag:
            w.quick_draft.click()
        flag.assert_called_once()
        self.assertTrue(w.dirty)
        self.assertEqual(self.a,w.current)
        self.assertEqual(len(w.import_queue['images']),3)
        w.quick_draft.click()
        self.assertNotEqual(w.current,self.a)
        self.assertEqual(w.store.current(self.a)['title'],'Filter selection resets')

    def test_copy_click_and_undo_never_approve_an_image(self):
        self.queue()
        w=self.w
        w.quick_draft.click()
        self.assertTrue(w.reapply.isVisible())
        w.reapply.click()
        self.assertEqual(w.board.marks,w.store.current(self.a)['evidence'][0]['marks'])
        self.assertTrue(w.persist())
        self.assertTrue(pending_reviews(w.store.current(w.current)))
        w.board.undo()
        self.assertFalse(w.board.marks)
        w.board.undo(True)
        self.assertEqual(len(w.board.marks),2)
        self.assertFalse(w.data['evidence'][0]['reviewed'])
        w.fields['title'].setPlainText('B')
        w.quick_draft.click()
        w.reapply.click()
        w.fields['title'].setPlainText('C')
        w.quick_draft.click()
        self.assertFalse(w.reapply.isVisible())
        w.apply_initial_marks()
        self.assertFalse(w.board.marks)

    def test_stale_previous_record_cannot_copy_after_source_transfer(self):
        self.queue()
        w=self.w
        w.quick_draft.click()
        w.store.transfer(self.a,'Almond preview','Almond Labs')
        w.reapply.click()
        self.warning.assert_called_once()
        self.assertFalse(w.board.marks or w.reapply.isVisible())

    def test_wrong_environment_or_project_invalidates_the_batch(self):
        self.queue()
        w=self.w
        w.quick_draft.click()
        w.fields['environment'].setText('Different device')
        w.apply_initial_marks()
        self.assertFalse(w.board.marks)
        w.new()
        self.assertIsNone(w.import_queue)
        self.assertIsNone(w.prior_regions)
        self.assertIsNone(w.batch_anchor)

    def test_android_quick_draft_never_carries_over_device_identity(self):
        from adb5 import Device,Shot,Target
        from android_meta import append_capture,snapshot
        from engine import image_bytes
        w=self.w
        dev=Device('synthetic','device','Lab A','1','emulator',1)
        target=Target(dev,'com.example.demo','Lab A','14','1.0','emulator','42',_profile='0',_avd='A')
        shot=Shot(target,image_bytes(solid(360,640,'#0a7265')),360,640)
        append_capture(w,snapshot(w.current,w.data),shot,now())
        w.fields['title'].setPlainText('Portrait title cut off')
        w.quick_draft.click()
        d=w.store.current(self.a)
        self.assertEqual(d['status'],'Draft')
        self.assertEqual(d['evidence'][0]['android']['build'],'42')
        self.assertNotEqual(w.current,self.a)
        self.assertEqual(w.data['project'],d['project'])
        self.assertFalse(w.images or w.data['version'] or w.data['environment'] or w.data['reviewer'])
        self.assertFalse(w.data['evidence'])

    def test_explicit_build_import_cancel_and_changed_environment(self):
        self.queue()
        w=self.w
        w.persist()
        key='Almond preview','Win QA'
        w.build_options[key]=['1.2','1.1']
        dlg=Retest(w,w.data)
        dlg.show()
        APP.processEvents()
        self.addCleanup(dlg.reject)
        button=dlg.import_builds['1.1']
        self.assertTrue(button.isVisible())
        with patch.object(QFileDialog,'getOpenFileName',return_value=('','')):
            button.click()
        self.assertTrue(dlg.im.isNull())
        self.assertFalse(dlg.version.text())
        dlg.env.setText('Other environment')
        self.assertFalse(button.isVisible())
        dlg.env.setText(key[1])
        with patch.object(QFileDialog,'getOpenFileName',return_value=(self.files[2],'')):
            button.click()
        self.assertEqual(dlg.version.text(),'1.1')
        self.assertFalse(dlg.result.toPlainText() or dlg.reviewer.text())
        self.assertEqual(dlg.conclusion.currentData(),'uncertain')

    def test_inline_retest_prevents_parent_actions_until_explicit_cancel(self):
        self.queue()
        w=self.w
        w.persist()
        before=w.store.current(self.a)
        log=[]
        def inspect():
            d=w.inline_round
            if d is None:return
            try:
                log.append(not d.isWindow() and not w.base.isEnabled())
                QTest.keyClick(d.version,Qt.Key_N,Qt.ControlModifier)
                log.append(w.current==self.a)
                d.version.setText('2.0')
                log.append(not w.close() and d.isVisible() and d.version.text()=='2.0')
            finally:d.reject()
        QTimer.singleShot(5,inspect)
        w.retest_button.click()
        self.assertEqual(log,[True]*3)
        self.assertTrue(w.base.isEnabled() and w.isVisible())
        self.assertIsNone(w.inline_round)
        self.assertEqual(before,w.store.current(self.a))
        self.assertTrue(all(s.isEnabled() for s in w.hot))

    def test_long_reviewer_remains_visible_when_signing_to_next(self):
        w=self.w
        self.queue()
        w.resize(910,534)
        w.my_id=('Almond preview','C.L.Morris')
        w.by_rule.click()
        panel=w.assessment
        self.addCleanup(w.exit_assessment)
        panel.defect_pick.click()
        APP.processEvents()
        self.assertIn('C.L.Morris',panel.sign_next.text())
        self.assertGreaterEqual(panel.sign_next.width(), panel.sign_next.sizeHint().width())

    def test_new_actions_fit_narrow_english_and_chinese(self):
        w=self.w
        self.queue()
        for width in (910,1092,1410):
            w.resize(width,534)
            for _ in range(2):
                w.toggle_language()
                APP.processEvents()
                for b in [w.quick_draft,w.record_button,w.decide_button,w.by_rule,w.business_button]:
                    self.assertTrue(b.isVisible())
                    self.assertTrue(b.visibleRegion().contains(b.rect().center()), (b.text(),width))
                    self.assertGreaterEqual(b.width(),b.sizeHint().width(),(b.text(),width,b.width(),b.sizeHint().width()))
