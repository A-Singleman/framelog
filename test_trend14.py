"""Cross-build trends and target-only observations in customer documents."""
from copy import deepcopy
from io import BytesIO
from unittest import TestCase
from zipfile import ZipFile

from test_publication11 import APP, add, order, pictures, plain
from publication import build, summary
from outcomes import apply, resolve
from workspace import fact_digest


class ClientTrends(TestCase):
    def channels(self, d, lang):
        before = deepcopy(d)
        yield plain(summary(41, d, lang))
        for brief in (True, False):
            pages = []
            raw = build([(41, d, pictures(d))], lang, brief=brief, preview=pages)
            with ZipFile(BytesIO(raw)) as package:
                self.assertIsNone(package.testzip())
                yield plain(package.read('report.md').decode())
            yield plain(' '.join(c[3] for p in pages for c in p[1:] if c[0] == 'label'))
        self.assertEqual(before, d)

    def test_prior_pass_does_not_make_target_mixed(self):
        d = order('wide')
        add(d, 'wide')
        add(d, 'wide', 'persists', version='1.4.2')
        self.assertTrue(resolve(d).conflict)
        self.assertEqual(resolve(d).status, 'Reopened')
        for lang in ('zh', 'en'):
            for text in self.channels(d, lang):
                self.assertNotRegex(text, 'Mixedresults|结论冲突')
                for token in (('疑似回归', '1.4.1E02通过', '1.4.2E03失败', '宽屏失败（E03）', '重开')
                              if lang == 'zh' else ('Regressionsignal', '1.4.1E02passed',
                                  '1.4.2E03failed', 'Widefailed(E03)', 'Reopened')):
                    self.assertIn(token, text)

    def test_same_target_can_be_mixed_and_regressed(self):
        d = order('both')
        add(d, 'compact')
        add(d, 'wide')
        add(d, 'compact', 'persists', version='1.4.2')
        add(d, 'wide', version='1.4.2')
        for lang in ('zh', 'en'):
            for text in self.channels(d, lang):
                for token in (('疑似回归', '目标版本结论冲突', '窄屏失败（E04）', '宽屏通过（E05）')
                              if lang == 'zh' else ('Regressionsignal', 'Mixedresultsontarget',
                                  'Compactfailed(E04)', 'Widepassed(E05)')):
                    self.assertIn(token, text)
        add(d, 'compact', version='1.4.3')
        add(d, 'wide', version='1.4.3')
        self.assertEqual(resolve(d).status, 'Verified')
        self.assertNotRegex(summary(41, d), 'Mixed results|Regression signal')

    def test_bad_clock_does_not_count_as_a_pass_on_target(self):
        d = order('both')
        add(d, 'compact')
        add(d, 'compact', 'persists', version='1.4.2')
        e = add(d, 'wide', version='1.4.2')
        e['imported_at'] = '2026-12-23T13:00:00+08:00'
        e['facts'] = fact_digest(d, e)
        apply(d)
        text = summary(41, d)
        self.assertIn('Regression signal', text)
        self.assertIn('Wide invalid evidence', text)
        self.assertNotIn('Mixed results', text)
