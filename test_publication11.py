"""Layout-aware delivery. Tests use local synthetic evidence, no live devices."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile
import re
import unittest

from outcomes import apply, propose, revert_scope
from publication import build, summary, issue_pages, render_preview
from test_audit import APP, issue, subsequent, solid, QImage
from workspace import approve_owner, fact_digest, review_key


def plain(text):
    return ''.join(re.sub(r'\\(.)', r'\1', text).split())


def order(required='compact', *, legacy=False):
    d = issue('Depot QA')
    d.update(version='1.4.0', revision=2, conditions='One selection', severity='Critical')
    if legacy:
        d.update(conditions='Compact layout',environment='Desktop / Compact')
    else:
        d.update(layout=required)
    approve_owner(d,'explicit')
    d['evidence'][0].update(number=1,version=d['version'],reviewed=True)
    return d


def add(d, layout, verdict='fixed', *, legacy=False, version='1.4.1', changed=''):
    e = subsequent(version=version,verdict=verdict)
    j = len(d['evidence'])+1
    e.update(number=j,orientation='landscape',reviewed=True,steps=changed or d['steps'],
             conditions='One selection',intent='current',
             imported_at=f'2026-12-23T08:{j:02}:00+08:00',time=f'2026-12-23T09:{j:02}:00+08:00')
    if legacy:
        e.update(conditions=layout.title()+' layout',environment='Desktop / '+layout.title())
    else:
        e.update(layout=layout)
    e['facts']=fact_digest(d,e)
    d['evidence'].append(e)
    apply(d)
    return e


def pictures(d):
    return [solid(960 if e.get('layout')=='wide' or e['conditions']=='Wide layout' else 680,670,
                  f'#10{j+4:02}52') for j,e in enumerate(d['evidence'])]


class ClientLayout11(unittest.TestCase):
    def channels(self,d):
        snapshot=deepcopy(d)
        for lang in ('en','zh'):
            yield lang, 'summary', plain(summary(21,d,lang))
            ims=pictures(d)
            for short in (True,False):
                pages=[]
                raw=build([(21,d,lambda:ims)],lang,preview=pages,brief=short)
                with ZipFile(BytesIO(raw)) as pkg:
                    self.assertIsNone(pkg.testzip())
                    self.assertEqual(len(pages),pkg.read('report.pdf').count(b'/Type /Page\n'))
                    md=pkg.read('report.md').decode()
                    row,=[v for v in md.splitlines() if v.startswith('| [FL-0021]')]
                    self.assertTrue(row.endswith(f'| {issue_pages(pages)[21]} |'))
                    self.assertEqual(len([n for n in pkg.namelist() if '/evidence-' in n]),
                                     0 if short else len(d['evidence']))
                    for page in pages:
                        self.assertFalse(render_preview(page,pkg).isNull())
                for mode,text in [('Markdown',md),('preview','\n'.join(
                        c[3] for p in pages for c in p[1:] if c[0]=='label'))]:
                    self.assertNotIn('scope_history',text)
                    for e in d['evidence']:self.assertNotIn(e['uid'],text)
                    if lang=='en':self.assertNotRegex(text,'[一-鿿]')
                    yield lang, ('brief ' if short else 'full ')+mode, plain(text)
        self.assertEqual(snapshot,d)

    def test_wide_pass_never_claims_compact_coverage(self):
        for legacy in (True,False):
            d=order(legacy=legacy)
            add(d,'wide',legacy=legacy)
            self.assertEqual(d['status'],'Pending')
            for lang,mode,body in self.channels(d):
                expected=('Pending retest','Required layout','Compact not tested','Wide passed') if lang=='en' else (
                    '待复测','初测要求布局','窄屏未测','宽屏通过')
                for token in (*expected,'1.4.1','E02'):
                    self.assertIn(plain(token),body,mode)
                self.assertNotRegex(body,'Verified|Fixconfirmed|已验证|已确认修复')
                if mode!='summary':
                    self.assertIn('Nextstep' if lang=='en' else '使用建议',body)

    def test_both_layouts_require_two_witnesses(self):
        d=order('both')
        add(d,'wide')
        self.assertEqual(d['status'],'Pending')
        add(d,'compact')
        self.assertEqual(d['status'],'Verified')
        for lang,mode,body in self.channels(d):
            self.assertIn('Compact+Wide' if lang=='en' else '窄屏和宽屏',body,mode)
            self.assertIn('Verified' if lang=='en' else '已验证',body,mode)
            self.assertNotRegex(body,'Layoutstillneeded|待复测布局')

    def test_unconfirmed_is_visible_even_without_free_notes(self):
        d=order()
        add(d,'unknown')
        for lang,mode,body in self.channels(d):
            self.assertIn('Unconfirmed' if lang=='en' else '未确认',body,mode)
            self.assertNotRegex(body,'Verified|已验证')

    def test_conflicting_environment_does_not_hide_the_signed_choice(self):
        d=order()
        e=add(d,'compact')
        e['environment']='Windows / Wide'
        e['facts']=fact_digest(d,e)
        apply(d)
        self.assertEqual(d['status'],'Pending')
        for lang,mode,body in self.channels(d):
            self.assertIn('Unconfirmed(selectedCompact)' if lang=='en'
                          else '未确认（选择了窄屏）',body,mode)
            self.assertIn('Windows/Wide',body,mode)
            self.assertNotRegex(body,'Verified|已验证')

    def test_same_build_failure_first_or_last_cannot_disappear(self):
        for reverse in (False,True):
            d=order()
            checks=[('wide','fixed'),('compact','persists')]
            for layout,verdict in checks[::-1] if reverse else checks:
                add(d,layout,verdict)
            self.assertEqual(d['status'],'Reopened')
            for lang,mode,body in self.channels(d):
                self.assertIn('Reopened' if lang=='en' else '重开',body,mode)
                self.assertIn('Stillfailing' if lang=='en' else '仍有问题',body,mode)
                self.assertNotRegex(body,'Verified|Fixconfirmed|已验证|已确认修复')

    def test_signed_exception_preserves_gap_at_review_after_later_compact_pass(self):
        d=order()
        uid=add(d,'wide')['uid']
        scoped=propose(d,uid,[uid],'Wide pilot only','Pilot lead',override_initial=True)
        self.assertEqual(scoped['status'],'Verified')
        self.assertEqual(revert_scope(scoped,'Full test','Pilot lead')['status'],'Pending')
        for later in (False,True):
            if later:add(scoped,'compact')
            for lang,mode,body in self.channels(scoped):
                expected=('Limited scope','Compact not tested','Wide passed') if lang=='en' else (
                    '限定范围','窄屏未测','宽屏通过')
                for token in (*expected,'Wide pilot only','Pilot lead',scoped['scope_history'][-1]['time']):
                    self.assertIn(plain(token),body,mode)
                self.assertNotRegex(body,'Fixconfirmed|已确认修复')

    def test_grouped_screenshot_detail_and_comparison_retain_mask_and_geometry(self):
        d=order()
        add(d,'compact',changed='Select only row 0044, then preview.')
        for e in d['evidence']:
            e['marks']=[['mask',.1,.13,.48,.19],['box',.04,.63,.96,.91]]
            e['review_key']=review_key(e)
        for lang in ('en','zh'):
            pages=[]
            raw=build([(21,d,pictures(d))],lang,preview=pages)
            with ZipFile(BytesIO(raw)) as z:
                md=z.read('report.md').decode()
                self.assertIn('Select only row 0044, then preview.',md)
                self.assertCountEqual(re.findall(r'!\[.*?\]\((.*?)\)',md),[n for n in z.namelist() if n.endswith('.png')])
                for fn in ('evidence-01.png','evidence-02.png','diff-01-02.png'):
                    im=QImage.fromData(z.read('FL-0021/'+fn))
                    self.assertEqual(im.pixelColor(110,103).name(),'#101922')
                self.assertEqual(len(pages),4)
                self.assertEqual(sum(c[0]=='image' for c in pages[-1][1:]),3)
                for pg in pages:
                    boxes=[]
                    for command in pg[1:]:
                        if command[0]!='image':continue
                        _,x,y,w,h,name=command
                        self.assertLessEqual(x+w,pg[0][0]-76)
                        self.assertLessEqual(y+h,pg[0][1]-122)
                        for l,t,r,b in boxes:
                            self.assertTrue(x>=r or x+w<=l or y>=b or y+h<=t,name)
                        boxes.append((x,y,x+w,y+h))


if __name__=='__main__':
    unittest.main(verbosity=2)
