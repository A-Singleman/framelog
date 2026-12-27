"""RC14 customer package. Synthetic workspaces only. No system clipboard."""
from dataclasses import replace
import csv
from io import BytesIO, StringIO
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile
from test_audit import APP, solid, issue, QImage
from test_publication11 import order, add, pictures
from test_privacy12 import ORIGINAL, MORE
from publication import build, render_preview, regression, _client_view, issue_pages
from dispatch14 import artwork, Presentation, PresentationDialog, complete_package, cell
from privacy11 import terms, check_fields, inspect_generated, note_text, attach, save_aliases
from framelog import Studio
from panels import Delivery


class Dispatch(TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.owner='Depot QA'
        self.names=terms(self.owner,ORIGINAL+MORE+['Issues','Readme','Executive'])
        self.config=Presentation(self.owner,'QA review','Parcel workbench','QA lead','Team Ember','2027-04-01',False)

    def package(self,rows,lang='en'):
        pages,brief=[],[]
        for i,d,_ in rows:
            check_fields([(i,d)],'',self.names,'report')
        self.config.validate(self.owner,self.names)
        full=build(rows,lang,preview=pages,presentation=self.config)
        short=build(rows,lang,preview=brief,presentation=self.config,brief=True)
        data,proof=complete_package(full,short,rows,pages,lang,self.owner,self.config.client)
        inspect_generated(data,pages,self.names,fields_checked=True,complete=(brief,proof))
        return data,pages,brief,proof

    def test_signal_requires_prior_pass_same_condition_and_target(self):
        for change in ('correct','other-layout','procedure','clock','archived','same-build','older'):
            d=order()
            passed=add(d,'compact')
            failed=add(d,'wide' if change=='other-layout' else 'compact','persists',
                       changed='New procedure' if change=='procedure' else '',
                       version={'same-build':'1.4.1','older':'1.4.0'}.get(change,'1.4.2'))
            if change=='clock':passed['imported_at']='2034-12-22T09:00:00+08:00'
            if change=='archived':passed['intent']='history'
            result=regression(_client_view(d))
            self.assertEqual(bool(result),change=='correct',change)
            if result:self.assertEqual(result,(passed,failed))

    def test_trend_both_languages_linked_evidence_csv(self):
        d=order('both')
        add(d,'compact')
        add(d,'wide')
        add(d,'compact','persists',version='1.4.2')
        add(d,'wide',version='1.4.2')
        for lang in ('en','zh'):
            trend='Regression signal' if lang=='en' else '疑似回归'
            data,pages,brief,_=self.package([(32,d,pictures(d))],lang)
            for part in (pages,brief):
                body='\n'.join(c[3] for page in part for c in page[1:] if c[0]=='label')
                for token in (trend,'E02','E04','1.4.2','1.4.1','Team Ember','QA review','QA lead',
                              'Parcel workbench','2027-04-01'):
                    self.assertIn(token,body)
                self.assertNotIn(self.owner,body)
                self.assertNotIn('FrameLog',body)
            with ZipFile(BytesIO(data)) as z:
                self.assertIsNone(z.testzip())
                self.assertTrue(z.read('Executive.pdf').startswith(b'%PDF-'))
                self.assertIn('/Link',z.read('report.pdf').decode('latin1'))
                self.assertNotIn(self.owner,z.read('Readme.txt').decode('utf8'))
                _,r=csv.reader(StringIO(z.read('Issues.csv').decode('utf-8-sig')))
                self.assertEqual(r[0],'FL-0032')
                self.assertEqual(int(r[-1]),issue_pages(pages)[32])
                self.assertIn(trend,r[6])
                self.assertEqual(r[7],'E01 E02 E03 E04 E05')
                self.assertIn('Compact failed (E04)' if lang=='en' else '窄屏失败（E04）',r[6])

    def test_logo_metadata_approval_isolation_and_bad_input(self):
        path=self.root/'mark.png'
        im=solid(96,44)
        im.setText('Comment','Hidden QA Metadata')
        self.assertTrue(im.save(str(path)))
        clean=artwork(path,self.names)
        self.assertFalse(QImage.fromData(clean).isNull())
        self.assertFalse(QImage.fromData(clean).textKeys())
        with self.assertRaises(ValueError):replace(self.config,logo=clean).validate(self.owner,self.names)
        self.config=replace(self.config,logo=clean,approved=True)
        d=issue(self.owner)
        data,pages,brief,_=self.package([(17,d,[solid()])])
        with ZipFile(BytesIO(data)) as z:
            for page in (pages[0],brief[0]):
                _,x,y,w,h,raw=next(c for c in page[1:] if c[0]=='logo')
                self.assertEqual(raw,clean)
                self.assertEqual(render_preview(page,z).pixelColor(x+w//2,y+h//2).name(),'#17303a')
        with self.assertRaises(ValueError):build([(17,issue('Other'),[solid()])],presentation=self.config)
        for invalid in (b'junk',b'\x89PNG\r\n\x1a\n'+b' '*4200000):
            path.write_bytes(invalid)
            with self.assertRaises(ValueError):artwork(path,self.names)

    def test_privacy_every_slot_and_generated_identity(self):
        for attr in ('title','team','client','author'):
            for bad in ('Slate Logistics','qa@example.invalid','C:\\Users\\QA\\sample.txt','token=example'):
                with self.assertRaises(ValueError):
                    replace(self.config,**{attr:bad}).validate(self.owner,self.names)
        with self.assertRaises(ValueError):note_text('Issues.csv',b'Question',self.names)
        with self.assertRaises(ValueError):note_text('Detail.csv',b'Target Build',self.names)
        d=issue(self.owner)
        d['title']='=EXAMPLE(1,2)'
        data,pages,brief,proof=self.package([(37,d,[solid()])])
        for bad in (' +X','\t@X','-X','=X','\ufeff=X','\uff1dX'):
            self.assertTrue(cell(bad).startswith("'"))
        with ZipFile(BytesIO(data)) as z:
            self.assertIn("'=EXAMPLE(1,2)",z.read('Issues.csv').decode('utf8'))
            for damaged in ('Executive.pdf','Issues.csv','Readme.txt','report.pdf','report.md','FL-0037/evidence-01.png'):
                out=BytesIO()
                with ZipFile(out,'w') as dirty:
                    for n in z.namelist():dirty.writestr(n,z.read(n)+(b'x' if damaged==n else b''))
                with self.assertRaises(ValueError):
                    inspect_generated(out.getvalue(),pages,self.names,fields_checked=True,complete=(brief,proof))
        with self.assertRaises(ValueError):attach(data,[('Supplement.csv',b'Owner,Issue\nSlate Logistics,12')],self.names)
        self.assertEqual(d['title'],'=EXAMPLE(1,2)')

    def test_guide_names_are_local_to_generated_guide(self):
        self.names=terms(self.owner,['West Retro'],{'West Retro':['Executive','Issues']})
        self.package([(37,issue(self.owner),[solid()])])
        for key in ('Executive','Issues'):
            with self.assertRaises(ValueError):note_text('Readme.txt',('See '+key+'.pdf').encode(),self.names)
            with self.assertRaises(ValueError):self.package([(37,dict(issue(self.owner),title=key),[solid()])])
            with self.assertRaises(ValueError):replace(self.config,client=key).validate(self.owner,self.names)

    def preview_dialog(self):
        w=Studio(self.root/'ws.sqlite3',False)
        self.addCleanup(w.close)
        w.show()
        primary=w.store.insert(issue(self.owner),[solid()])
        w.store.insert(issue('West Retail'),[solid()])
        w.show_case(primary)
        dlg=Delivery(w,True)
        self.addCleanup(dlg.close)
        dlg.show()
        dlg.format.setCurrentIndex(3)
        dlg.lang.setCurrentIndex(0)
        if not dlg.selected():dlg.all_button.click()
        self.assertEqual(dlg.selected(),[primary])
        edit=PresentationDialog(dlg,self.config)
        edit.apply()
        dlg.presentation=edit.value
        dlg.notes=(('Acceptance.txt',b'Synthetic delivery only'),)
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(15000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(),1,dlg.thread.error)
        self.assertLessEqual(len(dlg.thread.executive),2)
        return w,dlg

    def test_preview_switch_pdf_and_save_exact_snapshot(self):
        w,dlg=self.preview_dialog()
        for start,key in ((dlg.first_page,'report.pdf'),(dlg.executive_start,'Executive.pdf')):
            dlg.files.setCurrentIndex(start)
            dlg.go_issue(1)
            self.assertGreaterEqual(dlg.files.currentIndex(),start)
            dst=self.root/key
            with patch.object(dlg,'choose_destination',return_value=str(dst)):
                dlg.pdf_copy.click()
            self.assertEqual(dst.read_bytes(),dlg.archive.read(key))
        for n in ('Readme.txt','Issues.csv','Supplement/Acceptance.txt'):
            dlg.files.setCurrentIndex(dlg.files.findText(n))
            self.assertEqual(dlg.md.toPlainText(),dlg.archive.read(n).decode('utf-8-sig').replace('\r\n','\n'))
        dst=self.root/'handoff.zip'
        with patch.object(dlg,'choose_destination',return_value=str(dst)):
            dlg.save.click()
        self.assertEqual(dst.read_bytes(),dlg.package)
        new=Delivery(w,True)
        self.assertIsNone(new.presentation)
        new.close()

    def test_alias_after_preview_stops_branded_handoff(self):
        w,dlg=self.preview_dialog()
        save_aliases(w.store,'West Retail',['Team Ember'])
        dst=self.root/'blocked.zip'
        with patch.object(dlg,'choose_destination',return_value=str(dst)),patch('panels.warning') as alert:
            dlg.save.click()
        self.assertTrue(alert.called)
        self.assertFalse(dst.exists())

