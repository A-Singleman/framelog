"""Management brief acceptance. Uses synthetic records in memory or a fresh workspace."""
from io import BytesIO
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from test_audit import APP, issue, solid, subsequent
from engine import QFontMetricsF, Qt, font
from framelog import Studio
from panels import Delivery
from publication import build
from workspace import evidence


PROJECT = 'Parcel Zero'
SCOPE = 'Local-only order validation'
QUESTION = 'Which badge total should include gifts?'


def cases():
    fixed = issue(PROJECT)
    fixed.update(title='Incorrect export', severity='High', actual='Exported 90 rows',
                 expected='Export exactly one row', status='Verified', internal_hint='INTERNAL-HINT')
    fixed['evidence'].extend([
        dict(subsequent(version='1.1b'), result='Exported 74 rows'),
        dict(subsequent(version='1.2c', verdict='fixed'), result='Exported row 0042 alone'),
        evidence('capture', pending=True, version='PRIVATE-VERSION', note='PRIVATE-CANDIDATE')])
    open_case = issue(PROJECT)
    open_case.update(title='Unexpected badge', severity='Critical', decision='needs_context',
                     reason=QUESTION, reason_user=True, actual='Badge 5', expected='Badge 4',
                     reviewer='', decided_at='')
    return [(42, fixed, [solid(color=color) for color in ('red', 'green', 'blue', 'black')]),
            (73, open_case, [solid()])]


class ManagementBrief(unittest.TestCase):
    def brief(self, rows, language='en'):
        pages = []
        data = build(rows, language=language, scope=SCOPE, preview=pages, brief=True)
        with ZipFile(BytesIO(data)) as z:
            self.assertIsNone(z.testzip())
            self.assertCountEqual(z.namelist(), ['report.md', 'report.pdf'])
            pdf = z.read('report.pdf')
            self.assertTrue(pdf.startswith(b'%PDF-'))
            self.assertNotRegex(pdf, rb'/Subtype\s*/Image\b')
            md = z.read('report.md').decode('utf8')
        self.assertTrue(pages)
        for page in pages:
            self.assertFalse(any(cmd[0] == 'image' for cmd in page[1:]))
        text = '\n'.join(cmd[3] for page in pages for cmd in page[1:] if cmd[0] == 'label')
        for doc in [md, text]:
            self.assertNotIn('PRIVATE-', doc)
            self.assertNotIn('INTERNAL-HINT', doc)
            self.assertNotRegex(doc, r'!\[|\.png\b|\.jpe?g\b')
        return md, text

    def test_brief_in_both_languages_has_results_and_risks(self):
        for language in ['en', 'zh']:
            with self.subTest(language=language):
                md, text = self.brief(cases(), language)
                self.assertIn('TEST BRIEF' if language == 'en' else '简报', text)
                verdicts = (['High', 'Critical', 'Still failing', 'Fixed', 'Verified'] if language == 'en'
                            else ['高', '严重', '仍有问题', '已修复', '已验证'])
                for doc in [md, text]:
                    for target in [PROJECT, SCOPE, 'FL-0042', 'FL-0073', 'Incorrect export',
                                   'Unexpected badge', 'Exported 90 rows', 'Export exactly one row',
                                   'Badge 5', 'Badge 4', '1.1b', '1.2c', QUESTION, *verdicts]:
                        self.assertIn(target, doc)
                    self.assertLess(doc.index('Exported 74 rows'), doc.index('Exported row 0042 alone'))

    def test_default_full_report_still_contains_attachments(self):
        with ZipFile(BytesIO(build(cases(), scope=SCOPE))) as z:
            md = z.read('report.md').decode('utf8')
            links = re.findall(r'!\[.*?\]\(([^)]+)\)', md)
            self.assertIn('FL-0042/evidence-03.png', links)
            self.assertIn('FL-0073/evidence-01.png', links)
            self.assertNotIn('FL-0042/evidence-04.png', links)
            self.assertCountEqual(z.namelist(), ['report.md', 'report.pdf', *links])
            self.assertRegex(z.read('report.pdf'), rb'/Subtype\s*/Image\b')

    def test_long_title_wraps_without_page_overflow_or_lost_words(self):
        for language in ('en', 'zh'):
            with self.subTest(language=language):
                rows = cases()
                title = 'BEGIN0042 ' + 'ExtremelyLongColumn订单编号 ' * 19 + 'END0042'
                rows[0][1]['title'] = title
                pages = []
                raw = build(rows, language, preview=pages, brief=True)
                with ZipFile(BytesIO(raw)) as z:
                    md = z.read('report.md').decode('utf8')
                self.assertGreaterEqual(md.count(title), 2)
                index = next(line for line in md.splitlines() if line.startswith('| [FL-0042]'))
                number = int(index.rstrip(' |').split('|')[-1])
                self.assertIn('1.2c', index)
                labels = []
                for page in pages:
                    width, height = page[0]
                    lines = []
                    for cmd in page[1:]:
                        if cmd[0] != 'label':
                            continue
                        _, x, y, text, size, _, bold = cmd
                        length = QFontMetricsF(font(size, bold)).horizontalAdvance(text)
                        self.assertLessEqual(x + length, width, text)
                        self.assertTrue(0 < y <= height)
                        lines.append(text)
                    labels.append(''.join(lines))
                self.assertIn('BEGIN0042', labels[number - 1])
                self.assertIn(''.join(title.split()), ''.join(''.join(labels[number - 1:]).split()))

    def test_guardrails_also_apply_to_text_only_brief(self):
        for failure in ('mixed', 'masked', 'stale', 'missing', 'foreign', 'unreviewed-loader'):
            with self.subTest(failure=failure):
                rows = cases()
                i, d, images = rows[0]
                if failure == 'mixed':
                    rows[1][1]['project'] = 'Different client'
                elif failure == 'masked':
                    d['evidence'][0]['marks'] = [['mask', .1, .2, .4, .5]]
                elif failure == 'stale':
                    d['verification_invalid'] = True
                elif failure == 'missing':
                    images.clear()
                elif failure == 'foreign':
                    d['owner_project'] = 'Different client'
                else:
                    d['review_required'] = True
                    rows[0] = i, d, lambda: images
                with self.assertRaises(ValueError):
                    build(rows, brief=True)

    def test_old_fixed_round_is_not_counted_as_current_verification(self):
        rows = cases()
        rows[0][1].update(status='Pending', verification_invalid=True)
        for doc in self.brief(rows):
            self.assertIn('Fixed', doc)
            self.assertIn('Pending retest', doc)
            self.assertIn('A new retest is required', doc)
            self.assertNotIn('Fix confirmed', doc)
            self.assertNotIn('Verified', doc)

    def preview(self):
        tmp = tempfile.TemporaryDirectory(prefix='管理简报 ')
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        w = Studio(root / 'cases.sqlite3', False)
        self.addCleanup(w.close)
        w.show()
        ids = [w.store.insert(d, images) for _, d, images in cases()]
        other = issue('Another customer')
        other.update(title='Excluded client')
        w.store.insert(other, [solid()])
        w.show_case(ids[0])
        dlg = Delivery(w, True)
        dlg.show()
        self.addCleanup(dlg.close)
        APP.processEvents()
        self.assertEqual({dlg.rows.item(j).data(Qt.UserRole) for j in range(dlg.rows.count())}, set(ids))
        dlg.all_button.click()
        self.assertCountEqual(dlg.selected(), ids)
        dlg.scope.setText(SCOPE)
        dlg.format.setCurrentIndex(2)
        self.assertEqual(dlg.format.currentIndex(), 2)
        dlg.make.click()
        self.assertIsNotNone(dlg.thread)
        self.assertTrue(dlg.thread.wait(12000))
        APP.processEvents()
        self.assertEqual(dlg.stack.currentIndex(), 1, dlg.thread.error)
        self.assertTrue(dlg.save.isVisible() and dlg.save.isEnabled())
        self.assertCountEqual(dlg.archive.namelist(), ['report.md', 'report.pdf'])
        self.assertEqual(dlg.md.toPlainText(), dlg.archive.read('report.md').decode('utf8'))
        self.assertIn(QUESTION, dlg.md.toPlainText())
        self.assertNotIn('Excluded client', dlg.md.toPlainText())
        self.assertNotIn('PRIVATE-', dlg.md.toPlainText())
        self.assertEqual(dlg.files.count(), 1 + len(dlg.thread.pages))
        self.assertTrue(dlg.thread.pages)
        for i, page in enumerate(dlg.thread.pages, 1):
            dlg.files.setCurrentIndex(i)
            self.assertFalse(dlg.photo.img.isNull())
            self.assertIn('TEST BRIEF', [cmd[3] for cmd in page[1:] if cmd[0] == 'label'])
        return w, dlg, root

    def test_brief_dialog_saves_only_the_previewed_pdf(self):
        w, dlg, folder = self.preview()
        pdf = dlg.archive.read('report.pdf')
        self.assertTrue(pdf.startswith(b'%PDF-'))
        self.assertNotRegex(pdf, rb'/Subtype\s*/Image\b')
        with patch.object(dlg, 'choose_destination', return_value=''):
            dlg.save.click()
        self.assertIsNone(dlg.dest)
        dest = folder / '简报'
        with patch.object(dlg, 'choose_destination', return_value=str(dest)) as pick:
            dlg.save.click()
        self.assertEqual(pick.call_args.args[1], 'pdf')
        self.assertEqual(dest.with_suffix('.pdf').read_bytes(), pdf)
        self.assertFalse(list(folder.glob('*.zip')))

    def test_moving_one_selected_row_after_preview_blocks_save(self):
        w, dlg, folder = self.preview()
        w.store.transfer(w.current, PROJECT, 'Another customer')
        dest = folder / 'stale.pdf'
        with patch.object(dlg, 'choose_destination', return_value=str(dest)), patch('panels.warning') as error:
            dlg.save.click()
        self.assertTrue(error.called)
        self.assertFalse(dest.exists())
        self.assertIsNone(dlg.dest)


if __name__ == '__main__':
    unittest.main(verbosity=2)
