"""Exercise natural RC19 gestures on isolated SQLite projects and synthetic screenshots."""
from pathlib import Path
import unittest
from unittest.mock import patch
from PySide6.QtCore import Qt,QPoint
from PySide6.QtWidgets import QFileDialog
from PySide6.QtGui import QColor,QPainter
from PySide6.QtTest import QTest
from test_audit import APP,solid
from panels import Retest
from projects18 import put
import flow19, i18n, test_fast18


class Reuse19(unittest.TestCase):
    def setUp(self):
        self.fixture=f=test_fast18.BatchEntry()
        self.addCleanup(f.doCleanups)
        f.setUp()
        self.w=f.w

    def begin(self):
        self.fixture.queue()
        w=self.w
        w.board.marks.append(['ignore',.13,.65,.33,.75])
        w.board.change()
        w.quick_draft.click()
        APP.processEvents()
        self.assertTrue(w.reapply.isVisible())

    def test_warning_undo_redo_and_explicit_redraw_keep_review_open(self):
        w=self.w
        self.begin()
        w.reapply.click()
        APP.processEvents()
        self.assertTrue(w.alert19.isVisible() and w.redraw19.isVisible())
        self.assertIn('Marks 1    Masks 1    Ignored 1',w.notice19.text())
        self.assertNotIn('Layout may differ',w.notice19.text())
        i18n._select('zh')
        w.info()
        self.assertIn('标注 1    遮挡 1    忽略 1',w.notice19.text())
        w.redraw19.click()
        self.assertFalse(w.board.marks or w.alert19.isVisible())
        self.assertEqual(w.board.tool,'mask')
        w.board.undo(True)
        self.assertTrue(w.alert19.isVisible())
        self.assertTrue(w.persist())
        doc=w.store.current(w.current)
        self.assertFalse(doc['evidence'][0]['reviewed'] or doc['reviewer'] or doc['decided_at'])
        self.assertEqual(doc['decision'],'needs_context')

    def test_shifted_synthetic_widgets_and_orientation(self):
        def draw(x,y,width=90,height=55,shade='#12487a',colour='#ffffff',rows=3):
            im=solid(420,240,colour)
            painter=QPainter(im)
            for i in range(rows):
                painter.fillRect(32,36+26*i,215,16,QColor('#457fa5'))
            painter.fillRect(x,y,width,height,QColor(shade))
            painter.end()
            return im
        src=draw(287,160)
        marks=[['mask',.67,.66,.92,.93],['box',.05,.10,.6,.55],['ignore',.01,.01,.6,.12]]
        self.assertFalse(flow19.changed(src,src,marks))
        for context,img in {
            'input shifted':draw(32,144),
            'personal data shifted':draw(288,98),
            'scroll':draw(287,80,rows=1),
            'table grew':draw(287,160,rows=7),
            'zoom':draw(245,106,142,96),
            'theme':draw(287,160,colour='#143153'),
            'portrait':solid(240,420,'#fefefe'),
            'modal':draw(106,38,246,149),
            'mask moved':draw(230,160),
        }.items():
            with self.subTest(context=context):
                self.assertTrue(flow19.changed(src,img,marks))
                self.assertTrue(flow19.changed(img,src,marks))

    def test_same_size_shift_warns_after_copy_without_modal(self):
        w=self.w
        im=solid(420,240,'#759060')
        p=QPainter(im)
        p.fillRect(290,166,98,55,QColor('#e4d98a'))
        p.end()
        self.assertTrue(im.save(self.fixture.files[1]))
        self.begin()
        w.reapply.click()
        self.assertTrue(w.alert19.isVisible())
        self.assertIn('Layout may differ',w.notice19.text())
        self.assertFalse(w.data['evidence'][0]['reviewed'])
        self.fixture.warning.assert_not_called()

    def test_reassigned_then_restored_client_revokes_queue_and_copy(self):
        w=self.w
        p=w.data['project']
        put(w.store,p,dict(client='Renwood Labs',language='en'))
        self.begin()
        original=w.import_queue['owner']
        put(w.store,p,dict(client='Moondrop Agency',language='en'))
        put(w.store,p,dict(client='Renwood Labs',language='en'),client_id=original[0])
        self.assertGreater(flow19.customer(w)[1],original[1])
        w.reapply.click()
        self.fixture.warning.assert_called_once()
        self.assertFalse(w.board.marks)
        here=w.current
        w.batch_entry.click()
        self.assertEqual(w.current,here)
        self.assertIsNone(w.import_queue)

    def test_order_changed_in_file_picker_never_imports_selected_pixels(self):
        w=self.w
        p=w.data['project']
        put(w.store,p,dict(client='Renwood Labs',order_ref='RW811'))
        def pick(*_):
            put(w.store,p,dict(client='Renwood Labs',order_ref='RW972'))
            return self.fixture.files,''
        with patch.object(QFileDialog,'getOpenFileNames',side_effect=pick):
            w.batch_entry.click()
        self.assertFalse(w.images or w.import_queue)
        self.fixture.warning.assert_called_once()

    def test_forgotten_session_drops_identity_builds_regions_categories(self):
        w=self.w
        self.begin()
        p=w.data['project']
        w.my_id=(p,'QA')
        w.build_options[p,'Win QA']=['17']
        w.last_retest_build[p,'Win QA']='17'
        w.project_categories[p]=['Tax']
        flow19.forget(w,p)
        self.assertFalse(any((w.batch_anchor,w.my_id,w.import_queue,w.prior_regions,w.last_retest_build,
                              w.project_categories,w.build_options,w.reapply.isVisible(),w.copy_rule19.isVisible())))
        self.assertTrue(w.images)

    def test_tool_sequence_requires_hand_drawing(self):
        w=self.w
        with patch.object(QFileDialog,'getOpenFileNames',return_value=(self.fixture.files,'')):
            w.batch_entry.click()
        APP.processEvents()
        self.assertFalse(w.board.marks or w.draw19.isChecked())
        w.draw19.click()
        for k,name in enumerate(('mask','box','ignore')):
            self.assertEqual(w.board.tool,name)
            self.assertEqual(len(w.board.marks),k)
            r=w.board.target()
            a=r.center().toPoint()+QPoint(k*15-100,k*16-50)
            b=a+QPoint(40,20)
            QTest.mousePress(w.board,Qt.LeftButton,Qt.NoModifier,a)
            QTest.mouseMove(w.board,b)
            QTest.mouseRelease(w.board,Qt.LeftButton,Qt.NoModifier,b)
            APP.processEvents()
            self.assertEqual(w.board.marks[-1][0],name)
        self.assertFalse(w.data['evidence'][0]['reviewed'])
        w.fields['title'].setPlainText('Undo test')
        w.quick_draft.click()
        self.assertEqual(w.board.tool,'mask')
        self.assertFalse(w.board.marks)
        w.draw19.click()
        self.assertFalse(w.draw19.isChecked())

    def test_manual_observation_does_not_set_conclusion_or_sign(self):
        w=self.w
        self.fixture.queue()
        w.fields['expected'].setPlainText('42')
        w.fields['actual'].setPlainText('0042')
        self.assertTrue(w.persist())
        d=Retest(w,w.data)
        d.show()
        APP.processEvents()
        self.addCleanup(d.reject)
        self.assertFalse(d.result.toPlainText() or d.quick_verdict19['fixed'].isVisible())
        d.expected_value19.click()
        self.assertEqual(d.result.toPlainText(),'42')
        self.assertEqual(d.conclusion.currentData(),'uncertain')
        self.assertFalse(d.reviewer.text())
        d.initial_value19.click()
        self.assertEqual(d.result.toPlainText(),'42')
        d.quick_verdict19['persists'].click()
        self.assertEqual(d.conclusion.currentData(),'persists')
        self.assertFalse(d.reviewer.text())

    def test_named_defect_shortcut_needs_current_id_empty_question_and_filled_facts(self):
        self.begin()
        w=self.w
        w.my_id=(w.data['project'],'Mira QA')
        w.fields['title'].setPlainText('New result')
        w.fields['actual'].setPlainText('4')
        w.copy_rule19.click()
        APP.processEvents()
        d=w.assessment
        self.assertFalse(d.sign_defect19.isVisible())
        d.basis.setPlainText('RC-1303')
        d.expected.setPlainText('5')
        self.assertTrue(d.sign_defect19.isVisible())
        d.reason.setPlainText('Why is the minimum different?')
        self.assertFalse(d.sign_defect19.isVisible())
        d.reason.clear()
        self.assertTrue(d.sign_defect19.isVisible())
        self.assertIn('Mira QA',d.defect_id19.text())
        w.my_id=None
        d.sign_defect19.click()
        self.assertFalse(d.reviewer.text() or w.store.current(w.current)['reviewer'])
        self.assertEqual(d.verdict.currentData(),'needs_context')
        d.cancel.click()

if __name__=='__main__':unittest.main()
