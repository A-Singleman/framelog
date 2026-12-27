"""Synthetic RC6 timeline interactions, including keyboard, locale and cancellation."""
from copy import deepcopy
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
from PySide6.QtCore import Qt, QEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QWidget, QStyle, QStyleOptionButton
from test_audit import APP, issue, solid, subsequent
import i18n
from framelog import Studio
from outcomes import propose, resolve
from panels import Delivery, Retest
from timeline6 import DeviceInfo, Timeline
from workspace import evidence, fact_digest
from provenance import init_sources


def sample():
    d=issue('Timeline Lab')
    d.update(status='Reopened', revision=2)
    late=subsequent(version='1.2',verdict='persists')
    late.update(captured_at='2026-12-23T07:30:00+00:00', orientation='landscape', number=3,
                time='2026-12-23T07:31:00+00:00', result='<img src="hidden">',intent='current')
    early=subsequent(version='1.1',verdict='fixed')
    early.update(captured_at='2026-12-23T14:20:00+08:00', orientation='portrait', number=5,
                 time='2026-12-23T15:35:00+08:00',intent='current')
    d['evidence'].extend([late, early, evidence('capture',pending=True,time='2026-12-24T08:00:00+08:00')])
    for e in (late, early):
        e['facts']=fact_digest(d,e)
    init_sources(d)
    return d


class TimelineUX(unittest.TestCase):
    def setUp(self):
        self.addCleanup(i18n._select,i18n.language())
        self.enterContext(patch.object(i18n,'_preference',None))
        i18n._select('en')
        self.d=sample()

    def discard(self,w):
        w.close()
        w.deleteLater()
        APP.sendPostedEvents(w,QEvent.DeferredDelete)

    def show(self,w):
        self.addCleanup(self.discard,w)
        w.show()
        APP.processEvents()
        return w

    def test_sort_by_instant_jump_by_uid_and_filter_local(self):
        t=self.show(Timeline(None,self.d))
        self.assertEqual(t.table.rowCount(),2)
        self.assertEqual([t.table.item(n,0).text() for n in range(2)],['E05','E03'])
        self.assertEqual(t.table.currentRow(),1)
        self.assertIn('<img src="hidden">',t.browser.toPlainText())
        self.assertIn('1.2',t.target_label.value)
        self.assertIn('E03',t.warning.value)
        QTest.keyClick(t.table, Qt.Key_Up)
        t.view.click()
        self.assertEqual(t.jump_index,2)
        self.assertIsNone(t.change)

    def test_scope_affected_rounds_consent_and_resignature(self):
        previous=deepcopy(self.d)
        t=self.show(Timeline(None,self.d,2))
        t.edit.click()
        t.target.setCurrentIndex(0)
        t.reason.setText('Approved rollback')
        t.reviewer.setText('QA A')
        t.confirm.click()
        self.assertTrue(t.save.isEnabled())
        t.table.item(1,0).setCheckState(Qt.Unchecked)
        self.assertFalse(t.confirm.isChecked())
        self.assertFalse(t.save.isEnabled())
        self.assertIn('E03',t.impact.toPlainText())
        self.assertIn('Verified',t.impact.toPlainText())
        self.assertEqual(t.table.item(1,6).text(),'Excluded')
        t.confirm.click()
        t.reason.setText('Rollback approved under SPEC-Y')
        self.assertFalse(t.confirm.isChecked())
        t.confirm.click()
        t.save.click()
        self.assertEqual(t.result(),QDialog.Accepted)
        self.assertEqual(previous,self.d)
        d=propose(self.d,**t.change)
        self.assertEqual(resolve(d).status,'Verified')
        history=self.show(Timeline(None,d))
        history.history.click()
        self.assertIn('E03',history.browser.toPlainText())
        self.assertIn('QA A',history.browser.toPlainText())
        self.assertIn('SPEC-Y',history.browser.toPlainText())
        self.assertFalse(history.view.isEnabled())

    def test_translation_keeps_candidate_scope_and_cancel_discards(self):
        t=self.show(Timeline(None,self.d))
        t.edit.click()
        t.target.setCurrentIndex(0)
        t.table.item(1,0).setCheckState(Qt.Unchecked)
        t.reviewer.setText('Sam')
        t.reason.setText('Release 43 only')
        t.ui_language.click()
        self.assertEqual(t.reviewer.text(),'Sam')
        self.assertEqual(t.reason.text(),'Release 43 only')
        self.assertEqual(t.target.currentIndex(),0)
        self.assertEqual(t.table.item(1,0).checkState(),Qt.Unchecked)
        self.assertIn('排除',t.impact.toPlainText())
        t.back.click()
        t.edit.click()
        self.assertEqual(t.reviewer.text(),'')
        self.assertEqual(t.reason.text(),'')
        self.assertEqual(t.table.item(1,0).checkState(),Qt.Checked)
        self.assertFalse(t.save.isEnabled())
        self.assertIsNone(t.change)

    def test_scope_cannot_exclude_target_or_save_without_reason_and_signature(self):
        t=self.show(Timeline(None,self.d))
        t.edit.click()
        t.table.item(t.target.currentIndex(),0).setCheckState(Qt.Unchecked)
        t.reason.setText('Temporary rollback')
        t.reviewer.setText('QA')
        self.assertFalse(t.confirm.isEnabled())
        t.commit()
        self.assertIsNone(t.change)
        t.table.item(t.target.currentIndex(),0).setCheckState(Qt.Checked)
        t.reason.setText('    ')
        t.confirm.click()
        self.assertFalse(t.save.isEnabled())
        t.reason.setText('Temporary rollback')
        t.reviewer.setText('  ')
        t.confirm.click()
        self.assertFalse(t.save.isEnabled())

    def test_stale_facts_and_manually_lowered_status(self):
        d=propose(self.d,self.d['evidence'][2]['uid'],[self.d['evidence'][2]['uid']],'Approved','QA')
        d['status']='Pending'
        t=self.show(Timeline(None,d))
        self.assertEqual(t.badge.text(),'Pending retest')
        d['verification_invalid']=True
        t=self.show(Timeline(None,d))
        self.assertFalse(t.edit.isEnabled())
        t.begin()
        self.assertFalse(t.editing)
        self.assertTrue(t.warning.isVisible())

    def test_prior_failure_survives_new_target_until_explicitly_excluded(self):
        d=self.d
        d['actual']='Both rows exported under changed initial facts'
        current=subsequent(version='1.3',verdict='fixed')
        current.update(captured_at='2026-12-24T07:30:00+00:00',orientation='landscape',
                       number=6,time='2026-12-24T07:42:00+00:00',intent='current')
        d['evidence'].append(current)
        current['facts']=fact_digest(d,current)
        t=self.show(Timeline(None,d))
        t.edit.click()
        t.target.setCurrentIndex(2)
        self.assertEqual(t.table.item(1,0).checkState(),Qt.Checked)
        self.assertFalse(t.target.model().item(1).isEnabled())
        self.assertIn('Reopened  →  Reopened',t.impact.toPlainText())
        t.table.item(1,0).setCheckState(Qt.Unchecked)
        self.assertIn('Reopened  →  Verified',t.impact.toPlainText())
        self.assertIn('E03',t.impact.toPlainText())
        self.assertEqual(t.table.item(1,6).text(),'Excluded')

    def test_imported_timestamp_orientation_and_scope_switch(self):
        w=QWidget()
        self.addCleanup(self.discard,w)
        w.images=[solid() for e in self.d['evidence']]
        t=self.show(Retest(w,self.d))
        t.attach(solid(91,210))
        t.version.setText('1.3')
        t.result.setPlainText('Only one item')
        t.reviewer.setText('QA A')
        t.intent.setCurrentIndex(1)
        self.assertEqual(t.reviewer.text(),'')
        t.reviewer.setText('QA B')
        t.conclusion.setCurrentIndex(t.conclusion.findData('fixed'))
        stamp=t.imported_at
        self.assertTrue(stamp)
        t.material.setCurrentIndex(1)
        self.assertEqual(t.intent.currentIndex(),0)
        self.assertEqual(t.reviewer.text(),'')
        t.material.setCurrentIndex(0)
        self.assertEqual(t.imported_at,stamp)
        t.intent.setCurrentIndex(1)
        t.reviewer.setText('QA B')
        t.conclusion.setCurrentIndex(t.conclusion.findData('fixed'))
        t.ok.click()
        self.assertEqual(t.entry['intent'],'history')
        self.assertNotIn('captured_at',t.entry)
        self.assertEqual(t.entry['imported_at'],stamp)
        self.assertEqual(t.entry['orientation'],'portrait')

    def test_device_source_switch_and_explicit_copy_only(self):
        w=QWidget()
        self.addCleanup(self.discard,w)
        p=DeviceInfo()
        p.setParent(w)
        e=evidence('retest',version='1.0 (43)',android=dict(kind='emulator',model='Synthetic',android='11',
                   package='com.example.synthetic',width=360,height=720))
        with patch('timeline6.QApplication.clipboard') as clipboard:
            p.show_entry(e,2)
            self.assertIn('E03',p.device.text())
            self.assertIn('Portrait',p.screen.text())
            p.more.click()
            i18n._select('zh')
            self.assertIn('竖屏',p.screen.text())
            self.assertIn('1.0 (43)',p.build.text())
            clipboard.assert_not_called()
            p.copy.click()
            clipboard.return_value.setText.assert_called_once_with('com.example.synthetic')
            p.show_entry(dict(e,uid='another'),1)
            self.assertFalse(p.more.isChecked())
            p.show_entry(None)
            self.assertTrue(p.isHidden())
            self.assertEqual(p.package.text(),'')

    def test_bilingual_buttons_fit_after_state_and_language_changes(self):
        parent=QWidget()
        parent.setStyleSheet(Path(__file__).with_name('style.qss').read_text('utf8'))
        self.addCleanup(self.discard,parent)
        t=self.show(Timeline(parent,self.d))
        t.resize(910,552)
        t.edit.click()
        for lang in ('en','zh','en'):
            i18n._select(lang)
            APP.processEvents()
            self.assertEqual(t.back.text(),'取消调整' if lang=='zh' else 'Cancel')
            for b in [t.save,t.back,t.ui_language]:
                opt=QStyleOptionButton()
                b.initStyleOption(opt)
                rect=b.style().subElementRect(QStyle.SE_PushButtonContents,opt,b)
                self.assertGreaterEqual(rect.width(),b.fontMetrics().horizontalAdvance(b.text()))
        t.back.click()
        self.assertEqual(t.back.text(),'Done')

    def test_review_scope_commit_and_reopen_on_actual_studio(self):
        td=tempfile.TemporaryDirectory(prefix='timeline-')
        self.addCleanup(td.cleanup)
        p=Path(td.name)/'cases.sqlite3'
        w=self.show(Studio(p,False))
        d=sample()
        d.pop('revision')
        i=w.store.insert(d,[solid(),solid(640,360),solid(360,640),solid()])
        w.open_case(i)
        def inspect(dlg):
            dlg.show()
            APP.processEvents()
            dlg.table.setCurrentCell(0,0)
            dlg.view.click()
            return dlg.result()
        with patch.object(Timeline,'exec',inspect):
            w.round_button.click()
        self.assertEqual(w.index,2)
        self.assertIn('1.2',w.round_heading.value)
        def sign(dlg):
            dlg.show()
            APP.processEvents()
            dlg.edit.click()
            dlg.target.setCurrentIndex(0)
            dlg.table.item(1,0).setCheckState(Qt.Unchecked)
            dlg.reason.setText('Rollback confirmed')
            dlg.reviewer.setText('Reviewer A')
            dlg.confirm.click()
            dlg.save.click()
            return dlg.result()
        with patch.object(Timeline,'exec',sign):
            w.round_button.click()
        w.show_case(i)
        self.assertEqual(w.data['status'],'Verified')
        self.assertEqual(w.data['scope_history'][-1]['reviewer'],'Reviewer A')
        self.assertEqual(w.data['scope_history'][-1]['excluded'],[d['evidence'][1]['uid']])
        self.assertIn('1.1',w.round_heading.value)
        x=self.show(Delivery(w,True))
        self.assertIn('1.1',x.rows.item(0).text())
        self.assertIn('Verified',x.rows.item(0).text())
