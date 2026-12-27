"""Independent assertions for project routing, privacy and release assistance."""
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from io import BytesIO
from copy import deepcopy
from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from test_publication11 import order,add,pictures,APP
from framelog import Studio
from projects18 import put,profile,history,groups,remember,resume,Project
from preflight18 import findings,Checks
from panels import Delivery
from privacy11 import catalog,check_fields
from dispatch14 import Presentation
from english18 import Palette
from publication import build

class Commercial18(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.w=w=Studio(self.root/'scratch.sqlite3',False)
        self.addCleanup(w.close)
        w.show()
        self.ids=[]
        for n in range(4):
            d=order()
            if n==1:add(d,'compact','persists')
            if n==2:add(d,'compact')
            if n==3:
                from test_audit import issue
                d=issue('Marble Desk')
            self.ids.append(w.store.insert(d,pictures(d)))
        w.show_case(2)
        APP.processEvents()

    def dialog(self):
        dlg=Delivery(self.w,True)
        self.addCleanup(dlg.close)
        dlg.show()
        dlg.format.setCurrentIndex(3)
        return dlg

    def generate(self,dlg):
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(30000))
        QTest.qWait(45)
        self.assertEqual(dlg.stack.currentIndex(),1,dlg.status.text())

    def test_distinct_project_profiles_and_scope(self):
        w=self.w
        put(w.store,'Depot QA',dict(client='Lunar Coast',language='zh',scope='Local preview',notes='Internal only'))
        self.assertEqual(profile(w.store.db,'Marble Desk'),{})
        d=self.dialog()
        self.assertEqual(d.scope.text(),'Local preview')
        self.assertEqual(d.lang.currentIndex(),1)
        w.show_case(5)
        self.assertEqual(self.dialog().scope.text(),'')
        other=dict(w.data,title='Orders at Lunar Coast')
        with self.assertRaises(ValueError):check_fields([(5,other)],'',catalog(w.store,'Marble Desk'),'PDF')
        self.assertEqual(w.store.current(5)['project'],'Marble Desk')

    def test_group_navigation(self):
        w=self.w
        rows,total=groups(w.store.list(),'Depot QA')
        self.assertEqual([len(r) for r in rows[:7]],[3,0,3,1,1,1,0])
        d=Project(w)
        d.stats.setCurrentRow(5)
        d.open_item()
        self.assertEqual(d.target,3)
        d.close()

    def test_restart_position_without_touching_order(self):
        w=self.w
        before=w.store.list()
        w.remember_position18=True
        remember(w)
        w.show_case(5)
        resume(w)
        self.assertEqual(w.current,2)
        self.assertEqual(w.store.list(),before)

    def test_select_retests_and_csv_matches_zip(self):
        d=self.dialog()
        d.retests18.click()
        self.assertEqual(set(d.selected()),{3,4})
        self.generate(d)
        for filename,button in [('table.csv',d.csv18),('all.zip',d.save)]:
            with patch.object(d,'choose_destination',return_value=str(self.root/filename)):button.click()
        with ZipFile(self.root/'all.zip') as z:self.assertEqual(z.read('Issues.csv'),(self.root/'table.csv').read_bytes())
        self.assertEqual([x[1] for x in history(self.w.store.db,'Depot QA')],[3,4])
        self.assertFalse(history(self.w.store.db,'Marble Desk'))

    def test_protected_report_details(self):
        for key in ('report_id','contact','footer'):
            for v in ('Private@example.invalid','Marble Desk','password=sample'):
                c=Presentation('Depot QA',**{key:v})
                with self.assertRaises(ValueError):c.validate('Depot QA',catalog(self.w.store,'Depot QA'))

    def test_preflight_fields_and_warning(self):
        d=self.dialog()
        d.meta[2]=dict(d.meta[2],steps='',actual='',expected='',note='example@invalid.test',status='Draft',decision='needs_context')
        rows=list(findings(d))
        self.assertTrue(any(i==2 and k==0 and not field for k,i,field,_ in rows))
        self.assertTrue(any(i==2 and k==0 and field=='steps' for k,i,field,_ in rows))
        self.assertTrue(any(i==2 and k==0 and field=='actual' for k,i,field,_ in rows))
        self.assertTrue(any(i==2 and k==1 and field=='expected' for k,i,field,_ in rows))
        self.assertTrue(any(i==2 and k==1 and field=='title' for k,i,field,_ in rows))

    def test_preflight_return_selection(self):
        d=self.dialog()
        d.all_button.click()
        d.scope.setText('Selected routes')
        d.meta[3]=dict(d.meta[3])
        self.w.pending_delivery=(('Depot QA',3,tuple(d.selected())),3,1,d.scope.text(),3)
        self.w.resume18=self.w.pending_delivery
        self.w.show_case(3)
        again=Delivery(self.w,True)
        self.addCleanup(again.close)
        self.assertEqual(set(again.selected()),{2,3,4})
        self.assertEqual(again.lang.currentIndex(),1)
        self.assertIsNone(again.presentation)
        self.assertFalse(again.notes)

    def test_editable_phrase_cancel_and_undo(self):
        w=self.w
        before=w.fields['steps'].toPlainText()
        def press():
            picker=APP.activeModalWidget()
            if isinstance(picker,Palette):
                picker.target.setCurrentIndex(1)
                picker.search.setText('refresh')
                picker.insert.click()
        QTimer.singleShot(50,press)
        w.phrases.click()
        self.assertEqual(w.fields['steps'].toPlainText(),before+'\nRefresh the page and check the result.')
        w.fields['steps'].undo()
        self.assertEqual(w.fields['steps'].toPlainText(),before)
        self.assertEqual(w.store.current(2)['reviewer'],'Tester QA')

    def test_numbered_steps_do_not_double_prefix(self):
        d=order()
        d.update(steps='1. Open search.\n2. Rotate display.')
        initial=deepcopy(d)
        img=pictures(d)
        img[0]=img[0].scaled(440,810)
        pack=build([(2,d,img)])
        with ZipFile(BytesIO(pack)) as z:
            text=z.read('report.md').decode()
            self.assertIn('1. Open search.',text)
            self.assertNotIn('1. 1\\. Open search.',text)
        self.assertEqual(initial,d)
