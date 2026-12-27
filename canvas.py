"""Evidence canvas. Only composited images are painted on the workspace."""
from engine import *
from theme14 import colour
from i18n import bind_language, localize, tr
from icons import icon
from widgets import ui_font, StartAction

_PAPER = '#e9ecf1'
_INK = '#1a2231'
_MUTED = '#536074'
_BLUE = '#2857db'
_EDGE = '#cdd4df'

class DiffSignals(QObject):
    ready = Signal(int,object)


class Difference(QRunnable):
    def __init__(self, token, ims, marks, tolerance):
        super().__init__()
        self.token, self.ims, self.marks, self.tolerance = token, list(ims), marks, tolerance
        self.signals = DiffSignals()

    def run(self):
        groups=[]
        try:
            result=(*compare(*self.ims, self.marks, self.tolerance, groups), groups)
        except Exception as err:
            result=str(err)
        self.signals.ready.emit(self.token,result)


class Board(QWidget):
    edited=Signal()
    updateInfo=Signal()
    viewChanged=Signal()
    importFile=Signal(str)
    def __init__(self):
        super().__init__()
        self.setMinimumSize(230,142)
        self.token=0
        self.comparisons=QThreadPool(self)
        self.comparisons.setMaxThreadCount(1)
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.tool='box'
        self.dropping=False
        self.reading_bar=QScrollBar(Qt.Vertical,self)
        self.reading_bar.setObjectName('reading')
        self.reading_bar.setFocusPolicy(Qt.NoFocus)
        self.reading_bar.valueChanged.connect(self._scroll_to)
        self.reading_bar.hide()
        self.start_actions = [StartAction(self,glyph,key) for glyph,key in
                              [('import','Ctrl+O'),('paste','Ctrl+Shift+V'),('capture','Ctrl+Shift+G')]]
        self.reset([QImage(),QImage()],[],24)
        bind_language(self, self.translate)
    def reset(self,ims,marks,tolerance,other=None):
        self.marks_by_image = [marks, [] if other is None else other]
        self.stacks = [([],[]),([],[])]
        self.invalidate()
        self.ims,self.marks,self.tolerance=ims,marks,tolerance
        self.undo_stack=[];self.redo_stack=[]
        self.cache={};self.ratio=None;self.zones=[];self.focusIndex=-1
        self.divider=.5;self.mode=0
        self.setmode(0)
    def setmode(self,i):
        self.mode=i;self.drag=None;self.focusIndex=-1
        self.marks = self.marks_by_image[int(i==1)]
        self.undo_stack,self.redo_stack = self.stacks[int(i==1)]
        self.view='fit'
        self.area_mode=False
        self.zoom=1.0;self.pan=QPointF()
        self.translate()
        self.updateInfo.emit()
    def translate(self):
        for action,(en,cn) in zip(self.start_actions,[
                ('Import image','导入图片'),('Paste image','粘贴截图'),('Capture window','窗口取证')]):
            action.translate(tr(en,cn))
        self.position_actions()
        self.setAccessibleName((
            tr('Initial screenshot', '初测截图'), tr('Current screenshot', '当前截图'),
            tr('Split comparison', '拖动比较'), tr('Pixel differences', '像素差异'),
            tr('Side by side', '并排查看'),
        )[self.mode])
        if self.area_mode:
            description=tr('Drag over an area to zoom. Esc cancels.', '拖动框选需要放大的区域，按 Esc 取消。')
            cursor=Qt.CrossCursor
        elif self.mode == 2:
            description = tr('Drag the divider or use the left and right arrow keys. The initial test is on the left.',
                             '拖动分隔线或按左右方向键，左边是初测。')
            cursor = Qt.SplitHCursor
        elif self.mode == 4:
            description = tr('Initial test on the left, current evidence on the right.', '左边是初测，右边是当前证据。')
            cursor = Qt.ArrowCursor
        elif self.base().isNull():
            description = tr('Drop an image, press Ctrl+O to import or Ctrl+Shift+V to paste.',
                             '拖入截图，按 Ctrl+O 导入，或按 Ctrl+Shift+V 粘贴。')
            cursor = Qt.ArrowCursor
        else:
            description = tr('Scroll to zoom. Right-drag to pan. W fits width, 1 shows actual pixels, Z zooms a selection.',
                             '滚轮缩放，右键平移。W 适宽，1 原始像素，Z 框选放大。')
            cursor = Qt.CrossCursor if self.can_draw() else Qt.OpenHandCursor
        self.setAccessibleDescription(description)
        self.reading_bar.setAccessibleName(tr('Read image vertically','纵向阅读图片'))
        self._sync_scroll()
        self.setCursor(cursor)
        self.viewChanged.emit()
        self.update()
    def can_draw(self):return self.mode in (0,1) and self.tool!='pan'
    def settool(self,t):
        self.tool=t
        self.drag=None
        self.area_mode=False
        self.translate()
    def remember(self):
        self.undo_stack.append(self.marks.copy())
        del self.undo_stack[:-80]
        self.redo_stack.clear()
    def clear(self):
        if not self.marks:return
        self.remember();self.marks.clear();self.change()
    def undo(self,redo=False):
        if self.mode>=2:return
        a,b=(self.redo_stack,self.undo_stack) if redo else (self.undo_stack,self.redo_stack)
        if a:
            b.append(self.marks.copy());self.marks[:]=a.pop();self.change()
    def invalidate(self):
        self.token+=1
        self.comparisons.clear()
        self.pending=False
        self.failure=''
        self.zones=[]
        self.focusIndex=-1
        self.ratio=None
        if hasattr(self,'cache'):self.cache.pop(3,None)

    @Slot(int,object)
    def receive(self, token, result):
        if self.token!=token:return
        self.pending=False
        if isinstance(result,str):
            self.failure=result
        else:
            im,n,total,self.zones=result
            self.ratio=(n,total)
            self.cache[3]=im
        self.update();self.updateInfo.emit()

    def change(self):
        self.invalidate()
        self.cache.clear();self.ratio=None;self.drag=None
        self.update();self.edited.emit();self.updateInfo.emit()
    def shown(self,i):
        if i not in self.cache:
            if i==3:
                if self.ims[0].size()!=self.ims[1].size() or self.ims[0].isNull():return QImage()
                self.zones=[];self.focusIndex=-1
                marks=self.marks_by_image[0]+self.marks_by_image[1]
                if self.pending or self.failure:return QImage()
                if self.ims[0].width()*self.ims[0].height() > 1500000:
                    self.pending=True
                    job=Difference(self.token,self.ims,marks,self.tolerance)
                    job.signals.ready.connect(self.receive,Qt.QueuedConnection)
                    self.comparisons.start(job)
                    return QImage()
                try:
                    im,n,total=compare(*self.ims,marks,self.tolerance,self.zones)
                except Exception as err:
                    self.failure=str(err) or type(err).__name__
                    return QImage()
                self.ratio=(n,total)
            else:
                im=flattened(self.ims[i],self.marks_by_image[i])
            self.cache[i]=im
        return self.cache[i]
    def base(self):return self.ims[int(self.mode==1)]
    def fit_ratio(self, size=None):
        size=self.size() if size is None else size
        im=self.base()
        if im.isNull():return 1.
        return min((size.width()-44)/im.width(),(size.height()-44)/im.height())

    def view_ratio(self):
        """Logical pixels per source pixel. 1:1 means physical, even at high DPI."""
        if self.base().isNull():return 1.
        if self.view=='pixel':return 1/self.devicePixelRatioF()
        if self.view=='width':return (self.width()-44)/self.base().width()
        if self.view=='manual':return self.manual_ratio
        return self.fit_ratio()

    def pixel_ratio(self):
        return self.view_ratio()*self.devicePixelRatioF()

    def _scroll_to(self,value):
        if self.view!='width' or self.base().isNull():return
        height=self.base().height()*self.view_ratio()
        self.pan.setY((height-self.height())/2+22-value)
        self.update()

    def _sync_scroll(self):
        bar=self.reading_bar
        available=self.height()-44
        height=self.base().height()*self.view_ratio()
        if self.view!='width' or height<=available+.5:
            bar.hide()
            return
        with QSignalBlocker(bar):
            bar.setGeometry(self.width()-15,12,10,self.height()-24)
            bar.setRange(0,math.ceil(height-available))
            bar.setPageStep(available)
            bar.setSingleStep(44)
            bar.setValue(round(22-self.target().top()))
            bar.show()

    def target(self):
        im=self.base()
        if im.isNull():return QRectF()
        z=self.view_ratio()
        w,h=im.width()*z,im.height()*z
        dx=max(0,(w-self.width())/2+22);dy=max(0,(h-self.height())/2+22)
        self.pan=QPointF(max(-dx,min(dx,self.pan.x())),max(-dy,min(dy,self.pan.y())))
        left,top=(self.width()-w)/2+self.pan.x(),(self.height()-h)/2+self.pan.y()
        if self.view=='pixel':
            dpr=self.devicePixelRatioF()
            left,top=round(left*dpr)/dpr,round(top*dpr)/dpr
        return QRectF(left,top,w,h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position_actions()
        if self.base().isNull():return
        self.drag=None  # A drag from the previous coordinate system must not be committed.
        if self.view=='width' and event.oldSize().width()>44:
            old=(event.oldSize().width()-44)/self.base().width()
            old_top=(event.oldSize().height()-self.base().height()*old)/2+self.pan.y()
            self.pan=QPointF(0,(self.base().height()*self.view_ratio()-self.height())/2+22 if
                             old_top>=21 else self.pan.y()*self.view_ratio()/old)
        self.zoom=self.view_ratio()/self.fit_ratio()
        self.target()
        self._sync_scroll()
        self.viewChanged.emit()

    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.DevicePixelRatioChange and hasattr(self,'ims'):
            self.drag=None
            self.target()
            self.viewChanged.emit()
            self.update()
        return result

    def _apply_view(self, mode, ratio=None, pan=None):
        if self.base().isNull() or self.mode==4:return
        self.view=mode
        self.drag=None
        self.area_mode=False
        self.manual_ratio=ratio
        self.zoom=self.view_ratio()/self.fit_ratio()
        self.pan=pan if pan is not None else QPointF()
        self.target()
        self.translate()

    def _zoom_rect(self,rect):
        im=self.base()
        rect=QRectF(rect).intersected(QRectF(im.rect()))
        if self.mode==4 or rect.isEmpty():return
        ratio=max(self.fit_ratio(),min(12./self.devicePixelRatioF(),(self.width()-44)/rect.width(),
                                     (self.height()-44)/rect.height()))
        point=rect.center()
        self._apply_view('manual',ratio,QPointF(im.width()/2-point.x(),im.height()/2-point.y())*ratio)

    def next_change(self):
        if self.mode!=3 or not self.zones:return
        self.focusIndex=(self.focusIndex+1)%len(self.zones)
        rect=self.zones[self.focusIndex][1]
        pad=max(6,int(max(rect.width(),rect.height())*.10))
        self._zoom_rect(rect.adjusted(-pad,-pad,pad,pad))
        self.updateInfo.emit()

    def zoom_mark(self):
        if self.mode not in (0,1):return
        for mark in reversed(self.marks):
            if mark[0]=='box':
                im=self.base()
                rect=region(mark,im.width(),im.height())
                pad=max(12,int(max(im.width(),im.height())*.014))
                self._zoom_rect(rect.adjusted(-pad,-pad,pad,pad))
                self.setFocus(Qt.OtherFocusReason)
                return

    def choose_area(self):
        if self.mode==4 or self.base().isNull():return
        self.area_mode=not self.area_mode
        self.drag=None
        self.setFocus(Qt.OtherFocusReason)
        self.translate()
        self.updateInfo.emit()

    def fit(self):
        self.focusIndex=-1
        self._apply_view('fit')
        self.updateInfo.emit()

    def fit_width(self):
        im=self.base()
        if im.isNull() or self.mode==4:return
        height=im.height()*(self.width()-44)/im.width()
        self._apply_view('width',pan=QPointF(0,max(0,(height-self.height())/2+22)))
        self.setFocus(Qt.OtherFocusReason)
        self.updateInfo.emit()

    def actual_pixels(self):
        if self.mode==4 or self.base().isNull():return
        self.target()
        self._apply_view('pixel',pan=self.pan/self.pixel_ratio())
        self.setFocus(Qt.OtherFocusReason)
        self.updateInfo.emit()

    def scale(self,x,center=None):
        if self.mode==4 or self.base().isNull() or self.drag or x==1.:return
        old=self.view_ratio()
        dpr=self.devicePixelRatioF()
        low=min(self.fit_ratio(),1./dpr)
        high=max(self.fit_ratio(),12./dpr)
        ratio=max(low,min(high,old*x))
        if abs(ratio-old)<1e-9:return
        if center is None:center=QPointF(self.width()/2,self.height()/2)
        self.target()
        delta=center-QPointF(self.width()/2,self.height()/2)
        moving=(self.pan-delta)*(ratio/old)+delta
        self._apply_view('manual',ratio,moving)
        self.updateInfo.emit()

    def wheelEvent(self,e):
        step=e.angleDelta().y()
        if not step or self.drag:return
        if e.modifiers()==Qt.ShiftModifier or (not e.modifiers() and self.reading_bar.isVisible()):
            self.pan+=QPointF(0,step*.8)
            self.target()
            self._sync_scroll()
            self.update()
        else:
            self.scale(1.2 if step>0 else 1/1.2,e.position())
        e.accept()

    def mousePressEvent(self,e):
        if self.base().isNull():
            # Handle events sent directly to the canvas by accessibility clients.
            if e.button()==Qt.LeftButton:
                for action in self.start_actions:
                    if action.isVisible() and action.geometry().contains(e.position().toPoint()):
                        action.click()
                        return
            return
        if self.mode==4:return
        at=e.position()
        if e.button()==Qt.RightButton or e.button()==Qt.MiddleButton:
            self.drag='move'
        elif e.button()!=Qt.LeftButton:return
        elif self.area_mode:
            if not self.target().contains(at):return
            self.drag='area'
        elif self.mode==2:self.drag='split'
        elif self.can_draw():
            if not self.target().contains(at):return
            self.drag=self.tool
            if self.tool=='box':
                if e.modifiers()==Qt.ShiftModifier:self.drag='mask'
                elif e.modifiers()==Qt.AltModifier:self.drag='ignore'
        else:self.drag='move'
        self.start=self.cur=at;self.initial=self.pan
        self.mouseMoveEvent(e)
    def mouseMoveEvent(self,e):
        if not self.drag:return
        r=self.target()
        at=e.position()
        self.cur=QPointF(max(r.left(),min(r.right(),at.x())),max(r.top(),min(r.bottom(),at.y())))
        if self.drag=='split' and r.width():self.divider=(self.cur.x()-r.x())/r.width()
        if self.drag=='move':
            self.pan=self.initial+at-self.start
            self._sync_scroll()
        self.update()
    def mouseReleaseEvent(self,e):
        if self.drag in ('box','mask','ignore','area'):
            self.mouseMoveEvent(e)
            rect=QRectF(self.start,self.cur).normalized()
            r=self.target()
            if rect.width()>=4 and rect.height()>=4 and r.width()>0:
                if self.drag=='area':
                    z=self.view_ratio()
                    self._zoom_rect(QRectF((rect.topLeft()-r.topLeft())/z,rect.size()/z))
                    self.updateInfo.emit()
                else:
                    self.remember()
                    self.marks.append([self.drag,(rect.left()-r.x())/r.width(),(rect.top()-r.y())/r.height(),(rect.right()-r.x())/r.width(),(rect.bottom()-r.y())/r.height()])
                    self.change()
        self.drag=None
        self.update()
    def keyPressEvent(self,e):
        shortcuts={Qt.Key_0:self.fit,Qt.Key_1:self.actual_pixels,Qt.Key_W:self.fit_width,Qt.Key_Z:self.choose_area}
        viewable=self.mode!=4 and not self.base().isNull() and not e.modifiers()
        if viewable and e.key() in shortcuts:
            if not e.isAutoRepeat():shortcuts[e.key()]()
        elif viewable and not self.drag and e.key() in (Qt.Key_PageUp,Qt.Key_PageDown,Qt.Key_Home,Qt.Key_End):
            if e.key() in (Qt.Key_Home,Qt.Key_End):
                height=self.target().height()
                self.pan.setY(height*(1 if e.key()==Qt.Key_Home else -1))
            else:self.pan+=QPointF(0,self.height()*(.8 if e.key()==Qt.Key_PageUp else -.8))
            self.target()
            self._sync_scroll()
            self.update()
        elif self.mode==2 and e.modifiers()==Qt.NoModifier and e.key() in (Qt.Key_Left,Qt.Key_Right):
            self.divider=max(0.,min(1.,self.divider + (.05 if e.key()==Qt.Key_Right else -.05)))
            self.update()
        elif e.key()==Qt.Key_Escape:
            if self.area_mode:self.choose_area()
            self.drag=None
            self.update()
        elif e.matches(QKeySequence.Undo):self.undo()
        elif e.matches(QKeySequence.Redo):self.undo(True)
        else:super().keyPressEvent(e)
    def dragEnterEvent(self,e):
        urls=e.mimeData().urls()
        if urls and urls[0].isLocalFile():
            self.dropping=True
            self.update()
            e.acceptProposedAction()
    def dragLeaveEvent(self,e):
        self.dropping=False
        self.update()
    def dropEvent(self,e):
        self.dropping=False
        self.update()
        urls=e.mimeData().urls()
        if not urls or not urls[0].isLocalFile():return
        self.importFile.emit(urls[0].toLocalFile())
        e.acceptProposedAction()
    def paintEvent(self,e):
        p=QPainter(self)
        try:
            self.paint_board(p)
            if self.dropping or self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor(colour(self,_BLUE if self.dropping else '#92a8db')), 3 if self.dropping else 1))
                p.drawRect(self.rect().adjusted(1,1,-2,-2))
        finally:p.end()
    def position_actions(self):
        count=(3 if self.mode==0 else 2) if self.mode<2 and self.base().isNull() else 0
        height=self.height()
        row=42 if height>=260 else 33 if height>=210 else 28
        self.start_header=112 if height>=260 else 78 if height>=190 else 40
        top=(height-self.start_header-row*count)//2
        self.start_title_top=top
        width=min(300,self.width()-24)
        for j,b in enumerate(self.start_actions):
            b.setGeometry((self.width()-width)//2,top+self.start_header+j*row,width,row-3)
            b.setVisible(j<count)

    def _empty(self, p):
        width, height = self.width(), self.height()
        short = width < 324 or height < 260
        title = tr('Drop a screenshot here', '将截图拖到这里')
        if self.mode == 1:
            title = tr('Add a comparison' if short else 'Drop a comparison image here', '拖入一张普通对照图')
        if self.dropping:
            title = tr('Release to import', '松开以导入截图')
        y=self.start_title_top
        if self.start_header>40:
            n=30 if short else 42
            icon('imageplus', colour(self,'#2452c9'), n).paint(p, QRect((width-n)//2, y+3, n, n))
        p.setFont(ui_font(15 if short else 21, True))
        p.setPen(QColor(colour(self,_INK)))
        p.drawText(QRect(0, y+self.start_header-(47 if self.start_header>100 else 36), width, 26),
                   Qt.AlignCenter, title)
        if self.start_header==112 and not self.dropping and height>=295:
            hint=(tr('Keep the original. Add a second image to compare.', '保留初测图，再添加一张对照图。')
                  if self.mode==1 else tr('Add an image, then name the issue. Drafts save automatically.',
                                         '添加截图，填写问题标题。草稿自动保存在本机。'))
            p.setFont(ui_font(13))
            if p.fontMetrics().horizontalAdvance(hint)>=width-20:
                hint=tr('Add a second image to compare.', '添加对照图。') if self.mode==1 else tr(
                    'Drafts save automatically.', '草稿自动保存。')
            p.setPen(QColor(colour(self,'#51647f')))
            if p.fontMetrics().horizontalAdvance(hint)<width-20:
                p.drawText(QRect(0,y+90,width,18),Qt.AlignCenter,hint)

    def _difference_notice(self, p):
        failed = self.failure or self.ims[0].size()!=self.ims[1].size() or self.ims[0].isNull()
        title = tr('Cannot compare images', '无法比较截图') if failed else tr('Comparing pixels…', '正在逐像素比较…')
        x = self.width() // 2
        y = self.height() // 2 - (14 if failed else 0)
        color = colour(self,'#b45309' if failed else '#2452c9')
        icon('alert' if failed else 'diff', color, 24).paint(p, QRect(x-12,y-32,24,24))
        p.setPen(QColor(colour(self,_INK)))
        p.setFont(ui_font(15, True))
        p.drawText(QRect(0,y,self.width(),24), Qt.AlignCenter, title)
        if failed:
            message = localize(self.failure or '需要两张尺寸相同的截图')
            p.setPen(QColor(colour(self,_MUTED)))
            p.setFont(ui_font(13))
            p.drawText(QRect(12,y+28,self.width()-24,self.height()-y-31),
                       Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, message)

    def _side_by_side(self, p):
        width, height = self.width(), self.height()
        middle = width // 2
        p.fillRect(middle, 0, 1, height, QColor(colour(self,_EDGE)))
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for index, name in enumerate([tr('Initial test', '初测'), tr('Current', '当前')]):
            image = self.shown(index)
            x = middle*index + 12
            available = middle - 24
            p.setPen(QColor(colour(self,_INK)))
            p.setFont(ui_font(13, True))
            p.drawText(QRect(x, 9, available, 21), Qt.AlignLeft | Qt.AlignVCenter, name)
            if image.isNull():
                continue
            metrics = f'{image.width()} × {image.height()}'
            p.setFont(ui_font(12, False, True))
            p.setPen(QColor(colour(self,_MUTED)))
            compact = available < 175
            align = Qt.AlignLeft if compact else Qt.AlignRight
            p.drawText(QRect(x, 29 if compact else 9, available, 21),
                       align | Qt.AlignVCenter, metrics)
            y = 53 if compact else 39
            size = image.size().scaled(available, height-y-12, Qt.KeepAspectRatio)
            dest = QRect(x+(available-size.width())//2,
                         y+(height-y-12-size.height())//2, size.width(), size.height())
            p.drawImage(dest, image)

    def paint_board(self,p):
        paper='#eef3f9' if self.mode<2 and self.base().isNull() else _PAPER
        p.fillRect(self.rect(), QColor(colour(self,'#e0e9fd' if self.dropping else paper)))
        if self.mode == 4:
            self._side_by_side(p)
            return
        r=self.target()
        im=self.shown(0 if self.mode==2 else self.mode)
        if im.isNull():
            if self.mode == 3:
                self._difference_notice(p)
            else:
                self._empty(p)
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform,self.view!='pixel')
        p.drawImage(r,im)
        if self.mode in (0,1):
            for mk in self.marks:
                if mk[0]=='ignore':
                    p.setPen(QPen(QColor('#a66a00'),2,Qt.DashLine))
                    p.drawRect(QRectF(r.x()+mk[1]*r.width(),r.y()+mk[2]*r.height(),(mk[3]-mk[1])*r.width(),(mk[4]-mk[2])*r.height()))
        if self.mode==3 and len(self.zones)<=40:
            p.setPen(QPen(QColor('#e04932'),1.5))
            for j,(n,rect) in enumerate(self.zones):
                if self.focusIndex>=0 and self.focusIndex!=j:continue
                z=r.width()/im.width()
                area=QRectF(r.x()+rect.x()*z,r.y()+rect.y()*z,rect.width()*z,rect.height()*z)
                p.drawRoundedRect(area.adjusted(-4,-4,4,4),3,3)
        if self.mode==2:
            split=r.x()+r.width()*self.divider
            p.save();p.setClipRect(QRectF(split,r.y(),r.right()-split,r.height()))
            p.drawImage(r,self.shown(1));p.restore()
            p.setPen(QPen(QColor(_BLUE),2))
            p.drawLine(QPointF(split,r.top()),QPointF(split,r.bottom()))
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor('#ffffff'),1.5))
            p.setBrush(QColor(_BLUE))
            center=self.height()//2
            p.drawEllipse(QPointF(split,center),15,15)
            icon('left','#ffffff',13).paint(p,QRect(round(split)-12,center-6,13,13))
            icon('right','#ffffff',13).paint(p,QRect(round(split)-1,center-6,13,13))
            if r.top()>=22:
                p.setPen(QColor(colour(self,_MUTED)))
                p.setFont(ui_font(12, True))
                label = QRect(22,0,self.width()-44,22)
                p.drawText(label,Qt.AlignLeft|Qt.AlignVCenter,tr('Initial test','初测'))
                p.drawText(label,Qt.AlignRight|Qt.AlignVCenter,tr('Current','当前'))
        if self.drag in ('mask','box','ignore','area'):
            if self.drag=='area':
                p.setPen(QPen(QColor(_BLUE),2,Qt.DashLine))
                p.setBrush(QColor(40,87,219,32))
            elif self.drag == 'ignore':
                p.setPen(QPen(QColor('#a66a00'),2,Qt.DashLine))
                p.setBrush(QColor(223,173,55,32))
            elif self.drag == 'mask':
                p.setPen(Qt.NoPen)
                p.setBrush(QColor('#101922'))
            else:
                p.setPen(QPen(QColor(CORAL),2))
                p.setBrush(QColor(235,75,48,26))
            p.drawRect(QRectF(self.start,self.cur).normalized())
