"""RC16 independent scope, history and delivery-message counterexamples."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest import TestCase
from zipfile import ZipFile

import outcomes
from coverage7 import layout_results
from facts16 import before_review, describe, limited
from letter16 import category
from message15 import DeliveryRecord
from publication import summary, _client_view
from test_publication11 import APP, order, add, pictures, plain
from workspace import fact_digest


def pilot(required='both',result='persists'):
    d=order(required)
    add(d,'compact',result)
    final=add(d,'wide')['uid']
    return outcomes.propose(d,final,[final],'Wide pilot only','Pilot lead',override_initial=required=='both')


def letter(*items,lang='en'):
    return DeliveryRecord('Depot QA',tuple(enumerate(items,2)),lang,'',3,Path('synthetic.zip'),b'').compose(lang)


class ScopeObservations(TestCase):
    def test_ui_both(self):
        self.outputs('both')
    def test_ui_wide(self):
        self.outputs('wide')
    def outputs(self,required):
        from test_dispatch14 import Dispatch
        test=Dispatch()
        test.setUp()
        self.addCleanup(test.doCleanups)
        d=pilot(required)
        before=deepcopy(d)
        self.assertEqual(outcomes.resolve(d).status,'Verified')
        for lang in ('en','zh'):
            raw,pages,brief,_=test.package([(2,d,pictures(d))],lang)
            with ZipFile(BytesIO(raw)) as z:
                texts=[z.read(name).decode('utf-8-sig') for name in ['Issues.csv','report.md']]
            self.assertIn('Verified in limited scope' if lang=='en' else '仅限定范围内通过',texts[0])
            for plan in [pages,brief]:
                texts.append(' '.join(c[3] for p in plan for c in p[1:] if c[0]=='label'))
            texts.extend(summary(2,d,lang,compact=k) for k in (True,False))
            texts.append(letter(d,lang=lang))
            for s in texts:
                for token in (('Wide passed (E03)','Compact failed (E02)','excluded') if lang=='en' else
                              ('宽屏通过（E03）','窄屏失败（E02）','已排除')):
                    self.assertIn(plain(token),plain(s))
                self.assertNotRegex(plain(s),r'Compactnottested|窄屏未测|separateassessment|不属于以上两类|已验证修复1条')
        self.assertEqual(before,d)

    def test_included_failure_and_restoration(self):
        d=outcomes.revert_scope(pilot(),'Include all','Reviewer')
        self.assertEqual(d['status'],'Reopened')
        self.assertFalse(limited(outcomes.resolve(d)))
        self.assertEqual(layout_results(d,lang='en'),'Compact failed (E02) · Wide passed (E03)')
        self.assertNotIn('excluded',letter(d))

    def test_pass_excluded(self):
        d=pilot(result='fixed')
        self.assertIn('Compact passed (E02) — excluded',letter(d))
        self.assertNotIn('failure',letter(d))
        self.assertNotIn('not tested',summary(2,d))

    def test_sign_retest_and_sign_again(self):
        d=pilot()
        first=d['scope_history'][0]
        snapshot=before_review(d,first,'en')
        self.assertIn('Compact failed (E02) · Wide passed (E03)',snapshot)
        self.assertNotIn('excluded',snapshot)
        add(d,'compact')
        self.assertIn('Compact passed (E04)',letter(d))
        self.assertIn('Compact failed (E02)',letter(d))
        self.assertNotIn('when the issue',letter(d))
        d=outcomes.revert_scope(d,'Again','Reviewer')
        self.assertEqual(before_review(d,first,'en'),snapshot)
        self.assertIn('E04',before_review(d,d['scope_history'][1],'en'))
        self.assertIn('excluded',before_review(d,d['scope_history'][1],'en'))

    def test_invalid_clock_excluded(self):
        d=order('both')
        e=add(d,'compact')
        e.update(imported_at='2026-12-23T14:20:00+08:00')
        e['facts']=fact_digest(d,e)
        uid=add(d,'wide')['uid']
        d=outcomes.propose(d,uid,[uid],'Wide only','Pilot',override_initial=True)
        for s in (summary(2,d),letter(d),before_review(d,d['scope_history'][0],'en')):
            self.assertIn('invalid evidence',s)
            self.assertNotIn('Compact not tested',s)
        self.assertNotIn('Compact passed (E02)',before_review(d,d['scope_history'][0],'en'))

    def test_other_build(self):
        d=order('both')
        add(d,'compact')
        add(d,'wide',version='1.4.2')
        text=describe(d,outcomes.resolve(d),'en')
        self.assertIn('Compact not tested',text)
        self.assertIn('1.4.1 Compact passed (E02)',text)
        self.assertIn('historical only',text)
        self.assertNotIn('corrected build',letter(d))

    def test_candidate_not_evidence(self):
        d=order('both')
        add(d,'wide')
        c=add(d,'compact','persists')
        c['pending']=True
        outcomes.apply(d)
        self.assertIn('Compact not tested',letter(d))
        self.assertNotIn('E03',letter(d))

    def test_signed_environment_mismatch(self):
        d=order('both')
        e=add(d,'compact')
        e['conditions']='Guest'
        d['conditions']='Signed in'
        e['facts']=fact_digest(d,e)
        outcomes.apply(d)
        self.assertIn('conditions differ',layout_results(d,lang='en'))
        self.assertNotIn('Compact not tested',letter(d))
        self.assertNotEqual(outcomes.resolve(d).status,'Verified')

    def test_android_orientation_and_other_build(self):
        from test_publication8 import ladder,BAD,WIDE,UP
        i,d,images=ladder(BAD,WIDE,UP)
        ids=[e['uid'] for e in d['evidence'][1:]]
        d=outcomes.propose(d,ids[-1],ids[1:],'Exclude kiosk mode','Scope lead')
        self.assertEqual(category(_client_view(d)),'limited')
        self.assertIn('excluded',letter(d))
        self.assertIn('different build or device',letter(d))
        self.assertNotIn('when the issue',letter(d))

    def test_mixed_exclusions_do_not_request_two_builds(self):
        d=order('compact')
        add(d,'compact','persists')
        msg=letter(pilot(),d)
        self.assertEqual(msg.count('Please let me know'),1)
        self.assertIn('including the failure outside',msg)
        self.assertIn('1 item remains open',msg)

    def test_true_gap_only(self):
        d=order('both')
        add(d,'wide')
        self.assertEqual(category(_client_view(d)),'pending')
        self.assertIn('remaining checks',letter(d))
        self.assertNotRegex(letter(d),r'corrected build|when a fix|next build')
        self.assertNotIn('修复版本',letter(d,lang='zh'))
        self.assertIn('窄屏未测',letter(d,lang='zh'))

    def test_mixed_delivery(self):
        d=order('both')
        add(d,'wide')
        add(d,'compact')
        self.assertIn('Verification is complete',letter(d))
        self.assertIn('1 of the 2',letter(d,pilot()))
        self.assertIn('1 item passed only',letter(d,pilot()))
        self.assertNotIn('separate assessment',letter(d,pilot()))

    def test_expected_draft_question(self):
        a,b,c=order(),order(),order()
        a.update(decision='not_defect')
        b.update(status='Draft')
        c.update(decision='needs_context',reason='Which format is required?')
        msg=letter(a,b,c)
        for term in ('non-defect','draft','Which format','clarification'):
            self.assertIn(term,msg)
        self.assertNotIn('corrected build',msg)

    def test_bad_time_does_not_prompt_for_new_version(self):
        d=order('compact')
        e=add(d,'compact')
        e['imported_at']='2026-12-23T15:00:00+08:00'
        e['facts']=fact_digest(d,e)
        outcomes.apply(d)
        self.assertIn('valid evidence',letter(d))
        self.assertNotIn('corrected build',letter(d))
