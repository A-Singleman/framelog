"""An individual pass is not a release decision. Synthetic signed records only."""
from copy import deepcopy
from io import BytesIO
import unittest
from zipfile import ZipFile

import outcomes
from publication import build, issue_pages, summary
from test_publication8 import APP, ladder, plain, UP
from test_publication7 import portrait
from workspace import can_verify


def on_hold(state, *extra, owner=91):
    i,d,images=ladder(UP,*extra,owner=owner)
    assert can_verify(d)
    d.update(status=state,internal_hint='INTERNAL-REVIEW-NOTE')
    return i,d,images


class Publication9(unittest.TestCase):
    def check_held(self, record, expected):
        i,d,images=record
        self.assertEqual(outcomes.resolve(d).held,expected)
        self.assertEqual(d['status'],expected)
        before=deepcopy(d)
        for lang in ('en','zh'):
            def t(en,zh):return zh if lang=='zh' else en
            label=(t('Manually reopened','人工重开') if expected=='Reopened'
                   else t('Retest requested','人工待复测'))
            status=t('Reopened','重开') if expected=='Reopened' else t('Pending retest','待复测')
            src={'clipboard':summary(i,d,lang)}
            for brief in (True,False):
                kind='brief' if brief else 'full'
                pages=[]
                blob=build([(i,d,lambda:images)],lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(blob)) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(len(pages),z.read('report.pdf').count(b'/Type /Page\n'))
                    md=z.read('report.md').decode()
                    self.assertFalse(any('INTERNAL' in k for k in z.namelist()))
                row,=[s for s in md.splitlines() if s.startswith('| [FL-')]
                self.assertIn(label,row)
                self.assertTrue(plain(row).endswith(plain(f'| {status} | 1.0 (45) | {issue_pages(pages)[i]} |')))
                src[kind+' Markdown']=md
                src[kind+' preview']='\n'.join(c[3] for page in pages for c in page[1:] if c[0]=='label')
            for channel,body in src.items():
                required=[status,label,t('The issue remains open','问题尚未结案'),
                          t('This round only','仅本轮通过'),t('Fixed','已修复'),t('Target build','目标版本')]
                if channel!='clipboard':required.append(t('Closure pending 1','尚未结案 1'))
                for e in d['evidence'][1:]:
                    required.extend([e['time'],e['reviewer'],e['version'],f"E{e['number']:02}"])
                    self.assertNotIn(e['uid'],body)
                for token in required:
                    self.assertIn(plain(token),plain(body),(channel,token))
                self.assertNotRegex(plain(body),'Verified|Fixconfirmed|已确认修复|已验证|Defectpersists|仍有问题|'
                                               'Inconclusive|无法判断|INTERNAL|PRIVATE-TEST-DEVICE|held_status|hold_history')
                if lang=='en':self.assertNotRegex(body,'[一-鿿]')
        self.assertEqual(before,d)

    def test_reopened_target_and_an_older_pass_are_not_a_failed_retest(self):
        self.check_held(on_hold('Reopened',(41,'portrait','fixed')),'Reopened')

    def test_pending_hold_survives_target_lock_and_restore(self):
        i,d,images=on_hold('Pending')
        uid=d['evidence'][1]['uid']
        pinned=outcomes.propose(d,uid,[uid],'Release 45 only','Release lead')
        restored=outcomes.revert_scope(pinned,'Resume automatic selection','Release lead')
        for row in (d,pinned,restored):
            self.check_held((i,row,images),'Pending')
        self.assertIn('Release 45 only',summary(i,pinned))
        self.assertNotIn('Release 45 only',summary(i,restored))

    def test_historical_pass_is_labelled_separately(self):
        i,d,images=portrait((*UP,'current'),(41,'portrait','fixed','history'))
        d['status']='Reopened'
        self.check_held((i,d,images),'Reopened')
        self.assertIn('Historical entry',summary(i,d))

    def test_manual_decisions_new_failures_and_signed_closures_have_distinct_totals(self):
        rows=[on_hold('Reopened'),on_hold('Pending',owner=92),
              ladder(UP,(46,'portrait','persists'),owner=93),ladder(UP,owner=94)]
        for lang in ('en','zh'):
            def t(en,zh):return zh if lang=='zh' else en
            for brief in (True,False):
                pages=[]
                data=build(rows,lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(data)) as z:md=z.read('report.md').decode()
                preview='\n'.join(c[3] for page in pages for c in page[1:] if c[0]=='label')
                for body in (preview,md):
                    for term in (t('Closure pending 2','尚未结案 2'),t('Defect persists 1','仍有问题 1'),
                                 t('Fix confirmed 1','已确认修复 1'),t('Reopened 2','重开 2'),
                                 t('Pending retest 1','待复测 1'),t('Verified 1','已验证 1')):
                        self.assertIn(plain(term),plain(body))
                index={s.split(']')[0][-7:]:s for s in md.splitlines() if s.startswith('| [FL-')}
                self.assertIn(t('Manually reopened','人工重开'),index['FL-0091'])
                self.assertIn(t('Retest requested','人工待复测'),index['FL-0092'])
                self.assertIn(t('Reopened','重开'),index['FL-0093'])
                self.assertIn(t('Verified','已验证'),index['FL-0094'])
                for key in ('FL-0093','FL-0094'):
                    self.assertNotRegex(index[key],r'Manually reopened|Retest requested|人工重开|人工待复测')


if __name__=='__main__':
    unittest.main(verbosity=2)
