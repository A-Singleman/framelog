"""Customer summary policy. No test reaches the native clipboard."""
from contextlib import ExitStack
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch, Mock
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from test_audit import issue, solid, APP
import test_privacy5 as fixtures
from identity12 import save_aliases, catalog, terms
from privacy11 import note_text, check_fields, reviewer_email
from publication import summary
from workspace import Store
import i18n

class CustomerSummary(TestCase):
    def setUp(self):
        self.g=fixtures.RedactionGate()
        self.addCleanup(self.g.doCleanups)
        self.g.setUp()
        self.w=self.g.w
        self.w.open_case(self.g.clean)
        self.peer=Store(self.g.path,False)
        self.addCleanup(self.peer.db.close)
        self.context=ExitStack()
        self.addCleanup(self.context.close)
        self.message=self.context.enter_context(patch('framelog.warning'))
        self.text='previous content'
        self.stub=Mock(spec=['setText'])
        self.stub.setText.side_effect=lambda value:setattr(self,'text',value)
        self.clip=self.context.enter_context(patch.object(QApplication,'clipboard',return_value=self.stub))

    def click(self,blocked,field=None):
        self.stub.reset_mock()
        self.clip.reset_mock()
        self.message.reset_mock()
        clear=self.text
        QTest.mouseClick(self.w.copy_button,Qt.LeftButton)
        APP.processEvents()
        if blocked:
            self.clip.assert_not_called()
            self.assertEqual(self.text,clear)
            self.assertNotIn('summary copied',self.w.statusText.text().lower())
            self.assertNotIn('已复制',self.w.statusText.text())
            self.message.assert_called_once()
            if field:
                msg=str(self.message.call_args.args[-1])
                self.assertIn('FL-%04d'%self.w.current,msg)
                self.assertIn(field,msg)
            return
        self.clip.assert_called_once()
        self.stub.setText.assert_called_once()
        self.message.assert_not_called()
        self.assertIn('Initial assessment',self.text)
        self.assertEqual(self.text,summary(self.w.current,self.w.store.current(self.w.current)))

    def note(self,txt):
        self.w.fields['note'].setPlainText(txt)
        self.assertTrue(self.w.persist())
        APP.processEvents()

    def test_original_controls_and_denials_bilingual(self):
        self.peer.insert(issue('Slate Logistics'),[solid()])
        save_aliases(self.peer,'Slate Logistics',['HarborFox'])
        for lang,label in [('en','Notes'),('zh','备注')]:
            if i18n.language()!=lang:self.w.toggle_language()
            self.note('Windows x64 / Check order history.')
            self.click(False)
            for value in ('Compare with Slate Logistics.', 'Follow up with HarborFox.',
                          'Test operator: qa@example.invalid', 'Reference C:'+chr(92)+r'Users\Demo\Notes.txt'):
                self.note(value)
                snapshot=deepcopy(self.w.store.current(self.w.current))
                self.click(True,label)
                self.assertEqual(self.w.store.current(self.w.current),snapshot)
                self.assertNotIn(value,str(self.message.call_args.args[-1]))
        self.assertEqual(self.stub.setText.call_count,0)

    def test_clipboard_never_requested_on_stale_preview_or_after_alias_refresh(self):
        self.note('Internal reference HarborFox')
        self.click(False)
        save_aliases(self.peer,'NORTH Labs',['HarborFox'])
        self.click(True,'Notes')
        self.click(True,'Notes')
        save_aliases(self.peer,'NORTH Labs',[])
        self.click(False)
        self.note('Follow up with Cedar Depot.')
        self.click(False)
        self.peer.insert(issue('Cedar Depot'),[solid()])
        self.click(True,'Notes')
        self.note('Check order history')
        self.click(False)
        row=self.peer.current(self.w.current)
        row['note']='Different saved issue'
        self.peer.save(self.w.current,row)
        self.click(True)

    def test_write_lock_keeps_prior_content_and_recovers(self):
        self.note('Brief results')
        self.w.store.db.execute('PRAGMA busy_timeout=1')
        self.peer.db.execute('BEGIN IMMEDIATE')
        try:self.click(True)
        finally:self.peer.db.rollback()
        self.click(False)

    def test_unreviewed_local_candidate_is_not_a_delivery_field(self):
        d=issue('Juniper Freight')
        from workspace import evidence
        extra=evidence('capture',note='Compare with Slate Logistics.')
        extra['pending']=True
        d['evidence'].append(extra)
        text=summary(42,d,forbidden=terms(d['project'],['Slate Logistics']))
        self.assertNotIn('Slate',text)
        self.assertNotIn('E02',text)

    def test_final_render_is_checked_even_when_fields_are_clean(self):
        d=issue('Juniper Freight')
        with patch('publication._evidence_line',return_value=('Additional text','qa@example.invalid')):
            with self.assertRaisesRegex(ValueError,'FL-0042'):summary(42,d)

    def test_signed_names_and_scope_are_not_silently_rewritten(self):
        for field in ['reviewer','result','version','note','basis','expected','conditions','steps','environment']:
            d=issue('Juniper Freight')
            d['evidence'][0][field]='foreign@example.invalid'
            before=deepcopy(d)
            with self.assertRaisesRegex(ValueError,'E01'):check_fields([(1,d)],'',(),'report.pdf')
            self.assertEqual(d,before)
        for key in ('reviewer','reason'):
            d=dict(scope_history=[{key:'secret-tag'}])
            with self.assertRaisesRegex(ValueError,'FL-0002'):
                check_fields([(2,d)],'',terms('A',['B'],{'B':['secret-tag']}),'Summary')

    def test_email_paths_and_secret_notes_use_same_checks(self):
        for s in ('a@例子.测试','ops@example.invalid中文','qa%40example.invalid','qa@exa**mple**.invalid'):
            self.assertTrue(reviewer_email(s))
        for s in ('Report Builder','Acme QA / A','ID-42','Windows x64'):
            self.assertFalse(reviewer_email(s))
        for bad in ('qa@example.invalid','~/Documents/Notes','/home/Lab/checks',
                    'api_token=fixture','client_secret: fixture','private key: fixture'):
            for ext in ('.txt','.csv','.md'):
                with self.assertRaises(ValueError):note_text('checks'+ext,bad.encode())
            with self.assertRaises(ValueError):check_fields([(1,dict(note=bad))],'',(),'Summary')
            with self.assertRaises(ValueError):summary(1,dict(issue('NORTH'),note=bad))
