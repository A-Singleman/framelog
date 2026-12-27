"""RC6 output agreement for backfilled, contradictory and explicitly scoped retests."""
from copy import deepcopy
from io import BytesIO
import re
import unittest
from zipfile import ZipFile

from outcomes import apply, propose
from publication import build, summary, issue_pages
from test_audit import APP, issue, solid, subsequent
from workspace import approve_owner, evidence, fact_digest


def manual(*, old_version='2.3', direction='portrait', condition='Filtered list',
           old_intent='current', first='persists', second='fixed'):
    d = issue('Unreleased demo')
    approve_owner(d, 'explicit')
    d['revision'] = 7
    d['evidence'][0]['number'] = 1
    a = dict(subsequent(version='2.4', verdict=first), source='Import',
             number=7, time='2026-12-23T12:30:00+08:00', reviewer='Tester A',
             orientation=direction, conditions=condition, intent='current',
             imported_at='2026-12-23T10:45:00+08:00')
    b = dict(subsequent(version=old_version, verdict=second), source='Import',
             number=102, time='2026-12-23T13:45:00+08:00', reviewer='Tester B',
             orientation='portrait', conditions='Filtered list', intent=old_intent,
             imported_at='2026-12-23T11:50:00+08:00')
    private = evidence('capture', pending=True, candidate_number=4, version='HIDDEN-BUILD',
                       conditions='HIDDEN-CONDITION', note='HIDDEN-NOTE')
    d['evidence'].extend((a, private, b))
    d['archived'] = [dict(a, number=33, version='HIDDEN-ARCHIVE')]
    for entry in (a, b):
        entry['facts'] = fact_digest(d, entry)
    apply(d)
    ims = [solid(90, 160), solid(160, 90) if direction == 'landscape' else solid(90, 160),
           solid(90, 160, '#2b8293'), solid(90, 160, '#a83838')]
    return d, ims


def plain(text):
    return ''.join(re.sub(r'\\(.)', r'\1', text).split())


class Publication6(unittest.TestCase):
    def outputs(self, d, ims, lang='en', *, lazy=True):
        before = deepcopy(d)
        yield 'clipboard', summary(12, d, lang)
        for brief in (True, False):
            pages = []
            data = build([(12, d, (lambda: ims) if lazy else ims)], lang, preview=pages, brief=brief)
            kind = 'brief' if brief else 'full'
            with ZipFile(BytesIO(data)) as z:
                self.assertIsNone(z.testzip())
                md = z.read('report.md').decode()
                pdf = z.read('report.pdf')
                self.assertTrue(pdf.startswith(b'%PDF'))
                self.assertEqual(pdf.count(b'/Type /Page\n'), len(pages))
                self.assertNotIn('HIDDEN', md + repr(pages))
                self.assertIn('| %d |' % issue_pages(pages)[12], md)
                if brief:
                    self.assertEqual(sorted(z.namelist()), ['report.md', 'report.pdf'])
                    self.assertNotRegex(pdf, rb'/Subtype\s*/Image\b')
                else:
                    shots = sorted(s for s in z.namelist() if 'evidence-' in s)
                    self.assertEqual(shots, ['FL-0012/evidence-01.png','FL-0012/evidence-07.png',
                                             'FL-0012/evidence-102.png'])
            yield kind + ' Markdown', md
            yield kind + ' preview', '\n'.join(c[3] for pg in pages for c in pg[1:] if c[0] == 'label')
        self.assertEqual(before,d)

    def test_last_signature_cannot_choose_the_target_build(self):
        d, ims = manual(old_intent='history')
        for language in ('en','zh'):
            for source, text in self.outputs(d, ims, language):
                expected = (['Reopened','Target build','Mixed results','Unresolved','Still failing',
                             'Historical entry','Imported'] if language == 'en' else
                            ['重开','目标版本','结论冲突','未解决证据','仍有问题','历史补录','导入'])
                for value in expected + ['E07','E102','2.4','2.3','Tester A','Tester B',
                                         '10:45:00','12:30:00','11:50:00','13:45:00']:
                    self.assertIn(plain(value), plain(text), (source,value))
                self.assertNotRegex(text, 'Verified|Fix confirmed|已验证|已确认修复|HIDDEN|E33')
                if 'Markdown' in source:
                    row = next(line for line in text.splitlines() if line.startswith('| [FL-0012]'))
                    self.assertRegex(row,r'\| 2\.4 \| \d+ \|$')
                if source == 'clipboard':
                    self.assertIn('2.4', next(line for line in text.splitlines() if expected[1] in line))

    def test_two_orientations_and_custom_conditions_stay_distinguishable(self):
        d, ims = manual(old_version='2.4', direction='landscape', condition='Offline and filtered')
        for source, text in self.outputs(d, ims, lazy=False):
            for value in ('E07','E102','Offline and filtered','Filtered list','Portrait',
                          'Landscape','Still failing','Fixed','Mixed results','Reopened'):
                self.assertIn(plain(value),plain(text),(source,value))
            if source != 'clipboard':
                self.assertIn('Defectpersists1', plain(text))
            self.assertNotRegex(text,'Verified|Fix confirmed|HIDDEN')

    def test_reviewed_scope_has_reason_signature_and_excluded_evidence(self):
        d, ims = manual(old_version='2.4', direction='landscape')
        b = d['evidence'][-1]['uid']
        d = propose(d,b,[b],'Trial only','Superseded QA')
        d = propose(d,b,[b],'Portrait only by agreement','Project lead')
        stamp = d['scope_history'][-1]['time']
        for source, text in self.outputs(d, ims):
            for value in ('E07','E102','Verified','Outside scope','Target at review','Project lead',
                          'Portrait only by agreement','Still failing',stamp):
                self.assertIn(plain(value),plain(text),(source,value))
            self.assertNotRegex(text,'Superseded QA|Trial only|HIDDEN|Mixed results')
            for ev in d['evidence']:
                self.assertNotIn(ev['uid'],text)
            if source != 'clipboard':
                self.assertIn('Fixconfirmed1',plain(text))

    def test_manual_downgrade_stays_open_in_all_channels(self):
        d, ims = manual(old_version='2.5')
        self.assertEqual(d['status'],'Verified')
        d['status'] = 'Pending'
        for source, text in self.outputs(d, ims):
            self.assertIn('Pendingretest',plain(text),source)
            self.assertNotRegex(text,'Verified|Fix confirmed|HIDDEN')

    def test_unknown_branch_and_inconclusive_round_never_claim_fix(self):
        for version in ('feature-C','Unknown'):
            d, ims = manual(old_version=version, first='uncertain')
            for source, text in self.outputs(d, ims):
                for value in ('Mixed results', 'Pending retest','Inconclusive','Unresolved',version):
                    self.assertIn(plain(value),plain(text),(version,source,value))
                self.assertNotRegex(text,'Verified|Fix confirmed|HIDDEN')

    def test_forced_verified_rejected_before_even_rendering_a_brief(self):
        d, ims = manual()
        d['status']='Verified'
        for brief in (False, True):
            with self.assertRaises(ValueError):
                build([(12,d,ims)],brief=brief)
        with self.assertRaises(ValueError):
            summary(12,d)

    def test_legacy_renderers_cannot_bypass_conflicts_or_expose_candidates(self):
        import reports
        d, ims = manual()
        for func in (reports.markdown, reports.pdf_bytes):
            with self.assertRaises(ValueError):
                func(12,d,ims)


if __name__ == '__main__':
    unittest.main(verbosity=2)
