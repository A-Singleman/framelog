"""Visible entry points only. Exercise the same queue and privacy gates as keyboard users."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QFileDialog
import i18n
from framelog import Studio
from panels import Retest
from project_review15 import ProjectReview
from test_audit import APP,issue,solid
from workspace import evidence, pending_reviews


class MouseRoutes(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.enterContext(patch.object(QApplication,'clipboard',side_effect=AssertionError('clipboard')))
        self.enterContext(patch.object(i18n,'_preference',None))
        self.addCleanup(i18n._select,i18n.language())
        self.assertEqual(i18n.init_language(self.base),'en')
        from publication import _load_fonts
        _load_fonts()
        self.w=w=Studio(self.base/'cases.sqlite3',False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.resize(910,680)
        w.show()
        self.tick()
        self.assertTrue(w.batch_entry.isVisible())
        self.assertFalse(w.batch_entry.isEnabled())
        self.assertFalse(w.project_check.isEnabled())
        d=issue('Topaz')
        d['evidence'].append(evidence(kind='capture',pending=True,environment=d['environment']))
        self.seed=w.store.insert(d,[solid(),solid(color='#FF2244')])
        self.peer=w.store.insert(issue('Topaz'),[solid(color='#E12399')])
        self.other=w.store.insert(issue('Topaz Labs'),[solid(color='#FECBBA')])
        w.open_case(self.seed)
        self.tick()

    @staticmethod
    def tick():
        APP.processEvents()
        QTest.qWait(10)
        APP.processEvents()

    def click(self,b):
        self.assertTrue(b.isVisible() and b.isEnabled(),b.text())
        self.assertTrue(b.visibleRegion().contains(b.rect().center()),b.text())
        QTest.mouseClick(b,Qt.LeftButton)
        self.tick()

    def test_queue_button_label_tracks_images_cancel_and_project_switch(self):
        w=self.w
        files=[]
        for k in range(3):
            path=self.base/f'{k}.png'
            self.assertTrue(solid(color=f'#EEBBD{k}').save(str(path)))
            files.append(str(path))
        for mode,button in [('standard',w.batch_entry),('entry',w.queue_shortcut)]:
            w.set_workspace_mode(mode)
            self.tick()
            with patch.object(QFileDialog,'getOpenFileNames',return_value=(files,'')) as picker:
                self.click(button)
                self.assertIn('2',button.text())
                self.click(button)
                picker.assert_called_once()
                self.assertIn('1',button.text())
                self.assertEqual(button.text(),button.accessibleName())
            if mode=='standard':w.clear_image_queue()
            else:w.open_case(self.other)
            self.tick()
            self.assertIsNone(w.import_queue)
            self.assertNotIn('Next image',button.text())

    def test_unfiltered_project_counter_skips_candidates_and_unrelated_issues(self):
        w=self.w
        before=w.store.current(self.other)
        w.search.setText('No such issue')
        self.tick()
        self.assertEqual(w.history.count(),0)
        self.assertEqual(w.project_counts,('Topaz',2,2))
        self.assertIn('2',w.project_check.text())
        calls=[]
        def review(d):
            self.assertEqual(d.queue,[(self.seed,0),(self.peer,0)])
            d.show()
            self.tick()
            self.click(d.confirm)
            calls.append(d.index)
            d.reject()
        with patch.object(ProjectReview,'exec',review),patch('project_review15.warning') as warning:
            self.click(w.project_check)
            warning.assert_not_called()
        self.assertEqual(calls,[1])
        self.assertEqual(w.project_counts,('Topaz',2,1))
        self.assertFalse(w.store.current(self.seed)['evidence'][1]['reviewed'])
        self.assertEqual(len(pending_reviews(w.store.current(self.peer))),1)
        self.assertEqual(w.store.current(self.other),before)
        w.open_case(self.other)
        self.assertEqual(w.project_counts,('Topaz Labs',1,1))

    def test_counter_checks_review_key_before_showing_complete(self):
        w=self.w
        d=w.store.current(self.seed)
        d['evidence'][0].update(reviewed=True,review_key='obsolete')
        from history16 import HistoryIndex
        with patch.object(w.store,'list',return_value=[(self.seed,d)]):
            index=HistoryIndex().read(w.store)
        w.refresh_project_actions(index.images)
        self.assertEqual(w.project_counts,('Topaz',1,1))
        self.assertIn('1',w.project_check.text())

    def test_language_switch_resizes_actions_without_approval(self):
        w=self.w
        before=w.store.current(self.seed)
        for width in (910,1366):
            w.resize(width,768)
            for label in ('项目复核','Project review'):
                w.toggle_language()
                self.tick()
                self.assertIn(label,w.project_check.text())
                from PySide6.QtWidgets import QStyle,QStyleOptionComboBox
                severity=w.fields['severity']
                opt=QStyleOptionComboBox()
                severity.initStyleOption(opt)
                area=severity.style().subControlRect(QStyle.CC_ComboBox,opt,QStyle.SC_ComboBoxEditField,severity)
                for i in range(severity.count()):
                    self.assertGreaterEqual(area.width()-6,severity.fontMetrics().horizontalAdvance(severity.itemText(i)))
                self.assertNotIn('…',w.statusText.text())
                for b in (w.batch_entry,w.project_check):
                    self.assertTrue(b.isVisible())
                    self.assertGreaterEqual(b.width(),b.fontMetrics().horizontalAdvance(b.text())+24)
                    self.assertEqual(b.visibleRegion().boundingRect(),b.rect())
            self.assertEqual(before,w.store.current(self.seed))

    def test_editor_shortcuts_do_not_sign_or_overwrite_steps(self):
        w=self.w
        before=w.store.current(self.seed)
        d=Retest(w,w.data)
        d.show()
        self.tick()
        self.click(d.select_steps)
        self.assertEqual(d.steps.textCursor().selection().toPlainText(),before['steps'])
        self.assertFalse(d.reviewer.text())
        d.reject()
        # Offscreen has no window manager to return focus from the retest dialog.
        w.activateWindow()
        self.tick()
        w.new_related()
        w.edit_assessment()
        self.addCleanup(w.exit_assessment)
        self.tick()
        panel=w.assessment
        self.click(panel.requirement_pick)
        self.assertEqual(panel.source.currentData(),'requirement')
        self.assertTrue(panel.basis.hasFocus())
        self.click(panel.defect_pick)
        self.assertEqual(panel.verdict.currentData(),'defect')
        self.assertFalse(panel.reviewer.text())
        self.assertEqual(w.store.current(w.current)['decision'],'needs_context')
        self.assertEqual(before,w.store.current(self.seed))
