"""Expected actionable issue IDs come from the order, not the renderer."""
from unittest import TestCase
from copy import deepcopy
from test_scope16 import order, add, letter, pilot
from test_release15 import fixture

class Actionable18(TestCase):
    def details(self,rows,expected):
        copy=deepcopy(rows)
        for lang in ('en','zh'):
            text=letter(*rows,lang=lang)
            lines=[l for l in text.splitlines() if l.startswith('FL-')]
            self.assertEqual([l.split()[0] for l in lines],['FL-%04d'%n for n in expected])
            self.assertEqual(rows,copy)
            yield text,lines

    def test_review_database_case(self):
        a,b,c=order(),order(),order()
        a['title']='Filters reset when returning to the list'
        b['title']='Export includes unchecked rows'
        c['title']='Print preview drops the last line'
        add(b,'compact','persists')
        add(c,'compact')
        for text,lines in self.details([a,b,c],[2,3]):
            self.assertIn(a['title'],lines[0])
            self.assertIn(b['title'],lines[1])
            self.assertIn('1.4.1',lines[1])
            self.assertIn('E02',lines[1])
            self.assertNotIn(c['title'],text)

    def test_all_initial_and_large_mail(self):
        rows=[dict(order(),title='Line '+str(n)+'\n'+'x'*270) for n in range(100)]
        for text,lines in self.details(rows,range(2,102)):
            for i,l in enumerate(lines):
                self.assertIn('Line '+str(i)+' ',l)
                self.assertLess(len(l),186)
                self.assertIn('…',l)

    def test_draft_and_question(self):
        a,b,c=order(),order(),order()
        a.update(decision='needs_context',reason='Which rounding rule applies?')
        b.update(status='Draft')
        c.update(decision='matches')
        for text,lines in self.details([a,b,c],[2,3]):
            self.assertIn('Which rounding rule applies?',lines[0])

    def test_mixed_targets_and_approval(self):
        a=fixture('prior-fixed')
        b=order('both')
        add(b,'wide')
        for text,lines in self.details([a,b,pilot(),order()],[2,3,4,5]):
            self.assertIn('1.4.2',lines[0])
            self.assertIn('1.4.1',lines[1])
            self.assertIn('E02',lines[2])
