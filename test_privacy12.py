"""Regressions for REVIEW-RC11 and customer identity collisions. No real workspaces."""
from unittest import TestCase
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile
import test_privacy5 as fixtures
from test_audit import issue,solid,APP
from test_supplements11 import pack
from privacy11 import check_fields,terms,note_text,scan_handover,inspect_generated,attach
from identity12 import load_aliases,save_aliases,catalog
from publication import build
from workspace import Store

ORIGINAL=['Report Builder','Windows Calculator','Order Management','Shipment Tracker',
          'Calc Windows','Weekly Planner','Test Store','Slate Logistics']
MORE=['Target Build','Issue Index','Test Scope','Next Step','测试范围','问题目录',
      'Shipment Logistics','Order Logistics','Windows Inc','Order','Windows']

class Policy(TestCase):
    def setUp(self):
        self.names=terms('Juniper Freight',ORIGINAL+MORE)

    def test_review_and_template_collisions(self):
        for lang in ('en','zh'):
            for brief in (False,True):
                with self.subTest(lang=lang,brief=brief):
                    d=issue('Juniper Freight')
                    d['environment']='Windows x64'
                    d['title']='Check the order and shipment preview'
                    s='Switch to Windows x64. Project Report exported successfully.'
                    check_fields([(2,d)],s,self.names,'report.pdf')
                    pages=[]
                    blob=build([(2,d,[solid()])],lang,scope=s,preview=pages,brief=brief)
                    members=inspect_generated(blob,pages,self.names,fields_checked=True)
                    self.assertIn('report.md',members)
                    self.assertIn('report.pdf',members)

    def test_fixed_names_in_user_files_still_checked(self):
        names=terms('Juniper Freight',['Report Builder'],{'Report Builder':['Report']})
        for p in ('report.md','Supplement/Report.txt'):
            with self.assertRaises(ValueError):scan_handover(pack([(p,'ok')]),names)
        with self.assertRaises(ValueError):note_text('x.md',b'Issue Index',self.names)
        with self.assertRaises(ValueError):check_fields([], 'Test Scope',self.names,'report.pdf')

    def test_file_scope_and_nested_foreign_names(self):
        for label in ORIGINAL:
            with self.subTest(label=label):
                with self.assertRaises(ValueError):note_text(label.replace(' ','_')+'.txt',b'ok',self.names)
                with self.assertRaises(ValueError):check_fields([],label,self.names,'report.pdf')
                with self.assertRaises(ValueError):
                    scan_handover(pack([('a.zip',pack([('report.md',label)]))]),self.names)

    def test_org_stems_and_ordinary_actions(self):
        for body in ['Switch to Windows x64.','Switch to order history.','Switch to shipment preview.',
                     'Project Report exported successfully.','Order and shipment details']:
            note_text('Summary.md',body.encode(),self.names)
        for text in ['Client: Shipment','Switch Juniper to Slate and back.','Customer: Windows',
                     'Customer,Issue\nOrder,JF-20','Account: Report','Slate']:
            with self.assertRaises(ValueError):note_text('Checks.csv',text.encode(),self.names)

    def test_customer_noun_and_delivery_verbs(self):
        n=terms('Juniper Freight',ORIGINAL)
        for body in ('Customer order history resets after sign-in.', 'Customer shipment details mismatch.',
                     'Generate customer report from order history.', '客户 Windows x64 无法登录',
                     'Return to the customer order.', 'Open customer shipment tracking.',
                     'The user references order history twice.', 'Send to Windows 11.'):
            note_text('scope.md',body.encode(),n)
        for body in ('Customer: Order','Client Slate','Client: Slate','Customer Report Builder',
                     '客户订单 Order Management','Send to Order Management.'):
            with self.assertRaises(ValueError):note_text('scope.md',body.encode(),n)

    def test_current_spans_only(self):
        for own,other in [('North Labs','North'),('North','North Labs'),('北辰实验室','北辰'),
                          ('North Labs','North-Labs'),('北辰 A','北辰_A')]:
            with self.subTest(own=own,other=other):
                n=terms(own,[own,other],{other:['Vendo'],own:['Solo']})
                note_text('Notes.txt',('Client: '+own).encode(),n)
                note_text('Notes.txt',b'Solo',n)
                for text in ('Client: '+other,own+' / '+other,'Client: Vendo'):
                    with self.assertRaises(ValueError):note_text('Notes.txt',text.encode(),n)

    def test_specific_diagnostics_do_not_echo_body(self):
        with self.assertRaises(ValueError) as err:
            check_fields([(27,{'evidence':[dict(number=4,result='Report Builder')]})],'',self.names,'report.pdf')
        msg=str(err.exception)
        for part in ('report.pdf','FL-0027','E04'):self.assertIn(part,msg)
        self.assertNotIn('Report Builder',msg)
        with self.assertRaises(ValueError) as err:note_text('Extra.csv',b'id,obs\n1,a@example.invalid',self.names)
        self.assertIn('Extra.csv',str(err.exception))
        self.assertNotIn('a@example.invalid',str(err.exception))

    def test_private_values_and_encoding(self):
        for body in ['Report%20Builder','Win**dows** Calculator','Sl<b>at</b>e Logistics',
                     'Ｒｅｐｏｒｔ\u200b Builder','api_key=not-a-key','file:///fictional','a@example.invalid']:
            with self.assertRaises(ValueError):note_text('Extra.md',body.encode(),self.names)

class PreviewGuard(TestCase):
    def setUp(self):
        self.t=fixtures.RedactionGate()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.w=self.t.w

    def preview(self,text):
        dlg=self.t.chooser(False)
        from shiboken6 import isValid
        self.addCleanup(lambda:dlg.close() if isValid(dlg) else None)
        dlg.scope.setText(text)
        self.t.generated(dlg)
        return dlg

    def test_same_preview_copy_and_zip(self):
        d=self.preview('Order preview')
        self.assertGreaterEqual(d.zoom.width(),112)
        a,b=self.t.root/'copy.pdf',self.t.root/'final.zip'
        with patch.object(d,'choose_destination',side_effect=[str(a),str(b)]):
            d.pdf_copy.click()
            self.assertTrue(d.isVisible())
            d.save.click()
        with ZipFile(b) as z:self.assertEqual(a.read_bytes(),z.read('report.pdf'))

    def test_other_customer_appears_between_preview_and_save(self):
        d=self.preview('Customer: Cedar Depot')
        peer=Store(self.t.path,False)
        try:peer.insert(issue('Cedar Depot'),[solid()])
        finally:peer.db.close()
        self.deny(d)

    def deny(self,d):
        for pdf in (True,False):
            p=self.t.root/('copy.pdf' if pdf else 'safe.zip')
            self.t.warning.reset_mock()
            with patch.object(d,'choose_destination',return_value=str(p)):d.write(pdf_copy=pdf)
            self.t.warning.assert_called_once()
            self.assertFalse(p.exists())
            self.assertTrue(d.isVisible())

    def test_other_alias_added_after_preview_survives_restart(self):
        d=self.preview('Status: Hydrangea')
        owner='NORTH Labs'
        peer=Store(self.t.path,False)
        try:save_aliases(peer,owner,['Hydrangea','hydrangea'])
        finally:peer.db.close()
        self.deny(d)
        d.close()
        self.t.restart()
        db=self.t.w.store
        self.assertEqual(len(load_aliases(db)[owner]),1)
        with self.assertRaises(ValueError):note_text('notes.txt',b'Hydrangea',catalog(db,'NORTH'))
        note_text('notes.txt',b'Hydrangea',catalog(db,owner))
        save_aliases(db,owner,[])
        note_text('notes.txt',b'Hydrangea',catalog(db,'NORTH'))
