"""Independent RC17 acceptance oracle. Expected facts never call the resolver.

Run with unittest discover to exercise a fresh, isolated source build, or run
python test_angle17.py DIR_EN DIR_ZH to check two native --angle17-check runs.
Only the external QA reader uses PDFium, not the desktop app.
"""
import csv
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from zipfile import ZipFile

import pypdfium2 as pdfium


# Status, chronological evidence numbers in the original signed records,
# and facts that have to survive in the current conclusion, in that order.
# PF = portrait failure, LP = landscape pass, PN = portrait not reproduced.
ORACLE = {
    '01': ('Reopened', 'PF LP', 'pf2 lp3'),
    '02': ('Reopened', 'LF PP', 'lf2 pp3'),
    '03': ('Pending', 'LP', 'missing_p lp2'),
    '04': ('Verified', 'PP LP', 'pp2 lp3'),
    '05': ('Reopened', 'PF LF', 'pf2 lf3'),
    '06': ('Verified', 'PF PP', 'pp3'),
    '07': ('Reopened', 'PP PF', 'pf3'),
    '08': ('Pending', 'PP LP', 'missing_p lp3 prior'),
    '09': ('Verified', 'LF PP', 'pp3 excluded'),
    '10': ('Reopened', 'LF PP', 'lf2 pp3'),
    '11': ('Reopened', 'LP PF', 'pf3 lp2'),
    '12': ('Reopened', 'PF PP', 'pf2 invalid clock'),
    '13': ('Pending', 'PP', 'missing_l pp2'),
    '13-b': ('Pending', 'LP', 'missing_p lp2'),
    '14': ('Reopened', 'LF PN', 'lf2 pn3 unknown'),
    '15': ('Reopened', 'PP LP', 'pp2 lp3')
}
TOKENS = {
    'pf2': ('Portrait still fails (E02)', '竖屏仍失败（E02）'),
    'pf3': ('Portrait still fails (E03)', '竖屏仍失败（E03）'),
    'lf2': ('Landscape still fails (E02)', '横屏仍失败（E02）'),
    'lf3': ('Landscape still fails (E03)', '横屏仍失败（E03）'),
    'pp2': ('Portrait passed (E02)', '竖屏已通过（E02）'),
    'pp3': ('Portrait passed (E03)', '竖屏已通过（E03）'),
    'lp2': ('Landscape passed (E02)', '横屏已通过（E02）'),
    'lp3': ('Landscape passed (E03)', '横屏已通过（E03）'),
    'pn3': ('Portrait was not reproduced (E03)', '竖屏未复现（E03）'),
    'unknown': ('fix unconfirmed', '暂不能确认修复'),
    'missing_p': ('Still needed on the target build: portrait', '目标版本尚缺竖屏复测'),
    'missing_l': ('Still needed on the target build: landscape', '目标版本尚缺横屏复测'),
    'excluded': ('Landscape failed (E02) — excluded', '横屏失败（E02），本次签署已排除'),
    'prior': ('1.0 (44) Portrait passed (E02) — historical only, unverified on this build',
              '1.0 (44) 竖屏通过（E02），仅为历史通过，当前版本尚未验证'),
    'invalid': ('Portrait has insufficient evidence (E03)', '竖屏证据有效性不足（E03）'),
    'clock': ('captured after signing', '采集晚于签署')
}
STATES = {'Reopened': ('Reopened','重开'), 'Verified': ('Verified','已验证'),
          'Pending': ('Pending retest','待复测')}
LABELS = {'P': ('Portrait','竖屏'), 'L': ('Landscape','横屏')}
ROUNDS = {'P': ('Fixed','已修复'), 'F': ('Still failing','仍有问题'), 'N': ('Cannot reproduce','无法复现')}
INPUTS = None


def plain(text):
    # PDF CID mapping may substitute compatible CJK glyphs. Markdown escapes
    # parentheses. Preserve numbers, case, punctuation and direction words.
    s = unicodedata.normalize('NFKC',text).replace('\\','')
    return ''.join(s.split())


def pages(raw):
    doc = pdfium.PdfDocument(raw)
    try:
        result = []
        for p in doc:
            text = p.get_textpage()
            result.append(text.get_text_bounded())
            text.close()
            p.close()
        return result
    finally:
        doc.close()


def exercise(folder, language):
    from framelog import Studio, QApplication, ui_font
    from acceptance_angle17 import run
    app = QApplication.instance() or QApplication([])
    if sys.platform == 'win32' and app.platformName() == 'offscreen':
        # The offscreen platform lacks the Windows native font catalogue.
        # Match the workbench's font metrics before mounting any widgets.
        from PySide6.QtGui import QFontDatabase
        fonts = Path(os.environ['SystemRoot'])/'Fonts'
        for name in ('msyh.ttc','msyhbd.ttc','segoeui.ttf','seguisb.ttf','segoeuib.ttf'):
            if (fonts/name).is_file():
                QFontDatabase.addApplicationFont(str(fonts/name))
    app.setFont(ui_font(13))
    return run(app, Studio, folder, language)


class AndroidDelivery17(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if INPUTS:
            cls.paths = INPUTS
        else:
            # Keep global Qt preferences, per-window state and all files local.
            local = tempfile.TemporaryDirectory()
            cls.addClassCleanup(local.cleanup)
            cls.paths = [Path(local.name)/lang for lang in ('en','zh')]
            for lang, folder in zip(('en','zh'),cls.paths):
                cmd = [sys.executable,'-B','-X','utf8',str(Path(__file__).resolve()),'--exercise',str(folder),lang]
                env = dict(os.environ,QT_QPA_PLATFORM='offscreen')
                proc = subprocess.run(cmd,capture_output=True,env=env,timeout=180)
                if proc.returncode:
                    log = folder/'acceptance.log'
                    raise AssertionError((proc.stderr[-1000:], log.read_text('utf8') if log.exists() else folder))
        for lang,folder in zip(('en','zh'),cls.paths):
            log = (folder/'acceptance.log').read_text('utf8')
            assert ' '+lang+' ' in log.splitlines()[0]
            assert 'PASS angle UI' in log and 'Rejected cross-device merge' in log

    def check_facts(self, text, expected, channel, lang):
        clean = plain(text)
        start = 0
        for fact in expected:
            value = TOKENS[fact][lang]
            offset = clean.find(plain(value), start)
            self.assertGreaterEqual(offset,0,(channel,value,text[:1450]))
            start = offset+len(plain(value))
        for key in ('missing_p','missing_l'):
            if key not in expected:
                self.assertNotIn(plain(TOKENS[key][lang]),clean,channel)
        self.assertNotIn('SYNTH-PRIVATE-',text)
        if 'invalid' in expected:
            self.assertNotIn(plain(TOKENS['pp3'][lang]),clean)
        if expected == ['pp3']:
            self.assertNotIn(plain(TOKENS['pf2'][lang]),clean)

    def check_single(self, folder, key, lang, code, row, report, brief, md, line):
        state, rounds, expected = ORACLE[key]
        expected = expected.split()
        status = STATES[state][lang]
        data = json.loads((folder/f'{code}.json').read_text('utf8'))
        self.assertEqual(data['status'],state)
        self.assertEqual(data['selected'],state)
        board = data['board']
        self.assertIn(status,board)
        self.assertIn('1.0 (45)',board)
        if key=='12':
            self.assertIn('E03',board)
            self.assertIn(plain(TOKENS['clock'][lang]).casefold(),plain(board).casefold())
            self.assertIn(('Not valid for closure','不作结案依据')[lang],board)
        elif key=='15':
            self.assertIn(('Manual hold','人工保留')[lang],board)
        else:
            self.check_facts(board,expected,'board',lang)
        badge,target,warning = data['timeline']
        self.assertEqual(badge,status)
        self.assertIn('1.0 (42)',target)
        self.assertIn('1.0 (45)',target)
        by_ref = {e[0]:e for e in data['table']}
        self.assertEqual(len(by_ref),len(rounds.split()))
        for j,(side,result) in enumerate(rounds.split(),2):
            ref = f'E{j:02}'
            version = '1.0 (44)' if key=='08' and j==2 else '1.0 (45)'
            self.assertEqual(by_ref[ref][1:4],[version,ROUNDS[result][lang],LABELS[side][lang]])
        if key=='11':
            self.assertEqual([r[0] for r in data['table']],['E03','E02'])
        if key=='09':
            self.assertEqual(by_ref['E02'][6],('Excluded','已排除')[lang])
        if key=='12':
            self.assertIn(('Not valid for closure','不作结案依据')[lang],warning)
        elif key not in ('04','06'):
            self.check_facts(warning,expected,'timeline',lang)
        preview = data['preview']
        self.assertIn(plain(status+' → '+status),plain(preview))
        self.check_facts(preview.splitlines()[-1],expected,'scope preview',lang)
        if key in ('09','10'):
            proposal = (folder/'exclude.txt').read_text('utf8')
            self.assertIn(('Reopened→Verified','重开→已验证')[lang],plain(proposal))
            self.check_facts(proposal.splitlines()[-1],['pp3','excluded'],'exclude',lang)
        if key=='10':
            restore = (folder/'restore.txt').read_text('utf8')
            self.assertIn(('Verified→Reopened','已验证→重开')[lang],plain(restore))
            self.check_facts(restore.splitlines()[-1],expected,'restore',lang)
        if folder.name in ('02-pin','02-auto'):
            text = (folder/('pin.txt' if folder.name=='02-pin' else 'restore.txt')).read_text('utf8')
            self.check_facts(text.splitlines()[-1],expected,'pin change',lang)
            self.assertEqual(('Pinned target','固定目标')[lang] in target,folder.name=='02-pin')
        self.assertEqual(row[0],code)
        expected_csv = ('Verified in limited scope','仅限定范围内通过')[lang] if key=='09' else status
        self.assertEqual(row[3:6],[expected_csv,'1.0 (42)','1.0 (45)'])
        self.assertEqual(row[7], 'E01 E02' if len(by_ref)==1 else 'E01 E02 E03')
        channels = {'compact':data['ticket'],'full':data['full'],'message':line,
                    'executive':brief,'report':report,'Markdown':md,'CSV':' / '.join(row)}
        for channel, text in channels.items():
            with self.subTest(channel=channel):
                self.check_facts(text,expected,channel,lang)
                if channel!='message':
                    self.assertIn(plain(expected_csv if channel=='CSV' else status),plain(text))
                    self.assertIn(plain('1.0 (45)'),plain(text))
                if key=='15':
                    label = (('Held open for review','人工保留')[lang] if channel=='message' else
                             ('Manually reopened','人工重开')[lang])
                    self.assertIn(plain(label),plain(text))
                if key=='09' and channel!='message':
                    self.assertIn(plain(('limited scope','限定范围')[lang]),plain(text).lower())

    def audit(self, name):
        names = {'02':['02','02-pin','02-auto'],'13':['13','13-b']}.get(name,[name])
        for lang,root in enumerate(self.paths):
            for tag in names:
                with self.subTest(language=('en','zh')[lang],case=tag):
                    folder = root/tag
                    with ZipFile(folder/'delivery.zip') as z:
                        self.assertIsNone(z.testzip())
                        csv_data = z.read('Issues.csv').decode('utf-8-sig')
                        md = z.read('report.md').decode('utf8')
                        brief = '\n'.join(pages(z.read('Executive.pdf')))
                        reports = pages(z.read('report.pdf'))
                    rows = list(csv.reader(io.StringIO(csv_data)))[1:]
                    note = (folder/'message.txt').read_text('utf8')
                    self.assertIn('1.0 (45)',note)
                    selections = {'FL-0002':'01','FL-0003':'02','FL-0004':'04'} if tag=='16' else {
                        'FL-0002': '02' if tag.startswith('02-') else tag}
                    self.assertCountEqual([r[0] for r in rows],selections)
                    messages = [s for s in note.splitlines() if s.startswith('FL-')]
                    self.assertCountEqual([s[:7] for s in messages],selections)
                    for row in rows:
                        code = row[0]
                        key = selections[code]
                        line, = [s for s in messages if s.startswith(code)]
                        # Verify each report section separately. Three identical
                        # titles intentionally make global substring tests unsafe.
                        details = reports[int(row[-1])-1]
                        self.assertIn(code,details)
                        markdown = md.split('# '+code+' ',1)[1].split('<a id="fl-',1)[0]
                        segment = brief.split(code+' Cannot export selected rows / report.pdf')[-1]
                        self.assertNotEqual(segment,brief)
                        segment = re.split(r'FL-\d{4} Cannot export selected rows',segment)[0]
                        self.check_single(folder,key,lang,code,row,details,segment,markdown,line)

    def test_01_portrait_fails(self): self.audit('01')
    def test_02_landscape_fails_auto_pin_restore(self): self.audit('02')
    def test_03_untested(self): self.audit('03')
    def test_04_both_pass(self): self.audit('04')
    def test_05_both_fail(self): self.audit('05')
    def test_06_resolved(self): self.audit('06')
    def test_07_reopened(self): self.audit('07')
    def test_08_different_builds(self): self.audit('08')
    def test_09_exclusion(self): self.audit('09')
    def test_10_restore_original(self): self.audit('10')
    def test_11_opposite_signature_order(self): self.audit('11')
    def test_12_late_capture(self): self.audit('12')
    def test_13_device_isolation(self): self.audit('13')
    def test_14_not_reproduced(self): self.audit('14')
    def test_15_manual_hold(self): self.audit('15')
    def test_16_mixed_project(self): self.audit('16')


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--exercise':
        sys.exit(exercise(Path(sys.argv[2]),sys.argv[3]))
    if len(sys.argv)==3 and all(Path(x).is_dir() for x in sys.argv[1:]):
        INPUTS = list(map(Path,sys.argv[1:]))
        sys.argv = sys.argv[:1]
    unittest.main(verbosity=2)
