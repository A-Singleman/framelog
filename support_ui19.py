"""Independent consent for supporting material. No verdict or signing controls."""
from html import escape
import json
from PySide6.QtCore import Qt,QRect,QEvent,QSignalBlocker,Signal,QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QDialog,QFileDialog,QPlainTextEdit,QAbstractItemView,
    QStackedWidget,QListWidget,QListWidgetItem,QVBoxLayout,QSizePolicy,QTableWidget,
    QTableWidgetItem,QWidget,QRubberBand,QComboBox)

from engine import flattened,read_image
from i18n import tr
from theme14 import skin
from panels import (Photo,zoom_action,live,label,action,field,options,shell,divider,
                    horizontal,warning,hint,ProjectLabel)
import supplement19 as store


class MaskImage(Photo):
    changed=Signal()

    def __init__(self):
        super().__init__()
        self.raw=QImage()
        self.masks=[]
        self.press=None
        self.band=QRubberBand(QRubberBand.Rectangle,self.view)
        self.view.setCursor(Qt.CrossCursor)

    def describe(self):
        self.view.setToolTip(tr('Drag to cover private details.  0 Fit   W Width   1 Actual pixels',
                                '拖动遮挡隐私区域。  0 全图   W 适宽   1 原始像素'))
        self.setAccessibleName(tr('Mask private details','隐私遮挡'))

    def load(self,img):
        self.raw=img
        self.masks.clear()
        self.fit()
        self.refresh()

    def undo(self):
        if self.masks:
            self.masks.pop()
            self.refresh()

    def refresh(self):
        self.display(flattened(self.raw,[['mask',*m] for m in self.masks]))
        self.changed.emit()

    def eventFilter(self,obj,event):
        if obj is getattr(self,'view',None) and not self.img.isNull():
            kind=event.type()
            if kind==QEvent.MouseButtonPress and event.button()==Qt.LeftButton:
                self.setFocus(Qt.MouseFocusReason)
                self.press=event.position().toPoint()
                self.band.setGeometry(QRect(self.press,self.press))
                self.band.show()
                return True
            if self.press is not None and kind in (QEvent.MouseMove,QEvent.MouseButtonRelease):
                rect=QRect(self.press,event.position().toPoint()).normalized().intersected(obj.rect())
                self.band.setGeometry(rect)
                if kind==QEvent.MouseButtonRelease:
                    self.band.hide()
                    self.press=None
                    if rect.width()>1 and rect.height()>1:
                        w,h=obj.width(),obj.height()
                        self.masks.append((rect.left()/w,rect.top()/h,(rect.right()+1)/w,(rect.bottom()+1)/h))
                        self.refresh()
                return True
            if kind==QEvent.MouseButtonRelease:return True
        return super().eventFilter(obj,event)


class Editor(QDialog):
    """Save first, then inspect what the customer would see in Manager."""
    def __init__(self,parent):
        super().__init__(parent)
        self.manager=parent
        self.sid=None
        shell(self,'Add supporting material','添加补充材料',884,682)
        self.context.setText(parent.context.value)
        row=horizontal(self.body)
        row.addWidget(label('Round','测试轮次','muted'))
        self.anchors=list(store.rounds(parent.d))
        captions=[]
        for n,uid,version in self.anchors:
            original=uid==parent.d['evidence'][0].get('uid')
            captions.append(tuple(f'E{n:02}    {s}   ·   {version}' for s in
                                  (('Initial','初测') if original else ('Retest','复测'))))
        self.round=options(captions)
        self.round.setProperty('project19',True)
        self.round.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.round.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        focus=getattr(parent.studio,'index',0) if getattr(getattr(parent.studio,'board',None),'mode',0) else 0
        uid=parent.d['evidence'][focus].get('uid') if 0<=focus<len(parent.d['evidence']) else None
        self.round.setCurrentIndex(next((j for j,a in enumerate(self.anchors) if a[1]==uid),0))
        row.addWidget(self.round,1)
        row.addSpacing(12)
        row.addWidget(label('Purpose','材料用途','muted'))
        self.kind=options(list(store.PURPOSE.values()))
        row.addWidget(self.kind)
        self.caption=field('Caption for the client · explain what this shows','交付说明 · 这份材料证明了什么')
        self.body.addWidget(self.caption)
        self.stack=QStackedWidget()
        self.body.addWidget(self.stack,1)

        art=QWidget()
        self.stack.addWidget(art)
        area=QVBoxLayout(art)
        area.setContentsMargins(0,0,0,0)
        tools=horizontal(area)
        self.photo=MaskImage()
        self.browse=action('Choose image…','选择图片…',self.pick)
        self.undo=action('Undo mask','撤销遮挡',self.photo.undo)
        self.undo.setEnabled(False)
        self.photo.changed.connect(lambda:self.undo.setEnabled(bool(self.photo.masks)))
        tools.addWidget(self.browse)
        tools.addWidget(hint('Drag over private details to mask them.','拖动框选需要遮挡的隐私区域。'),1)
        tools.addWidget(self.undo)
        tools.addWidget(zoom_action(self.photo))
        area.addWidget(self.photo,1)

        document=QWidget()
        self.stack.addWidget(document)
        area=QVBoxLayout(document)
        area.setContentsMargins(0,0,0,0)
        area.addWidget(hint('Enter only authorized, redacted fields. Replace private IDs with aliases. Never paste the original export.',
                            '仅填写已授权并脱敏的字段，用代号替换敏感标识。请勿粘贴原始导出文件。'))
        self.description=QPlainTextEdit()
        self.description.setTabChangesFocus(True)
        area.addWidget(self.description,1)
        self.body.addWidget(divider())
        bottom=horizontal(self.body)
        bottom.addWidget(hint('Local until reviewed. This does not change the signed result.',
                              '复核前仅保存在本地，不影响正式签署结果。'),1)
        bottom.addWidget(action('Cancel','取消',self.reject))
        self.save=action('Add for review','添加并待复核',self.commit,True)
        bottom.addWidget(self.save)
        self.kind.currentIndexChanged.connect(self.purpose)
        live(self,self.purpose)

    def purpose(self):
        self.key=tuple(store.PURPOSE)[self.kind.currentIndex()]
        self.stack.setCurrentIndex(int(self.key not in store.PHOTOS))
        self.description.setPlaceholderText(
            tr('CSV · 2–8 columns and up to 100 data rows\n\nSelection,Expected IDs,Actual IDs,Expected,Actual,Extra,Amounts\nOne item,A1,"A1, B2",1,2,1,Match',
               'CSV · 2–8 列，最多 100 行数据\n\n选择条件,预期编号,实际编号,预期行数,实际行数,多余行数,金额\n单选,A1,"A1, B2",1,2,1,一致')
            if self.key=='table' else tr('Approved text for the report and a plain-text attachment',
                                         '可交付的正文，将同时用于报告和纯文本附件'))

    def pick(self):
        path,_=QFileDialog.getOpenFileName(self,tr('Select a screenshot','选择截图'),'',
                          tr('Images','图片')+' (*.png *.jpg *.jpeg *.bmp)')
        if path:
            try:self.photo.load(read_image(path))
            except Exception as exc:warning(self,exc)

    def commit(self):
        p=self.manager
        try:
            if self.key in store.PHOTOS and self.photo.raw.isNull():
                raise ValueError(tr('Choose an image first.','请先选择一张图片。'))
            args=(dict(image=self.photo.raw,masks=self.photo.masks) if self.key in store.PHOTOS
                  else dict(text=self.description.toPlainText()))
            self.sid=store.add(p.store,p.issue,self.anchors[self.round.currentIndex()][0],
                               self.key,self.caption.text(),expected=p.expected,**args)
        except Exception as exc:
            warning(self,exc)
            return
        self.accept()


class CheckTable(QTableWidget):
    """Fit ordinary seven-column export comparisons. Keep long fields scrollable."""
    def __init__(self):
        super().__init__()
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setWordWrap(True)
        self.horizontalHeader().setMinimumSectionSize(40)
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.fit)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.timer.start(25)

    def fill(self,rows):
        self.clear()
        self.setColumnCount(len(rows[0]))
        self.setRowCount(len(rows)-1)
        self.setHorizontalHeaderLabels(rows[0])
        for c,title in enumerate(rows[0]):
            self.horizontalHeaderItem(c).setToolTip('<qt>'+escape(title)+'</qt>')
        for r,row in enumerate(rows[1:]):
            for c,cell in enumerate(row):
                item=QTableWidgetItem(cell)
                item.setToolTip('<qt>'+escape(cell)+'</qt>')
                self.setItem(r,c,item)
        self.fit()
        self.horizontalScrollBar().setValue(0)
        self.scrollToTop()

    def fit(self):
        if not self.columnCount():return
        fm=self.horizontalHeader().fontMetrics()
        cols=range(self.columnCount())
        headers=[self.horizontalHeaderItem(c) for c in cols]
        minima=[max(50,min(195,fm.horizontalAdvance(v.text())+18)) for v in headers]
        available=self.viewport().width()-sum(minima)-3
        for i,w in enumerate(minima):
            # Prefer the columns with lists of IDs. Keep headings and full data
            # accessible even when a small window requires horizontal scrolling.
            extra=max(0,available)//len(minima)
            self.setColumnWidth(i,w+extra)
        self.resizeRowsToContents()


class Manager(QDialog):
    def __init__(self,studio):
        super().__init__(studio)
        self.studio=studio
        self.issue=studio.current
        self.store=studio.store
        self.d=self.store.current(self.issue)
        route=store._route(self.store.db,self.d)
        self.expected=route,self.d.get('revision')
        self.removed=[]
        self.item=None
        shell(self,'Supporting evidence','补充证据',1000,690)
        self.meta=json.loads(route)
        if not list(store.rounds(self.d)):
            raise ValueError(tr('Save the first test or a retest with a build number before adding material.',
                                '请先保存有版本信息的初测或复测，再添加材料。'))
        self.summary=hint('','')
        self.body.addWidget(self.summary)
        columns=horizontal(self.body,16)
        self.body.setStretchFactor(columns,1)
        left=QVBoxLayout()
        columns.addLayout(left,2)
        actions=horizontal(left)
        self.add=action('Add material…','添加材料…',self.create)
        self.undo=action('Undo removal','撤销移除',self.restore)
        actions.addWidget(self.add)
        actions.addWidget(self.undo)
        self.listing=QListWidget()
        self.listing.setMinimumWidth(232)
        self.listing.setSpacing(3)
        skin(self.listing,'QListWidget::item {padding:6px 9px; border-radius:4px}')
        self.listing.setTextElideMode(Qt.ElideMiddle)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listing.currentRowChanged.connect(self.choose)
        left.addWidget(self.listing,1)
        actions=horizontal(left,5)
        self.up=action('Up','上移',lambda:self.change(store.move,-1))
        self.down=action('Down','下移',lambda:self.change(store.move,1))
        self.remove=action('Remove','移除',lambda:self.change(store.retire,True))
        for b in (self.up,self.down,self.remove):actions.addWidget(b)
        right=QVBoxLayout()
        columns.addLayout(right,4)
        actions=horizontal(right)
        self.title_item=ProjectLabel()
        self.title_item.setObjectName('title')
        actions.addWidget(self.title_item,1)
        self.photo=Photo()
        self.zoom=zoom_action(self.photo)
        actions.addWidget(self.zoom)
        self.caption=hint('','')
        right.addWidget(self.caption)
        self.stack=QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.empty=hint('Add a screenshot, file result, data check or test conditions. Choose a test round and check privacy before including it in the client package.',
                        '可添加截图、导出结果、数据核对表或测试条件。选择对应轮次，单独复核隐私后可将材料加入交付包。')
        self.empty.setAlignment(Qt.AlignCenter)
        self.text=QPlainTextEdit()
        self.text.setReadOnly(True)
        self.grid=CheckTable()
        for w in (self.empty,self.photo,self.text,self.grid):self.stack.addWidget(w)
        right.addWidget(self.stack,1)
        self.state=hint('','')
        right.addWidget(self.state)
        self.body.addWidget(divider())
        actions=horizontal(self.body)
        actions.addWidget(hint('Supporting items never change signed results or verification status.',
                               '补充材料不会改变签署结果或验证状态。'),1)
        self.approve=action('Privacy checked · Include','已核对隐私，加入交付',lambda:self.change(store.review),True)
        self.include=action('','',lambda:self.change(store.include,not self.item.chosen))
        self.close_button=action('Done','完成',self.accept)
        for b in (self.approve,self.include,self.close_button):actions.addWidget(b)
        self.refresh()
        live(self,self.translate_visible)

    def translate_visible(self):
        # A hidden dialog can outlive its workspace until Qt processes deleteLater.
        if self.isVisible():self.refresh()

    def check(self):
        d=self.store.current(self.issue)
        if self.expected!=(store._route(self.store.db,d),d.get('revision')):raise store._changed()

    def refresh(self,sid=None):
        try:
            self.check()
            self.rows=store.items(self.store,self.issue)
            stale=store.stale(self.store,self.issue)
        except Exception as exc:
            self.rows=[]
            self.reject()
            warning(self,exc)
            return
        if sid is None and self.item:sid=self.item.sid
        recipient=self.meta[4] or tr('Project only','仅项目归属')
        self.context.setText('    ·    '.join(x for x in
            (f'FL-{self.issue:04}',recipient,self.meta[0],self.meta[5]) if x))
        with QSignalBlocker(self.listing):
            self.listing.clear()
            self.labels=[]
            chosen=0
            for v in self.rows:
                if not v.approved():badge=tr('Review privacy','待复核')
                elif v.chosen:
                    chosen+=1
                    badge=f'S{chosen:02}   ·   '+tr('Included','交付')
                else:badge=tr('Local only','仅本地')
                desc=f'E{v.anchor:02}   ·   '+tr(*store.PURPOSE[v.kind])+'    /    '+v.version
                self.labels.append(desc)
                cell=QListWidgetItem(desc+'\n'+badge+'   ·   '+v.caption)
                cell.setToolTip('<qt>'+escape(desc+'  ·  '+v.caption)+'</qt>')
                self.listing.addItem(cell)
            row=next((j for j,v in enumerate(self.rows) if v.sid==sid),0)
            self.listing.setCurrentRow(row)
        self.undo.setEnabled(bool(self.removed))
        note=tr(f'{chosen} of {len(self.rows)} selected for the full report and ZIP.',
                f'共 {len(self.rows)} 份材料，已选 {chosen} 份用于完整报告和交付包。')
        if stale:note+='  '+tr(f'{stale} set aside after a recipient or round change.',
                                  f'客户或轮次变更后，已隔离 {stale} 份旧材料。')
        self.summary.setText(note)
        self.choose(row)

    def choose(self,j):
        v=self.item=self.rows[j] if 0<=j<len(self.rows) else None
        self.up.setEnabled(j>0)
        self.down.setEnabled(0<=j<len(self.rows)-1)
        self.remove.setEnabled(bool(v))
        self.title_item.setText(self.labels[j] if v else tr('Client preview','交付预览'))
        self.caption.setText(v.caption if v else '')
        self.caption.setVisible(bool(v))
        self.zoom.setVisible(bool(v and v.png))
        self.approve.hide()
        self.include.hide()
        self.stack.setCurrentWidget(self.empty)
        self.state.clear()
        if not v:return
        try:
            if v.png:
                self.photo.fit()
                self.photo.display(v.picture(),reset=True)
                self.stack.setCurrentWidget(self.photo)
            elif v.kind=='table':
                rows=store.parse_table(v.text)
                self.grid.fill(rows)
                self.stack.setCurrentWidget(self.grid)
            else:
                self.text.setPlainText(v.text)
                self.stack.setCurrentWidget(self.text)
        except Exception as exc:
            self.state.setText(str(exc))
            return
        if v.approved():
            self.state.setText(tr('Privacy reviewed','隐私已复核')+'    ·    '+v.reviewed_at[:16].replace('T',' ')+'    /    '+
                               (tr('Included','已加入交付') if v.chosen else tr('Local only','仅本地')))
            self.include.setText(tr('Keep local','仅保留在本地') if v.chosen else tr('Include in delivery','加入交付'))
            self.include.show()
        else:
            self.state.setText(tr('Check the recipient, round, caption and every visible detail for private data.',
                                  '请核对客户、轮次、交付说明和全部可见内容，确认没有隐私信息。'))
            self.approve.show()

    def create(self):
        try:
            self.check()
            editor=Editor(self)
            if editor.exec():self.refresh(editor.sid)
            editor.deleteLater()
        except Exception as exc:warning(self,exc)

    def change(self,op,*args):
        if not self.item:return
        try:
            self.check()
            op(self.store,self.item.sid,*args,expected=self.item)
            if op is store.retire:self.removed.append(self.item.sid)
            self.refresh()
        except Exception as exc:warning(self,exc)

    def restore(self):
        if not self.removed:return
        try:
            self.check()
            store.retire(self.store,self.removed[-1],False)
            self.refresh(self.removed.pop())
        except Exception as exc:warning(self,exc)
