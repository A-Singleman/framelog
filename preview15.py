"""Paired, interactive proofing of full-resolution images and PDF pages."""
from PySide6.QtWidgets import QWidget,QHBoxLayout,QVBoxLayout,QSizePolicy,QLabel
from PySide6.QtGui import QImage
from PySide6.QtCore import Qt
from i18n import tr

class Proofing:
    def setup_proofing(self,page,second):
        from panels import action,shortcut,Photo,zoom_action
        strip=QHBoxLayout()
        strip.setSpacing(6)
        self.pairs=action('Two up','双页',self.toggle_pair)
        self.pairs.setCheckable(True)
        self.pairs.setToolTip('Ctrl+2')
        self.first_item=action('First','首项',lambda:self.files.setCurrentIndex(0))
        self.prev_item=action('‹','‹',lambda:self.step_item(-1))
        self.next_item=action('›','›',lambda:self.step_item(1))
        self.prev_item.setToolTip('Ctrl+←')
        self.next_item.setToolTip('Ctrl+→')
        self.to_pdf=action('Switch PDF','切换报告',self.swap_pdf)
        self.to_open=action('Next open issue','下一未解决项',self.open_issue)
        self.edit_current=action('Edit issue','修改问题',self.leave_for_edit)
        self.edit_current.setToolTip(tr('Return to this issue. Generate a fresh preview after editing.',
                                        '返回工作台修改此问题，修改后须重新预览。'))
        self.to_masks=action('Next redaction','下一处遮挡',self.open_mask)
        for b in (self.pairs,self.first_item,self.prev_item,self.next_item,self.to_pdf,self.to_open,self.to_masks,self.edit_current):strip.addWidget(b)
        strip.addStretch()
        self.position=QLabel()
        strip.addWidget(self.position)
        page.addLayout(strip)
        self.companion=Photo()
        self.peer_index=-1
        self.saved_place=None
        self.panes=QWidget()
        both=QHBoxLayout(self.panes)
        both.setContentsMargins(0,0,0,0)
        self.peer_title=QLabel()
        self.peer_title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.right_pane=QWidget()
        box=QVBoxLayout(self.right_pane)
        box.setContentsMargins(0,0,0,0)
        bar=QHBoxLayout()
        bar.addWidget(self.peer_title,1)
        bar.addWidget(zoom_action(self.companion))
        box.addLayout(bar)
        box.addWidget(self.companion,1)
        both.addWidget(self.photo,1)
        both.addWidget(self.right_pane,1)
        self.content.addWidget(self.panes)
        for key,slot in (('Ctrl+2',self.pairs.click),('Ctrl+Right',self.next_item.click),
                         ('Ctrl+Left',self.prev_item.click),('Ctrl+J',self.to_open.click),
                         ('Ctrl+M',self.to_masks.click),('Ctrl+Tab',self.to_pdf.click)):
            shortcut(second,key,slot,True)

    def toggle_pair(self):
        self.inspect(self.files.currentIndex())

    def block(self,j):
        if 0<j<self.first_note:return 1,self.first_note
        if self.first_page<=j<self.executive_start:return self.first_page,self.executive_start
        if j>=self.executive_start:return self.executive_start,self.files.count()
        return j,j+1

    def step_item(self,direction):
        j=self.files.currentIndex()
        if direction>0:j=max(j,self.peer_index)+1
        elif self.pairs.isChecked() and j>0:
            lo,hi=self.block(j-1)
            j=lo+2*((j-1-lo)//2) if j==hi else max(lo,j-2)
        else:j-=1
        if 0<=j<self.files.count():self.files.setCurrentIndex(j)

    def swap_pdf(self):
        if self.thread.executive:
            self.files.setCurrentIndex(self.first_page if self.short_preview else self.executive_start)

    def open_issue(self):
        if self.risk_ids:
            self.risk_index=(self.risk_index+1)%len(self.risk_ids)
            i=self.risk_ids[self.risk_index]
            from publication import issue_pages
            self.files.setCurrentIndex(self.first_page+issue_pages(self.thread.pages)[i]-1)
            self.jump_issue.setCurrentIndex(next((k for k in range(1,self.jump_issue.count())
                if self.jump_issue.itemText(k).startswith(f'FL-{i:04} ')),0))
            self.jump_issue.setToolTip(self.jump_issue.currentText())

    def open_mask(self):
        if self.mask_files:
            j=self.files.currentIndex()
            self.files.setCurrentIndex(next((i for i in self.mask_files if i>j),self.mask_files[0]))

    def current_issue(self):
        import re
        j=self.files.currentIndex()
        key=self.files.currentText() if j<self.first_page else self.jump_issue.currentText()
        match=re.match(r'FL-(\d+)\b',key)
        if match and int(match[1]) in self.preview_ids:return int(match[1])
        if len(self.preview_ids)==1:return self.preview_ids[0]

    def leave_for_edit(self):
        from panels import warning
        i=self.current_issue()
        if not i:return
        try:self.check_preview()
        except Exception as err:return warning(self,err)
        self.edit_target=i
        self.studio.pending_delivery=((self.project,i,tuple(self.preview_ids)),
            self.format.currentIndex(),self.lang.currentIndex(),self.scope.text(),i)
        self.review_interrupted=False
        self.reject()

    def init_proofing(self):
        from publication import _open,_numbered,_client_view,issue_pages
        self.mask_files=[]
        self.risk_ids=[]
        self.risk_index=-1
        for i in issue_pages(self.thread.pages):
            d=_client_view(_numbered(self.meta[i]))
            if _open(d):self.risk_ids.append(i)
            for e in d['evidence']:
                if any(m[0]=='mask' for m in e['marks']):
                    k=self.files.findText(f"FL-{i:04}/evidence-{e['number']:02}.png")
                    if 0<k<self.first_note:self.mask_files.append(k)
        self.mask_files.sort()
        self.to_open.setEnabled(bool(self.risk_ids))
        self.to_open.setToolTip('Ctrl+J')
        self.to_masks.setVisible(self.first_note>1)
        self.to_masks.setEnabled(bool(self.mask_files))
        self.to_masks.setToolTip('Ctrl+M')
        self.to_pdf.setVisible(bool(self.thread.executive))
        self.to_pdf.setToolTip('Ctrl+Tab')

    def update_pair(self,j):
        from publication import render_preview
        peer=j+1 if self.pairs.isChecked() and j+1<self.block(j)[1] else -1
        self.peer_index=peer
        self.first_item.setEnabled(j>0)
        self.prev_item.setEnabled(j>0)
        self.next_item.setEnabled(max(j,peer)+1<self.files.count())
        self.position.setText(tr('Item ','预览项 ')+(f'{j+1}–{peer+1}' if peer>=0 else str(j+1))+' / '+str(self.files.count()))
        self.right_pane.setVisible(peer>=0)
        if peer<0:
            self.companion.display(QImage())
            return
        self.peer_title.setText(self.files.itemText(peer))
        self.peer_title.setToolTip(self.files.itemText(peer))
        if peer>=self.executive_start:
            img=render_preview(self.thread.executive[peer-self.executive_start],self.archive)
        elif peer>=self.first_page:
            img=render_preview(self.thread.pages[peer-self.first_page],self.archive)
        else:img=QImage.fromData(self.archive.read(self.files.itemText(peer)))
        self.companion.display(img,reset=True)
