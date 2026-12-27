"""An open-issue list must cover persistent failures as well as regressions."""
from unittest import TestCase
from test_scope16 import order,add,letter


class DeliveryLines17(TestCase):
    def test_every_failed_item_locatable_in_both_languages(self):
        a,b,c=order('wide'),order('wide'),order('wide')
        for d in (a,b,c):
            add(d,'wide','fixed' if d is a else 'persists')
            add(d,'wide','fixed' if d is c else 'persists',version='1.4.2')
        for lang,phrase in [('en','Wide failed (E03)'),('zh','宽屏失败（E03）')]:
            text=letter(a,b,c,lang=lang)
            lines=[s for s in text.splitlines() if s.startswith('FL-')]
            self.assertEqual([s[:7] for s in lines],['FL-0002','FL-0003'])
            self.assertTrue(all(phrase in s and 'E02' not in s for s in lines),lines)
            self.assertIn('2 items remain open' if lang=='en' else '尚未解决 2 条',text)
