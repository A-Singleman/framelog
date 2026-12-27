"""Release reporting and composition. Inject a fake writer on every copy."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from io import BytesIO
from zipfile import ZipFile
import test_dispatch14 as dispatch
import test_publication11 as sample
from publication import _client_view,regression,summary,Labels,trend_field
from trends15 import history
from workspace import fact_digest
from privacy11 import save_aliases
import outcomes
from message15 import MessageDialog

SCENARIOS={
    'unfixed':[('1.4.2',0)],
    'older-pass':[('1.3.9',1),('1.4.2',0)],
    'prior-fixed':[('1.4.1',1),('1.4.2',0)],
    'prior-mixed':[('1.4.1',1),('1.4.1',0),('1.4.2',0)],
    'continuous':[('1.4.1',1),('1.4.2',0),('1.4.3',0)],
    'fixed':[('1.4.1',1),('1.4.2',0),('1.4.3',1)]}
KINDS=dict(zip(SCENARIOS,['persists','older','regressed','mixed','regressed','recovered']))
PHRASES={'persists':('still fails','仍失败'),'older':('before the initial build','初测前'),
         'regressed':('first observed recurrence','首次观测到复发'),
         'mixed':('Conflicting earlier results','先前版本结果冲突'),'recovered':('passed again','再次通过')}

def fixture(name):
    d=sample.order('compact')
    for v,ok in SCENARIOS[name]:
        sample.add(d,'compact','fixed' if ok else 'persists',version=v)
    return d

class HistoricalReport(TestCase):
    def test_round_cannot_cite_a_later_image(self):
        from publication import _round_context
        d=sample.order('both')
        sample.add(d,'wide',version='1.4.1')
        sample.add(d,'wide',version='1.4.2')
        view=_client_view(d)
        self.assertTrue(view['_outcome'].gap)
        for lang in ('en','zh'):
            note=_round_context(view['evidence'][1],view,Labels(lang))
            self.assertNotIn('E03',note)
            self.assertIn('Issue remains open' if lang=='en' else '问题仍未关闭',note)

    def test_six_orders_all_channels_are_pure(self):
        t=dispatch.Dispatch()
        t.setUp()
        self.addCleanup(t.doCleanups)
        for name,kind in KINDS.items():
            d=fixture(name)
            original=deepcopy(d)
            view=_client_view(d)
            self.assertEqual(history(view)[0].kind,kind)
            self.assertEqual(bool(regression(view)),kind=='regressed')
            self.assertEqual(view['status'],'Verified' if name=='fixed' else 'Reopened')
            for j,lang in enumerate(['en','zh']):
                data,pages,brief,_=t.package([(52,d,sample.pictures(d))],lang)
                with ZipFile(BytesIO(data)) as z:
                    texts=[z.read(k).decode('utf8') for k in ('report.md','Issues.csv')]
                texts.extend(' '.join(cmd[3] for p in pdf for cmd in p[1:] if cmd[0]=='label') for pdf in (pages,brief))
                for text in texts+[summary(52,d,lang),summary(52,d,lang,compact=True)]:
                    line=sample.plain(text)
                    self.assertIn(sample.plain(PHRASES[kind][j]),line,(name,j,line[:580]))
                    if name=='continuous':
                        self.assertIn('1.4.2',line)
                        self.assertIn('1.4.3',line)
                self.assertEqual(original,d)

    def test_incompatible_scope_and_time_prevent_signal(self):
        for k,v in [('conditions','region=NA'),('steps','Different flow'),('orientation','portrait'),
                    ('layout','wide'),('environment','Different machine'),('intent','history'),
                    ('imported_at','2028-02-03T13:00:00+08:00')]:
            d=fixture('prior-fixed')
            r=d['evidence'][1]
            r[k]=v
            r['facts']=fact_digest(d,r)
            self.assertIsNone(regression(_client_view(d)),k)
    def test_repeated_failure_keeps_first_recurrence(self):
        d=fixture('continuous')
        sample.add(d,'compact','persists',version='1.4.4')
        p,f=regression(_client_view(d))
        self.assertEqual((p['number'],f['number']),(2,3))
    def test_same_build_mixed_both_orders(self):
        d=fixture('prior-mixed')
        for first,second in [('fixed','persists'),('persists','fixed')]:
            for e,result in zip(d['evidence'][1:],(first,second)):
                e['conclusion']=result
                e['facts']=fact_digest(d,e)
            self.assertEqual(history(_client_view(d))[0].kind,'mixed')
    def test_new_repair_starts_another_episode(self):
        d=fixture('fixed')
        sample.add(d,'compact','persists',version='1.4.4')
        self.assertEqual([e['version'] for e in regression(_client_view(d))],['1.4.3','1.4.4'])
    def test_target_conflict_not_a_clean_repair(self):
        d=fixture('prior-fixed')
        sample.add(d,'compact','fixed',version='1.4.2')
        self.assertIsNone(regression(_client_view(d)))
    def test_incomparable_initial_build(self):
        d=fixture('prior-fixed')
        d['version']='branch-one'
        for e in d['evidence'][1:]:e['facts']=fact_digest(d,e)
        self.assertIsNone(regression(_client_view(d)))

class SentScope(TestCase):
    def setUp(self):
        self.t=dispatch.Dispatch()
        self.t.setUp()
        self.addCleanup(self.t.doCleanups)
    def saved(self):
        w,dlg=self.t.preview_dialog()
        with patch.object(dlg,'choose_destination',return_value=str(self.t.root/'handover.zip')):
            dlg.save.click()
        self.assertTrue(dlg.dest)
        return w,w.last_delivery
    def test_message_never_contacts_clipboard_on_refusal(self):
        w,r=self.saved()
        sink=['unchanged']
        for text in ['West Retail','id@demo.invalid','C:/'+'Users/Demo/notes.txt','token=demo','']:
            with self.assertRaises(ValueError):r.copy(w,text,sink.append)
        self.assertEqual(sink,['unchanged'])
        r.copy(w,r.compose('en'),sink.append)
        self.assertIn('1 item remains open',sink[-1])
        self.assertIn('尚未解决 1 条',r.compose('zh'))
    def test_edit_then_switch_language_preserves_drafts(self):
        w,r=self.saved()
        sink=[]
        dialog=MessageDialog(w,r,sink.append)
        dialog.editor.setPlainText('Updated wording')
        dialog.language.setCurrentIndex(1)
        self.assertIn('随附',dialog.editor.toPlainText())
        dialog.language.setCurrentIndex(0)
        dialog.send.click()
        self.assertEqual(sink,['Updated wording'])
    def test_scope_tied_to_output_bytes_and_new_aliases(self):
        w,r=self.saved()
        sink=[]
        save_aliases(w.store,'West Retail',['Guard Brand'])
        with self.assertRaises(ValueError):r.copy(w,'Guard Brand',sink.append)
        r.file.write_bytes(b'different test export')
        with self.assertRaises(ValueError):r.copy(w,'Hello',sink.append)
        self.assertEqual(sink,[])
    def test_new_alias_invalidates_previous_supplement_and_filename(self):
        from dataclasses import replace
        w,r=self.saved()
        sink=[]
        save_aliases(w.store,'West Retail',['Guard Brand'])
        w.last_delivery=replace(r,notes=(('Notes.txt',b'Guard Brand'),))
        with self.assertRaises(ValueError):w.last_delivery.copy(w,'Hello',sink.append)
        from privacy11 import filename
        with self.assertRaises(ValueError):filename('Guard Brand.txt',__import__('privacy11').catalog(w.store,r.project))
        self.assertEqual(sink,[])
    def test_switch_project_and_edit_invalidate_copy(self):
        w,r=self.saved()
        sink=[]
        i=w.current
        w.open_case(i+1)
        with self.assertRaises(ValueError):r.copy(w,'Hello',sink.append)
        w.open_case(i)
        doc=w.store.current(i)
        doc['impact']='Updated business context'
        w.store.save(i,doc)
        with self.assertRaises(ValueError):r.copy(w,'Hello',sink.append)
        self.assertEqual(sink,[])
    def test_guidance_fields_checked_even_when_not_displayed(self):
        for k in ['impact','action','workaround']:
            d=fixture('prior-fixed')
            d[k]='qa@example.invalid'
            with self.assertRaises(ValueError):summary(52,d,compact=True)
    def test_all_spreads_include_every_image_and_both_documents(self):
        w,dlg=self.t.preview_dialog()
        dlg.files.setCurrentIndex(0)
        dlg.pairs.click()
        seen=[]
        while True:
            seen.append(dlg.files.currentIndex())
            if dlg.peer_index>=0:
                self.assertFalse(dlg.companion.img.isNull())
                seen.append(dlg.peer_index)
            if not dlg.next_item.isEnabled():break
            dlg.next_item.click()
            self.assertGreater(dlg.files.currentIndex(),seen[-1])
        self.assertEqual(seen,list(range(dlg.files.count())))
        self.assertTrue(dlg.short_preview)
        dlg.to_pdf.click()
        self.assertFalse(dlg.short_preview)

    def test_open_edit_restore_and_revalidate(self):
        w,dlg=self.t.preview_dialog()
        dlg.go_issue(1)
        dlg.edit_current.click()
        self.assertEqual(dlg.edit_target,w.current)
        self.assertIsNotNone(w.pending_delivery)
        new=dispatch.Delivery(w,True)
        self.addCleanup(new.close)
        new.show()
        new.restore_settings()
        self.assertEqual(new.format.currentIndex(),3)
        self.assertFalse(new.notes)
        self.assertFalse(new.presentation)
        new.make.click()
        self.assertTrue(new.thread.wait(15000))
        dispatch.APP.processEvents()
        self.assertEqual(new.stack.currentIndex(),1,new.failed)
        page=dispatch.issue_pages(new.thread.pages)[w.current]
        self.assertEqual(new.page_number.value(),page)

    def test_message_error_clears_after_correction(self):
        w,r=self.saved()
        sink=[]
        dialog=MessageDialog(w,r,sink.append)
        dialog.editor.setPlainText('private@example.invalid')
        dialog.send.click()
        self.assertTrue(any(k in dialog.status.text() for k in ('Not copied','未复制')))
        dialog.editor.setPlainText('Thanks')
        self.assertFalse(any(k in dialog.status.text() for k in ('Not copied','未复制')))
        self.assertFalse(sink)
        dialog.send.click()
        self.assertEqual(sink,['Thanks'])
