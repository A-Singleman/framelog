"""RC15 desktop modes and client wording with synthetic records and no system clipboard."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from PySide6.QtCore import Qt,QPoint
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from framelog import Studio
from test_audit import APP, issue, solid
from test_publication11 import order,add
from workspace import has_content
from workbench15 import read_layout,BUSINESS
import i18n

class Workbench15(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/'local.sqlite3'
        self.addCleanup(i18n._select,i18n.language())
        self.enterContext(patch.object(i18n,'_preference',None))
        self.assertEqual(i18n.init_language(self.folder),'en')
        self.clip=Mock(spec=['setText'])
        self.getclip=self.enterContext(patch.object(QApplication,'clipboard',return_value=self.clip))
        from publication import _load_fonts
        _load_fonts()
        self.w=self.launch()

    def launch(self):
        w=Studio(self.path,False)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        w.show()
        w.activateWindow()
        APP.processEvents()
        return w

    def subject(self):
        d=order('both')
        for shape in ('compact','wide'):add(d,shape)
        add(d,'compact','persists',version='1.4.2')
        add(d,'wide',version='1.4.2')
        for e in d['evidence']:e['marks']=[['box',.12,.61,.32,.81]]
        w=self.w
        n=w.store.insert(d,[solid(690,550) for _ in d['evidence']])
        w.open_case(n)
        w.jump(3)
        APP.processEvents()
        return n

    def test_compact_evidence_keeps_outcome_privacy_and_number(self):
        w=self.w
        self.subject()
        for language in ('en','zh'):
            if i18n.language()!=language:w.toggle_language()
            for width,height,scale in [(910,680,.595),(1366,768,.73)]:
                w.resize(width,height)
                APP.processEvents()
                self.assertGreater(w.board.pixel_ratio(),scale)
                self.assertEqual(w.form.isHidden(),width==910)
                caption=w.timeline.caption()
                for phrase in ('E04',w.data['evidence'][3]['version']):
                    self.assertIn(phrase,caption)
                if language=='en':
                    self.assertRegex(caption,'Failed|Still failing')
                    self.assertIn('Privacy',caption)
                else:
                    self.assertRegex(caption,'失败|仍有问题')
                    self.assertIn('隐私',caption)
                if width==910:
                    self.assertTrue(w.target_line.isVisible())
                    self.assertIn('E04',w.target_line.text())
                    self.assertIn('E05',w.target_line.text())
                self.assertTrue(w.next_key.isVisible())
                self.assertIn('Ctrl+Shift+N',w.next_key.text())

    def test_shortcuts_modes_persist_without_case_data(self):
        w=self.w
        i=self.subject()
        record=w.store.current(i)
        for mode,key in [('compare',Qt.Key_D),('focus',Qt.Key_F),('standard',Qt.Key_S),('entry',Qt.Key_E)]:
            QTest.keyClick(w,key,Qt.ControlModifier|Qt.AltModifier)
            APP.processEvents()
            self.assertEqual(w.workspace_mode,mode)
            self.assertEqual(w.form.isHidden(),mode in ('focus','compare'))
            self.assertEqual(w.side.isHidden(),mode in ('focus','compare'))
            self.assertEqual(w.queue_shortcut.isVisible(),mode=='entry')
            self.assertEqual(w.board.mode==4,mode=='compare')
            self.assertEqual(w.store.current(i),record)
        self.assertNotIn(record['project'],(self.folder/'.framelog-layout').read_text('ascii'))
        w.close()
        other=self.launch()
        self.assertEqual(other.workspace_mode,'entry')
        self.assertEqual(other.store.current(i),record)
        self.assertEqual(other.current,i)
        self.getclip.assert_not_called()

    def test_pane_sizes_do_not_clip_canvas_or_hijack_a_new_case(self):
        w=self.w
        self.subject()
        w.resize(1440,900)
        APP.processEvents()
        handle=w.right_grip
        width=w.form.width()
        QTest.mousePress(handle,Qt.LeftButton,pos=handle.rect().center())
        QTest.mouseMove(handle,handle.rect().center()-QPoint(64,0))
        QTest.mouseRelease(handle,Qt.LeftButton)
        APP.processEvents()
        self.assertGreater(w.form.width(),width)
        self.assertEqual(read_layout(self.folder)['right'],w.form.width())
        w.resize(910,680)
        APP.processEvents()
        self.assertTrue(w.form.isHidden())
        w.detail_toggle.click()
        APP.processEvents()
        self.assertGreaterEqual(w.board.width(),380)
        w.set_workspace_mode('compare')
        w.new()
        APP.processEvents()
        self.assertTrue(w.form.isVisible())
        self.assertFalse(w.images)
        self.assertEqual(w.board.mode,0)
        self.assertTrue(w.fields['project'].hasFocus())
        w.reset_widths()
        self.assertEqual(read_layout(self.folder)['right'],0)

    def test_preferences_validate_invalid_or_injected_values(self):
        p=self.folder/'.framelog-layout'
        for bad in (b'x'*1000,b'\xff',b'[]',b'{"mode":"focus","right":-1,"left":998,"list_hidden":1,"details":"show"}'):
            p.write_bytes(bad)
            self.assertEqual(read_layout(self.folder)['mode'],'standard')
            self.assertEqual(p.read_bytes(),bad)

    def test_different_builds_and_evidence_mode_changes_keep_same_record(self):
        w=self.w
        self.subject()
        first=w.current
        second=self.subject()
        w.set_workspace_mode('compare')
        w.jump(1)
        self.assertEqual((w.timeline.currentIndex(),w.board.mode),(1,4))
        w.open_case(first)
        APP.processEvents()
        self.assertEqual((w.current,w.board.mode),(first,4))
        w.jump(0)
        self.assertNotEqual(w.workspace_mode,'compare')
        self.assertEqual(w.board.mode,0)
        w.set_workspace_mode('standard')
        w.open_case(second)
        self.assertEqual(w.timeline.currentIndex(),0)
        self.assertEqual(w.board.mode,0)

    def test_business_fields_edit_and_reopen_leave_signed_facts_intact(self):
        w=self.w
        i=self.subject()
        initial=w.store.current(i)
        QTest.keyClick(w,Qt.Key_I,Qt.ControlModifier|Qt.AltModifier)
        QTest.qWait(20)
        self.assertTrue(w.business_section.isVisible())
        self.assertTrue(w.fields['impact'].hasFocus())
        sample={'impact':'Stock may be oversold.', 'action':'Review available inventory.', 'workaround':'Use manual approval.'}
        for key,value in sample.items():w.fields[key].setPlainText(value)
        w.toggle_language()
        self.assertTrue(w.persist())
        w.new_related()
        self.assertFalse(any(w.fields[k].toPlainText() for k in sample))
        w.open_case(i)
        for key,value in sample.items():
            self.assertEqual(w.fields[key].toPlainText(),value)
            self.assertEqual(w.store.current(i)[key],value)
        for key in ('evidence','history','decided_at','decision','reviewer','status','target_uid'):
            self.assertEqual(w.data.get(key),initial.get(key))
        self.assertTrue(has_content({'impact':'Additional context'}))

    def test_project_scoped_reuse_checks_owner_and_revision_on_selection(self):
        w=self.w
        ids=[]
        for project,value in [('North Labs','Unrelated'),('North','Check totals')]:
            d=issue(project)
            d['action']=value
            ids.append(w.store.insert(d,[solid()]))
        w.open_case(ids[1])
        w.new_related()
        w.edit_business()
        field=w.fields['action']
        field.setPlainText('Verify first.')
        menu=w.business_menus['action']
        menu.aboutToShow.emit()
        self.assertEqual(len(menu.actions()),1)
        self.assertIn('Check totals',menu.actions()[0].text())
        self.assertNotIn("Unrelated",menu.actions()[0].text())
        menu.actions()[0].trigger()
        self.assertEqual(field.toPlainText(),'Verify first.\nCheck totals')
        field.undo()
        self.assertEqual(field.toPlainText(),'Verify first.')
        menu.aboutToShow.emit()
        w.store.transfer(ids[1],'North','Elsewhere')
        with patch('workbench15.warning') as warning:
            menu.actions()[0].trigger()
            warning.assert_called_once()
        self.assertEqual(field.toPlainText(),'Verify first.')
        menu.aboutToShow.emit()
        self.assertFalse(menu.actions()[0].isEnabled())
        self.assertTrue(w.persist())
        self.assertFalse(w.data['reviewer'])

    def test_copy_group_has_accessible_actions_and_uses_original_checks(self):
        w=self.w
        w.open_case(w.store.insert(issue('Atlas'),[solid()]))
        w.resize(910,580)
        APP.processEvents()
        self.assertTrue(w.ticket_button.text() and w.copy_button.text())
        choices=w.copy_menu.actions()
        self.assertEqual([a.text().split('\t')[0] for a in choices],
                         ['Copy short ticket','Copy full summary','Copy delivery message…'])
        with patch.object(w,'copy_delivery_message',create=True) as message:
            choices[2].trigger()
            message.assert_called_once()
        self.getclip.assert_not_called()
        choices[0].trigger()
        compact=self.clip.setText.call_args.args[0]
        choices[1].trigger()
        full=self.clip.setText.call_args.args[0]
        self.assertIn('Initial assessment',full)
        self.assertLess(len(compact),len(full))
        self.assertEqual(self.clip.setText.call_count,2)
        with patch('framelog.warning') as warning:
            for k,*_ in BUSINESS:
                w.fields[k].setPlainText('tester@example.invalid')
                for act in choices[:2]:act.trigger()
                w.fields[k].clear()
            self.assertEqual(warning.call_count,6)
        self.assertEqual(self.getclip.call_count,2)
        self.assertEqual(self.clip.setText.call_count,2)

    def test_switch_projects_mid_edit_then_restore_size_and_find_order(self):
        w=self.w
        original=self.subject()
        other=w.store.insert(issue('Depot QA Labs'),[solid()])
        w.refresh()
        w.resize(1366,768)
        w.edit_business()
        QTest.qWait(30)
        field=w.fields['impact']
        field.setPlainText('Rows may be missed.')
        self.assertTrue(field.hasFocus())
        w.resize(910,680)
        APP.processEvents()
        self.assertTrue(field.isVisible() and field.hasFocus())
        w.project_switch.setCurrentIndex(w.project_switch.findData('Depot QA Labs'))
        APP.processEvents()
        self.assertEqual(w.current,other)
        self.assertFalse(w.business_section.isVisible())
        self.assertEqual(w.store.current(original)['impact'],'Rows may be missed.')
        self.assertFalse(field.toPlainText())
        w.set_workspace_mode('entry')
        w.edit_business()
        w.business_menus['impact'].aboutToShow.emit()
        self.assertTrue(all(not a.isEnabled() for a in w.business_menus['impact'].actions()))
        self.assertNotIn('Rows may',str([a.text() for a in w.business_menus['impact'].actions()]))
        w.project_switch.setCurrentIndex(w.project_switch.findData('Depot QA'))
        APP.processEvents()
        self.assertEqual(w.current,original)
        self.assertEqual(field.toPlainText(),'Rows may be missed.')
        self.assertEqual(w.workspace_mode,'entry')
        self.assertFalse(w.business_section.isVisible())
        w.set_workspace_mode('standard')
        w.resize(1366,768)
        APP.processEvents()
        self.assertTrue(w.form.isVisible())
        self.assertEqual(w.topTitle.value,'Depot QA')
        self.assertEqual(w.fields['status'].currentData(),'Reopened')
        self.getclip.assert_not_called()
