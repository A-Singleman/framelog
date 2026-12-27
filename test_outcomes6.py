"""RC6 independent status matrix. Synthetic files and Qt only, no external devices."""
from copy import deepcopy
from datetime import datetime, timezone
from itertools import permutations
from pathlib import Path
import sqlite3, tempfile, json, unittest
from unittest.mock import patch

from outcomes import apply, decision, resolve, propose, stamp
from workspace import Store, can_verify, fact_digest, validate_state
from test_audit import APP, issue, solid, subsequent, STAMP
from provenance import init_sources
from panels import Retest, Delivery
from framelog import Studio
from acceptance import select
from publication import summary
from PySide6.QtWidgets import QDialog, QMessageBox
from PySide6.QtCore import Qt


def case(*events):
    d=issue('North Lab')
    d.update(revision=2)
    for n,(build,angle,result,minute) in enumerate(events):
        e=subsequent(version='1.0 ('+str(build)+')',verdict=result)
        w,h=(720,1520) if angle=='P' else (1520,720)
        e.update(android=dict(device='test-phone',package='org.test.rows',width=w,height=h,
                              build=str(build),version_name='1.0'),
                 captured_at=f'2026-12-23T10:{minute:02d}:00+08:00',
                 time=f'2026-12-23T11:{n:02d}:00+08:00',
                 conditions='Only selected rows',intent='current',number=n+2)
        e['facts']=fact_digest(d,e)
        d['evidence'].append(e)
    apply(d)
    return d


class OutcomeMatrix(unittest.TestCase):
    def test_independent_five_and_reversed_order(self):
        for a,b,expected,target in [
             ((43,'P','fixed',10),(44,'P','persists',15),'Reopened',44),
             ((43,'P','fixed',10),(43,'L','persists',15),'Reopened',43),
             ((43,'L','persists',10),(43,'P','fixed',15),'Reopened',43),
             ((43,'P','fixed',10),(43,'L','fixed',15),'Verified',43),
             ((43,'P','persists',10),(43,'P','fixed',15),'Verified',43),
             ((43,'P','fixed',10),(43,'P','persists',15),'Reopened',43)]:
            for pair in [(a,b),(b,a)]:
                d=case(*pair)
                self.assertEqual(resolve(d).status,expected,pair)
                self.assertEqual(resolve(d).target['android']['build'],str(target),pair)
                self.assertEqual(can_verify(d),expected=='Verified')

    def test_newer_build_requires_failure_condition_coverage(self):
        events=[(43,'L','persists',5),(43,'P','fixed',8),(44,'P','fixed',10),(44,'L','fixed',12)]
        for seq in permutations(events):
            self.assertEqual(case(*seq)['status'],'Verified')
        for seq in permutations(events[:3]):
            d=case(*seq)
            self.assertEqual(d['status'],'Reopened')
            self.assertEqual(resolve(d).open[0]['android']['width'],1520)

    def test_no_signature_only_tiebreaker(self):
        for moment in (10,9):
            self.assertFalse(can_verify(case((43,'P','persists',10),(44,'P','fixed',moment))))
        self.assertFalse(can_verify(case((43,'P','persists',10),(43,'P','fixed',10))))

    def test_timezones_and_clock_failure(self):
        d=case((43,'P','persists',10),(43,'P','fixed',15))
        a,b=d['evidence'][1:]
        for time,expected in [('2026-12-23T02:11:00Z',True),('2026-12-23T02:09:00Z',False),('bad',False)]:
            b['captured_at']=time
            b['facts']=fact_digest(d,b)
            self.assertEqual(can_verify(d),expected)

    def test_different_conditions_never_silently_merge(self):
        for key in ['conditions','environment','steps','basis','expected']:
            d=case((43,'P','persists',10),(44,'P','fixed',15))
            e=d['evidence'][-1]
            e[key]+=' / alternate setup'
            e['facts']=fact_digest(d,e)
            self.assertEqual(apply(d).status,'Reopened',key)

    def test_cannot_reproduce_does_not_clear_failure(self):
        for verdict in ['uncertain','cannot_reproduce']:
            d=case((43,'P','persists',10),(44,'P',verdict,15))
            self.assertFalse(can_verify(d))
            self.assertEqual(d['status'],'Reopened')

    def test_old_failure_not_erased_by_changing_facts(self):
        d=case((43,'P','persists',10),(44,'P','fixed',15))
        d['actual']='Changed after the first round'
        b=d['evidence'][-1]
        b['facts']=fact_digest(d,b)
        self.assertEqual(apply(d).status,'Reopened')

    def test_scope_is_explicit_and_reversible(self):
        d=case((44,'L','persists',12),(43,'P','fixed',10))
        a,b=(x['uid'] for x in d['evidence'][1:])
        closed=propose(d,b,[b],'Rollback to supported channel','QA Lead')
        self.assertEqual(closed['status'],'Verified')
        self.assertEqual(closed['scope_history'][0]['excluded'],[a])
        self.assertNotIn('scope_history',d)
        reopened=propose(closed,a,[a,b],'Release 44 is in scope again','QA B')
        self.assertEqual(reopened['status'],'Reopened')
        self.assertEqual(reopened['scope_history'][0],closed['scope_history'][0])
        self.assertEqual(closed['evidence'],d['evidence'])
        for params in [(b,[],'r','a'),(b,[b],' ','a'),(b,[b],'r',' '),(a,['none'],'r','a')]:
            with self.assertRaises(ValueError):propose(d,*params)

    def test_broken_scope_never_yields_a_confirmed_fix(self):
        d=case((43,'L','persists',12),(43,'P','fixed',15))
        b=d['evidence'][2]['uid']
        d=propose(d,b,[b],'Portrait only','Lead')
        for bad in [dict(excluded=[b]),dict(included=[]),dict(reason=' '),dict(excluded=['other']),dict(reviewer='')]:
            x=deepcopy(d)
            x['scope_history'][0].update(bad)
            with self.assertRaises(ValueError):resolve(x)

    def test_signed_scope_not_inherited_by_new_failure(self):
        d=case((43,'L','persists',12),(43,'P','fixed',15))
        b=d['evidence'][2]['uid']
        d=propose(d,b,[b],'Portrait only','Lead')
        item=case((45,'P','persists',32))['evidence'][-1]
        item['facts']=fact_digest(d,item)
        d['evidence'].append(item)
        self.assertEqual(apply(d).status,'Reopened')
        self.assertIn(item,resolve(d).open)

    def test_history_never_changes_target(self):
        d=case((44,'P','persists',21),(49,'P','fixed',24))
        e=d['evidence'][-1]
        e['intent']='history'
        e['facts']=fact_digest(d,e)
        self.assertEqual(apply(d).status,'Reopened')
        self.assertEqual(resolve(d).target['version'],'1.0 (44)')

    def test_invalidated_scope_no_longer_applies(self):
        d=case((44,'P','persists',21),(43,'P','fixed',24))
        uid=d['evidence'][-1]['uid']
        d=propose(d,uid,[uid],'Rolled back','Lead')
        d['scenario_revision']=1
        self.assertIsNone(resolve(d).scope)
        self.assertFalse(can_verify(d))


class DesktopRounds(unittest.TestCase):
    def setUp(self):
        out=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path=out/'cases.sqlite3'
        self.enterContext(patch.object(QMessageBox,'warning',return_value=QMessageBox.No))
        self.enterContext(patch.object(QMessageBox,'exec',return_value=QMessageBox.No))
        self.w=Studio(self.path)
        self.w.show()
        self.owner=self.w.store.insert(issue('North Lab'),[solid()])
        self.w.show_case(self.owner)
        self.addCleanup(self.shutdown)
        APP.processEvents()

    def shutdown(self):
        self.w.dirty=False
        self.w.close()
        APP.processEvents()

    def sign(self,build,verdict,wide=True,condition='Local',history=False):
        def fill(x):
            x.show()
            x.attach(solid(*( (200,100) if wide else (100,200))))
            x.version.setText(build)
            if history:x.intent.setCurrentIndex(1)
            x.conditions.setText(condition)
            x.result.setPlainText('Rows incorrect' if verdict=='persists' else 'Only 0042')
            x.reviewer.setText('Reviewer')
            select(x.conclusion,verdict)
            x.ok.click()
            self.assertEqual(QDialog.result(x),1)
            return 1
        with patch.object(Retest,'exec',fill):self.w.retest()
        APP.processEvents()
        d=self.w.store.current(self.owner)
        self.assertEqual(self.w.data,d)
        self.assertIn('imported_at',d['evidence'][-1])
        self.assertNotIn('captured_at',d['evidence'][-1])
        return d

    def test_manual_local_older_build_and_restart(self):
        self.sign('44','persists')
        self.sign('43','fixed')
        self.w.close()
        self.w=Studio(self.path)
        self.w.show_case(self.owner)
        d=self.w.data
        self.assertEqual(d['status'],'Reopened')
        self.assertFalse(can_verify(d))
        self.assertEqual(resolve(d).target['version'],'44')
        self.assertEqual(self.w.history.item(0).data(Qt.UserRole+1)[4],'44')
        self.assertNotIn('Verified',summary(self.owner,d))
        self.assertFalse(self.w.fields['status'].isEnabled())

    def test_manual_alternative_branch_and_unknown(self):
        self.sign('prod-a','persists')
        self.sign('unknown','fixed')
        d=self.sign('beta-42','fixed',history=True)
        self.assertEqual(d['status'],'Reopened')
        self.assertEqual(resolve(d).target['version'],'prod-a')

    def test_manual_rotation_and_newer_same_condition(self):
        self.sign('2.0','persists',wide=False)
        d=self.sign('2.0','fixed')
        self.assertEqual(d['status'],'Reopened')
        d=self.sign('2.1','fixed',wide=False)
        self.assertEqual(d['status'],'Verified')

    def test_scope_save_audit_and_stale_preview(self):
        w=self.w
        self.sign('2.0','persists')
        d=self.sign('2.1','fixed',condition='New channel')
        preview=Delivery(w,True)
        preview.show()
        try:
            preview.make.click()
            self.assertTrue(preview.thread.wait(16000))
            APP.processEvents()
            self.assertEqual(preview.stack.currentIndex(),1)
            uid=d['evidence'][-1]['uid']
            edited=propose(d,uid,[uid],'This release is channel B only','Lead')
            w.store.save(self.owner,edited)
            dest=self.path.parent/'stale.zip'
            preview.choose_destination=lambda *_:str(dest)
            preview.save.click()
            self.assertFalse(dest.exists())
            verified=w.store.current(self.owner)
            self.assertEqual(verified['status'],'Verified')
            verified['scope_history'][0]['reason']='rewritten'
            with self.assertRaises(ValueError):w.store.save(self.owner,verified)
            self.assertEqual(w.store.current(self.owner),edited)
        finally:preview.reject()

    def test_legacy_conflict_snapshot_once_preserves_rounds(self):
        self.sign('2.0','persists')
        d=self.sign('2.1','fixed',condition='Different configuration')
        self.w.close()
        d['status']='Verified'
        d.pop('target_uid',None)
        with sqlite3.connect(self.path) as conn:
            conn.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(d),self.owner))
        conn.close()
        self.w=Studio(self.path)
        snapshot=self.w.store.backup
        self.assertTrue(snapshot.is_file())
        self.w.show_case(self.owner)
        self.assertEqual(self.w.data['status'],'Reopened')
        self.assertEqual(self.w.data['evidence'],d['evidence'])
        with sqlite3.connect(snapshot) as conn:
            self.assertEqual(json.loads(conn.execute('SELECT body FROM issues WHERE id=?',(self.owner,)).fetchone()[0]),d)
        conn.close()
        self.w.close()
        self.w=Studio(self.path)
        self.assertIsNone(self.w.store.backup)

    def test_backfill_does_not_cancel_manual_hold(self):
        self.sign('2.4','fixed')
        select(self.w.fields['status'],'Pending')
        self.assertTrue(self.w.persist())
        d=self.sign('2.2','fixed',history=True)
        self.assertEqual(d['status'],'Pending')
        self.assertEqual(resolve(d).target['version'],'2.4')
        self.assertNotIn('Verified',summary(self.owner,d))

    def test_manual_change_of_input_method_keeps_failure(self):
        d=self.sign('2.0','persists')
        e=deepcopy(d['evidence'][-1])
        import uuid
        e.update(steps='Select with a mouse and export',uid=uuid.uuid4().hex,
                 version='2.1',conclusion='fixed',number=3,
                 imported_at='2030-09-01T16:04:00+03:00')
        e['facts']=fact_digest(d,e)
        d['evidence'].append(e)
        self.assertEqual(apply(d).status,'Reopened')

    def test_control_never_converts_import_into_capture(self):
        w=self.w
        for n in range(2):
            w.add_control()
            w.replace(solid(),source=('Import','Clipboard')[n])
            index=len(w.images)-1
            def sign(x):
                select(x.material,index)
                x.version.setText('2.0')
                x.result.setPlainText('Only 0042' if n else 'All rows')
                x.reviewer.setText('QA')
                select(x.conclusion,'fixed' if n else 'persists')
                x.ok.click()
                return QDialog.result(x)
            with patch.object(Retest,'exec',sign):w.retest()
            APP.processEvents()
            item=w.store.current(self.owner)['evidence'][-1]
            self.assertEqual(item['kind'],'retest')
            self.assertIn('imported_at',item)
            self.assertNotIn('captured_at',item)
        self.assertEqual(w.store.current(self.owner)['status'],'Reopened')
        legacy=deepcopy(w.data)
        for e in legacy['evidence'][1:]:
            e['captured_at']=e.pop('imported_at')
            e['facts']=fact_digest(legacy,e)
        self.assertEqual(decision(legacy).status,'Reopened')

    def test_generated_frame_tags_only(self):
        from outcomes import is_frame_tag
        for label in ('+00:01.0  ◉','+026:29.0  Screenshot captured','+00:59.0  已留图'):
            self.assertTrue(is_frame_tag(label))
            self.assertFalse(is_frame_tag(label+' by keyboard'))
        self.assertFalse(is_frame_tag('00:01 Screenshot captured'))

    def test_batch_steps_remain_distinct_after_adoption(self):
        for control in (False,True):
            for version in ('1.1','1.2'):
                d=issue()
                d['revision']=2
                for n,way in enumerate(('keyboard','mouse')):
                    step=f'Select row 0042 using {way} and export.'
                    e=subsequent(version=version if n else '1.1', verdict='fixed' if n else 'persists')
                    e.update(batch_uid='single-batch',intent='current',capture_step=step,
                             captured_at=f'2026-12-22T09:0{n}:00+08:00')
                    if not control:e['steps']+='\\n'+step
                    e['facts']=fact_digest(d,e)
                    d['evidence'].append(e)
                self.assertEqual(apply(d).status,'Reopened')
                self.assertFalse(can_verify(d))
