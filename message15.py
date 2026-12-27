"""Compose a local, editable delivery note from a successful, in-session export."""
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from hashlib import sha256
from PySide6.QtWidgets import QApplication,QDialog,QPlainTextEdit,QHBoxLayout,QPushButton
from PySide6.QtCore import Qt
from i18n import tr
from workspace import confirmed
from privacy11 import check_fields,check_rendered,catalog,_check

@dataclass(frozen=True)
class DeliveryRecord:
    project:str
    rows:tuple
    language:str
    scope:str
    kind:int
    file:Path
    digest:bytes
    presentation:object=None
    notes:tuple=()
    link_stamp:tuple=()
    support_stamp:tuple=()

    @classmethod
    def saved(cls,dialog,kind,dest,content):
        rows=tuple((i,deepcopy(dialog.meta[i])) for i in dialog.preview_ids)
        return cls(dialog.project,rows,dialog.thread.language,dialog.thread.scope,kind,
                   Path(dest),sha256(content).digest(),dialog.presentation,
                   tuple(dialog.thread.notes) if kind in (0,3) else (),dialog.link19,getattr(dialog.thread,'support_stamp',()))

    def compose(self,lang,compact=False):
        from letter16 import compose
        return compose(self,lang,compact)

    def check(self,studio):
        error=tr('Save a new report for this selection before copying a delivery message.',
                 '请先为当前选择重新保存报告，再复制交付消息。')
        if (getattr(studio,'last_delivery',None) is not self or studio.data.get('project')!=self.project
                or not confirmed(studio.data)):
            raise ValueError(error)
        if studio.current not in dict(self.rows):
            first=self.rows[0][0]
            raise ValueError(tr(f'Open FL-{first:04} or another issue in the saved report to copy its message.',
                                f'请打开已交付的 FL-{first:04} 或同一份报告中的其他问题，再复制交付消息。'))
        from clients19 import for_delivery
        names=for_delivery(studio.store,self.project,self.presentation)
        if self.link_stamp and self.link_stamp!=names.link_stamp:raise ValueError(error)
        from supplement19 import verify
        verify(studio.store,[i for i,d in self.rows],names,self.support_stamp)
        for i,row in self.rows:
            if row['project']!=self.project or studio.store.current(i)!=row or not confirmed(row):
                raise ValueError(error)
        if not self.file.is_file():raise ValueError(error)
        with self.file.open('rb') as stream:
            import hashlib
            if hashlib.file_digest(stream,'sha256').digest()!=self.digest:raise ValueError(error)
        from privacy11 import filename,note_text
        filename(self.file.name,names)
        for name,data in self.notes:note_text(name,data,names)
        if self.presentation:self.presentation.validate(self.project,names)
        check_fields(self.rows,self.scope,names,tr('Delivery message','交付消息'))
        return names

    def copy(self,studio,text,writer=None):
        if not text.strip():raise ValueError(tr('Enter a message first.','请先填写消息。'))
        with studio.store.db:
            studio.store.db.execute('BEGIN IMMEDIATE')
            names=self.check(studio)
            label=tr('Delivery message','交付消息')
            _check(text,names,label,'field')
            check_rendered(text,names,label)
            if writer is None:writer=QApplication.clipboard().setText
            writer(text)

class MessageDialog(QDialog):
    def __init__(self,studio,record,writer=None):
        from panels import shell,action,hint,options
        super().__init__(studio)
        shell(self,'Delivery message','客户交付消息',620,490)
        self.record,self.writer=record,writer
        row=QHBoxLayout()
        tag=hint('','')
        tag.setTextFormat(Qt.PlainText)
        tag.setText(record.project+'   /   '+record.file.name)
        row.addWidget(tag,1)
        self.language=options([('English','English'),('简体中文','简体中文')])
        # Account for the native arrow, padding and the extra six pixels
        # reserved by Choice.paintEvent, including Chinese font fallback.
        self.language.setMinimumWidth(max(138, max(self.language.fontMetrics().horizontalAdvance(
            self.language.itemText(i)) for i in range(self.language.count()))+74))
        self.language.setCurrentIndex(int(record.language=='zh'))
        row.addWidget(self.language)
        self.body.addLayout(row)
        self.length19=options([('Full message','完整消息'),('Short message','精简消息')])
        row.addWidget(self.length19)
        self.drafts=[record.compose(lang,short) for short in (False,True) for lang in ('en','zh')]
        self.index=self.language.currentIndex()
        self.editor=QPlainTextEdit(self.drafts[self.index])
        body_font=self.editor.font()
        body_font.setFamilies(['Segoe UI','Microsoft YaHei UI'])
        self.editor.setFont(body_font)
        self.body.addWidget(self.editor,1)
        self.language.currentIndexChanged.connect(self.change)
        self.length19.currentIndexChanged.connect(self.change)
        self.status=hint('Check the wording. This copies text only. Attach your saved files separately.',
                         '请核对措辞。只复制文字，需另行附上已保存文件。')
        self.status.setTextFormat(Qt.PlainText)
        self.editor.textChanged.connect(self.clear_notice)
        self.body.addWidget(self.status)
        foot=QHBoxLayout()
        from english18 import choose
        self.phrases=action('English phrases','英文句式',lambda:choose(self,{'editor':self.editor}))
        foot.addWidget(self.phrases)
        foot.addStretch()
        foot.addWidget(action('Close','关闭',self.reject))
        self.send=action('Copy message','复制消息',self.submit,True)
        foot.addWidget(self.send)
        self.body.addLayout(foot)

    def clear_notice(self):
        self.status.setText(tr('Check the wording. This copies text only. Attach your saved files separately.',
                               '请核对措辞。只复制文字，需另行附上已保存文件。'))

    def change(self,index):
        self.drafts[self.index]=self.editor.toPlainText()
        self.index=self.language.currentIndex()+2*self.length19.currentIndex()
        self.editor.setPlainText(self.drafts[self.index])

    def submit(self):
        try:self.record.copy(self.parentWidget(),self.editor.toPlainText(),self.writer)
        except Exception as err:
            self.status.setText(tr('Not copied. ','未复制。')+str(err))
            return
        self.accept()

def show_message(studio):
    if not studio.persist() or not studio.owner_ready():return
    saved=getattr(studio,'last_delivery',None)
    if not saved:
        studio.feedback(tr('Export a report first. The message will match the saved selection.',
                           '请先导出报告，交付消息会使用实际保存的问题范围。'))
        return
    try:saved.check(studio)
    except Exception as err:
        studio.feedback(str(err))
        return
    dlg=MessageDialog(studio,saved)
    if dlg.exec():studio.feedback(tr('Delivery message copied. Nothing was sent.','交付消息已复制，未发送。'))
    dlg.deleteLater()
