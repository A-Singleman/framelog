"""Small, local view helpers. They never own project, evidence or assessment data."""
from PySide6.QtCore import Qt, QObject, QEvent
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QDialog, QPlainTextEdit, QVBoxLayout, QPushButton, QSizePolicy
from i18n import tr, bind_language
from icons import icon
from theme14 import colour
from panels import ProjectLabel


class SaveLabel(ProjectLabel):
    """Do not style an unconfirmed project or an interrupted save as successful."""
    def setText(self, text):
        if text==tr('Unsaved','未保存'):
            state='error'
        elif text==tr('Project unconfirmed','项目草稿 · Enter 确认'):
            state='waiting'
        elif text==tr('Saved locally','●  已保存到本机'):
            state='saved'
        else:
            state='editing'
        if self.property('saveMode')!=state:
            self.setProperty('saveMode',state)
            self.style().unpolish(self)
            self.style().polish(self)
        super().setText(text)


class NoteDisclosure(QPushButton):
    """An optional folded field must still announce any client-visible content."""
    def __init__(self, note):
        super().__init__()
        self.note = note
        self.setObjectName('foldNote')
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFocusPolicy(Qt.ClickFocus)
        self.setCheckable(True)
        self.setChecked(True)
        self.setCursor(Qt.PointingHandCursor)
        self.toggled.connect(self.fold)
        note.textChanged.connect(self.describe)
        bind_language(self, self.describe)
        self.describe()

    def fold(self, expanded):
        self.note.setVisible(expanded)
        self.describe()

    def describe(self):
        key = 'down' if self.isChecked() else 'right'
        self._glyph = key, '#475973', 15
        self.setIcon(icon(key, colour(self, '#475973'), 15))
        self.setAccessibleName(tr('Additional notes','补充说明'))
        label = self.accessibleName()
        if not self.isChecked() and not self.note.document().isEmpty():
            label = tr('Notes  ·  Included in report', '补充说明  ·  含交付内容')
        self.setText(label)
        self.setToolTip(tr('Notes are included in summaries and reports even when collapsed.',
                           '折叠后，已填写的补充说明仍会出现在摘要与客户报告中。'))


class TitleReader(QObject):
    """A title can be wider than the display. Read the *current* editor, including unsaved edits."""
    def __init__(self, studio):
        super().__init__(studio)
        self.w = studio
        self.title = studio.fields['title']
        self.shortcut = QShortcut(QKeySequence('F2'), studio)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.open)
        studio.hot.append(self.shortcut)
        self.title.installEventFilter(self)
        self.title.setContextMenuPolicy(Qt.CustomContextMenu)
        self.title.customContextMenuRequested.connect(self.menu)
        bind_language(self, self.describe)
        self.describe()

    def describe(self):
        self.title.setAccessibleDescription(tr('Read the full title with F2.', '按 F2 查看完整标题。'))

    def eventFilter(self, obj, event):
        if event.type() == QEvent.ToolTip and self.title.toPlainText().strip():
            # Preserve the escaped tooltip already supplied by the workbench.
            from PySide6.QtWidgets import QToolTip
            text = self.title.toolTip()
            if text.endswith('</qt>'):
                QToolTip.showText(event.globalPos(), text[:-5]+'<br><br>'+
                    tr('Full title　 F2','查看完整标题　 F2')+'</qt>',self.title)
                return True
        return False

    def menu(self, pos):
        editor = self.title
        menu = editor.createStandardContextMenu()
        menu.addSeparator()
        action = menu.addAction(tr('Read full title', '查看完整标题')+'\tF2')
        action.setEnabled(bool(editor.toPlainText().strip()))
        action.triggered.connect(self.open)
        menu.exec(editor.viewport().mapToGlobal(pos))
        menu.deleteLater()

    def dialog(self):
        d = QDialog(self.w)
        d.setWindowTitle(self.w.code.text() + '   /   ' + tr('Full issue title','完整问题标题'))
        d.resize(min(640,self.w.width()-48),min(284,self.w.height()-50))
        layout = QVBoxLayout(d)
        layout.setContentsMargins(18,18,18,14)
        text = QPlainTextEdit()
        text.setObjectName('readTitle')
        text.setReadOnly(True)
        text.setPlainText(self.title.toPlainText())
        text.setAccessibleName(d.windowTitle())
        layout.addWidget(text)
        close = QPushButton(tr('Close','关闭'))
        close.clicked.connect(d.accept)
        layout.addWidget(close,0,Qt.AlignRight)
        return d

    def open(self):
        if not self.title.toPlainText().strip():
            return
        d = self.dialog()
        try:
            d.exec()
        finally:
            d.deleteLater()


def install(studio):
    studio.title_reader = TitleReader(studio)
    studio.ui(studio.history, 'setAccessibleName', 'Issue list', '问题列表')
    studio.ui(studio.history, 'setToolTip',
              'Hover for a full title. Select an issue and press F2 to read it.',
              '悬停预览全文，选择问题后可按 F2 查看完整标题。')
    studio.ui(studio.fields['title'], 'setPlaceholderText',
              'What went wrong?', '简述遇到的问题')
    for field in ('steps', 'expected', 'actual'):
        item = studio.fields[field]
        item.setProperty('fact', True)
    for b in (studio.capture_button, studio.mobile_button):
        b.setProperty('secondary', True)
    for b in (studio.undo,studio.redo,studio.clearbtn):
        b.setProperty('editTool', True)

