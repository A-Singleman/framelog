"""New sign-offs prevent customer exposure, preserving the source signature until explicit replacement."""
from unittest import TestCase
from unittest.mock import patch
from copy import deepcopy

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog
from acceptance import select
import i18n
from test_audit import APP, issue, solid
from test_layout11 import setup, add
from panels import Decision, DecisionPanel, Retest
from timeline6 import Timeline

EMAIL = 'Reviewer <synthetic-qa@example.invalid>'


class SafeSignatures(TestCase):
    def setUp(self):
        self.addCleanup(i18n._select, i18n.language())
        i18n._select('en')
        warn = patch('panels.warning')
        self.warning = warn.start()
        self.addCleanup(warn.stop)

    def show(self, dlg):
        self.addCleanup(dlg.deleteLater)
        self.addCleanup(dlg.close)
        dlg.show()
        dlg.activateWindow()
        APP.processEvents()
        return dlg

    def alert(self, d, btn):
        d.reviewer.setText(EMAIL)
        APP.processEvents()
        self.assertTrue(d.sign_notice.isVisible())
        self.assertNotIn('example.invalid', d.sign_notice.text())
        self.assertFalse(btn.isEnabled())
        self.assertIn('email', d.sign_notice.text())
        i18n._select('zh')
        APP.processEvents()
        self.assertIn('邮箱', d.sign_notice.text())
        self.assertEqual(d.reviewer.text(), EMAIL)
        self.assertFalse(btn.isEnabled())

    def test_decision_ctrl_enter_does_not_change_existing_signature(self):
        d = self.show(Decision(None, issue()))
        initial = deepcopy(d.d)
        self.alert(d, d.ok)
        QTest.keyClick(d.reviewer, Qt.Key_Return, Qt.ControlModifier)
        d.apply()
        self.assertEqual(d.result(), 0)
        self.assertEqual(d.d, initial)
        self.warning.assert_not_called()
        d.reviewer.setText('QA-13')
        self.assertTrue(d.ok.isEnabled())
        self.assertFalse(d.sign_notice.isVisible())
        d.ok.click()
        self.assertEqual(d.result(), 1)
        self.assertEqual(d.d['reviewer'], 'QA-13')
        self.assertEqual(d.d['history'][-1]['reviewer'], initial['reviewer'])

    def test_existing_email_kept_if_canceled(self):
        d = issue()
        d['reviewer'] = EMAIL
        initial = deepcopy(d)
        dialog = self.show(Decision(None, d))
        self.assertFalse(dialog.ok.isEnabled())
        self.assertTrue(dialog.sign_notice.isVisible())
        dialog.cancel.click()
        self.assertEqual(initial, d)
        self.assertEqual(initial, dialog.d)

    def test_inline_confirmation_and_next_respect_project(self):
        panel = self.show(DecisionPanel(None, issue()))
        panel.set_next_allowed(False)
        self.alert(panel, panel.ok)
        self.assertFalse(panel.next_button.isEnabled())
        panel.set_next_allowed(True)
        self.assertFalse(panel.next_button.isEnabled())
        panel.set_next_allowed(False)
        panel.reviewer.setText('QA-13')
        self.assertTrue(panel.ok.isEnabled())
        self.assertFalse(panel.next_button.isEnabled())
        panel.set_next_allowed(True)
        signed = []
        panel.committed.connect(lambda row, advance:signed.append((row['reviewer'],advance)))
        panel.next_button.click()
        self.assertEqual(signed, [('QA-13', True)])

    def test_retest_shortcut_direct_and_regular(self):
        data = setup()
        d = self.show(Retest(None, data))
        d.images=(solid(),)
        d.attach(solid())
        d.version.setText('1.4.1')
        d.result.setPlainText('One row')
        select(d.conclusion,'fixed')
        self.assertTrue(d.sign_same.isVisible())
        self.alert(d, d.ok)
        self.assertFalse(d.sign_same.isEnabled())
        d.use_initial_layout()
        self.assertIsNone(d.layout_key)
        d.apply()
        self.assertEqual(QDialog.result(d), 0)
        self.warning.assert_not_called()
        d.reviewer.setText('QA-13')
        d.sign_same.click()
        self.assertEqual(QDialog.result(d), 1)
        self.assertEqual(d.entry['reviewer'], 'QA-13')

    def test_scope_and_restore_recheck_on_commit(self):
        data=setup()
        add(data,'compact')
        for auto in (False,True):
            i18n._select('en')
            d = self.show(Timeline(None,data))
            d.begin()
            if auto:d.auto.click()
            d.reason.setText('Release verification')
            self.alert(d, d.save)
            d.confirm.setChecked(True)
            self.assertFalse(d.save.isEnabled())
            self.assertIsNone(d.change)
            d.reviewer.setText('QA-13')
            self.assertFalse(d.confirm.isChecked())
            d.confirm.setChecked(True)
            self.assertTrue(d.save.isEnabled())
            with QSignalBlocker(d.reviewer):d.reviewer.setText(EMAIL)
            d.commit()
            self.assertIsNone(d.change)
            d.reviewer.setText('QA-13')
            d.confirm.setChecked(True)
            d.save.click()
            self.assertEqual(d.result(),1)
            self.assertEqual(d.change['reviewer'],'QA-13')
            self.assertEqual(bool(d.change.get('auto')),auto)
            if not auto:
                from outcomes import propose
                data=propose(data, **d.change)
