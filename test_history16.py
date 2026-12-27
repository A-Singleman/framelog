"""History acceleration must never preserve a different customer's rows or stale edits."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import i18n
from test_audit import APP, issue, solid
from framelog import Studio, Store, Qt
from history16 import HistoryIndex
from panels import translated
from workspace import evidence, review_key


class HistorySafety(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(i18n, '_preference', None))
        self.addCleanup(i18n._select, i18n.language())
        i18n._select('en')
        self.path = Path(tmp.name)/'客户.sqlite3'
        self.store = Store(self.path,False)
        self.addCleanup(self.store.db.close)
        d = issue('North')
        d.update(title='A&B <table> Straße', impact='Hidden orders')
        self.i = self.store.insert(d,[solid()])
        self.index = HistoryIndex()

    def peer(self):
        s = Store(self.path,False)
        self.addCleanup(s.db.close)
        return s

    def snapshot(self):
        return self.index.read(self.store)

    def test_cached_read_does_not_route_or_mutate(self):
        with patch.object(self.store,'list',wraps=self.store.list) as fetch:
            r = self.snapshot().rows[0]
            self.assertIs(r,self.snapshot().rows[0])
            fetch.assert_called_once()
        self.assertEqual(r.issue,self.i)
        self.assertIn('strasse',r.search)
        self.assertIn('hidden orders',r.search)
        self.assertIn('A&amp;B &lt;table&gt;',r.tooltip)
        self.assertNotIn('<table>',r.tooltip)
        self.assertFalse(hasattr(r,'evidence'))
        row = self.store.current(self.i)
        row['note'] = 'new note'
        self.store.save(self.i,row)
        self.assertIn('new note',self.snapshot().rows[0].search)
        self.store.remove(self.i)
        self.assertEqual(self.snapshot().counts,{})

    def test_transfer_and_delete_by_another_connection(self):
        peer = self.peer()
        self.assertEqual(self.snapshot().counts,{'North':1})
        peer.transfer(self.i,'North','North Labs')
        self.assertEqual(self.snapshot().counts,{'North Labs':1})
        self.assertEqual(self.snapshot().images,{'North Labs':(1,1)})
        peer.remove(self.i)
        self.assertEqual(self.snapshot().images,{})

    def test_peer_write_during_load_is_not_cached_as_current(self):
        peer = self.peer()
        original = self.store.list
        def changed():
            rows = original()
            peer.transfer(self.i,'North','Other client')
            return rows
        with patch.object(self.store,'list',side_effect=changed):
            self.snapshot()
        self.assertEqual(self.snapshot().counts,{'Other client':1})

    def test_rollback_and_commit_after_uncommitted_read(self):
        db = self.store.db
        self.assertTrue(self.snapshot().counts)
        db.execute('DELETE FROM issues WHERE id=?',(self.i,))
        self.assertFalse(self.snapshot().counts)
        db.rollback()
        self.assertEqual(self.snapshot().counts,{'North':1})
        db.execute('DELETE FROM issues WHERE id=?',(self.i,))
        self.assertFalse(self.snapshot().counts)
        db.commit()
        self.assertFalse(self.snapshot().counts)

    def test_connection_identity_and_language(self):
        r = self.snapshot().rows[0]
        i18n._select('zh')
        cn = self.snapshot().rows[0]
        self.assertIn(translated('Recorded'),cn.search)
        self.assertNotEqual(r.tooltip,cn.tooltip)
        other = Store(self.path.with_name('independent.sqlite3'),False)
        self.addCleanup(other.db.close)
        other.insert(issue('South'),[solid()])
        self.assertEqual(self.index.read(other).counts,{'South':1})

    def test_review_counts_reject_candidates_and_stale_keys(self):
        d = issue('North')
        e = d['evidence'][0]
        e.update(reviewed=True, review_key=review_key(e))
        d['review_required']=True
        d['evidence'].append(evidence(kind='capture',pending=True))
        i = self.store.insert(d,[solid(),solid()])
        self.assertEqual(self.snapshot().images['North'],(2,1))
        peer = self.peer()
        row = peer.current(i)
        row['evidence'][0]['marks'].append(['mask',.1,.2,.3,.4])
        peer.save(i,row)
        self.assertEqual(self.snapshot().images['North'],(2,2))

    def test_ui_peer_edit_replaces_results_even_on_repeated_search(self):
        w = Studio(self.path,False)
        self.addCleanup(w.close)
        w.show()
        APP.processEvents()
        w.search.setText('strasse')
        self.assertEqual(w.history.item(0).data(Qt.UserRole),self.i)
        d=self.store.current(self.i)
        d['title']='Updated by another instance'
        self.store.save(self.i,d)
        w.refresh()
        self.assertEqual(w.history.count(),0)
        w.search.setText('another instance')
        self.assertEqual(w.history.count(),1)
        w.open_first()
        self.assertEqual(w.data['title'],d['title'])
