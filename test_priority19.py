from unittest import TestCase
from io import BytesIO
from zipfile import ZipFile
from test_publication11 import pictures,order,add,APP
from publication import build

class Priority19(TestCase):
    def test_first_link_is_current_open_round_and_short_action_stands_alone(self):
        case=order('wide')
        add(case,'wide','persists')
        add(case,'wide','persists',version='1.4.2')
        case['action']='Check the selection again. '+'Follow the full steps in the attachment. '*4
        for lang,prompt in [('en','See evidence E03'),('zh','查看证据 E03')]:
            package=build([(2,case,pictures(case))],lang)
            with ZipFile(BytesIO(package)) as z:
                full=z.read('report.md').decode()
            self.assertIn(prompt,full)
            self.assertIn('Check the selection again.',full)
            self.assertIn('E02',full)
