"""A single round never speaks for an uncovered initial defect in client output."""
from copy import deepcopy
from io import BytesIO
import unittest
from zipfile import ZipFile

import outcomes
from android_meta import environment, pixel_hash
from publication import build, issue_pages, summary
from test_audit import APP, issue, solid, subsequent
from test_publication6 import plain
from workspace import approve_owner, fact_digest


def portrait(*events, owner=72, version=42):
    """Signed simulation with noncontiguous IDs and user-written expectations."""
    d = issue('Print Lab')
    d.update(conditions='Portrait', steps='Export selected rows in portrait mode.',
             expected='Export the selected rows only.', revision=5)
    approve_owner(d, 'explicit')
    images = []
    for n, (build_id, direction, verdict, intent) in enumerate(
            [(version, 'portrait', '', ''), *events]):
        im = solid(*( (90,160) if direction == 'portrait' else (160,90) ))
        images.append(im)
        label = f'1.0 ({build_id})'
        stamp = f'2026-12-23T10:{1+n:02}:00+08:00'
        a = dict(issue=owner, primary=d['evidence'][0]['uid'], device='PRIVATE-TEST-DEVICE',
                 package='org.framelog.report', kind='emulator', model='Demo', android='14',
                 version_name='1.0', build=str(build_id), version=label,
                 width=im.width(), height=im.height(), system_bars=0, digest=pixel_hash(im), taken=stamp)
        if not n:
            d.update(version=label, environment=environment(a))
            e = d['evidence'][0]
            e.update(time=stamp)
        else:
            e = subsequent(version=label, verdict=verdict)
            e.update(time=f'2026-12-23T11:{n:02}:00+08:00', conditions=direction.capitalize(),
                     orientation=direction, intent=intent, steps=d['steps'], basis=d['basis'],
                     expected='Only selected rows', reviewer=f'Tester {n}')
            d['evidence'].append(e)
        e.update(version=label, number=1+n*5, android=a, captured_at=stamp,
                 source='Android ADB', environment=environment(a))
        if n:
            e['facts'] = fact_digest(d,e)
    outcomes.apply(d)
    return owner,d,images


class Publication7(unittest.TestCase):
    def check_all(self, record, status, target, *, incomplete=False, approved=False):
        i,d,images=record
        before = deepcopy(d)
        self.assertEqual(d['status'],status)
        for lang in ('en','zh'):
            def t(en,zh):return zh if lang=='zh' else en
            marker = t('Target build results','目标版本验证情况')
            limitation = t('Limited scope','限定范围')
            build_num = target or t('Not set','尚未指定')
            state = t('Pending retest','待复测') if status=='Pending' else t('Verified','已验证')
            documents={'summary':summary(i,d,lang)}
            for brief in (False, True):
                pages=[]
                blob=build([(i,d,lambda:images)],lang,preview=pages,brief=brief)
                with ZipFile(BytesIO(blob)) as z:
                    md=z.read('report.md').decode()
                    self.assertIsNone(z.testzip())
                    if brief:self.assertEqual(sorted(z.namelist()),['report.md','report.pdf'])
                    self.assertEqual(z.read('report.pdf').count(b'/Type /Page\n'),len(pages))
                row,=[r for r in md.splitlines() if r.startswith('| [FL-')]
                self.assertTrue(plain(row).endswith(plain(f'| {state} | {build_num} | {issue_pages(pages)[i]} |')),row)
                self.assertEqual(marker in row,incomplete,row)
                self.assertEqual(limitation in row,approved,row)
                overview=md.split('## '+t('Issue index','问题目录'))[0]
                if incomplete:self.assertIn(marker,overview)
                if approved:
                    self.assertIn(limitation,overview)
                    self.assertIn(t('Verified in limited scope','仅限定范围内通过'),overview)
                    self.assertNotIn(t('Fix confirmed','已确认修复'),overview)
                kind='brief' if brief else 'full'
                documents[kind+' Markdown']=md
                documents[kind+' preview']='\n'.join(c[3] for p in pages for c in p[1:] if c[0]=='label')
            for channel, text in documents.items():
                words = [state,'1.0 (42)','E01',t('Portrait','竖屏')]
                for entry in d['evidence'][1:]:
                    words.extend([f"E{entry['number']:02}",entry['reviewer'],entry['version']])
                    if entry['intent']=='history':words.append(t('Historical entry','历史补录'))
                    self.assertNotIn(entry['uid'],text)
                if incomplete:
                    words += [marker,t('Target build','目标版本'),build_num]
                if approved:
                    words += [limitation,'Publish landscape only','Review lead',d['scope_history'][-1]['time']]
                if status=='Pending':
                    self.assertNotRegex(text,'Verified|Fix confirmed|已验证|已确认修复')
                self.assertNotIn('PRIVATE-TEST-DEVICE',text)
                for word in words:
                    self.assertIn(plain(word),plain(text),(channel,word))
            self.assertEqual(d,before)

    def test_older_build_is_only_a_passing_round(self):
        self.check_all(portrait((41,'portrait','fixed','current')),'Pending',None,incomplete=True)

    def test_newer_build_other_direction_does_not_resolve_initial(self):
        self.check_all(portrait((43,'landscape','fixed','current')),'Pending','1.0 (43)',incomplete=True)

    def test_only_historical_results_have_no_current_target(self):
        for verdict in ('fixed','persists'):
            with self.subTest(verdict=verdict):
                self.check_all(portrait((44,'portrait',verdict,'history')),'Pending',None,incomplete=True)

    def test_later_portrait_retest_can_resolve_both_gaps(self):
        signed = [(41,'portrait','fixed','current'),(43,'landscape','fixed','current')]
        self.check_all(portrait(*signed),'Pending','1.0 (43)',incomplete=True)
        self.check_all(portrait(*signed,(43,'portrait','fixed','current')),'Verified','1.0 (43)')

    def test_tester_can_narrow_and_restore_scope_without_losing_evidence(self):
        i,d,ims=portrait((43,'landscape','fixed','current'))
        uid=d['evidence'][1]['uid']
        updated=outcomes.propose(d,uid,[uid],'Publish landscape only','Review lead',override_initial=True)
        self.check_all((i,updated,ims),'Verified','1.0 (43)',approved=True)
        restored=outcomes.revert_scope(updated,'Portrait required again','Review lead')
        self.check_all((i,restored,ims),'Pending','1.0 (43)',incomplete=True)
        self.assertNotIn('Publish landscape only',summary(i,restored))

    def test_mixed_targets_cannot_borrow_a_build_from_another_row(self):
        rows=[portrait((47,'portrait','fixed','history'),owner=15),
              portrait((45,'portrait','fixed','current'),owner=16),portrait(owner=17)]
        for brief in (True,False):
            pages=[]
            with ZipFile(BytesIO(build(rows,brief=brief,preview=pages))) as z:
                md=z.read('report.md').decode()
            index=[line for line in md.splitlines() if line.startswith('| [FL-')]
            self.assertEqual(len(index),3)
            self.assertIn('Pendingretest|Notset|',plain(index[0]))
            self.assertNotIn('47',index[0])
            self.assertIn('Initial build',index[1])
            self.assertIn('Recorded|1.0(42)|',plain(index[1]))
            self.assertIn('Verified|1.0(45)|',plain(index[2]))
            self.assertEqual(sum(c[3]=='Initial build' for p in pages for c in p[1:] if c[0]=='label'),1)


if __name__=='__main__':
    unittest.main(verbosity=2)
