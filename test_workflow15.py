"""RC15 workstation safeguards. Synthetic records, independent workspaces, no system clipboard."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QFileDialog
from test_audit import APP,issue,solid
from framelog import Studio
from panels import Retest
from project_review15 import ProjectReview
import i18n
from workspace import evidence,pending_reviews,review_key


class Workflows(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.enterContext(patch.object(QApplication,'clipboard',side_effect=AssertionError('clipboard')))
        self.enterContext(patch.object(i18n,'_preference',None))
        self.addCleanup(i18n._select,i18n.language())
        self.assertEqual(i18n.init_language(self.base),'en')
        self.warning=self.enterContext(patch('project_review15.warning'))
        self.input_warning=self.enterContext(patch('panels.warning'))
        self.open()

    def open(self):
        self.w=w=Studio(self.base/'cases.sqlite3',False)
        w.show()
        self.addCleanup(lambda:w.close() if w.isVisible() else True)
        self.wait()

    def wait(self):
        APP.processEvents()
        QTest.qWait(10)
        APP.processEvents()

    def setup_project(self):
        w=self.w
        d=issue('Orchid')
        d['evidence'].append(evidence(kind='control',version='1.0',environment=d['environment']))
        d['evidence'].append(evidence(kind='capture',pending=True,environment=d['environment']))
        self.a=w.store.insert(d,[solid(),solid(color='#00BB99'),solid(color='#FF2244')])
        self.other=w.store.insert(issue('Orchid Labs'),[solid(color='#EFFFA0')])
        self.b=w.store.insert(issue('Orchid'),[solid(color='#E12399')])
        w.open_case(self.a)
        self.wait()

    def review(self):
        d=ProjectReview(self.w)
        d.show()
        self.wait()
        self.addCleanup(lambda:d.reject() if d.isVisible() else None)
        self.assertEqual(d.queue,[(self.a,0),(self.a,1),(self.b,0)])
        return d

    def test_skipped_unmasked_issue_blocks_delivery_even_after_restart(self):
        from panels import Delivery
        self.setup_project()
        d=self.review()
        d.skip.click()
        self.wait()
        d.skip.click()
        self.wait()
        d.confirm.click()
        d.reject()
        self.assertTrue(self.w.close())
        self.open()
        self.w.open_case(self.a)
        self.assertEqual(len(pending_reviews(self.w.store.current(self.a))),2)
        self.assertFalse(pending_reviews(self.w.store.current(self.b)))
        self.assertFalse(pending_reviews(self.w.store.current(self.other)))
        delivery=Delivery(self.w,True)
        delivery.show()
        if len(delivery.selected())!=2:delivery.all_button.click()
        self.assertEqual([i for i,_,_ in delivery.review_targets],[self.a,self.a])
        self.assertFalse(delivery.make.isEnabled())
        delivery.reject()

    def test_unmasked_transfer_always_requires_destination_review(self):
        self.setup_project()
        store=self.w.store
        store.transfer(self.b,'Orchid','Orchid Labs')
        d=store.current(self.b)
        self.assertEqual(len(pending_reviews(d)),1)
        d.pop('review_required')
        self.assertEqual(len(pending_reviews(d)),1)  # same payload on old workspaces

    def test_new_signer_cannot_be_another_customer(self):
        self.setup_project()
        self.w.edit_assessment()
        self.addCleanup(self.w.exit_assessment)
        panel=self.w.assessment
        panel.reviewer.clear()
        QTest.keyClicks(panel.reviewer,'Orchid Labs')
        self.assertFalse(panel.session_sign.isEnabled())
        self.assertFalse(panel.sign_notice.allow())
        self.assertIsNone(self.w.my_id)

    def test_enrolling_review_is_atomic_under_stale_queue(self):
        self.setup_project()
        s=self.w.store
        a,b=s.current(self.a),s.current(self.b)
        s.save(self.b,deepcopy(b))
        with self.assertRaises(ValueError):s.start_review('Orchid',{self.a:a,self.b:b})
        self.assertEqual(a,s.current(self.a))

    def test_skip_note_restart_and_exclusions(self):
        self.setup_project()
        untouched=self.w.store.current(self.other)
        d=self.review()
        QTest.keyClicks(d.note,'Visible note')
        d.confirm.click()
        self.wait()
        d.skip.click()
        self.wait()
        self.assertEqual(d.index,2)
        d.confirm.click()
        self.wait()
        self.assertEqual(d.index,1)
        d.reject()
        self.assertEqual(self.w.store.current(self.a)['evidence'][0]['note'],'Visible note')
        self.assertTrue(self.w.close())
        self.open()
        self.w.open_case(self.b)
        d=self.review()
        self.assertEqual(d.index,1)
        self.assertFalse(d.entry(1)['reviewed'])
        d.confirm.click()
        self.assertFalse(d.isVisible())
        self.assertEqual(untouched,self.w.store.current(self.other))
        self.assertFalse(self.w.store.current(self.a)['evidence'][-1]['reviewed'])
        self.assertFalse(pending_reviews(self.w.store.current(self.a)))

    def test_each_image_requires_render_and_manual_action(self):
        self.setup_project()
        d=ProjectReview(self.w)
        d.confirm.click()
        self.assertFalse(d.entry(0)['reviewed'])
        d.show()
        self.wait()
        d.confirm.click()
        d.confirm.click()
        self.assertTrue(d.entry(0)['reviewed'])
        self.assertFalse(d.entry(1)['reviewed'])
        self.wait()
        self.assertEqual(d.index,1)
        d.reject()
        self.assertFalse(self.w.store.current(self.a)['evidence'][1]['reviewed'])

    def test_mask_undo_invalidate_readiness_and_preserve_pixels(self):
        self.setup_project()
        d=self.review()
        d.confirm.click()
        self.wait()
        view=d.photo.view
        self.assertTrue(d.entry(0)['reviewed'])
        QTest.mouseClick(d.mask,Qt.LeftButton)
        self.assertFalse(d.confirm.isEnabled())
        QTest.mousePress(view,Qt.LeftButton,Qt.NoModifier,QPoint(view.width()//4,view.height()//4))
        QTest.mouseRelease(view,Qt.LeftButton,Qt.NoModifier,QPoint(view.width()*3//4,view.height()*3//4))
        self.wait()
        self.assertEqual(d.photo.img.pixelColor(64,48).name(),'#101922')
        self.assertEqual(self.w.store.photo(self.a,d.entry(1)).pixelColor(64,48).name(),'#00bb99')
        self.assertEqual(len(pending_reviews(self.w.data)),2)
        self.assertFalse(d.entry(0)['reviewed'])
        d.undo.click()
        self.wait()
        self.assertEqual(d.photo.img.pixelColor(64,48).name(),'#00bb99')
        self.assertEqual(len(pending_reviews(self.w.data)),2)
        d.reject()
        self.assertEqual(len(pending_reviews(self.w.store.current(self.a))),2)

    def test_owner_changed_during_queue_stops_before_display(self):
        self.setup_project()
        d=self.review()
        row=self.w.store.current(self.b)
        self.w.store.transfer(self.b,'Orchid','Orchid Labs',row['revision'])
        d.visit(2)
        self.assertTrue(d.failed)
        self.assertTrue(d.photo.img.isNull())
        self.assertFalse(self.w.store.current(self.b)['evidence'][0]['reviewed'])
        self.warning.assert_called_once()

    def test_original_changed_without_revision_cannot_be_signed(self):
        self.setup_project()
        d=self.review()
        from engine import image_bytes
        db=self.w.store.db
        with db:db.execute('update pictures set png=? where owner=? and uid=?',
                           (image_bytes(solid(color='#009900')),self.a,d.entry(0)['uid']))
        d.confirm.click()
        self.assertTrue(d.failed)
        self.assertFalse(self.w.store.current(self.a)['evidence'][0]['reviewed'])
        self.warning.assert_called_once()

    def test_interrupted_save_does_not_mark_as_checked(self):
        self.setup_project()
        d=self.review()
        with patch.object(self.w.store,'save',side_effect=OSError('test write failure')):
            d.confirm.click()
        self.assertTrue(d.failed)
        self.assertFalse(self.w.data['evidence'][0]['reviewed'])
        self.assertFalse(self.w.store.current(self.a)['evidence'][0]['reviewed'])

    def test_consent_key_revoked_on_later_mark_edit(self):
        self.setup_project()
        d=self.review()
        d.confirm.click()
        original=d.entry(0)['review_key']
        self.assertEqual(original,review_key(d.entry(0)))
        d.reject()
        self.w.data['evidence'][0]['marks'].append(['mask',.1,.1,.9,.9])
        self.w.touch()
        self.assertTrue(self.w.persist())
        self.assertFalse(self.w.store.current(self.a)['evidence'][0]['reviewed'])
        self.assertEqual(self.review().index,0)

    def test_project_alias_only_after_explicit_typing_and_click(self):
        self.setup_project()
        w=self.w
        w.edit_assessment()
        panel=w.assessment
        self.assertEqual(panel.reviewer.text(),'Tester QA')
        self.assertFalse(panel.session_sign.isEnabled())
        panel.session_sign.click()
        self.assertIsNone(w.my_id)
        w.exit_assessment()
        d=Retest(w,w.data)
        d.show()
        self.wait()
        self.assertFalse(d.reviewer.text())
        QTest.keyClicks(d.reviewer,'Test@demo.invalid')
        self.assertFalse(d.session_sign.isEnabled())
        d.reviewer.clear()
        QTest.keyClicks(d.reviewer,'QA-4')
        self.assertIsNone(w.my_id)
        d.session_sign.click()
        self.assertEqual(w.my_id,('Orchid','QA-4'))
        d.reject()
        w.open_case(self.b)
        d=Retest(w,w.data)
        d.show()
        self.wait()
        self.assertFalse(d.reviewer.text())
        self.assertIn('QA-4',d.session_sign.text())
        d.session_sign.click()
        self.input_warning.assert_called()
        self.assertFalse(d.reviewer.text())
        QTest.keyClicks(d.reviewer,'QA-5')
        self.assertIsNone(w.my_id)
        d.session_sign.click()
        self.assertEqual(w.my_id,('Orchid','QA-5'))
        d.reject()
        w.open_case(self.other)
        self.assertIsNone(w.my_id)
        w.open_case(self.b)
        self.assertIsNone(w.my_id)
        self.assertTrue(w.close())
        self.open()
        self.assertIsNone(self.w.my_id)

    def test_queued_images_bind_exact_project_build_and_clear_safely(self):
        self.setup_project()
        w=self.w
        w.new_related()
        files=[self.base/'B.png',self.base/'A.png']
        for p,c in zip(files,('#662211','#337733')):self.assertTrue(solid(color=c).save(str(p)))
        first=w.current
        with patch.object(QFileDialog,'getOpenFileNames',return_value=([str(f) for f in files],'')):
            w.queue_images()
        self.assertEqual(w.current,first)
        self.assertEqual(w.images[0].pixelColor(10,10).name(),'#337733')
        self.assertEqual(len(w.import_queue['images']),1)
        w.fields['version'].setText('2.0')
        with patch.object(QFileDialog,'getOpenFileNames',side_effect=AssertionError('picker')):
            w.queue_images()
        self.assertIsNone(w.import_queue)
        self.assertEqual(w.current,first)
        self.assertEqual(w.images[0].pixelColor(10,10).name(),'#337733')
        self.assertTrue(all(f.exists() for f in files))

    def test_queued_image_source_cannot_change_and_no_implicit_insert(self):
        self.setup_project()
        w=self.w
        files=[self.base/'A.png',self.base/'B.png',self.base/'C.png']
        for p in files:self.assertTrue(solid(color='#336633').save(str(p)))
        before=len(w.store.list())
        with patch.object(QFileDialog,'getOpenFileNames',return_value=([str(f) for f in files],'')):
            w.queue_images()
        self.assertEqual(len(w.store.list()),before+1)
        self.assertIsNone(w.my_id)
        self.assertFalse(w.data['reviewer'])
        self.assertEqual(w.data['decision'],'needs_context')
        self.assertEqual(len(w.data['evidence']),1)
        self.assertTrue(solid(color='#770033').save(str(files[1])))
        w.queue_images()
        self.assertEqual(w.images[0].pixelColor(10,10).name(),'#336633')
        self.assertEqual(len(w.store.list()),before+2)
        self.assertEqual(len(w.import_queue['images']),1)
        w.open_case(self.other)
        self.assertIsNone(w.import_queue)
        w.open_case(self.a)
        self.assertIsNone(w.import_queue)
        self.assertEqual(len(w.store.list()),before+2)
