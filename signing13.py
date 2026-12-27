from theme14 import skin, colour
"""Shared guidance for client-visible signatures. Never edits an entered or saved name."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSizePolicy
from i18n import tr, bind_language


class SigningNotice(QLabel):
    """Show a local, non-modal message and revalidate at every commit path."""
    def __init__(self, reviewer):
        super().__init__()
        self.reviewer = reviewer
        self.audience=None
        self.context=None
        self.problem=''
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        skin(self,'background:#fff3e4;color:#873c0d;border-radius:4px;'
                           'padding:4px 7px;font-size:12px;font-weight:600;')
        reviewer.textChanged.connect(self.refresh)
        bind_language(self, self.refresh)
        self.refresh()

    def bind_workspace(self,studio,project):
        if not hasattr(studio,'store') or not project:return
        self.context=(studio.store,project)
        self.load_audience()
        self.refresh()

    def load_audience(self):
        if not self.context:return
        from privacy11 import catalog
        try:self.audience=catalog(*self.context)
        except Exception:self.audience=None

    def invalid(self):
        from privacy11 import reviewer_email,_check
        value=self.reviewer.text().strip()
        self.problem=''
        if reviewer_email(value):return True
        if value:
            if self.context and self.audience is None:
                self.problem=tr('Could not verify the client list. Reopen the issue.',
                                '无法核对客户列表。请重新打开问题。')
                return True
            try:_check(value,self.audience or (),tr('Reviewer','判定人'),'field')
            except ValueError as exc:
                self.problem=str(exc)
                return True
        return False

    def refresh(self):
        blocked = self.invalid()
        msg = tr('Replace email with an approved name or ID.',
                 '判定人含邮箱，请改用可向客户展示的姓名或代号。')
        hint = tr('Clients see this signature. Use an approved name or ID.',
                  '客户可见此署名，请填写允许对外展示的姓名或代号。')
        msg=self.problem or msg
        self.setText(msg)
        self.setVisible(blocked)
        self.reviewer.setToolTip(msg if blocked else hint)
        self.reviewer.setAccessibleDescription(self.reviewer.toolTip())

    def allow(self):
        self.load_audience()
        if self.invalid():
            self.refresh()
            self.reviewer.setFocus(Qt.OtherFocusReason)
            return False
        return True
