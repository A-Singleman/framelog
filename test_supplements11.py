import unittest
from io import BytesIO
from zipfile import ZipFile
from hashlib import sha256
from privacy11 import note_text, terms, scan_handover, attach, inspect_generated
from test_audit import issue,solid
from publication import build

def pack(files):
    data=BytesIO()
    with ZipFile(data,'w') as z:
        for name,raw in files:z.writestr(name,raw)
    return data.getvalue()

class SupplementTests(unittest.TestCase):
    def setUp(self):
        self.names=terms('Juniper Freight',['Juniper Freight','Slate Logistics'])

    def test_all_files_and_nested_names(self):
        for name,raw in [('checks.csv',b'JF-20,Switch to Slate and back'),('slate.txt',b'Clean'),
                         ('decision.md',b'Sl**at**e'),('decision.md',b'Sl<b>at</b>e'),
                         ('decision.md',b'Sl&#97;te'),('notes.txt',b'a@example.invalid'),
                         ('notes.md',b'[more](file:///C:/internal)')]:
            with self.subTest(name=name,raw=raw), self.assertRaises(ValueError):
                scan_handover(pack([('safe.txt','Passed'),('order.zip',pack([(name,raw)]))]),self.names)

    def test_unknown_binary_extensions_and_csv_formula(self):
        for name,data in [('a.pdf',b'%PDF-1.4'),('copy.png',b'raw'),('foo.exe',b'1'),('../a.txt',b'a'),
                          ('a.csv',b'1,=HYPERLINK()'),('a.txt',b'\x00'),('n.md',b'![img](local)')]:
            with self.subTest(name=name),self.assertRaises(ValueError):scan_handover(pack([(name,data)]))

    def test_rendered_archive_matches_expected_images_and_guarded_extras(self):
        pages=[]
        raw=build([(1,issue('Juniper Freight'),[solid()])],'en',preview=pages)
        data=attach(raw,(('Checks.csv',b'JF-20,Switch between test accounts'),('Scope.md',b'Offline preview')),self.names)
        paths=inspect_generated(data,pages,self.names)
        self.assertIn('Supplement/Checks.csv',paths)
        self.assertIn('Supplement/Scope.md',paths)
        self.assertIn('report.pdf',paths)
        with self.assertRaises(ValueError):attach(raw,(('file.csv',b'Slate'),),self.names)

    def test_no_unreviewed_namespace_or_wrong_scope(self):
        for scope in ('Slate','Slate Logistics'):
            pages=[]
            raw=build([(1,issue('Juniper Freight'),[solid()])],'en',scope=scope,preview=pages)
            with self.assertRaises(ValueError):inspect_generated(raw,pages,self.names)
        with self.assertRaises(ValueError):note_text('other/file.txt',b'clean',self.names)

    def test_binary_hashes_bound_to_approved_bytes_and_pdf_text(self):
        p=b'%PDF-1.5 approved'
        trusted={sha256(p).hexdigest():'Approved'}
        self.assertTrue(scan_handover(pack([('report.pdf',p)]),self.names,trusted))
        with self.assertRaises(ValueError):scan_handover(pack([('report.pdf',p+b' changed')]),self.names,trusted)
        with self.assertRaises(ValueError):scan_handover(pack([('report.pdf',p)]),self.names,{sha256(p).hexdigest():'Slate'})

    def test_current_project_can_contain_another_name(self):
        other=terms('NORTH Labs',['NORTH','NORTH Labs'])
        self.assertEqual(note_text('Summary.txt',b'NORTH Labs',other),'NORTH Labs')
        with self.assertRaises(ValueError):note_text('Summary.txt',b'NORTH Labs / NORTH',other)
