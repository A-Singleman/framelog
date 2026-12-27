"""Customer-facing regression tests for independent build/condition ladders."""
from copy import deepcopy
from io import BytesIO
import unittest
from zipfile import ZipFile

import outcomes
from publication import build, issue_pages, summary
from test_publication7 import APP, portrait, plain
from workspace import fact_digest


BAD = (43, 'landscape', 'persists')
WIDE = (44, 'landscape', 'fixed')
UP = (45, 'portrait', 'fixed')
BOTH = (45, 'landscape', 'fixed')


def ladder(*seq, owner=81):
    """Use collection order by build even when the tester signs out of order."""
    i, d, imgs = portrait(*[(n,angle,v,'current') for n,angle,v in seq], owner=owner)
    for e, (n,angle,_) in zip(d['evidence'][1:],seq):
        stamp = f'2026-12-23T10:{n-30:02}:00+08:00'
        e.update(steps=f'Export selected rows in {angle} mode.',captured_at=stamp)
        e['android']['taken'] = stamp
        e['facts'] = fact_digest(d,e)
    outcomes.apply(d)
    return i, d, imgs


class Publication8(unittest.TestCase):
    def check(self, record, expected, build_id=45, *, uncovered=False):
        i,d,images = record
        original = deepcopy(d)
        self.assertEqual(d['status'],expected)
        result = outcomes.resolve(d)
        target = f'1.0 ({build_id})'
        self.assertEqual(result.target['version'],target)
        for lang in ('en','zh'):
            def t(en,zh):return en if lang=='en' else zh
            state = {'Pending':t('Pending retest','待复测'),'Verified':t('Verified','已验证'),
                     'Reopened':t('Reopened','重开')}[expected]
            marker = t('Target coverage gap','目标覆盖不足')
            total = t('Coverage incomplete','覆盖不全')
            hint = outcomes.gap_text(d,result,lang)
            outputs={'clipboard':summary(i,d,lang)}
            for brief in (True,False):
                pages = []
                data = build([(i,d,lambda:images)],lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(data)) as z:
                    self.assertIsNone(z.testzip())
                    self.assertEqual(z.read('report.pdf').count(b'/Type /Page\n'),len(pages))
                    md=z.read('report.md').decode()
                row, = [s for s in md.splitlines() if s.startswith('| [FL-')]
                self.assertTrue(plain(row).endswith(plain(f'| {state} | {target} | {issue_pages(pages)[i]} |')),row)
                self.assertEqual(marker in row,uncovered,row)
                overview=md.split('## '+t('Issue index','问题目录'))[0]
                self.assertEqual(marker in overview,uncovered)
                if uncovered:
                    self.assertIn(total+' 1', overview)
                kind='brief' if brief else 'full'
                outputs[kind+' MD']=md
                outputs[kind+' preview']='\n'.join(c[3] for p in pages for c in p[1:] if c[0]=='label')
            for source,text in outputs.items():
                body=plain(text)
                for term in [state,target,t('Target build','目标版本'),hint]:
                    self.assertIn(plain(term),body,(source,term))
                if uncovered:
                    self.assertIn(plain(marker),body,source)
                    self.assertNotRegex(body,r'Initialtestnotcovered|初测未覆盖|Defectpersists|未解决证据|Unresolved|Mixedresults|结论冲突')
                if expected!='Verified':
                    self.assertNotRegex(body,r'Verified|已验证|Fixconfirmed|已确认修复')
                if lang=='en':
                    self.assertNotRegex(text,'[一-鿿]')
                for entry in d['evidence'][1:]:
                    self.assertNotIn(entry['uid'],text)
                    for term in (f"E{entry['number']:02}",entry['reviewer'],entry['time']):
                        self.assertIn(plain(term),body,(source,term))
                self.assertNotIn('PRIVATE-TEST-DEVICE',text)
        self.assertEqual(original,d)

    def test_automatic_pinned_and_restored_target_retain_missing_landscape(self):
        i,d,imgs=ladder(BAD,WIDE,UP)
        ids=[e['uid'] for e in d['evidence'][1:]]
        pinned=outcomes.propose(d,ids[-1],ids,'Keep build 45','Release lead')
        restored=outcomes.revert_scope(pinned,'Resume automatic selection','Release lead')
        for case in (d,pinned,restored):
            self.check((i,case,imgs),'Pending',uncovered=True)
            note = outcomes.gap_text(case,lang='en')
            self.assertIn('landscape',note.casefold())
            self.assertIn('44',note)
            self.assertIn('横屏',outcomes.gap_text(case,lang='zh'))

    def test_reverse_signature_and_carried_pass_do_not_hide_a_gap(self):
        for seq in ((BAD,UP,WIDE),(BAD,WIDE,(44,'portrait','fixed'),UP)):
            self.check(ladder(*seq),'Pending',uncovered=True)

    def test_target_coverage_can_be_completed(self):
        self.check(ladder(BAD,WIDE,UP,BOTH),'Verified')
        self.check(ladder(BAD,WIDE,(44,'portrait','fixed')),'Verified',44)
        self.check(ladder(UP),'Verified')

    def test_never_fixed_and_uncovered_initial_remain_distinct(self):
        self.check(ladder(BAD,UP),'Reopened')
        self.check(ladder(BAD,WIDE,UP,(46,'landscape','fixed')),'Pending',46)

    def test_signed_exclusion_does_not_change_all_history(self):
        i,d,imgs=ladder(BAD,WIDE,UP)
        ids=[e['uid'] for e in d['evidence'][1:]]
        chosen=outcomes.propose(d,ids[-1],ids[1:],'Exclude kiosk mode','Scope lead')
        self.check((i,chosen,imgs),'Verified')
        self.assertIn('Exclude kiosk mode',summary(i,chosen))
        restored=outcomes.revert_scope(chosen,'Include all devices','Scope lead')
        self.check((i,restored,imgs),'Pending',uncovered=True)

    def test_waiving_initial_gap_never_waives_a_different_missing_condition(self):
        i,d,imgs=ladder(BAD,WIDE,BOTH)
        for e in d['evidence'][1:3]:
            e['conditions'] += ' / Offline'
            e['facts'] = fact_digest(d,e)
        outcomes.apply(d)
        self.check((i,d,imgs),'Pending',uncovered=True)
        ids=[e['uid'] for e in d['evidence'][1:]]
        limited=outcomes.propose(d,ids[-1],ids,'Landscape trial','Scope lead',override_initial=True)
        self.check((i,limited,imgs),'Pending',uncovered=True)
        for lang in ('en','zh'):
            def t(en,zh):return en if lang=='en' else zh
            old=t('Still needed on the target build','目标版本尚缺竖屏')
            for brief in (True,False):
                with ZipFile(BytesIO(build([(i,limited,imgs)],lang,brief=brief))) as z:
                    md=z.read('report.md').decode()
                row,=[s for s in md.splitlines() if s.startswith('| [FL-')]
                self.assertIn(t('Limited scope','限定范围'),row)
                self.assertIn(t('Target coverage gap','目标覆盖不足'),row)
                prior,=[s for s in md.splitlines() if t('Before review','调整前') in s]
                self.assertIn(old,prior)
                self.assertNotIn('Offline',prior)
                self.assertEqual(md.count(old),1)
                self.assertEqual(md.count(t('Last passed on','上次通过为')),1)

    def test_target_and_initial_gaps_grouped_separately_in_one_overview(self):
        rows=[ladder(BAD,WIDE,UP),ladder(BOTH,owner=82),ladder(UP,owner=83)]
        for lang in ('en','zh'):
            def t(en,zh):return en if lang=='en' else zh
            for brief in (True,False):
                with ZipFile(BytesIO(build(rows,lang,brief=brief))) as z:
                    md=z.read('report.md').decode()
                head=md.split('## '+t('Issue index','问题目录'))[0]
                for field,ref in [(t('Target build results','目标版本验证情况'),'FL-0082'),
                                  (t('Target coverage gap','目标覆盖不足'),'FL-0081')]:
                    line,=[line for line in head.splitlines() if field in line]
                    self.assertTrue(line.endswith(ref),line)
                    self.assertEqual(line.count('FL-'),1,line)
                for term in (t('Pending retest  2','待复测  2'),t('Verified  1','已验证  1'),
                             t('Fix confirmed 1','已确认修复 1'),t('Coverage incomplete 1','覆盖不全 1')):
                    self.assertIn(plain(term),plain(head))


if __name__ == '__main__':
    unittest.main(verbosity=2)
