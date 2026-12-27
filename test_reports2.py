"""RC2 client-facing reports. Only in-memory synthetic records and images are used."""
from copy import deepcopy
from io import BytesIO
import re
import unittest
from zipfile import ZipFile

from test_publication import APP, fixture
from publication import build, client_question, summary


def observation(i, reason=''):
    _, d, images = fixture(i, retest=False)
    d['evidence'] = d['evidence'][:1]
    d['evidence'][0].update(source='指定窗口', note='')
    d.update(category='功能', steps='Open the order.\n+00:08.4  已留图', note='',
             decision='needs_context', reason=reason, expected='', basis_type='unspecified',
             quantity={}, basis='', reviewer='', decided_at='')
    return i, d, images[:1]


def bundle(records, language='en'):
    pages = []
    with ZipFile(BytesIO(build(records, language=language, preview=pages))) as archive:
        return archive.read('report.md').decode(), pages


def labels(page):
    return [cmd[3] for cmd in page[1:] if cmd[0] == 'label']


class ClientReports(unittest.TestCase):
    def test_group_questions_once_and_keep_custom_text(self):
        q = 'Which sales unit applies?'
        records = [observation(3, q), observation(11, q), observation(21), observation(29)]
        records[-1][1].update(category='支付明细', note='原文 0/O', internal_hint='NOT FOR EXPORT')
        original = deepcopy(records[-1][1])
        for lang in ('en', 'zh'):
            md, pages = bundle(records, lang)
            text = '\n'.join(line for page in pages for line in labels(page))
            for doc in (md, text):
                self.assertEqual(doc.count(q), 1)
                self.assertIn('支付明细', doc)
                self.assertIn('原文 0/O', doc)
                self.assertNotIn('NOT FOR EXPORT', doc)
                self.assertIn('Q01', doc)
                self.assertIn('Q02', doc)
                self.assertEqual(doc.count('Please confirm the applicable rule' if lang == 'en'
                                           else '请确认当前版本适用的业务规则'), 1)
            self.assertRegex(md, r'Q01.*FL-0003.*FL-0011')
            self.assertRegex(md, r'Q02.*FL-0021.*FL-0029')
        self.assertEqual(original, records[-1][1])

    def test_no_internal_or_generated_chinese_in_english(self):
        reminders = ('已补充证据，请复核。', '初测已变更，请核对判断。',
                     '测试条件或结果已修改，请重新核对。', '旧版记录，请补充预期依据并复核截图。')
        records = [observation(n, reason) for n, reason in enumerate(reminders, 1)]
        records[2][1]['evidence'][0]['source'] = '演练商店 · 合成样本'
        records[3][1]['evidence'][0]['source'] = 'D:\\PRIVATE\\file.png'
        for lang in ('en', 'zh'):
            md, pages = bundle(records, lang)
            text = md + repr(pages) + ''.join(summary(i, d, lang) for i, d, _ in records)
            for reminder in reminders:
                self.assertNotIn(reminder, text)
            self.assertNotIn('PRIVATE', text)
            self.assertNotIn('The template language', text)
            if lang == 'en':
                self.assertNotRegex(text, '[一-鿿]')
                self.assertIn('Functional', md)
                self.assertIn('Window capture', md)
                self.assertIn('Screenshot captured', md)
            else:
                self.assertIn('已留图', text)
                self.assertIn('功能', text)

    def test_reason_user_preserves_even_a_system_phrase(self):
        rec = observation(42, '已补充证据，请复核。')
        rec[1].update(reason_user=True, steps='用户已留图，查看详情。')
        md, _ = bundle([rec])
        for doc in (md, summary(*rec[:2])):
            self.assertIn('已补充证据，请复核。', doc)
            self.assertIn('用户已留图，查看详情。', doc)

    def test_quantity_prompts_and_reason(self):
        rec = fixture()
        rec[1].update(reason='0 + 1 × 1 = 1，实际 3。', note='')
        item = observation(9, '请核对同一商品的件数，购物车总角标不能作为单品数量。')
        item[1]['quantity'] = dict(observed_metric='cart_badge_unknown')
        md, pages = bundle([rec, item])
        self.assertNotRegex(md + repr(pages) + summary(*item[:2]), '[一-鿿]')
        self.assertIn(r'0 \+ 1 × 1 = 1', md)
        self.assertIn('0 + 1 × 1 = 1', repr(pages))
        self.assertIn('badge', md)

    def test_real_page_references_priority_and_latest_version(self):
        fixed, high, critical = fixture(5), fixture(7), fixture(10)
        fixed[1].update(severity='Critical', status='Verified')
        fixed[1]['evidence'][1].update(conclusion='fixed', result='One piece.')
        high[1].update(severity='High')
        high[1]['evidence'].append(deepcopy(high[1]['evidence'][-1]))
        high[1]['evidence'][-1].update(version='1.12b')
        high[2].append(high[2][-1].copy())
        critical[1].update(severity='Critical', note='A long paragraph.\n' * 91)
        records = [fixed, observation(3), high, critical]
        for lang in ('en', 'zh'):
            md, pages = bundle(records, lang)
            positions = {}
            for j, page in enumerate(pages, 1):
                for value in labels(page):
                    if re.match(r'^FL-\d+   /   ', value):
                        positions[value[:7]] = j
            self.assertEqual(list(positions), ['FL-0010', 'FL-0007', 'FL-0003', 'FL-0005'])
            rows = [line for line in md.splitlines() if line.startswith('| [FL-')]
            self.assertEqual(len(rows), 4)
            for row, (key, number) in zip(rows, positions.items()):
                self.assertIn(f'[{key}](#{key.lower()})', row)
                self.assertIn(f'id="{key.lower()}"', md)
                self.assertTrue(row.endswith(f'| {number} |'), row)
            self.assertIn('1.12b', rows[1])
            self.assertIn('High' if lang == 'en' else '高', rows[1])
            self.assertIn('1.0', rows[2])

    def test_old_retest_stays_historical(self):
        rec = fixture()
        rec[1].update(verification_invalid=True, status='Pending')
        rec[1]['evidence'][-1].update(conclusion='fixed')
        md, pages = bundle([rec])
        for doc in [md, ' '.join(v for p in pages for v in labels(p)), summary(*rec[:2])]:
            self.assertIn('Fixed', doc)
            self.assertIn('Pending retest', doc)
            self.assertIn('A new retest is required', doc)

    def test_summary_drops_pending(self):
        rec = fixture()
        rec[1]['evidence'][-1].update(pending=True, result='PRIVATE candidate')
        self.assertNotIn('PRIVATE', summary(*rec[:2]))

    def test_pending_excluded_from_overview_and_evidence(self):
        rec = fixture()
        candidate = deepcopy(rec[1]['evidence'][-1])
        candidate.update(kind='capture', pending=True, version='PRIVATE-VERSION',
                         environment='PRIVATE-ENV', note='PRIVATE-NOTE', source='PRIVATE-SOURCE')
        rec[1]['evidence'].append(candidate)
        rec[2].append(rec[2][0].copy())
        md, pages = bundle([rec])
        self.assertNotIn('PRIVATE', md + repr(pages) + summary(*rec[:2]))
        self.assertIn('Images  2', md)
        self.assertNotIn('evidence-03.png', md)

    def test_no_stale_clipboard_or_export(self):
        rec = fixture()
        rec[1].update(status='Verified', verification_invalid=True)
        rec[1]['evidence'][-1].update(conclusion='fixed')
        for invoke in (lambda: summary(*rec[:2]), lambda: build([rec])):
            with self.assertRaises(ValueError):
                invoke()
        rec[1].update(status='Pending', owner_project='Other project')
        for invoke in (lambda: summary(*rec[:2]), lambda: build([rec])):
            with self.assertRaises(ValueError):
                invoke()

    def test_preflight_missing_questions(self):
        for reason in ('', '已补充证据，请复核。', '0 + 1 × 1 = 1，实际 3。'):
            self.assertEqual(client_question(observation(1, reason)[1]), '')
        custom = '请核对销售单位。'
        self.assertEqual(client_question(observation(1, custom)[1]), custom)

    def test_long_index_rows_repeat_column_headers(self):
        records = [observation(i, 'Which profile?') for i in range(1, 7)]
        records[0][1].update(title='Multiline | title\n' + '订单号 0042 ' * 320 + 'End of title')
        records[1][1].update(version='Release-0042-' * 24 + 'ReleaseEnd')
        md, pages = bundle(records)
        self.assertIn(r'Multiline \| title<br>', md)
        self.assertEqual(md.count('End of title'), 2)
        tables = [p for p in pages if 'Latest version' in labels(p)]
        self.assertGreaterEqual(len(tables), 2)
        for table in tables:
            self.assertIn('Severity', labels(table))
            self.assertIn('Page', labels(table))
            self.assertTrue(any(v.startswith('FL-') or '0042' in v for v in labels(table)))
        for key, number in re.findall(r'^\| \[(FL-\d+)\].+\| (\d+) \|$', md, re.M):
            self.assertTrue(any(v.startswith(key + '   /') for v in labels(pages[int(number)-1])))


if __name__ == '__main__':
    unittest.main(verbosity=2)
