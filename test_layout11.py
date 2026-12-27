"""Closure invariants for signed layout evidence, including the old natural-language case."""
import unittest, tempfile, sqlite3, json
from pathlib import Path
from copy import deepcopy
from itertools import product,permutations
from test_audit import issue,subsequent,solid
from workspace import Store,can_verify,fact_digest
from outcomes import apply,propose,revert_scope,resolve,rounds
from test_targets8 import _make
from layout11 import layout_of,strip_layout,missing_layouts
from provenance import scenario

def setup(req='compact',text=''):
    d=issue('Offline QA')
    d.update(version='1.4.0',conditions=text)
    if req:d['layout']=req
    return d

def add(d,key,build=1,verdict='fixed',condition='',env='Local QA only',intent='current'):
    e=subsequent(version='1.4.'+str(build),verdict=verdict)
    e.update(orientation='landscape',intent=intent,conditions=condition,environment=env,
             number=len(d['evidence'])+1,imported_at='2026-12-23T08:%02d:00+08:00'%len(d['evidence']))
    if key:e['layout']=key
    e['facts']=fact_digest(d,e)
    d['evidence'].append(e)
    apply(d)
    return e

class LayoutDecision(unittest.TestCase):
    def test_actual_review_case_and_controls(self):
        for need,seen in [('Compact layout','Wide layout'),('layout=Compact','layout=Wide'),
                          ('窄屏','宽屏'),('ｌａｙｏｕｔ＝Ｃｏｍｐａｃｔ','Wide layout')]:
            d=setup('',need)
            d['environment']='Windows / Compact'
            add(d,'',condition=seen,env='Windows / Wide')
            self.assertEqual(d['status'],'Pending')
            self.assertEqual(missing_layouts(d),('compact',))
            add(d,'',verdict='persists',condition=need,env='Windows / Compact')
            self.assertEqual(d['status'],'Reopened')
            from coverage7 import gap_text
            self.assertIn('Compact failed (E03)',gap_text(d,lang='en'))
            self.assertIn('窄屏失败（E03）',gap_text(d,lang='zh'))
            add(d,'',2,condition=seen,env='Windows / Wide')
            self.assertEqual(d['status'],'Reopened')
            add(d,'',2,condition=need,env='Windows / Compact')
            self.assertTrue(can_verify(d))

    def test_explicit_rule_or_copied_step_not_a_layout_observation(self):
        for field in ('steps','basis'):
            for requirement in ('layout=Compact','Choose Compact layout'):
                d=setup('')
                d[field]=requirement
                e=add(d,'wide',condition='layout=Wide')
                e[field]=requirement
                e['facts']=fact_digest(d,e)
                self.assertFalse(can_verify(d))
                e.pop('layout')
                e['conditions']=''
                e['facts']=fact_digest(d,e)
                self.assertFalse(can_verify(d))
                add(d,'compact')
                self.assertTrue(can_verify(d))

    def test_layout_binding_does_not_depend_on_initial_disposition(self):
        for choice in ('needs_context','not_defect','matches','defect','rule_mismatch'):
            d=setup('compact')
            d['decision']=choice
            add(d,'wide')
            self.assertFalse(can_verify(d))
            self.assertEqual(d['status'],'Pending')
            add(d,'compact')
            self.assertTrue(can_verify(d))

    def test_a_mention_is_not_an_affirmative_observation(self):
        for note in ('Compact layout not tested','Unable to check Compact layout','Wide or Compact layout',
                     'No Compact layout','未测试窄屏','窄屏未验证','Compact layout pending',
                     'Compact layout was not checked','Compact layout excluded'):
            d=setup()
            add(d,'',condition=note)
            self.assertFalse(can_verify(d),note)
        for note in ('Compact layout','layout=Compact','窄屏','Compact layout / offline'):
            d=setup()
            add(d,'',condition=note)
            self.assertTrue(can_verify(d),note)

    def test_both_forms_never_reduced_to_one_observation(self):
        for note in ('Compact + Wide','Narrow and Wide layouts','Layout: Compact + Wide','Wide / Compact','宽窄屏'):
            d=setup('',note)
            self.assertEqual(layout_of(d),'both')
            self.assertFalse(strip_layout(note))
            add(d,'wide')
            self.assertFalse(can_verify(d))
            add(d,'compact')
            self.assertTrue(can_verify(d))

    def test_signed_dimensions_cross_product(self):
        jobs=list(product(('compact','wide'),('portrait','landscape')))
        for count in range(1,5):
            for order in permutations(jobs,count):
                d=_make([(45,side) for _,side in order])
                d.update(layout='both',conditions='both orientations')
                for e,(key,_) in zip(rounds(d),order):
                    e['layout']=key
                    e['facts']=fact_digest(d,e)
                apply(d)
                self.assertEqual(can_verify(d),count==4,order)
                self.assertEqual(set(missing_layouts(d)),{l for l,s in set(jobs)-set(order)})

    def test_notes_can_differ_and_steps_never_assert_coverage(self):
        d=setup('compact','For EU users')
        d['steps']='Select a shipment. Use Compact layout.'
        e=add(d,'',condition='Same user, new session')
        e['steps']=d['steps']
        e['facts']=fact_digest(d,e)
        self.assertFalse(can_verify(d))
        add(d,'compact',condition='Same user, new session')
        self.assertTrue(can_verify(d))
        self.assertEqual(strip_layout('Compact / Wide'),'')
        self.assertEqual(strip_layout('ｌａｙｏｕｔ＝Ｃｏｍｐａｃｔ'),'')
        self.assertEqual(layout_of({'conditions':'wide range of filters'}),'')

    def test_mismatched_or_missing_attestation_not_adopted(self):
        for key,note,env in [('unknown','Compact layout','Compact'),('compact','Wide layout','Windows'),
                             ('compact','','Wide'),('','Compact layout','Windows / Wide'),('','','')]:
            d=setup()
            add(d,key,condition=note,env=env)
            self.assertFalse(can_verify(d))
        d=setup()
        add(d,'compact',intent='history')
        self.assertFalse(can_verify(d))

    def test_layout_changes_protected_by_both_signatures_and_anchor(self):
        d=setup()
        e=add(d,'compact')
        saved=e['facts']
        anchor=scenario(d)
        e['layout']='wide'
        self.assertNotEqual(saved,fact_digest(d,e))
        d['layout']='wide'
        self.assertNotEqual(anchor,scenario(d))
        self.assertFalse(can_verify(d))

    def test_reselected_layout_after_an_edit_requires_current_signatures(self):
        d=setup()
        add(d,'compact')
        self.assertTrue(can_verify(d))
        d.update(scenario_revision=2, layout='compact',verification_invalid=False)
        add(d,'wide')
        self.assertFalse(can_verify(d))
        add(d,'compact')
        self.assertTrue(can_verify(d))

    def test_explicit_exception_is_scoped_and_audited(self):
        d=setup()
        x=add(d,'wide')
        uid=x['uid']
        pinned=propose(d,uid,[uid],'Release line','QA')
        self.assertFalse(can_verify(pinned))
        with self.assertRaises(ValueError):propose(d,uid,[uid],'','QA',override_initial=True)
        signed=propose(d,uid,[uid],'Only Wide in pilot','QA',override_initial=True)
        self.assertTrue(can_verify(signed))
        self.assertEqual(signed['scope_history'][-1]['initial_layouts'],['compact'])
        self.assertFalse(can_verify(revert_scope(signed,'All layouts','QA')))
        self.assertEqual(d['evidence'],signed['evidence'])

    def test_layout_failure_cannot_be_cleared_on_another_layout(self):
        for order in [('wide','compact'),('compact','wide')]:
            d=setup('both')
            for layout in order:add(d,layout,verdict='persists' if layout=='compact' else 'fixed')
            self.assertEqual(d['status'],'Reopened')
            add(d,'wide',2)
            self.assertEqual(d['status'],'Reopened')
            add(d,'compact',2)
            self.assertTrue(can_verify(d))
            add(d,'wide',3)
            self.assertFalse(can_verify(d))

    def test_no_implicit_coverage_by_future_or_older_target(self):
        d=setup('both')
        add(d,'compact')
        e=add(d,'wide',2)
        self.assertFalse(can_verify(d))
        x=add(d,'compact',2)
        x['imported_at']='2026-12-23T09:00:00.001+08:00'
        x['facts']=fact_digest(d,x)
        self.assertFalse(can_verify(d))
        self.assertEqual(missing_layouts(d),('compact',))

    def test_reconcile_and_idempotent_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'cases.sqlite3'
            st=Store(path,False)
            try:
                d=setup('','Compact layout')
                idx=st.insert(d,[solid()])
                d=st.current(idx)
                add(d,'',condition='Wide layout')
                st.save(idx,d,[solid(),solid()])
                saved=deepcopy(d['evidence'])
                d['status']='Verified'
                with st.db:st.db.execute('update issues set body=? where id=?',(json.dumps(d),idx))
            finally:st.db.close()
            for _ in range(2):
                st=Store(path,False)
                try:
                    row=st.current(idx)
                    self.assertEqual(row['status'],'Pending')
                    self.assertEqual(row['legacy_status_rc10'],'Verified')
                    self.assertEqual(row['evidence'],saved)
                    row['evidence'][-1]['layout']='compact'
                    with self.assertRaises(ValueError):st.save(idx,row)
                finally:st.db.close()
            self.assertEqual(len(list(path.parent.glob('before-rc11-*.sqlite3'))),1)
