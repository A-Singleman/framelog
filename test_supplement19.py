"""Supporting material must never sign a round or cross a recipient boundary."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import Qt, QPoint
from PySide6.QtTest import QTest
from PySide6.QtGui import QImage
from test_publication11 import order, add as round_of, pictures, APP
from test_audit import solid,issue
from workspace import Store, evidence
from supplement19 import add, review, items, include, move, retire, verify, collect, count, stale
from projects18 import put
from identity12 import catalog
from publication import build
from privacy11 import inspect_generated


class Supporting(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.s=s=Store(self.folder/'supp.sqlite3')
        self.addCleanup(lambda:self.s.db.close())
        self.ids=[]
        for p in ('Depot QA','Marble Desk'):
            d=order() if p=='Depot QA' else issue(p)
            if p=='Depot QA':round_of(d,'compact','persists')
            self.ids.append(s.insert(d,pictures(d)))
        self.i,self.peer=self.ids
        self.uid=put(s,'Depot QA',dict(client='Lunar Coast',order_ref='A-10'))
        put(s,'Marble Desk',dict(client='Lunar Coast',order_ref='A-11'),client_id=self.uid)

    def selected(self):
        return collect(self.s.db,[(self.i,*self.s.load(self.i))],catalog(self.s,'Depot QA'))

    def raw(self):
        return [self.s.db.execute('SELECT * FROM '+t+' ORDER BY rowid').fetchall() for t in ('issues','pictures')]

    def test_formal_rows_unchanged_and_selection_independent(self):
        s,i=self.s,self.i
        before=self.raw()
        a=add(s,i,1,'context','Rotation',text='Clockwise only.')
        b=add(s,i,2,'context','Observation',text='Not yet retested in portrait.')
        self.assertEqual(self.selected(),({},()))
        with self.assertRaises(ValueError):include(s,b,True)
        review(s,a,include=False)
        include(s,a,True)
        review(s,b)
        self.assertEqual(count(s,i,catalog(s,'Depot QA')),(2,0))
        support,stamp=self.selected()
        self.assertEqual([v.sid for v in support[i]],[a,b])
        move(s,b,-1)
        self.assertEqual([v.sid for v in self.selected()[0][i]],[b,a])
        with self.assertRaises(ValueError):verify(s,[i],catalog(s,'Depot QA'),stamp)
        include(s,a,False)
        retire(s,b)
        self.assertEqual(self.selected(),({},()))
        retire(s,b,False)
        self.assertEqual(self.selected(),({},()))
        review(s,b)
        s.db.close()
        self.s=s=Store(self.folder/'supp.sqlite3')
        self.assertEqual(self.selected()[0][i][0].sid,b)
        self.assertEqual(before,self.raw())

    def test_same_client_two_orders_no_attachment_mixing_or_stale_consent(self):
        s,i=self.s,self.i
        a=add(s,i,1,'before','Before input',image=solid())
        review(s,a)
        b=add(s,self.peer,1,'context','Internal view',text='Separate check')
        review(s,b)
        material,stamp=self.selected()
        self.assertEqual(list(material),[i])
        self.assertEqual([row.sid for row in material[i]],[a])
        put(s,'Depot QA',dict(client='Lunar Coast',order_ref='A-12'),client_id=self.uid)
        put(s,'Depot QA',dict(client='Lunar Coast',order_ref='A-10'),client_id=self.uid)
        with self.assertRaises(ValueError):verify(s,[i],catalog(s,'Depot QA'),stamp)
        self.assertFalse(items(s,i))
        self.assertEqual(stale(s,i),1)
        self.assertEqual(self.selected(),({},()))
        with self.assertRaises(ValueError):review(s,a)

    def test_private_identifiers_and_formula_never_approved(self):
        for text in ['expected,actual\n1,=SUM(B2)', 'a,b\nx,Marble Desk', 'a,b\nx,A-11',
                     'ID,Name\n1,qa@example.invalid', 'ID,Notes\n1,password=hidden']:
            with self.subTest(text=text),self.assertRaises(ValueError):
                sid=add(self.s,self.i,1,'table','Compare',text=text)
                review(self.s,sid)
        self.assertFalse(self.selected()[0])

    def test_pending_wrong_anchor_and_unreviewed_blocked(self):
        s,i=self.s,self.i
        for n in (0,3,999):
            with self.assertRaises(ValueError):add(s,i,n,'control','No anchor',image=solid())
        with self.assertRaises(ValueError):add(s,i,1,'before','',image=solid())
        with self.assertRaises(ValueError):add(s,i,1,'before','Bad mask',image=solid(),masks=[(0,.5,.1,.4)])
        sid=add(s,i,1,'context','Check',text='One route')
        s.db.execute('UPDATE supports19 SET chosen=1 WHERE sid=?',(sid,))
        s.db.commit()
        with self.assertRaises(ValueError):self.selected()

    def test_table_padding_limits_and_quoted_commas(self):
        s,i=self.s,self.i
        for text in ['a,b\n1','header\nvalue','a,b','a,b\n1,'+'x'*181]:
            with self.assertRaises(ValueError):add(s,i,1,'table','Compare',text=text)
        table='Expected IDs,Actual IDs,Extra,Amounts\nC1,"C1, C2",1,Match'
        sid=add(s,i,1,'table','Check selection',text=table)
        review(s,sid)
        self.assertEqual(self.selected()[0][i][0].text,table)
        s.db.execute("UPDATE supports19 SET caption='Changed' WHERE sid=?",(sid,))
        s.db.commit()
        with self.assertRaises(ValueError):self.selected()

    def test_masked_support_and_table_visible_in_preview_pdf_and_markdown(self):
        s,i=self.s,self.i
        baseline=self.raw()
        img=QImage(600,1000,QImage.Format_RGB32)
        img.fill(Qt.red)
        img.setText('Description','secret-metadata')
        sid=add(s,i,1,'before','Portrait before rotation',image=img,masks=[(0,0,1,.1)])
        review(s,sid)
        table='Selection,Expected,Actual,Extra,Amounts\n1 row,1,4,3,Match'
        tid=add(s,i,2,'table','CSV validation',text=table)
        review(s,tid)
        support,stamp=self.selected()
        for lang in ('en','zh'):
            pages=[]
            pack=build([(i,*s.load(i))],lang,preview=pages,supplements=support)
            inspect_generated(pack,pages,catalog(s,'Depot QA'),fields_checked=True)
            with ZipFile(BytesIO(pack)) as z:
                png=z.read('FL-0002/support-01.png')
                self.assertNotIn(b'secret-metadata',png)
                im=QImage.fromData(png)
                self.assertEqual(im.pixelColor(3,50).name(),'#101922')
                self.assertEqual(im.pixelColor(50,350).name(),'#ff0000')
                self.assertEqual(z.read('Supplement/FL-0002-S02.csv').decode('utf8').strip(),table)
                md=z.read('report.md').decode('utf8')
                self.assertIn('Portrait before rotation',md)
                self.assertIn('CSV validation',md)
                self.assertIn('FL-0002/support-01.png',md)
                self.assertIn('Match',md)
                pdf=z.read('report.pdf')
                self.assertTrue(pdf.startswith(b'%PDF-'))
                commands=[cmd for page in pages for cmd in page[1:]]
                self.assertIn('FL-0002/support-01.png',[c[-1] for c in commands if c[0]=='image'])
                labels=' '.join(c[3] for c in commands if c[0]=='label')
                for val in ['Portrait before rotation','CSV validation','Match','E01','E02','S01','S02']:
                    self.assertIn(val,labels)
        self.assertEqual(self.raw(),baseline)


    def test_real_delivery_worker_uses_preview_and_revalidates_before_save(self):
        from framelog import Studio
        from panels import Delivery
        s,i=self.s,self.i
        sid=add(s,i,1,'before','Portrait before rotation',image=solid())
        review(s,sid)
        text='Condition,Expected,Actual\nOne row,1,4'
        b=add(s,i,2,'table','Check exported file',text=text)
        review(s,b)
        w=Studio(self.folder/'supp.sqlite3',False)
        self.addCleanup(w.close)
        w.show()
        w.show_case(i)
        APP.processEvents()
        dlg=Delivery(w,False)
        self.addCleanup(dlg.close)
        dlg.show()
        dlg.format.setCurrentIndex(3)
        dlg.make.click()
        self.assertTrue(dlg.thread.wait(30000))
        QTest.qWait(80)
        self.assertEqual(dlg.stack.currentIndex(),1,dlg.status.text())
        png=f'FL-{i:04}/support-01.png'
        table=f'Supplement/FL-{i:04}-S02.csv'
        self.assertIn(png,dlg.archive.namelist())
        self.assertIn(table,dlg.archive.namelist())
        dlg.files.setCurrentIndex(dlg.files.findText(png))
        APP.processEvents()
        self.assertEqual(dlg.content.currentIndex(),1)
        self.assertEqual(dlg.photo.img.size(),solid().size())
        dlg.files.setCurrentIndex(dlg.files.findText(table))
        APP.processEvents()
        self.assertEqual(dlg.content.currentIndex(),0)
        self.assertEqual(dlg.md.toPlainText(),text)
        dlg.check_privacy()
        include(s,sid,False)
        with self.assertRaises(ValueError):dlg.check_privacy()
        include(s,sid,True)
        with self.assertRaises(ValueError):dlg.check_privacy()

    def test_editor_mask_and_separate_explicit_include(self):
        from supplement19 import Manager,Editor
        from PySide6.QtWidgets import QWidget
        from i18n import _select,zh
        self.addCleanup(_select,'zh' if zh() else 'en')
        w=QWidget()
        self.addCleanup(w.close)
        w.current=self.i
        w.store=self.s
        m=Manager(w)
        self.addCleanup(m.close)
        m.show()
        e=Editor(m)
        self.addCleanup(e.close)
        e.show()
        e.photo.load(solid())
        e.caption.setText('Portrait starting screen')
        QTest.qWait(50)
        view=e.photo.view
        for n in range(2):
            QTest.mousePress(view,Qt.LeftButton,pos=QPoint(1,1))
            QTest.mouseRelease(view,Qt.LeftButton,pos=view.rect().center())
            self.assertEqual(len(e.photo.masks),1)
            if not n:e.undo.click()
        _select('zh')
        self.assertIn('添加',e.save.text())
        self.assertEqual(e.caption.text(),'Portrait starting screen')
        e.save.click()
        m.refresh(e.sid)
        APP.processEvents()
        self.assertTrue(m.approve.isVisible())
        self.assertEqual(self.selected(),({},()))
        x=m.photo.img.width()//4
        y=m.photo.img.height()//4
        self.assertEqual(m.photo.img.pixelColor(x,y).name(),'#101922')
        m.approve.click()
        self.assertTrue(m.item.chosen)
        m.include.click()
        self.assertFalse(m.item.chosen)
        m.include.click()
        self.assertTrue(m.item.chosen)
        m.remove.click()
        self.assertEqual(m.listing.count(),0)
        m.undo.click()
        self.assertFalse(m.item.chosen or m.item.approved())
        _select('en')
        self.assertIn('Privacy',m.approve.text())

    def test_multi_page_table_and_archive_consent(self):
        i=self.i
        header='Selection,Expected IDs,Actual IDs,Expected count,Actual count,Extra,Amounts'
        rows=[header]+[f'Item {j},X-{j},"X-{j}, Extra",1,2,1,Match' for j in range(1,91)]
        text='\n'.join(rows)
        n=add(self.s,i,2,'table','Repeat check',text=text)
        review(self.s,n)
        groups,stamp=self.selected()
        pages=[]
        pack=build([(i,*self.s.load(i))],preview=pages,supplements=groups)
        inspect_generated(pack,pages,catalog(self.s,'Depot QA'),fields_checked=True)
        headings=[' '.join(c[3] for c in p[1:] if c[0]=='label') for p in pages]
        self.assertGreater(sum('Amounts' in s for s in headings),1)
        for s in headings:
            if 'Match' in s:self.assertIn('Selection',s)
        self.assertIn('Item 90',' '.join(headings))
        with self.assertRaises(ValueError):
            build([(i,*self.s.load(i))],supplements={i+1:groups[i]})
        orphan=self.s.current(i)
        orphan['evidence'][1]['uid']='uid-mismatch'
        with self.assertRaises(ValueError):
            build([(i,orphan,pictures(orphan))],supplements=groups)
