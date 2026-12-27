"""RC3 regression tests. Input consists entirely of synthetic records and pixels."""
from copy import deepcopy
from io import BytesIO
import re
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import publication
from test_publication import APP, fixture


def labels(page):
    return '\n'.join(cmd[3] for cmd in page[1:] if cmd[0] == 'label')


def document(records, brief=False, lang='en'):
    pages = []
    blob = publication.build(records, lang, preview=pages, brief=brief)
    with ZipFile(BytesIO(blob)) as z:
        return pages, z.read('report.md').decode(), z.read('report.pdf'), z.namelist()


def history():
    i, d, images = fixture()
    d.update(note='Compare E03 with E01.', reviewer='Initial tester',
             decided_at='2026-12-22T11:00:06', reason='An extra item was added.')
    first, second = d['evidence']
    first.update(number=1)
    second.update(number=3, reviewer='Second tester', time='2026-12-22T14:03:05')
    candidate = dict(first, kind='capture', pending=True, version='PRIVATE',
                     environment='PRIVATE', note='PRIVATE', candidate_number=1)
    del candidate['number']
    later = dict(second, number=105, version='2.0', reviewer='Final tester',
                 time='2026-12-22T15:03:08', conclusion='fixed', result='One item.')
    d.update(status='Verified', evidence=[first, candidate, second, later],
             archived=[dict(first, number=4, note='PRIVATE')])
    return i, d, [images[0], images[0], images[1], images[1]]


class Report3(unittest.TestCase):
    def test_numbers_signatures_and_packaged_paths(self):
        i, d, images = history()
        original = deepcopy(d)
        for lang in ('en', 'zh'):
            for brief in (False, True):
                pages, md, pdf, paths = document([(i, d, images)], brief, lang)
                for content in (md, '\n'.join(map(labels, pages)), publication.summary(i, d, lang)):
                    for value in ('E01', 'E03', 'E105', d['note'], d['reviewer'], d['decided_at'],
                                  d['reason'], 'Second tester', 'Final tester',
                                  '2026-12-22T14:03:05', '2026-12-22T15:03:08'):
                        self.assertIn(value, content)
                    self.assertNotRegex(content, 'E02|E04|PRIVATE')
                expected = ['report.md', 'report.pdf']
                if not brief:
                    for n in ('01', '03', '105'):
                        expected += [f'FL-0042/evidence-{n}.png', f'FL-0042/detail-{n}-01.png']
                    expected += ['FL-0042/diff-01-03.png', 'FL-0042/diff-01-105.png']
                    self.assertIn('E01 - E105', md)
                self.assertCountEqual(paths, expected)
        self.assertEqual(original, d)

    def test_defend_against_duplicate_or_malformed_numbers(self):
        for n in (1, 0, True, -1, 1.25, '42'):
            i, d, imgs = history()
            d['evidence'][2]['number'] = n
            with self.subTest(n=n), self.assertRaises(ValueError):
                document([(i, d, imgs)])
            with self.subTest(n=n), self.assertRaises(ValueError):
                publication.summary(i, d)

    def test_ordinary_control_stays_referencable_without_a_claim(self):
        i, d, images = fixture(retest=False)
        d['evidence'][1].update(number=8, conclusion='fixed', reviewer='IGNORED')
        d.update(note='See E08 for comparison.')
        for brief in (False, True):
            pages, md, pdf, paths = document([(i, d, images)], brief)
            for doc in (md, '\n'.join(map(labels, pages)), publication.summary(i, d)):
                self.assertGreaterEqual(doc.count('E08'), 2)
                self.assertIn('Control', doc)
                self.assertNotIn('Fixed', doc)
                self.assertNotIn('IGNORED', doc)

    def test_brief_continuations_keep_id(self):
        rec = fixture()
        rec[1]['note'] = '\n'.join(f'Long line {n}' for n in range(160))
        for lang in ('en', 'zh'):
            pages, *_ = document([rec], brief=True, lang=lang)
            split = [labels(p) for p in pages if 'Long line' in labels(p)]
            self.assertGreater(len(split), 2)
            self.assertEqual(sum(p.count('Long line') for p in split), 160)
            self.assertTrue(all('FL-0042' in p for p in split))

    def test_targets_are_not_derived_from_user_text(self):
        records = [fixture(42), fixture(17)]
        records[0][1]['note'] = 'FL-2026   /   private-looking fake title'
        for brief in (False, True):
            pages, md, pdf, paths = document(records, brief)
            self.assertIn(b'/Outlines ', pdf)
            self.assertIn(b'/PageMode /UseOutlines', pdf)
            self.assertGreater(pdf.count(b'/Subtype /Link'), len(pages))
            self.assertNotRegex(pdf, rb'/(?:URI|JavaScript|Launch|GoToR)\b')
            expected = {int(k): int(n) for k, n in re.findall(
                r'^\| \[FL-(\d+)\].+\| (\d+) \|$', md, re.M)}
            self.assertEqual(set(expected), {17, 42})
            self.assertEqual(publication.issue_pages(pages), expected)

    def test_lazy_overview_cannot_include_candidate_metadata(self):
        i, d, images = history()
        pages, md, *_ = document([(i, d, lambda: images)])
        self.assertNotIn('PRIVATE', md + repr(pages))
        self.assertIn('Images  3', md)

    def test_legacy_unassigned_numbers_survive_candidate_filter(self):
        i, d, images = history()
        for e in d['evidence']:
            e.pop('number', None)
        pages, md, pdf, paths = document([(i, d, images)])
        self.assertIn('FL-0042/evidence-03.png', paths)
        self.assertIn('FL-0042/evidence-04.png', paths)
        self.assertNotIn('FL-0042/evidence-02.png', paths)

    def test_navigation_fails_closed_without_publishing_preview(self):
        def reject(raw, count, anchors, bookmarks, links):
            from pdf_navigation import navigate
            return navigate(raw.replace(b'/Annots ', b'/Action ', 1), count,
                            anchors, bookmarks, links)

        preview = []
        with patch('publication.navigate', side_effect=reject):
            with self.assertRaisesRegex(OSError, 'PDF 导航生成失败'):
                publication.build([fixture()], preview=preview)
        self.assertEqual(preview, [])

    def test_pdf_parser_rejects_unknown_layout_and_invalid_destinations(self):
        original = publication.navigate
        with patch('publication.navigate', wraps=original) as call:
            document([fixture()])
        pdf, count, anchors, bookmarks, links = call.call_args.args
        failures = [
            (pdf[:-10], count, anchors, bookmarks, links),
            (pdf.replace(b'00000 n ', b'00001 n ', 1), count, anchors, bookmarks, links),
            (pdf.replace(b'/Catalog', b'/Compute', 1), count, anchors, bookmarks, links),
            (pdf.replace(b'595.000000', b'690.000000', 1), count, anchors, bookmarks, links),
            (pdf.replace(b'\n[ ]\nendobj', b'\n[0]\nendobj', 1), count, anchors, bookmarks, links),
            (pdf, count-1, anchors, bookmarks, links),
            (pdf, count, {}, bookmarks, links),
            (pdf, count, anchors, [], links),
            (pdf, count, anchors, bookmarks, links + [(1, (-1, 0, 2, 3), 'index')]),
        ]
        for j, args in enumerate(failures):
            with self.subTest(j=j), self.assertRaisesRegex(OSError, 'PDF 导航生成失败'):
                original(*args)


if __name__ == '__main__':
    unittest.main()
