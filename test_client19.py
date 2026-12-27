"""One public label, independent records, explicit links and fail-closed exports."""
import subprocess,sys,sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from workspace import Store
from test_audit import issue,solid
from identity12 import catalog,save_aliases
from projects18 import put,profile,exists,KEYS
from clients19 import linked,ident,rename,stamp,directory
from privacy11 import _check
from supplement19 import add,review,collect,stale
from dispatch14 import Presentation
from clients19 import for_delivery,remember_recipient


class Accounts(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'orders.sqlite3'
        self.s=Store(self.path)
        self.addCleanup(lambda:self.s.db.close())
        self.a='Depot QA'
        self.b='Marble Desk'
        self.customer='Lunar Coast'
        self.i=self.make(self.a)
        self.j=self.make(self.b)

    def make(self,p):
        return self.s.insert(issue(p),[solid()])

    def set_client(self,p,ref,uid=None,client=None,**opts):
        row=dict(client=self.customer if client is None else client,order_ref=ref,**opts)
        return put(self.s,p,row,client_id=uid)

    def legacy(self):
        db=self.s.db
        with db:
            db.execute('CREATE TABLE projects18(project TEXT PRIMARY KEY,'+','.join(k+' TEXT NOT NULL' for k in KEYS)+')')
            for p,ref in ((self.a,'A-10'),(self.b,'A-11')):
                db.execute('INSERT INTO projects18 VALUES(?,?,?,?,?,?,?,?,?)',(p,self.customer,ref,'','','','','','en'))

    def test_order_both_directions_without_name_merge(self):
        x=self.set_client(self.b,'A-11')
        y=self.set_client(self.a,'A-10')
        self.assertNotEqual(x,y)
        self.assertEqual(len(directory(self.s.db)),2)
        self.assertEqual(self.set_client(self.b,'A-11',y),y)
        self.assertEqual(linked(self.s.db,y),[self.a,self.b])

    def test_ten_orders_reopen_independent(self):
        names=[self.a,self.b]+['Site '+str(j) for j in range(8)]
        for p in names[2:]:self.make(p)
        before=self.s.list()
        uid=None
        for j,p in enumerate(names):uid=self.set_client(p,'T-'+str(j+30),uid)
        self.s.db.close()
        self.s=Store(self.path)
        self.assertEqual(before,self.s.list())
        self.assertEqual(set(linked(self.s.db,uid)),set(names))
        self.assertEqual(len({profile(self.s.db,p)['order_ref'] for p in names}),10)

    def test_same_public_project_title(self):
        for j,name in enumerate(['Alpine Studio','Coastal Goods']):
            owner='Marketplace · 00'+str(j)
            self.make(owner)
            self.set_client(owner,'00'+str(j),client=name)
        self.assertNotEqual(ident(self.s.db,'Marketplace · 000'),ident(self.s.db,'Marketplace · 001'))

    def test_rename_changes_only_explicit_links(self):
        x=self.set_client(self.a,'A-10')
        y=self.set_client(self.b,'A-11')
        prior=stamp(self.s.db,self.a)
        rename(self.s,x,self.customer,'Coastal Studio')
        self.assertEqual(directory(self.s.db)[y],self.customer)
        self.assertEqual(profile(self.s.db,self.a)['client'],'Coastal Studio')
        with self.assertRaises(ValueError):put(self.s,self.a,{},expected=prior)

    def test_aba_and_different_recipient(self):
        x=self.set_client(self.a,'A-10')
        tag=stamp(self.s.db,self.a)
        sid=add(self.s,self.i,1,'context','Confirm',text='One desktop site.')
        review(self.s,sid)
        self.assertFalse(stale(self.s,self.i))
        self.set_client(self.a,'A-10',client='')
        self.assertFalse(ident(self.s.db,self.a))
        self.assertTrue(stale(self.s,self.i))
        self.set_client(self.a,'A-10',x)
        self.assertNotEqual(tag,stamp(self.s.db,self.a))
        self.assertTrue(stale(self.s,self.i))
        other=self.set_client(self.b,'A-11',client='Birch Park')
        self.set_client(self.a,'A-10',other,client='Birch Park')
        self.assertEqual(ident(self.s.db,self.a),other)
        self.assertEqual(2,len(linked(self.s.db,other)))

    def test_peer_scopes_not_shared(self):
        uid=self.set_client(self.a,'A-10')
        self.set_client(self.b,'A-11',uid,notes='PrivateMaple')
        self.make('Fifth Branch')
        self.set_client('Fifth Branch','X-208',client='Eastern Shipyard')
        names=catalog(self.s,self.a)
        _check('Lunar Coast',names,'Scope','field')
        for foreign in (self.b,'PrivateMaple','A-11','Eastern Shipyard','x@example.com'):
            with self.subTest(token=foreign),self.assertRaises(ValueError):
                _check('For '+foreign,names,'Scope','field')

    def test_shared_project_word_only_inside_exact_compound_recipient(self):
        self.make('Harbor Lookup')
        self.set_client('Harbor Lookup','HL-01',client='Orchid Deck')
        self.set_client(self.a,'A-10',client='North Harbor')
        names=catalog(self.s,self.a)
        _check('North Harbor',names,'Recipient','identity')
        for word in ('Harbor','West Harbor','Harbor Lookup','Orchid Deck','client: Harbor'):
            with self.assertRaises(ValueError):_check(word,names,'Recipient','identity')
        save_aliases(self.s,'Harbor Lookup',['Harbor'])
        with self.assertRaises(ValueError):_check('North Harbor',catalog(self.s,self.a),'Recipient','identity')

    def test_alias_overrides_public_name(self):
        save_aliases(self.s,self.a,[self.customer])
        with self.assertRaises(ValueError):self.set_client(self.b,'A-11')

    def test_new_issued_title_does_not_approve_foreign_attachment(self):
        with self.s.db:remember_recipient(self.s.db,self.a,self.customer)
        self.set_client(self.b,'A-11')
        names=for_delivery(self.s,self.a,Presentation(self.a,client=self.customer))
        self.assertEqual(names.previous19,self.customer)
        with self.assertRaises(ValueError):_check('For Lunar Coast',names,'File','field')

    def test_old_schema_keeps_evidence_and_unmatched_names_separate(self):
        self.legacy()
        before=self.s.list()
        self.assertFalse(ident(self.s.db,self.a))
        self.assertNotEqual(self.set_client(self.a,'A-10'),self.set_client(self.b,'A-11'))
        self.assertEqual(before,self.s.list())

    def test_process_exit_in_upgrade_rolls_back(self):
        self.legacy()
        before=self.s.list()
        self.s.db.close()
        proc=subprocess.run([sys.executable,'-B','-c',
            "import os,sys,clients19,workspace; s=workspace.Store(sys.argv[1]); clients19._validate=lambda *a:os._exit(47); clients19.put(s,'Depot QA',dict(client='Lunar Coast'))",str(self.path)],
            cwd=Path(__file__).parent,timeout=35)
        self.assertEqual(proc.returncode,47)
        self.s=Store(self.path)
        self.assertFalse(exists(self.s.db,'link19'))
        self.assertEqual(before,self.s.list())
        self.assertEqual(profile(self.s.db,self.a)['order_ref'],'A-10')
        self.set_client(self.a,'A-10')
        self.assertEqual(self.s.db.execute('PRAGMA integrity_check').fetchone(),('ok',))
