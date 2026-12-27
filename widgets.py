from theme14 import colour
"""Compact navigation and evidence strip. Only viewport rows are drawn."""
from engine import *
from icons import icon
from i18n import tr, zh
from panels import translated, ProjectLabel
from provenance import code, usable

BLUE='#2857db'
MUTED='#606a7e'
INK='#1a2231'

def ui_font(n,strong=False,mono=False):
    f=QFont('Consolas' if mono else 'Microsoft YaHei UI' if zh() else 'Segoe UI')
    f.setPixelSize(n)
    if strong:f.setWeight(QFont.DemiBold)
    return f


class EvidenceMetrics(ProjectLabel):
    """Keep dimensions and redaction count legible when tools occupy the footer."""
    compact=''

    def elide(self):
        width=max(0,self.contentsRect().width()-2)
        if self.compact and self.fontMetrics().horizontalAdvance(self.value)>width:
            QLabel.setText(self,self.fontMetrics().elidedText(self.compact,Qt.ElideRight,width))
        else:
            super().elide()


class StartAction(QAbstractButton):
    """Keyboard and mouse share one action across the entire row, including the hint."""
    def __init__(self, parent, glyph, shortcut):
        super().__init__(parent)
        self.glyph, self.hint = glyph, shortcut
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)

    def translate(self, text):
        self.setText(text)
        self.setAccessibleName(text)
        self.setAccessibleDescription(self.hint)
        self.setToolTip(text+'    '+self.hint)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and not event.modifiers():
            if not event.isAutoRepeat():
                self.click()
            event.accept()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.Antialiasing)
            active = self.isEnabled() and (self.underMouse() or self.hasFocus())
            primary = self.glyph == 'import'
            if primary:
                surface = '#0d554a' if active or self.isDown() else '#1b7766'
                edge = '#92a8db' if self.hasFocus() else surface
            else:
                surface = '#dae6ff' if self.isDown() else '#f4f7ff' if active else '#ffffff'
                edge = '#2452c9' if active else '#cedae4'
            p.setPen(QPen(QColor(colour(self,edge)), 2 if self.hasFocus() else 1))
            p.setBrush(QColor(colour(self,surface)))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -2, -2), 5, 5)
            if not self.isEnabled():
                p.setOpacity(.49)
            tight = self.width()<250 or self.height()<31
            left = 9 if tight else 14
            if self.width()>=230:
                icon(self.glyph, '#ffffff' if primary else colour(self,"#2452c9"), 16).paint(p,QRect(left,(self.height()-16)//2,16,16))
                left += 23
            line = self.rect().adjusted(left, 0, -12, 0)
            p.setFont(ui_font(11 if tight else 12, mono=True))
            p.setPen(QColor('#ecfffc' if primary else colour(self,MUTED)))
            p.drawText(line,Qt.AlignRight|Qt.AlignVCenter,self.hint)
            line.adjust(0,0,-p.fontMetrics().horizontalAdvance(self.hint)-5,0)
            p.setPen(QColor('#ffffff' if primary else colour(self,'#2452c9' if active else INK)))
            p.setFont(ui_font(12 if tight else 13,True))
            p.drawText(line,Qt.AlignLeft|Qt.AlignVCenter,
                       p.fontMetrics().elidedText(self.text(),Qt.ElideRight,line.width()))
        finally:
            p.end()


class ZoomControl(QPushButton):
    """Show the physical pixel ratio of the image, including display scaling."""
    def __init__(self, board):
        super().__init__()
        self.board = board
        self.setObjectName('zoomPicker')
        self.setCursor(Qt.PointingHandCursor)
        picker = QMenu(self)
        self.setMenu(picker)
        self.options = {}
        for mode, glyph, callback in [
                ('fit', 'fit', board.fit), ('width', 'width', board.fit_width),
                ('pixel', 'import', board.actual_pixels), ('area', 'magnify', board.choose_area)]:
            action = picker.addAction(icon(glyph), '')
            action.triggered.connect(callback)
            self.options[mode] = action
        board.viewChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        b = self.board
        for key, en, cn, shortcut in [
            ('fit', 'Fit to window', '适应窗口', '0'),
            ('width', 'Fit width', '适应宽度', 'W'),
            ('pixel', 'Actual pixels (1:1)', '原始像素 (1:1)', '1'),
            ('area', 'Zoom to selection', '框选放大', 'Z')]:
            self.options[key].setText(tr(en, cn)+'\t'+shortcut)
        ratio = b.pixel_ratio()*100
        label = (f'{ratio:.1f}' if ratio<100 else f'{ratio:.0f}')+'%'
        if label.endswith('.0%'):
            label = label[:-3]+'%'
        if b.area_mode:
            mode = tr('Area', '框选')
        else:
            mode = {'fit':tr('Fit','全图'), 'width':tr('Width','适宽'), 'pixel':'1:1'}.get(b.view,'')
        # Keep room for the menu indicator even with wide fallback fonts.
        full = (mode+' '+label).strip()
        budget = max(86, min(116, b.width()//4 - 24))
        compact = {'width':'W','area':'Z'}.get('area' if b.area_mode else b.view,mode)
        self.setText(full if self.fontMetrics().horizontalAdvance(full)<=budget
                     else (compact+' '+label).strip())
        tip = tr('Image zoom', '图像缩放')+'   '+self.text()
        self.setAccessibleName(tip)
        self.setToolTip(tip+'\n'+tr('On the canvas, press 0 to fit, W for width, 1 for actual pixels or Z to zoom to a selection.',
                                  '聚焦画布后，按 0 适应窗口、W 适宽、1 原始像素、Z 框选放大。'))

def status_icon(status):
    return {'Verified':('review','#0f8563'),'Reopened':('open','#ca5428'),
            'Pending':('clock','#af740d'),'Draft':('edit','#8b94a4')}.get(status,('record','#64728a'))

class CaseDelegate(QStyledItemDelegate):
    def paint(self,p,opt,index):
        title,project,status,severity,version=index.data(Qt.UserRole+1)
        number=index.data(Qt.UserRole)
        held=index.data(Qt.UserRole+2)
        rect=opt.rect
        active=bool(opt.state & QStyle.State_Selected)
        p.save()
        p.setClipRect(rect)
        tone=lambda c:QColor(colour(self.parent(),c))
        if active or opt.state & QStyle.State_MouseOver:
            p.setRenderHint(QPainter.Antialiasing)
            p.setBrush(tone('#e4ebff' if active else '#e8f1f8'))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(rect.adjusted(7,2,-7,-2),6,6)
        x=rect.left()+17
        y=rect.top()+4
        conflict=index.data(Qt.UserRole+3)
        mark,col=status_icon(status) if not conflict else ('alert','#b45309')
        w=rect.width()-34
        p.setFont(ui_font(13,False,True))
        p.setPen(tone('#435163'))
        p.drawText(QRect(x,y,w-59,20),Qt.AlignVCenter,f'FL-{number:04}')
        p.setFont(ui_font(12,True))
        level=translated(severity)
        p.setPen(tone({'High':'#9d4b09','Critical':'#ad352a'}.get(severity,MUTED)))
        p.drawText(QRect(x,y,w,20),Qt.AlignVCenter|Qt.AlignRight,level)
        # Severity has a constant visual position even when its label changes.
        right=x+w-p.fontMetrics().horizontalAdvance(level)-17
        p.setPen(Qt.NoPen)
        rank={'Low':1,'Medium':2,'High':3,'Critical':4}.get(severity,0)
        for j in range(4):
            p.setBrush(tone(('#ad352a' if rank==4 else '#9d4b09' if rank==3 else MUTED)
                            if j<rank else '#c7cfdd'))
            p.drawRect(right+j*3,y+12-2*j,2,3+2*j)
        p.setFont(ui_font(14 if w>=198 else 13,True))
        p.setPen(tone(INK))
        text=' '.join(title.split()) or tr('Untitled issue','未命名问题')
        fm=p.fontMetrics()
        # Keep the second line useful for long descriptions and exact customer identifiers.
        draw_count=1
        if fm.horizontalAdvance(text)>w:
            first=fm.elidedText(text,Qt.ElideRight,w).rstrip('…')
            end=first.rfind(' ')
            if end>len(first)//2:first=first[:end]
            if first:
                draw_count=2
                p.drawText(QRect(x,y+20,w,20),Qt.AlignVCenter,first.rstrip())
                text=text[len(first):].lstrip()
        p.drawText(QRect(x,y+20*draw_count,w,20),Qt.AlignVCenter,fm.elidedText(text,Qt.ElideMiddle,w))
        # Keep state and build together on a common baseline across short and long titles.
        baseline=rect.bottom()-24
        if held:mark,col='folder',MUTED
        icon(mark,colour(self.parent(),col),15).paint(p,QRect(x,baseline+2,15,15))
        state=tr('Unassigned','待确认') if held else index.data(Qt.UserRole+4) or (
            tr('Conflict','冲突') if conflict else translated(status))
        p.setFont(ui_font(12,True))
        p.setPen(tone(col))
        width=min(p.fontMetrics().horizontalAdvance(state)+2,w-18)
        p.drawText(QRect(x+18,baseline,width,19),Qt.AlignVCenter,p.fontMetrics().elidedText(state,Qt.ElideRight,width))
        # Actual project and target stay in the full tooltip when the pane is narrow.
        available=w-26-width
        if available>28 and not held:
            p.setFont(ui_font(12))
            p.setPen(tone(MUTED))
            meta='  ·  '.join(filter(None,(version,project)))
            p.drawText(QRect(x+w-available,baseline,available,19),Qt.AlignVCenter|Qt.AlignRight,
                       p.fontMetrics().elidedText(meta,Qt.ElideMiddle,available))
        if active:
            p.setPen(Qt.NoPen)
            p.setBrush(tone('#2452c9'))
            p.drawRoundedRect(QRect(rect.x()+6,y+7,3,rect.height()-22),1,1)
        p.restore()

class Filmstrip(QFrame):
    """Three stable click targets plus an indexed list for larger sets."""
    def __init__(self,studio):
        super().__init__()
        self.study=studio
        self.setObjectName('film')
        layout=QHBoxLayout(self)
        layout.setContentsMargins(8,5,8,5)
        layout.setSpacing(7)
        self.cells=[]
        self.previews={}
        for n in (-1,0,1,2,3):
            b=QPushButton()
            if n in (-1,3):
                b.setObjectName('ghost')
                b.setIcon(icon('left' if n<0 else 'right','#758991'))
                b.setFixedWidth(26)
                b.clicked.connect(lambda _,delta=(-1 if n<0 else 1):studio.cycle_image(delta))
                if n<0:self.prev=b
                else:self.nxt=b
                layout.addWidget(b)
            else:
                b.setObjectName('shot')
                b.setCheckable(True)
                b.setMinimumWidth(0)
                b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
                b.clicked.connect(lambda _,cell=b:self.bind(cell))
                self.cells.append(b)
                layout.addWidget(b,1)
            b.setCursor(Qt.PointingHandCursor)

    def bind(self,button):
        self.study.jump(button.property('slot'))
        self.render()

    def render(self):
        w=self.study
        if not hasattr(w,'data'):return
        photos=w.data['evidence']
        selected=w.index if w.board.mode else 0
        self.setVisible(bool(photos) and not (
            w.workspace_mode in ('focus','entry') or len(photos)==1 and w.height()<820))
        self.prev.setVisible(len(photos)>1)
        self.nxt.setVisible(len(photos)>1)
        self.prev.setToolTip(tr('Previous image','上一张')+'   Alt+←')
        self.nxt.setToolTip(tr('Next image','下一张')+'   Alt+→')
        self.prev.setAccessibleName(self.prev.toolTip())
        self.nxt.setAccessibleName(self.nxt.toolTip())
        start=max(0,min(len(photos)-3,selected-1))
        for n,b in enumerate(self.cells):
            i=start+n
            b.setVisible(i<len(photos))
            if i>=len(photos):continue
            e=photos[i]
            private=e.get('pending')
            label=code(e,i)
            if e['version'] and not private:label+='    '+('' if e['version'].lower().startswith('v') else 'v')+e['version']
            if private:what=tr('Local candidate','本机候选') if usable(w.data,e) else tr('View only','仅供回看')
            else:what=translated(e.get('conclusion') or e['kind'])
            b.setProperty('slot',i)
            b.setChecked(selected==i)
            avail=max(58,(self.width()-(85 if len(photos)>1 else 20))//min(3,len(photos))-12)
            # Only display an already redacted composite. No original or
            # unadopted candidate ever enters the filmstrip.
            if not private and avail>=175 and i<len(w.images):
                im=w.images[i]
                key=(im.cacheKey(),repr(e['marks']),w.current,i)
                if key not in self.previews:
                    if len(self.previews)>=6:self.previews.clear()
                    self.previews[key]=QIcon(QPixmap.fromImage(flattened(im,e['marks']).scaled(88,62,Qt.KeepAspectRatio,Qt.SmoothTransformation)))
                b.setIcon(self.previews[key])
                thumb=QSize(30,21) if self.height()<55 else QSize(44,31)
                b.setIconSize(thumb)
                avail-=thumb.width()+7
            else:b.setIcon(QIcon())
            def fit(text):return b.fontMetrics().elidedText(text,Qt.ElideRight,avail).replace('&','&&')
            if self.height()<55:
                description=label+'   '+what
                if b.fontMetrics().horizontalAdvance(description)>avail:
                    description=code(e,i)+'   '+what
                b.setText(fit(description))
            else:b.setText(fit(label)+'\n'+fit(what))
            b.setToolTip(label+'   '+what+'\n'+e['time'])
            b.setAccessibleName(label+'  '+what)

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.render()
