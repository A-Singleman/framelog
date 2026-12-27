"""Workstation acceptance with isolated data and no clipboard access."""
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from test_audit import APP, solid, issue, subsequent
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from framelog import Studio, Delivery
from timeline6 import Timeline
import theme14, i18n
from publication import build
from acceptance_studio import digest
from io import BytesIO
from zipfile import ZipFile

class Workspace14(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.enterContext(patch.object(QApplication,'clipboard',side_effect=AssertionError('clipboard')))
        self.enterContext(patch.object(i18n,'_preference',None))
        self.addCleanup(i18n._select,i18n.language())
        self.assertEqual(i18n.init_language(self.base),'en')
        self.w=w=Studio(self.base/'cases.sqlite3',False)
        w.show()
        self.addCleanup(w.close)
        APP.processEvents()

    def sample(self,project='Atlas',width=128):
        d=issue(project)
        d['evidence'].append(subsequent(verdict='fixed'))
        d['status']='Verified'
        d['evidence'][0]['marks']=[['mask',.1,.1,.2,.3],['box',.35,.35,.6,.6]]
        w=self.w
        i=w.store.insert(d,[solid(),solid(w=width,color='#597512')])
        w.show_case(i)
        w.jump(1)
        return i

    def test_export_and_difference_do_not_follow_theme(self):
        w=self.w
        from publication import _load_fonts,render_preview
        # Avoid changing the installed font set between the first evidence
        # render and the PDF render on Windows Qt's fontless offscreen plugin.
        _load_fonts()
        i=self.sample()
        from panels import Review
        dlg=Review(w,w.data['evidence'],w.images,0,required=True)
        dlg.show()
        for j in range(2):
            self.assertEqual(dlg.selector.currentIndex(),j)
            self.assertFalse(dlg.photo.img.isNull())
            dlg.confirm.click()
        self.assertTrue(all(e['reviewed'] for e in w.data['evidence']))
        def compare():
            w.board.cache.clear()
            pixels=[digest(w.board.shown(j)) for j in (0,1,3)]+[digest(p) for p in w.images]
            pages=[]
            with ZipFile(BytesIO(build([(i,w.data,w.images)],'en',preview=pages))) as z:
                pixels.extend(digest(render_preview(page,z)) for page in pages)
                # PDF creation time is not business content.
                return pixels,{n:z.read(n) for n in z.namelist() if n!='report.pdf'}
        baseline=compare()
        for mode in ('light','dark','system','dark'):
            self.assertTrue(w.appearance.select(mode))
            APP.processEvents()
            self.assertEqual(theme14.read(self.base),mode)
            self.assertEqual(compare(),baseline)
        self.assertTrue(w._framelog_dark)
        w.toggle_language()
        self.assertEqual(i18n.init_language(self.base),'zh')
        self.assertEqual(theme14.read(self.base),'dark')
        self.assertEqual(theme14.read(self.base/'different'),'system')

    def test_dark_modal_resolves_after_constructor(self):
        self.sample()
        self.w.appearance.select('dark')
        t=Timeline(self.w,self.w.data,1)
        t.show()
        APP.processEvents()
        self.assertIn('#191e22',t.browser.styleSheet())
        self.assertIn('#eef3f5',t.target_label.styleSheet())
        t.reject()
        dlg=Delivery(self.w,True)
        dlg.show()
        APP.processEvents()
        self.assertIn('#202529',dlg.rows.styleSheet())
        dlg.reject()

    def test_bad_theme_file_is_local_and_recoverable(self):
        p=self.base/'.framelog-theme'
        p.write_bytes(b'\xff'*30)
        self.assertEqual(theme14.read(self.base),'system')
        with self.assertRaises(ValueError):self.w.appearance.select('untrusted')
        self.assertEqual(p.read_bytes(),b'\xff'*30)
        self.assertTrue(self.w.appearance.select('light'))

    def test_comparison_mask_is_not_retest_consent(self):
        self.sample()
        w=self.w
        initial=list(w.board.marks_by_image[0])
        w.switch(3)
        self.assertIn('Selected masks 0',w.res.toolTip())
        self.assertTrue(w.can_reuse_marks())
        w.reapply.click()
        self.assertEqual(w.board.mode,1)
        self.assertEqual(w.board.marks,initial)
        w.board.undo()
        self.assertEqual(w.board.marks,[])
        self.assertEqual(w.board.marks_by_image[0],initial)
        self.assertFalse(w.data['evidence'][1]['reviewed'])
        self.sample(width=160)
        w.switch(4)
        self.assertFalse(w.can_reuse_marks())
        w.mask_selected.click()
        self.assertEqual((w.board.mode,w.board.tool),(1,'mask'))
        self.assertFalse(w.board.marks)

    def test_category_and_draft_shortcuts_scoped(self):
        w=self.w
        self.sample()
        w.project_categories['Atlas']=['Freight']
        w.new_related()
        w.use_category(0)
        self.assertEqual(w.fields['category'].text(),'Freight')
        self.assertTrue(w.data['category_user'])
        w.quick_severity('High')
        self.assertEqual(w.fields['severity'].currentData(),'High')
        w.project_categories['Atlas'].insert(0,'New')
        w.use_category(0)
        self.assertEqual(w.fields['category'].text(),'Freight')
        self.sample('Atlas Two')
        self.assertFalse(w.category_history())
        w.new_related()
        w.use_category(0)
        self.assertNotIn(w.fields['category'].text(),['Freight','New'])
        self.assertFalse(w.data['reviewer'])
        self.assertFalse(w.data['evidence'])

    def test_cancelled_privacy_recheck_has_no_implicit_reuse(self):
        w=self.w
        self.sample()
        a=Delivery(w,True)
        a.format.setCurrentIndex(3)
        a.lang.setCurrentIndex(1)
        a.scope.setText('Atlas only')
        a.review_interrupted=True
        a.reject()
        b=Delivery(w,True)
        self.assertEqual(b.scope.text(),'')
        b.restore_settings()
        self.assertEqual((b.format.currentIndex(),b.lang.currentIndex(),b.scope.text()),(3,1,'Atlas only'))
        self.assertFalse(b.presentation or b.notes)
        b.review_interrupted=True
        b.reject()
        self.sample('Atlas Two')
        c=Delivery(w,True)
        c.restore_settings()
        self.assertEqual(c.scope.text(),'')
        c.reject()
