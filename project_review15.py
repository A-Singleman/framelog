"""Detached, project-scoped review. Load just the visible image; commit one at a time."""
from copy import deepcopy
from html import escape
from PySide6.QtCore import QEvent, QRect, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QDialog, QLineEdit, QRubberBand, QComboBox, QSizePolicy

from engine import flattened
from i18n import tr, localize
from panels import (Choice, Photo, ProjectLabel, action, code, divider, hint, horizontal, live, shell,
                    shortcut, translated, verify_issue, warning, zoom_action)
from workspace import confirmed, now, review_key


def approved(entry):
    return bool(entry.get('reviewed') and entry.get('review_key') == review_key(entry))


class MaskPhoto(Photo):
    """Draw directly on the visible, flattened output without ever exposing its original."""
    drawn = Signal(object)

    def __init__(self):
        super().__init__()
        self.masking = False
        self.drag = None
        self.seen = False
        self.guide = QRubberBand(QRubberBand.Rectangle, self.view)
        self.zoomChanged.connect(self.abort)

    def abort(self):
        self.drag = None
        self.guide.hide()

    def set_masking(self, on):
        self.abort()
        self.masking = bool(on)
        self.view.setCursor(Qt.CrossCursor if on else Qt.PointingHandCursor)

    def eventFilter(self, obj, event):
        if obj is self.view:
            kind = event.type()
            if kind == QEvent.Paint and self.view.isVisible() and not self.view.visibleRegion().isEmpty():
                self.seen = True
            elif kind in (QEvent.Hide,QEvent.Resize,QEvent.WindowDeactivate):
                if hasattr(self,'guide'):self.abort()
            elif kind in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease):
                pos = event.position().toPoint()
                if kind == QEvent.MouseButtonPress and event.button()==Qt.LeftButton and (
                        self.masking or event.modifiers() & Qt.ShiftModifier):
                    self.drag = pos
                    self.guide.setGeometry(QRect(pos,pos))
                    self.guide.show()
                    return True
                if self.drag is not None:
                    rect = QRect(self.drag, pos).normalized().intersected(self.view.rect())
                    if kind == QEvent.MouseMove:
                        self.guide.setGeometry(rect)
                    elif kind == QEvent.MouseButtonRelease:
                        self.abort()
                        if event.button()==Qt.LeftButton and rect.width()>=3 and rect.height()>=3:
                            w,h=self.view.width(),self.view.height()
                            self.drawn.emit(['mask',rect.left()/w,rect.top()/h,
                                             (rect.right()+1)/w,(rect.bottom()+1)/h])
                    return True
                if self.masking and kind==QEvent.MouseButtonRelease:
                    return True
        return super().eventFilter(obj,event)


class ProjectReview(QDialog):
    """Rows and project are frozen on entry. Any external change requires reopening."""
    def __init__(self,studio):
        super().__init__(studio)
        self.studio=studio
        self.anchor=studio.current
        self.project=studio.data['project']
        self.store=studio.store
        self.changed=set()
        self.failed=False
        self.busy=False
        self.index=-1
        self.snapshots={i:d for i,d in reversed(self.store.list())
                        if confirmed(d) and d['project']==self.project and not d.get('sample')}
        self.expected={i:d.get('revision') for i,d in self.snapshots.items()}
        self.queue=[(i,j)  for i,d in self.snapshots.items() for j,e in enumerate(d['evidence'])
                    if not e.get('pending')]
        if self.anchor not in self.snapshots or not self.queue:
            raise ValueError(tr('No project images to check. Confirm the project and add an image.',
                                '本项目暂无可复核图片。请确认项目归属并添加截图。'))
        self.verify(self.anchor)
        enrolled=self.store.start_review(self.project,self.snapshots)
        self.snapshots.update(enrolled)
        self.changed.update(enrolled)
        self.expected.update({i:d['revision'] for i,d in enrolled.items()})
        if self.anchor in enrolled:
            d=enrolled[self.anchor]
            studio.data.update(review_required=True,revision=d['revision'])
            for live_entry,saved in zip(studio.data['evidence'],d['evidence']):
                if not saved.get('reviewed') and live_entry.get('reviewed'):
                    live_entry['reviewed']=False
                    live_entry.pop('review_key',None)
                    live_entry.pop('reviewed_at',None)
        shell(self,'Review project images','连续复核项目图片',1070,780)
        self.context.setText(self.project)
        nav=horizontal(self.body)
        self.previous=action('Previous','上一张',lambda:self.move(-1))
        self.selector=Choice()
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.next=action('Next','下一张',lambda:self.move(1))
        self.skip=action('Next unchecked','下一张待复核',self.skip_pending)
        self.photo=MaskPhoto()
        self.mask=action('Redact','遮挡',lambda:None)
        self.mask.setCheckable(True)
        self.mask.toggled.connect(self.photo.set_masking)
        self.undo=action('Undo','撤销',self.unmask)
        self.undo.setEnabled(False)
        self.photo.drawn.connect(self.add_mask)
        self.edits={}
        for button in (self.previous,self.selector,self.next,self.skip,self.mask,self.undo,zoom_action(self.photo)):
            nav.addWidget(button,int(button is self.selector))
        self.meta=ProjectLabel()
        self.body.addWidget(self.meta)
        self.body.addWidget(self.photo,1)
        self.note=QLineEdit()
        self.body.addWidget(self.note)
        self.help=hint('Shift+drag to redact. Unchecked images block export, even after pausing. Redacting reopens this issue’s images.',
                       'Shift 拖动可直接遮挡。跳过或暂停仍须逐张确认后才能交付。遮挡改动后该问题全部图片须重审。')
        self.body.addWidget(self.help)
        self.body.addWidget(divider())
        row=horizontal(self.body)
        self.progress=hint('','')
        row.addWidget(self.progress,1)
        self.close_button=action('Pause','暂停并关闭',self.reject)
        self.confirm=action('','',self.check,True)
        self.confirm.installEventFilter(self)
        self.mask.toggled.connect(lambda on:self.describe() if self.index>=0 else None)
        row.addWidget(self.close_button)
        row.addWidget(self.confirm)
        for key in ('Ctrl+Return','Ctrl+Enter'):
            shortcut(self,key,self.check,repeat=False)
        shortcut(self,'PgUp',lambda:self.move(-1),repeat=False)
        shortcut(self,'PgDown',lambda:self.move(1),repeat=False)
        shortcut(self,'Ctrl+Shift+Z',self.unmask,repeat=False)
        self.selector.addItems(['']*len(self.queue))
        self.selector.currentIndexChanged.connect(self.visit)
        self.note.textEdited.connect(self.edit_note)
        self.note_changed=False
        live(self,self.translate)
        self.visit(next((k for k in range(len(self.queue)) if not approved(self.entry(k))),0))

    def eventFilter(self,obj,event):
        if obj is self.confirm and event.type()==QEvent.MouseButtonDblClick:
            return True
        return super().eventFilter(obj,event)

    def entry(self,index):
        i,j=self.queue[index]
        return self.snapshots[i]['evidence'][j]

    def verify(self,i):
        w=self.studio
        if (w.current!=self.anchor or w.dirty or not confirmed(w.data) or w.data['project']!=self.project or
                w.data.get('revision')!=self.expected[self.anchor] or
                w.fields['project'].text()!=self.project or
                [review_key(e) for e in w.data['evidence']]!=
                [review_key(e) for e in self.snapshots[self.anchor]['evidence']]):
            raise ValueError(tr('The active issue changed. Reopen project review.',
                                '当前问题已变化，请重新打开项目复核。'))
        for owner in {i,self.anchor}:
            row=self.store.current(owner)
            verify_issue(owner,row,self.project,self.expected,self.snapshots)

    def translate(self):
        self.note.setPlaceholderText(tr('Image note for the customer','随报告交付的图片备注'))
        self.confirm.setToolTip('Ctrl+Enter')
        self.undo.setToolTip(tr('Undo a redaction added here','撤销在本窗口新增的遮挡')+'   Ctrl+Shift+Z')
        self.mask.setToolTip(tr('Drag over private details, or Shift+drag once','拖动框选隐私内容，也可按住 Shift 单次遮挡'))
        self.skip.setToolTip(tr('Leave this image unchecked and go to the next unchecked image.',
                                '保留本张待复核状态，转到下一张待复核图片。'))
        with QSignalBlocker(self.selector):
            for k in range(len(self.queue)):
                self.refresh_item(k)
        if self.index>=0:self.describe()

    def refresh_item(self,k):
        i,j=self.queue[k]
        e=self.entry(k)
        state=tr('Reviewed','已复核') if approved(e) else tr('To check','待复核')
        s=f"FL-{i:04}    {code(e,j)}    {state}    ·    {self.snapshots[i]['title']}"
        self.selector.setItemText(k,s.replace('\n',' '))

    def describe(self):
        e=self.entry(self.index)
        reviewed=sum(approved(self.entry(k)) for k in range(len(self.queue)))
        total=len(self.queue)
        self.previous.setEnabled(self.index>0)
        self.next.setEnabled(self.index+1<total)
        more=reviewed+int(not approved(e))<total
        self.skip.setEnabled(more)
        self.confirm.setEnabled(not approved(e) and not self.mask.isChecked())
        masks=sum(m[0]=='mask' for m in e['marks'])
        state=tr('Reviewed','已复核') if approved(e) else (
            tr(f'Redactions  {masks}',f'遮挡  {masks}') if masks else tr('No redaction','未遮挡'))
        self.progress.setText(tr(f'{reviewed} of {total} reviewed',f'已复核 {reviewed} / {total}')+'    ·    '+state)
        self.confirm.setText(tr('Reviewed','已复核') if approved(e) else (
            tr('Confirm unredacted','确认无需遮挡') if not masks else
            tr('Confirm && next','确认此图并继续') if more else tr('Confirm && finish','确认此图并完成')))
        self.close_button.setText(tr('Pause','暂停并关闭') if reviewed<total else tr('Close','关闭'))
        self.meta.setText('    ·    '.join(filter(None,(translated(e['kind']),e.get('version'),
                          e.get('environment'),translated(e.get('conclusion')),e.get('result')))))
        self.selector.setToolTip('<qt>'+escape(self.selector.currentText())+'</qt>')
        self.undo.setEnabled(bool(self.edits.get(self.index)))

    def halt(self,exc):
        self.failed=True
        self.confirm.setEnabled(False)
        self.photo.display(type(self.photo.img)())
        warning(self,tr('Review stopped. Reopen to continue. ','复核已暂停，请重新打开后继续。')+localize(str(exc)))
        super().reject()

    def edit_note(self,*_):
        self.note_changed=True

    def save_note(self):
        if self.note_changed and self.index>=0:
            return self.write('note')
        return True

    def visit(self,index):
        if self.failed or self.busy or not 0<=index<len(self.queue):return
        if not self.save_note():return
        i,j=self.queue[index]
        try:
            self.verify(i)
            e=self.entry(index)
            self.original=self.store.photo(i,e)
            self.index=index
            with QSignalBlocker(self.selector):self.selector.setCurrentIndex(index)
            self.note.setText(e.get('note',''))
            self.mask.setChecked(False)
            self.photo.abort()
            self.photo.mode='fit'
            self.photo.zoomed=False
            self.photo.seen=False
            self.photo.display(flattened(self.original,e['marks']),reset=True)
            self.describe()
            if e.get('kind')=='retest' and not e.get('note') and not approved(e):
                self.note.setFocus()
            else:self.photo.setFocus()
        except Exception as exc:
            self.halt(exc)

    def move(self,delta):
        self.visit(self.index+delta)

    def next_pending(self):
        for step in range(1,len(self.queue)):
            k=(self.index+step)%len(self.queue)
            if not approved(self.entry(k)):return k
        return None

    def skip_pending(self):
        k=self.next_pending()
        if k is not None:self.visit(k)

    def write(self,mode,mark=None):
        if self.failed or self.busy or self.index<0:return False
        self.busy=True
        try:
            i,j=self.queue[self.index]
            self.verify(i)
            row=deepcopy(self.snapshots[i])
            e=row['evidence'][j]
            if self.note_changed:e['note']=self.note.text()
            # Compare to pixels loaded for this exact owner and UID. Also reject
            # damaged stores modified outside FrameLog without a revision bump.
            if self.original!=self.store.photo(i,e):
                raise ValueError(tr('Original image changed.','原图已变化。'))
            if mode=='check':
                if not self.photo.seen or self.photo.img!=flattened(self.original,e['marks']):
                    raise ValueError(tr('Wait for the current image to be displayed.','请等待当前图片显示完整。'))
                e.update(reviewed=True,reviewed_at=now(),review_key=review_key(e))
            elif mode=='redact':
                e['marks'].append(mark)
                e['had_mask']=True
            elif mode=='undo':
                if not self.edits.get(self.index) or self.edits[self.index][-1]!=e['marks'][-1]:
                    raise ValueError(tr('Marks changed.','标记已变化。'))
                e['marks'].pop()
            # Store.save performs optimistic concurrency checks and invalidates
            # the entire issue's reviews after adding or removing a mask.
            self.store.save(i,row)
            self.changed.add(i)
            self.note_changed=False
            self.snapshots[i]=row
            self.expected[i]=row['revision']
            if i==self.anchor:
                w=self.studio
                for a,b in zip(w.data['evidence'],row['evidence']):
                    for key in ('note','reviewed','review_key','reviewed_at','had_mask'):
                        if key in b:a[key]=b[key]
                        else:a.pop(key,None)
                    a['marks'][:]=deepcopy(b['marks'])
                w.data['revision']=row['revision']
                if 'review_required' in row:w.data['review_required']=row['review_required']
            if mode in ('redact','undo'):
                if mode=='redact':self.edits.setdefault(self.index,[]).append(mark)
                else:self.edits[self.index].pop()
                self.mask.setChecked(False)
                self.photo.seen=False
                self.photo.display(flattened(self.original,e['marks']))
                for k,(owner,_) in enumerate(self.queue):
                    if owner==i:self.refresh_item(k)
            else:self.refresh_item(self.index)
            self.describe()
            return True
        except Exception as exc:
            self.halt(exc)
            return False
        finally:self.busy=False

    def add_mask(self,mark):
        self.write('redact',mark)

    def unmask(self):
        if self.edits.get(self.index):self.write('undo')

    def check(self):
        if (not self.isVisible() or not self.photo.seen or not self.confirm.isEnabled() or
                self.photo.drag is not None or self.mask.isChecked()):return
        if self.write('check'):
            next_index=self.next_pending()
            if next_index is None:
                self.accept()
            else:self.visit(next_index)

    def reject(self):
        if not self.busy and self.save_note():super().reject()


def review_project(studio):
    if studio.assessment or not studio.persist() or not studio.owner_ready():return
    try:
        dialog=ProjectReview(studio)
        dialog.exec()
        if dialog.changed:
            if studio.current in dialog.changed:
                mode=studio.board.mode
                if dialog.edits:
                    studio.bind(0 if mode==0 else studio.index)
                    if mode>1:studio.switch(mode)
                studio.timeline_labels()
                studio.info()
            studio.refresh()
        dialog.deleteLater()
    except Exception as exc:
        warning(studio,exc)
