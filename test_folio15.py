"""RC15 decision pages and evidence pagination. Synthetic, local-only data."""
from collections import Counter
from copy import deepcopy
from io import BytesIO
import re
from unittest import TestCase
from zipfile import ZipFile

from publication import build,issue_pages,render_preview
from test_audit import APP,solid
from test_publication11 import order,add,plain
from workspace import review_key


def samples(count,open_count=4):
    rows=[]
    for i in range(1,count+1):
        d=order('wide')
        d.update(title=f'Count allocation {i:02}',category='Quantity',
                 actual='12 units',expected='5 units',conditions='',
                 steps='Select a warehouse.\nOpen stock.')
        failed=i<=open_count
        if failed:
            d.update(impact=f'Impact {i:02} affects the open allocation.',
                     action=f'Action {i:02} check the count before saving.',
                     workaround=f'Manual step {i:02} compare the ledger.')
        add(d,'wide','fixed' if i in [1,4] else 'persists',version='1.4.1')
        add(d,'wide','persists' if failed else 'fixed',version='1.4.2')
        rows.append((i,d,[solid(900,520) for _ in d['evidence']]))
    return rows


def labels(page):
    return ' '.join(c[3] for c in page[1:] if c[0]=='label')


class DecisionPages(TestCase):
    def publish(self,rows,brief,language):
        pages=[]
        snapshots=[deepcopy(d) for _,d,_ in rows]
        raw=build(rows,language,'Local inventory checks.',preview=pages,brief=brief)
        self.assertEqual(snapshots,[d for _,d,_ in rows])
        with ZipFile(BytesIO(raw)) as z:
            self.assertIsNone(z.testzip())
            md=z.read('report.md').decode('utf8')
            doc=z.read('report.pdf')
            self.assertEqual(doc.count(b'/Type /Page\n'),len(pages))
            self.assertIn(b'/Outlines',doc)
            self.assertGreaterEqual(doc.count(b'/Subtype /Link'),len(pages))
            ids={int(i):int(n) for i,n in re.findall(r'^\| \[FL-(\d+)\].+\| (\d+) \|$',md,re.M)}
            self.assertEqual(issue_pages(pages),ids)
            self.assertEqual(set(ids),{i for i,_,_ in rows})
            for i,ref in ids.items():
                self.assertIn(f'FL-{i:04}',labels(pages[ref-1]))
            for pg in pages:
                self.assertTrue(any(c[0]=='label' and 115<c[2]<1562 for c in pg[1:]))
            if brief:
                self.assertEqual(sorted(z.namelist()),['report.md','report.pdf'])
            else:
                names=[c[-1] for pg in pages for c in pg[1:] if c[0]=='image']
                self.assertEqual(Counter(names),Counter(n for n in z.namelist() if n.endswith('.png')))
                self.assertCountEqual(names,re.findall(r'!\[.*?\]\((.*?)\)',md))
                self.assertFalse(render_preview(pages[-1],z).isNull())
        return pages,md

    def test_fifteen_findings_cover_lists_all_four_business_decisions(self):
        for lang in ('en','zh'):
            with self.subTest(lang=lang):
                pages,md=self.publish(samples(15),True,lang)
                self.assertLessEqual(len(pages),2)
                cover=labels(pages[0])
                for i in range(1,5):
                    for txt in (f'FL-{i:04}',f'Impact {i:02}',f'Action {i:02}',f'Manual step {i:02}'):
                        self.assertIn(txt,cover)
                        self.assertIn(txt,md)
                for token in ('1.4.2','E03','Wide failed' if lang=='en' else '宽屏失败'):
                    self.assertIn(token,cover)

    def test_short_orders_keep_every_authored_risk_once(self):
        for lang in ('en','zh'):
            for n in range(1,6):
                pages,md=self.publish(samples(n,n),True,lang)
                self.assertEqual(len(pages),1)
                for k in range(1,n+1):
                    for label in ('Impact','Action','Manual step'):
                        self.assertEqual(labels(pages[0]).count(f'{label} {k:02}'),1)
                        self.assertIn(f'{label} {k:02}',md)

    def test_thirty_item_management_report(self):
        for lang in ('en','zh'):
            pages,md=self.publish(samples(30,4),True,lang)
            self.assertIn(len(pages),(2,3))
            for k in range(1,5):
                self.assertIn(f'Impact {k:02}',labels(pages[0]))

    def test_short_orders_are_single_page_and_do_not_invent_advice(self):
        for language in ('en','zh'):
            for n in (3,5):
                pages,md=self.publish(samples(n,0),True,language)
                self.assertEqual(len(pages),1)
                for text in (md,labels(pages[0])):
                    self.assertNotIn('Impact 01',text)
                    self.assertNotIn('Business impact',text)
                    self.assertNotIn('业务影响',text)
                    self.assertNotIn('safe to release',text)

    def test_desktop_sheets_keep_signatures_results_and_geometry(self):
        rows=samples(3,1)
        for _,d,_ in rows:
            for e in d['evidence']:
                e['marks']=[['mask',.02,.02,.3,.1],['box',.04,.68,.93,.86]]
                e['review_key']=review_key(e)
        for lang in ('en','zh'):
            pages,md=self.publish(rows,False,lang)
            self.assertLessEqual(len(pages),10)
            self.assertTrue(any(sum(c[0]=='image' for c in pg[1:])>=6 for pg in pages))
            all_labels=plain(' '.join(map(labels,pages)))
            for _,d,_ in rows:
                for e in d['evidence'][1:]:
                    for v in [e['time'],e['imported_at'],e['reviewer'],e['result'],e['version']]:
                        self.assertIn(plain(v),all_labels)
                        self.assertIn(plain(v),plain(md))
            for field in ('impact','action','workaround'):
                self.assertIn(plain(rows[0][1][field]),all_labels)
                self.assertIn(plain(rows[0][1][field]),plain(md))
            for pg in pages:
                boxes=[]
                for kind,x,y,*rest in pg[1:]:
                    if kind!='image':continue
                    w,h,name=rest
                    self.assertLessEqual(x+w,pg[0][0]-76)
                    self.assertLessEqual(y+h,pg[0][1]-122)
                    for a,b,r,z in boxes:
                        self.assertTrue(x>=r or x+w<=a or y>=z or y+h<=b,name)
                    boxes.append((x,y,x+w,y+h))

    def test_long_authored_impact_retained_and_short_reference_links(self):
        rows=samples(3,1)
        rows[0][1]['impact']='\n'.join(f'Inventory exception {k:02}' for k in range(90))
        for brief in (False,True):
            pages,md=self.publish(rows,brief,'en')
            body=' '.join(map(labels,pages))
            for k in range(90):
                self.assertIn(f'Inventory exception {k:02}',body)
                self.assertIn(f'Inventory exception {k:02}',md)
