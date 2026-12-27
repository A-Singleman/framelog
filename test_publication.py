"""Portable delivery acceptance tests. All case content and pixels are synthetic."""
import os
import re
import unittest
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from engine import QApplication, QImage, QColor, QPainter, new_case
from publication import build, summary, render_preview


APP = QApplication.instance() or QApplication([])


def fixture(i=42, shifted=112, retest=True, size=(800, 480)):
    """The second synthetic field is independently redacted, 112 px lower."""
    evidence, images = [], []
    for j, offset in enumerate((0, shifted)):
        w, h = size if j else (800, 480)
        img = QImage(w, h, QImage.Format_RGB32)
        img.fill(QColor('#f4f7f8'))
        p = QPainter(img)
        try:
            p.fillRect(80, 144 + offset, 416, 64, QColor('#ed3c82'))
            p.drawText(90, 180 + offset, 'SYNTHETIC ONLY')
            p.drawText(80, 265 + offset, 'Cart quantity: 3')
        finally:
            p.end()
        img.setText('private', 'Synthetic raw metadata')
        images.append(img)
        entry = dict(kind='initial' if not j else 'retest' if retest else 'control',
                     version='1.0' if not j else '1.1', time='2026-12-22T12:00:00',
                     source='Synthetic Qt fixture', note='Annotated evidence',
                     marks=[['mask', 72/w, (136+offset)/h, 508/w, (216+offset)/h],
                            ['box', 60/w, (122+offset)/h, 520/w, (225+offset)/h]],
                     reviewed=True, environment='Windows fixture', result='',
                     conclusion='', reviewer='', steps='', basis='', expected='',
                     conditions='', baseline=0)
        if j and retest:
            entry.update(result='Three pieces remain.', conclusion='persists',
                         reviewer='QA demo', steps='Repeat add once.',
                         basis='SPEC-A', expected='One piece.', conditions='No promotion')
        evidence.append(entry)
    d = new_case()
    d.update(title=f'Order 0042 / key{i:04} / 0/O', project='Demo shop', version='1.0',
             category='Functional', steps='Open the cart.\nAdd SKU-42 once.',
             environment='Windows fixture', basis_type='requirement', basis='SPEC-A',
             conditions='No promotion', expected='One piece.', actual='Three pieces.',
             decision='defect', status='Reopened' if retest else 'Recorded',
             reviewer='QA demo', decided_at='2026-12-22T12:00:00',
             reason='', quantity=dict(before=0, requested=1, pieces_per_unit=1, after=3,
                                      observed_metric='sku_pieces', applicable=True),
             evidence=evidence, note='Amount 1,280.50 / 测试')
    return i, d, images


class PublicationTests(unittest.TestCase):
    def test_shifted_review_blocks_batch(self):
        rec = fixture()
        for e in rec[1]['evidence']:
            e['reviewed'] = False
            with self.assertRaises(ValueError):
                build([fixture(9), rec])
            e['reviewed'] = True

    def test_flattened_images(self):
        rec = fixture()
        raw = build([rec])
        with ZipFile(BytesIO(raw)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(set(archive.namelist()), {
                'report.md', 'report.pdf', 'FL-0042/evidence-01.png',
                'FL-0042/evidence-02.png', 'FL-0042/detail-01-01.png',
                'FL-0042/detail-02-01.png', 'FL-0042/diff-01-02.png'})
            for path in archive.namelist():
                if not path.endswith('.png'):
                    continue
                img = QImage.fromData(archive.read(path))
                self.assertFalse(img.isNull())
                self.assertFalse(img.textKeys())
                if 'detail' in path:
                    points = [(img.width()//2, img.height()//2)]
                elif 'diff' in path:
                    points = [(92, 158), (92, 270)]
                else:
                    points = [(92, 158 if '01.png' in path else 270)]
                for x, y in points:
                    self.assertEqual(img.pixelColor(x, y).name(), '#101922', path)
            doc = archive.read('report.pdf')
            self.assertTrue(doc.startswith(b'%PDF'))
            self.assertIn(b'%%EOF', doc[-30:])
            self.assertNotIn(b'Synthetic raw metadata', doc)
        self.assertEqual(rec[-1][1].pixelColor(92, 270).name(), '#ed3c82')

    def test_size_mismatch_no_comparison(self):
        rec = fixture(size=(900, 480), retest=False)
        with ZipFile(BytesIO(build([rec]))) as archive:
            self.assertFalse(any('diff' in f for f in archive.namelist()))
            md = archive.read('report.md').decode()
            self.assertIn('Different image sizes', md)
            self.assertIn('Control', md)
            self.assertNotIn('Still failing', md)

    def test_observation_with_unknown_rule(self):
        rec = fixture(retest=False)
        rec[1].update(expected='', decision='needs_context', reason='Check the unit.',
                      basis_type='unspecified', basis='', conditions='', quantity={},
                      reviewer='', decided_at='')
        for lang, tokens in [('en', ('Observation', 'Needs clarification')),
                             ('zh', ('观察', '待确认'))]:
            with ZipFile(BytesIO(build([rec], lang))) as archive:
                md = archive.read('report.md').decode()
                for token in (*tokens, 'Check the unit.'):
                    self.assertIn(token, md)
                    self.assertIn(token, summary(*rec[:2], lang))
                self.assertNotIn('One piece.', md)

    def test_safeguards(self):
        a, b = fixture(4), fixture(5)
        b[1]['project'] = 'Another project'
        for invalid in ([], [a, a], [a, b]):
            with self.assertRaises(ValueError):
                build(invalid)

    def test_escaping_and_local_links(self):
        rec = fixture()
        rec[1]['note'] += '\n![x](https://example.invalid)\n<img src="bad">\n[ref]: //x'
        with ZipFile(BytesIO(build([rec, fixture(7)]))) as archive:
            md = archive.read('report.md').decode()
            self.assertNotIn('<img', md)
            self.assertNotIn('![x]', md)
            self.assertIn('1,280.50', md)
            self.assertIn('0/O', md)
            self.assertIn('Still failing', md)
            self.assertIn('Repeat add once.', md)
            self.assertEqual(set(re.findall(r'!\[.*?\]\(([^)]+)\)', md)),
                             {n for n in archive.namelist() if n.endswith('.png')})

    def test_no_comparable_region(self):
        rec = fixture()
        rec[1]['evidence'][1]['marks'].append(['mask', 0, 0, 1, 1])
        with ZipFile(BytesIO(build([rec]))) as archive:
            md = archive.read('report.md').decode()
            self.assertIn('No comparable area', md)
            self.assertNotIn('0.000%', md)

    def test_difference_ignore_vs_redaction(self):
        rec = fixture(shifted=0)
        rec[1]['evidence'][1]['marks'].append(['ignore', 0, 0, 1, 1])
        with ZipFile(BytesIO(build([rec]))) as archive:
            md = archive.read('report.md').decode()
            self.assertIn('No comparable area', md)
            self.assertIn('Ignored', md)
            img = QImage.fromData(archive.read('FL-0042/evidence-02.png'))
            self.assertEqual(img.pixelColor(0, 0).name(), '#f4f7f8')

    def test_preview_matches_document_and_attachments(self):
        rec = fixture()
        rec[1]['note'] = '\n'.join(f'check line {i+1:02}' for i in range(50))
        rec[1]['archived'] = [{'note':'PRIVATE_ARCHIVE_ONLY'}]
        pages = []
        raw = build([rec], preview=pages)
        with ZipFile(BytesIO(raw)) as archive:
            self.assertGreaterEqual(len(pages), 4)
            self.assertEqual(archive.read('report.pdf').count(b'/Type /Page\n'), len(pages))
            self.assertNotIn('PRIVATE_ARCHIVE_ONLY', repr(pages))
            self.assertNotIn(b'PRIVATE_ARCHIVE_ONLY', archive.read('report.md'))
            self.assertNotIn('QImage', repr(pages))
            self.assertIn('check line 50', repr(pages))
            paths = []
            for page in pages:
                img = render_preview(page, archive)
                self.assertEqual(img.size().toTuple(), page[0])
                for command in page[1:]:
                    if command[0] != 'image':
                        continue
                    _, left, top, w, h, path = command
                    paths.append(path)
                    if 'detail-' in path:
                        x, y = left+w//2, top+h//2
                    else:
                        x = left+round(w*92/800)
                        y = top+round(h*(158 if path.endswith('01.png') else 270)/480)
                    self.assertEqual(img.pixelColor(x,y).name(), '#101922', path)
            self.assertEqual(set(paths), {p for p in archive.namelist() if p.endswith('.png')})

    def test_cancel_does_not_publish_pages(self):
        pages = []
        def cancel(done,total):
            raise InterruptedError
        with self.assertRaises(InterruptedError):
            build([fixture(2),fixture(3)], progress=cancel, preview=pages)
        self.assertEqual(pages, [])

    def test_control_cannot_claim_retest_and_capture_time_survives(self):
        rec = fixture(retest=False)
        rec[1]['evidence'][1]['conclusion'] = 'fixed'
        with ZipFile(BytesIO(build([rec]))) as archive:
            self.assertNotIn(b'Fixed', archive.read('report.md'))
        rec = fixture()
        latest = deepcopy(rec[1]['evidence'][-1])
        latest.update(version='1.2', time='2026-12-22T14:00:00',
                      captured_at='2026-12-22T13:35:09', result='One piece.', conclusion='fixed')
        rec[1]['evidence'].append(latest)
        rec[2].append(rec[2][-1].copy())
        rec[1]['status'] = 'Verified'
        with ZipFile(BytesIO(build([rec]))) as archive:
            md = archive.read('report.md').decode()
            self.assertLess(md.index('Still failing'), md.index('Fixed'))
            self.assertIn('2026-12-22T13:35:09', md)
            self.assertIn('2026-12-22T14:00:00', md)


if __name__ == '__main__':
    unittest.main(verbosity=2)
