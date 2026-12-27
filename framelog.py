from theme14 import skin, colour
from workbench15 import WorkspaceModes, PaneHandle, EvidenceSelector, BUSINESS, EXTRA_KEYS, queue_tip
import sys,os,tempfile
from canvas import Board
from evidence12 import closing_images
from widgets import EvidenceMetrics, ZoomControl, CaseDelegate, Filmstrip, ui_font, status_icon
from icons import icon
from panels import DecisionPanel
from engine import *
from copy import deepcopy
from io import BytesIO
from provenance import code, scenario, usable
from i18n import tr, zh, language, localize, init_language, set_language, bind_language
from workspace import confirmed, approve_owner, Store,evidence,now,validate_state,can_verify,fact_digest,FACTS,subset,invalidate
from panels import ProjectLabel,Decision,Retest,Review,Delivery,translated,Choice,choice,warning,write_file
from publication import summary
from outcomes import resolve, propose, apply as apply_outcome
from timeline6 import DeviceInfo, Timeline, orientation, layout_name
from capture import CaptureDialog
from history16 import HistoryIndex
if not getattr(sys,'frozen',False):
    # Old source-level report API remains isolated from interactive delivery.
    from reports import items, deliver


def row(owner=None,gap=8,margins=0,vertical=False):
    layout=(QVBoxLayout if vertical else QHBoxLayout)(owner)
    layout.setContentsMargins(*((margins,)*4 if isinstance(margins,int) else margins))
    layout.setSpacing(gap)
    return layout

def col(owner=None,gap=8,margins=0):return row(owner,gap,margins,True)
def frame(name):
    f=QFrame();f.setObjectName(name)
    return f
def label(txt,name=''):
    w=QLabel(txt);w.setObjectName(name);w.setTextFormat(Qt.PlainText)
    return w
def button(name,click,style='',tip=''):
    b=QPushButton(name);b.setObjectName(style)
    b.clicked.connect(lambda checked=False:click())
    b.setCursor(Qt.PointingHandCursor);b.setToolTip(tip or name)
    return b
def hr():
    line=frame('hr');line.setFixedHeight(1);return line

def logo():
    return icon('logo','#2857db',96).pixmap(96,96)


class CategoryEdit(QLineEdit):
    fresh_click=False

    def focusInEvent(self,event):
        super().focusInEvent(event)
        self.fresh_click=(event.reason()==Qt.MouseFocusReason and self.text() in ('功能','Functional'))

    def mousePressEvent(self,event):
        super().mousePressEvent(event)
        if self.fresh_click and event.button()==Qt.LeftButton:self.selectAll()
        self.fresh_click=False


class ProjectEdit(QLineEdit):
    composing=False
    def inputMethodEvent(self,event):
        self.composing=bool(event.preeditString())
        super().inputMethodEvent(event)


class ThresholdEdit(QSpinBox):
    def paintEvent(self,event):
        super().paintEvent(event)
        opt=QStyleOptionSpinBox()
        self.initStyleOption(opt)
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for key,delta in [(QStyle.SC_SpinBoxUp,-1),(QStyle.SC_SpinBoxDown,1)]:
            rect=self.style().subControlRect(QStyle.CC_SpinBox,opt,key,self)
            if rect.width()<8 or rect.height()<6:continue
            active=bool(opt.activeSubControls & key)
            p.fillRect(rect,QColor(colour(self,'#e9efff' if active else '#f5f7fb')))
            x,y=rect.center().x(),rect.center().y()
            edge=self.value()==(self.minimum() if delta>0 else self.maximum())
            p.setPen(QPen(QColor(colour(self,'#929aaa' if edge else '#303d53')),1.5,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.drawPolyline(QPolygon([QPoint(x-3,y-delta),QPoint(x,y+delta*2),QPoint(x+3,y-delta)]))
        p.end()


class Detail(QWidget):
    def __init__(self,zoom):
        super().__init__()
        self.zoom=zoom
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(98)
        self.img=QImage()
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.zoom()
            return
        super().mouseReleaseEvent(e)
    def paintEvent(self,e):
        p=QPainter(self)
        if not self.img.isNull():
            sz=self.img.size().scaled(self.size()-QSize(6,6),Qt.KeepAspectRatio)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(QRect((self.width()-sz.width())//2,(self.height()-sz.height())//2,sz.width(),sz.height()),self.img)
        p.end()

class Studio(QMainWindow,WorkspaceModes):
    def __init__(self,path,demo=True):
        super().__init__()
        self.path=path
        self.store=Store(path,demo)
        self.history_index=HistoryIndex()
        self.index=1
        self.capture_dialog=None
        self.selecting=False
        self.assessment=None
        self.busy=True
        self.dirty=self.image_dirty=False
        self.hooks=[]
        self.redraw=QTimer(self)
        self.redraw.setSingleShot(True)
        self.redraw.timeout.connect(self.refresh)
        self.delay=QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.setInterval(500)
        self.delay.timeout.connect(self.persist)
        self.setWindowIcon(QIcon(logo()))
        self.setMinimumSize(910,520)
        self.resize(1440,900)
        from theme14 import Appearance
        self.appearance=Appearance(self,Path(path).parent)
        self.last_retest_build={}
        self.project_categories={}
        self.pending_delivery=None
        self.setup_layout()
        self.base=frame('base')
        self.setCentralWidget(self.base)
        layout=col(self.base,0)
        layout.addWidget(self.topbar())
        body=row(gap=0)
        layout.addLayout(body,1)
        body.addWidget(self.build_side())
        self.left_grip=PaneHandle(self,'left')
        body.addWidget(self.left_grip)
        main=col(gap=0)
        body.addLayout(main,1)
        self.fields={}
        main.addWidget(self.header())
        self.outside=ProjectLabel()
        self.outside.setObjectName('alert')
        main.addWidget(self.outside)
        self.outside.hide()
        region=row(gap=0)
        main.addLayout(region,1)
        self.form=QStackedWidget()
        self.form.addWidget(self.build_form())
        region.addWidget(self.build_board(),1)
        self.right_grip=PaneHandle(self,'right')
        region.addWidget(self.right_grip)
        region.addWidget(self.form)
        self.hot=[]
        import workflow15
        workflow15.setup(self)
        self.fields['title'].textChanged.connect(self.fit_title)
        self.fields['severity'].activated.connect(self.severity_focus)
        for seq,func in [('Ctrl+Alt+S',lambda:self.set_workspace_mode('standard')),
                         ('Ctrl+Alt+D',lambda:self.set_workspace_mode('compare')),
                         ('Ctrl+Alt+E',lambda:self.set_workspace_mode('entry')),
                         ('Ctrl+Alt+I',self.edit_business),('Ctrl+Alt+C',self.copy_md),
                         ('Ctrl+Alt+F',self.toggle_focus),('Ctrl+Shift+C',lambda:self.copy_md(True)),('Alt+P',self.pick_project),('Alt+End',self.open_proof),('Alt+Home',lambda:self.jump(0)),
                         ('Ctrl+Shift+T',self.round_details),('Ctrl+Shift+N',self.new_related),('Ctrl+Alt+N',lambda:self.new_related(True)),
                         ('Ctrl+Alt+V',self.related_paste),('Ctrl+Alt+O',self.related_import),
                         ('Alt+Right',lambda:self.cycle_image(1)),('Alt+Left',lambda:self.cycle_image(-1)),
                         ('Ctrl+Return',self.record_assessment),('Ctrl+Enter',self.record_assessment),('Ctrl+Shift+M',self.apply_initial_marks),('Ctrl+F',self.find),('Ctrl+Shift+R',self.retest),('Ctrl+Shift+G',self.capture),('Ctrl+Shift+A',self.android),
                         ('Ctrl+N',self.new),('Ctrl+S',self.save),('Ctrl+O',self.browse),
                         ('Ctrl+E',lambda:self.export(False)),('Ctrl+Shift+V',self.paste),
                         ('Ctrl+Shift+B',self.toggle_details),('Ctrl+B',self.toggle_side),('Ctrl+J',self.edit_assessment),('Ctrl+,',self.settings)]:
            k=QShortcut(QKeySequence(seq),self)
            k.activated.connect(func)
            self.hot.append(k)
        for index in range(5):
            cmd=QShortcut(QKeySequence('Alt+'+str(index+1)),self)
            cmd.activated.connect(lambda i=index:self.use_category(i))
            cmd.setAutoRepeat(False)
            self.hot.append(cmd)
        for index,value in enumerate(LEVEL):
            cmd=QShortcut(QKeySequence('Ctrl+Alt+'+str(index+1)),self)
            cmd.activated.connect(lambda key=value:self.quick_severity(key))
            cmd.setAutoRepeat(False)
            self.hot.append(cmd)
        self.show_case(self.store.list()[0][0])
        bind_language(self,self.retranslate)
        self.retranslate()
        self.restore_layout()
        if self.store.backup:
            if self.store.backup.name.startswith('before-rc8-'):
                self.feedback(tr('Retest status corrected. Review missing checks on the target build. Backup',
                                 '已修正复测结论，请打开时间线查看目标版本缺少的验证。备份')+'   '+self.store.backup.name)
            elif self.store.backup.name.startswith('before-rc7-'):
                self.feedback(tr('Retest status or target corrected. Review initial coverage in the timeline. Backup',
                                 '已修正旧库复测状态或目标。请打开时间线核对初测覆盖。备份')+'   '+self.store.backup.name)
            elif self.store.backup.name.startswith('before-rc6-'):
                self.feedback(tr('Earlier retests need review. Open the timeline. Backup','旧版复测存在冲突，请打开时间线核对。备份')+'   '+self.store.backup.name)
            else:
                self.feedback(tr('Upgraded. Verify each project before export. Backup','已升级，交付前请逐条核对归属。备份')+'   '+self.store.backup.name)
        self.setTabOrder(self.fields['project'],self.fields['version'])
        self.setTabOrder(self.fields['version'],self.fields['title'])
        self.setTabOrder(self.fields['title'],self.fields['environment'])
        for a,b in zip(('environment','steps','expected','actual','category'),('steps','expected','actual','category','note')):
            self.setTabOrder(self.fields[a],self.fields[b])

        if not self.data.get('project') and not self.images and not self.data.get('title'):
            self.fields['project'].setFocus()

        from welcome16 import attach
        attach(self)

    def ui(self,w,prop,en,cn):
        def render():getattr(w,prop)(tr(en,cn))
        self.hooks.append(render)
        render()
        return w

    def action(self,slot,key,en,cn,kind='ghost',words=True,keys=''):
        b=button('',slot,kind)
        if key:
            c='white' if kind=='primary' else '#2857db' if kind in ('soft','link') else '#303d53'
            b._glyph=key,('ink' if c=='#303d53' else '#2452c9' if c=='#2857db' else '#fafafa'),17
            b.setIcon(icon(key,colour(self,b._glyph[1] if b._glyph[1]!='ink' else '#303d53'),17))
            b.setIconSize(QSize(17,17))
        if words:self.ui(b,'setText',en,cn)
        else:
            b.setFixedWidth(30)
            b.setObjectName('glyph' if kind=='ghost' else kind)
        self.ui(b,'setToolTip',en+keys,cn+keys)
        self.ui(b,'setAccessibleName',en,cn)
        return b

    def toggle_language(self):
        before=self.focusWidget()
        if not set_language('en' if zh() else 'zh'):
            warning(self,tr('Language changed for this session. Could not save the preference.','语言仅在本次会话生效。未能保存设置。'))
        if before and before.isVisible():before.setFocus(Qt.OtherFocusReason)

    def retranslate(self):
        self.setWindowTitle('FrameLog   /   '+tr('Test workspace','测试工作台'))
        self.setFont(ui_font(13))
        for fn in self.hooks:fn()
        from panels import language_toggle
        language_toggle(self.lang_button)
        self.filter.blockSignals(True)
        self.filter.setItemText(0,tr('All statuses','所有状态'))
        for j,k in enumerate(STATUS,1):self.filter.setItemText(j,translated(k))
        self.filter.blockSignals(False)
        for key in ('severity','status'):
            cb=self.fields[key]
            for j in range(cb.count()):cb.setItemText(j,translated(cb.itemData(j)))
        if not self.data.get('category_user') and self.fields['category'].text() in ('功能','Functional'):
            w=self.fields['category']
            with QSignalBlocker(w):w.setText(tr('Functional','功能'))
        self.verification_option()
        self.business_label()
        self.queue_shortcut.setToolTip(queue_tip())
        self.refresh_copy_menu()
        failed=not self.recover.isHidden()
        if not failed:self.indicate()
        self.refresh()
        self.timeline_labels()
        self.fit_shell()
        self.info()
        self.board.update()
        self.history.viewport().update()
        if failed:self.saved.setText(tr('Unsaved','未保存'))
        elif self.dirty:self.saved.setText(tr('Editing…','编辑中…'))

    def resizeEvent(self,e):
        super().resizeEvent(e)
        if hasattr(self,'film'):
            if (self._layout_ready and self.workspace_mode=='standard'
                    and self.view_settings['details']=='auto' and self.has_retest()
                    and e.oldSize().width()>=1150 and self.width()<1150
                    and isinstance(self.focusWidget(),(QLineEdit,QPlainTextEdit))
                    and self.form.isAncestorOf(self.focusWidget()) and not self.focusWidget().isReadOnly()):
                # An active editor takes priority over automatic collapse.
                self._open_form=True
            self.fit_shell()

    def fit_shell(self):
        h=self.height()
        narrow=self.width()<1140
        compact=h<750
        self.set_edges()
        # A signed judgement is more useful than a redundant rail heading.
        # Keep the whole judgement even when the user narrows the inspector.
        compact_header=self.form.width()<305
        self.detail_heading.setText(tr('Details','详情') if self.form.width()<350 else tr('Issue details','问题详情'))
        self.detail_heading.setVisible(not compact_header)
        self.judgement.setAlignment((Qt.AlignLeft if compact_header else Qt.AlignRight)|Qt.AlignVCenter)
        from fast18 import fit_footer
        fit_footer(self)
        self.filter.setItemText(0,tr('All' if self.side.width()<228 else 'All statuses','全部' if self.side.width()<228 else '所有状态'))
        short=self.side.width()<228
        self.next_case.setText(tr('Continue' if short else 'Same project','继续' if short else '同项目继续'))
        self.next_key.show()
        self.next_case.setIcon(QIcon() if short else icon('plus',colour(self,'#2452c9')))
        self.copy_button.setToolTip(tr('Copy full English summary with all evidence references','复制包含所有证据编号的完整英文摘要'))
        self.top.setFixedHeight(46 if h<810 else 52)
        self.logo_text.setVisible(self.width()>=1080)
        self.saved.setMinimumWidth(62 if narrow else 112)
        self.copy_button.setText(tr('Full','完整') if narrow else tr('Full summary','完整摘要'))
        self.ticket_button.setText(tr('Copy short','精简复制') if narrow else tr('Copy ticket','复制工单'))
        self.status_icon.setVisible(not narrow)
        self.retest_button.setText(tr('Retest','复测') if narrow else tr('New retest','发起复测'))
        self.capture_button.setText(tr('Capture','取证'))
        self.ship.setText(tr('Export','导出') if narrow else tr('Export report','导出报告'))
        self.fit_title()
        self.title_bar.setSpacing(2 if narrow else 9)
        self.fields['severity'].setFixedWidth(96 if not zh() else 70)
        self.fields['status'].setFixedWidth((139 if narrow else 146) if not zh() else 110)
        self.detail.setFixedHeight(42 if compact else 61)
        self.detail.setToolTip(tr("Click the detail to enlarge","点击细节图放大查看"))
        self.film.setFixedHeight(43 if h<720 else 50 if h<820 else 65)
        self.film.render()
        self.fields['steps'].setFixedHeight(68 if compact else 75)
        for k in ('actual','expected'):self.fields[k].setFixedHeight(49 if compact else 62)
        self.field_layout.setSpacing(5 if h<820 else 8)
        self.fit_evidence()
        self.compact_timeline.setVisible(self.form.isHidden() and bool(self.data) and self.has_retest())
        self.size_tools()
        self.refresh_target_line()
        if self.proof_indexes:self.proof_caption(self.timeline.currentIndex())

    def fit_title(self):
        w=self.fields['title']
        w.setToolTip('<qt>'+__import__('html').escape(w.toPlainText())+'</qt>' if w.toPlainText() else '')
        long=w.fontMetrics().horizontalAdvance(w.toPlainText())>max(210,w.width()-12)
        high=long and self.height()>=635
        w.setFixedHeight(55 if high else 33 if self.height()<750 else 38)
        self.issue_heading.setFixedHeight(93 if high else 68 if self.height()<820 else 76)
        w.setLineWrapMode(QPlainTextEdit.WidgetWidth if high else QPlainTextEdit.NoWrap)

    def fit_evidence(self):
        if not hasattr(self,'board'):return
        board=self.board
        selected=bool(board.mode<2 and not board.base().isNull()
                      and any(k[0]=='box' for k in board.marks))
        large=(self.height()>=820 and self.workspace_mode not in ('focus','entry'))
        self.detailPanel.setVisible(selected and large)
        self.focus_mark.setVisible(selected)
        self.focus_mark.setText(tr('Enlarge','放大细节') if self.width()>1120 else '')
        # Retain the evidence selector and privacy status when making space
        # for portrait reading or side-by-side work.
        self.film.setVisible(bool(self.images) and not (
            self.workspace_mode in ('focus','entry') or
            len(self.images)==1 and self.height()<820))

    def size_tools(self):
        wide=self.width()-(0 if self.form.isHidden() else self.form.width())-(self.side.width() if not self.side.isHidden() else 0)
        # Splitter geometry settles after the top-level resize event.
        if self.board.isVisible():wide=min(wide,self.board.width())
        for name,en,cn in [('box','Mark','标注'),('mask','Redact','遮挡'),('ignore','Ignore','忽略')]:
            self.tools[name].setText(tr(en,cn) if wide>=690 else '')
        self.openbtn.setText(tr('Import','导入') if wide>580 or not self.images else '')
        self.pastebtn.setText(tr('Paste','粘贴') if not self.images else '')
        can_zoom=self.board.mode!=4 and not self.board.base().isNull()
        self.zoom.setVisible(can_zoom)
        for button in (self.pastebtn,self.openbtn):
            button.setVisible(not self.assessment and self.board.mode<2 and button.isEnabled())
        for z in (self.zoom_buttons[0],self.zoom_buttons[-1]):z.setVisible(wide>550 and can_zoom)
        portrait=can_zoom and self.board.base().height()>self.board.base().width()
        width_label=tr('Fit width','适应宽度')
        self.width_button.setText(width_label if wide>=360+self.width_button.fontMetrics().horizontalAdvance(width_label) else '')
        for button in self.quick_zoom:
            button.setVisible(portrait and not self.reapply.isVisible() and not self.adoptbtn.isVisible())
        self.width_button.setChecked(self.board.view=='width')
        self.pixels_button.setChecked(self.board.view=='pixel')
        self.area_button.setChecked(self.board.area_mode)
        self.addref.setText(tr('Add image','新增对照') if wide>565 else '')
        self.tabs[3].setText(tr('Diff','差异') if wide>520 else '')
        self.tabs[4].setText(tr('Side by side','并排') if wide>770 else '')
        self.tabs[2].setText(tr('Slide','滑动') if wide>740 else '')

    def topbar(self):
        self.top=frame('top')
        head=row(self.top,6,(13,0,12,0))
        brand=QLabel()
        brand.setPixmap(icon('logo','#2857db',25).pixmap(25,25))
        head.addWidget(brand)
        self.logo_text=label('FrameLog','brand')
        head.addWidget(self.logo_text)
        head.addSpacing(4)
        self.toggle_button=self.action(self.toggle_side,'panel','Toggle issues','折叠或展开列表',words=False,keys='    Ctrl+B')
        head.addWidget(self.toggle_button)
        self.topTitle=ProjectLabel()
        self.topTitle.setObjectName('projectName')
        self.topTitle.setCursor(Qt.PointingHandCursor)
        self.topTitle.mousePressEvent=lambda event:self.overview18.click() if event.button()==Qt.LeftButton else None
        head.addWidget(self.topTitle,1)
        self.demo=self.ui(label('','notice'),'setText','Sample','演练样例')
        head.addWidget(self.demo)
        from visual18 import SaveLabel
        self.saved=SaveLabel()
        self.saved.setObjectName('saveState')
        self.saved.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        head.addWidget(self.saved,1)
        self.recover=self.action(self.persist,'retry','Retry','重试','soft',False)
        self.rescue=self.action(self.save_copy,'copy','Save a copy','另存副本','soft',False)
        for w in (self.recover,self.rescue):head.addWidget(w);w.hide()
        self.lang_button=self.action(self.toggle_language,'globe','English','简体中文')
        self.lang_button.setFocusPolicy(Qt.TabFocus)
        head.addWidget(self.lang_button)
        self.settings_button=self.action(self.settings,'settings','Preferences and shortcuts','设置与快捷键',words=False,keys='    Ctrl+,')
        head.addWidget(self.settings_button)
        self.focus_button=self.action(self.toggle_focus,'fit','Focus evidence','专注看图',words=False,keys='    Ctrl+Alt+F')
        self.focus_button.setCheckable(True)
        head.addWidget(self.focus_button)
        self.mode_button=self.action(lambda:None,'','Layout','布局','mode')
        self.mode_button.setMenu(QMenu(self.mode_button))
        self.mode_button.menu().aboutToShow.connect(self.workspace_actions)
        head.addWidget(self.mode_button)
        self.capture_button=self.action(self.capture,'capture','Capture','取证','plain',keys='    Ctrl+Shift+G')
        head.addWidget(self.capture_button)
        self.mobile_button=self.action(self.android,'phone','Android','Android','plain',keys='    Ctrl+Shift+A')
        head.addWidget(self.mobile_button)
        self.ship=self.action(lambda:self.export(True),'export','Export report','导出报告','primary')
        head.addWidget(self.ship)
        return self.top

    def build_side(self):
        self.side=frame('sidebar')
        side=col(self.side,0)
        nav=row(gap=6,margins=(15,12,12,12))
        nav.addWidget(self.ui(label('','title'),'setText','Issues','问题列表'))
        self.count=label('','mono')
        nav.addWidget(self.count)
        nav.addStretch()
        self.new_button=self.action(self.new,'plus','New issue','新建问题','plain',False,'    Ctrl+N')
        nav.addWidget(self.new_button)
        side.addLayout(nav)
        projects=row(margins=(12,0,12,6))
        self.project_switch=Choice()
        self.project_switch.setProperty('project19',True)
        self.project_switch.view().setTextElideMode(Qt.ElideMiddle)
        self.project_switch.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.project_switch.setMaxVisibleItems(14)
        self.ui(self.project_switch,'setAccessibleName','Switch project','切换项目')
        self.project_switch.currentIndexChanged.connect(self.switch_project)
        projects.addWidget(self.project_switch)
        from projects18 import overview
        self.overview18=self.action(lambda:overview(self),'folder','Project overview','项目概览',words=False)
        nav.insertWidget(nav.count()-1,self.overview18)
        from customer_ui19 import create
        self.create19=self.action(lambda:create(self),'plus','Create project','新建项目','link',False)
        self.create19.setAccessibleName(tr('Create project','新建项目'))
        projects.addWidget(self.create19)
        side.addLayout(projects)
        search=row(margins=(12,0,12,0))
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.ui(self.search,'setPlaceholderText','Find issue   Ctrl+F','查找问题   Ctrl+F')
        self.ui(self.search,'setToolTip','Search ID, project, versions, title, conditions or outcome. Enter opens the first result.','搜索编号、项目、版本、标题、条件或结果。按 Enter 打开首项。')
        self.search.addAction(icon('search','#687188'),QLineEdit.LeadingPosition)
        self.search.textChanged.connect(self.refresh)
        self.search.returnPressed.connect(self.open_first)
        search.addWidget(self.search)
        side.addLayout(search)
        self.pinned=self.level=''
        self.unassigned_only=False
        opts=row(gap=2,margins=(9,6,10,6))
        self.filter=choice(['All']+STATUS)
        self.filter.setObjectName('flat')
        self.filter.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.filter.currentIndexChanged.connect(self.refresh)
        opts.addWidget(self.filter,1)
        self.refine=self.action(self.refine_list,'filter','Filter','筛选')
        opts.addWidget(self.refine)
        side.addLayout(opts)
        self.history=QListWidget()
        self.history.setResizeMode(QListView.Adjust)
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history.setItemDelegate(CaseDelegate(self.history))
        self.history.setUniformItemSizes(True)
        self.history.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.history.setObjectName('records')
        self.history.setMouseTracking(True)
        self.history.currentItemChanged.connect(self.choose)
        side.addWidget(self.history,1)
        self.empty_filter=self.action(self.clear_filters,'back','Clear filters','清除筛选','link')
        side.addWidget(self.empty_filter)
        side.addWidget(hr())
        foot=row(gap=2,margins=(8,6,8,1))
        self.next_case=self.action(self.new_related,'plus','Same project','同项目继续','link',keys='    Ctrl+Shift+N')
        self.more=self.action(self.related_menu,'down','New issue options','连续新建选项',words=False)
        foot.addWidget(self.next_case,1)
        self.next_key=label('Ctrl+Shift+N','shortcut')
        self.next_key.setAttribute(Qt.WA_TransparentForMouseEvents)
        foot.addWidget(self.next_key)
        foot.addWidget(self.more)
        side.addLayout(foot)
        self.queue_shortcut=self.action(lambda:self.queue_images(),'import','Queue images','逐图新建','soft',keys='   Ctrl+Shift+O')
        side.addWidget(self.queue_shortcut)
        self.queue_shortcut.hide()
        self.setup_project_actions(side)
        self.blank=self.action(self.new,'addfile','New issue     Ctrl+N','新建问题     Ctrl+N')
        side.addWidget(self.blank)
        side.addSpacing(6)
        return self.side

    def header(self):
        self.issue_heading=frame('issue')
        title=col(self.issue_heading,0,(13,2,13,2))
        self.title_bar=line=row(gap=6)
        self.code=label('','mono')
        line.addWidget(self.code)
        self.status_icon=QLabel()
        line.addWidget(self.status_icon)
        for k,keys,en,cn in [('status',STATUS,'Status','处理状态'),('severity',LEVEL,'Severity','严重程度')]:
            w=choice(keys)
            w.setObjectName('flat')
            w.currentIndexChanged.connect(self.touch)
            self.ui(w,'setToolTip',en,cn)
            self.ui(w,'setAccessibleName',en,cn)
            self.fields[k]=w
            line.addWidget(w)
        self.proof_indexes=()
        self.proof_button=self.action(self.open_proof,'eye','View final evidence','查看结案依据','link')
        self.proof_button.hide()
        line.addStretch()
        title.addLayout(line)
        w=self.fields['title']=QPlainTextEdit()
        w.setObjectName('issueTitle')
        w.setTabChangesFocus(True)
        w.setLineWrapMode(QPlainTextEdit.NoWrap)
        w.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.ui(w,'setPlaceholderText','Describe the issue','填写问题标题')
        self.ui(w,'setAccessibleName','Issue title','问题标题')
        w.textChanged.connect(self.touch)
        subject=row(gap=6)
        subject.addWidget(w,1)
        subject.addWidget(self.proof_button)
        title.addLayout(subject)
        self.ticket_button=self.action(lambda:self.copy_md(True),'copy','Copy short ticket','复制精简英文工单','shortTicket',keys='    Ctrl+Shift+C')
        self.copy_button=self.action(self.copy_md,'','Copy full summary','复制完整英文摘要','fullSummary',keys='    Ctrl+Alt+C')
        self.copy_more=self.action(lambda:None,'','Copy options','复制选项','copyOptions',False)
        self.copy_more.setFixedWidth(27)
        self.copy_menu=QMenu(self.copy_more)
        self.copy_more.setMenu(self.copy_menu)
        group=row(gap=0)
        for b in (self.ticket_button,self.copy_button,self.copy_more):group.addWidget(b)
        self.ui(self.copy_button,'setToolTip',
                'Copy a checked English summary for a client ticket. No images.',
                '复制已检查的英文摘要，用于客户工单。不包含图片。')
        self.retest_button=self.action(self.retest,'retry','New retest','发起复测','soft',keys='    Ctrl+Shift+R')
        self.manage=self.action(self.issue_menu,'more','Issue actions','问题操作',words=False)
        self.pdf_button=self.action(lambda:self.export(False),'export','Export PDF','导出 PDF')
        self.pdf_button.setParent(self.issue_heading)
        self.pdf_button.hide()
        self.detail_toggle=self.action(self.toggle_details,'rightpanel','Toggle issue details','折叠或展开问题详情',words=False,keys='    Ctrl+Shift+B')
        self.detail_toggle.setCheckable(True)
        self.compact_timeline=self.action(self.round_details,'clock','Retest timeline','复测时间线',words=False,keys='    Ctrl+Shift+T')
        self.compact_timeline.hide()
        line.addWidget(self.compact_timeline)
        line.addLayout(group)
        for b in (self.retest_button,self.manage,self.detail_toggle):line.addWidget(b)
        return self.issue_heading

    def issue_menu(self):
        menu=QMenu(self)
        menu.addAction(tr('Export PDF','导出 PDF')+'    Ctrl+E',lambda:self.export(False))
        menu.addAction(tr('Business impact and actions','业务影响与建议')+'\tCtrl+Alt+I',self.edit_business)
        menu.addAction(tr('Supporting evidence…','补充证据…'),self.supporting19)
        menu.addAction(tr('Review project images','连续复核项目图片')+'\tCtrl+Alt+R',lambda:self.review_project())
        menu.addAction(tr('Assessment window','打开判断窗口'),self.decide)
        menu.addAction(tr('View assessment history','查看判断历史'),self.decision_history)
        menu.addAction(tr('Retest timeline','复测时间线')+'    Ctrl+Shift+T',self.round_details).setEnabled(self.has_retest())
        menu.addSeparator()
        menu.addAction(tr('New issue from image','同项目新建并导入')+'    Ctrl+Alt+O',self.related_import).setEnabled(confirmed(self.data))
        menu.setToolTipsVisible(True)
        queue=menu.addAction(tr('Queue images in this project','同项目逐图新建')+'\tCtrl+Shift+O',lambda:self.queue_images())
        queue.setEnabled(confirmed(self.data))
        queue.setToolTip(queue_tip())
        clear=menu.addAction(tr('Clear image queue','清空待导入图片'),lambda:self.clear_image_queue())
        clear.setEnabled(bool(self.import_queue))
        clear.setToolTip(tr('Leave saved images and files unchanged.','不删除文件，已保存的图片不受影响。'))
        menu.addAction(tr('Move to project…','迁移项目…'),self.move_project).setEnabled(bool(self.data.get('owner_project')))
        menu.addSeparator()
        menu.addAction(tr('Delete issue…','移除问题…'),self.remove)
        menu.exec(self.manage.mapToGlobal(QPoint(0,self.manage.height())))
        menu.deleteLater()

    def clear_filters(self):
        self.pinned=self.level=''
        self.unassigned_only=False
        self.filter.setCurrentIndex(0)
        self.search.clear()
        self.refresh()


    def build_board(self):
        f=frame('surface')
        outer=col(f,0)
        self.board=Board()
        self.board.edited.connect(self.mark_changed)
        self.board.importFile.connect(self.import_image)
        self.board.updateInfo.connect(self.info)
        self.board.viewChanged.connect(self.size_tools)
        tools=row(gap=2,margins=(8,5,8,5))
        outer.addLayout(tools)
        self.tools={}
        self.tool_actions=[]
        for k,hot,en,cn in [('box','B','Numbered mark','编号框选'),('mask','M','Redact on this image','实色遮挡本图'),('ignore','I','Ignore in diff only','忽略差异，画面仍可见'),('pan','H','Pan','平移')]:
            b=self.action(lambda k=k:self.tool(k),k,en,cn,words=False,keys='    '+hot)
            if k!='pan':
                b.setMaximumWidth(180)
                b.setObjectName('ghost')
            if k=='mask':self.ui(b,'setToolTip','Redact private information   M  /  Shift + drag','遮挡隐私    M  /  Shift + 拖动')
            self.tools[k]=b
            b.setCheckable(True)
            tools.addWidget(b)
            short=QShortcut(QKeySequence(hot),self.board,context=Qt.WidgetShortcut)
            short.activated.connect(lambda k=k:self.tool(k))
            self.tool_actions.append(short)
        self.undo=self.action(self.board.undo,'undo','Undo','撤销',words=False,keys='    Ctrl+Z')
        self.redo=self.action(lambda:self.board.undo(True),'redo','Redo','重做',words=False,keys='    Ctrl+Y')
        self.clearbtn=self.action(self.clear_marks,'trash','Clear marks and redactions','清空标记和遮挡',words=False)
        self.limitlab=self.ui(label('','muted'),'setText','Threshold','差异阈值')
        self.limit=ThresholdEdit()
        self.limit.setRange(0,255)
        self.limit.setFixedWidth(64)
        self.ui(self.limit,'setToolTip','Count changes exceeding this value in any RGB channel','任一 RGB 通道的变化超过此数值才计入差异')
        self.limit.valueChanged.connect(self.threshold)
        self.nextzone=self.action(self.board.next_change,'search','Find changes','定位差异')
        for b in (self.undo,self.redo,self.clearbtn,self.limitlab,self.limit,self.nextzone):tools.addWidget(b)
        tools.addStretch()
        self.zoom=ZoomControl(self.board)
        self.zoom_buttons=[self.action(lambda:self.board.scale(.8),'minus','Zoom out','缩小',words=False),self.zoom,
                           self.action(lambda:self.board.scale(1.25),'plus','Zoom in','放大',words=False)]
        for b in self.zoom_buttons:tools.addWidget(b)
        self.pastebtn=self.action(self.paste,'paste','Paste','粘贴',keys='    Ctrl+Shift+V')
        self.openbtn=self.action(self.browse,'import','Import','导入','plain',keys='    Ctrl+O')
        tools.addWidget(self.pastebtn)
        tools.addWidget(self.openbtn)
        for action,original in zip(self.board.start_actions,(self.openbtn,self.pastebtn,self.capture_button)):
            action.clicked.connect(original.click)
        self.selection=frame('selection')
        tabs=row(self.selection,2,(9,2,9,3))
        outer.addWidget(self.selection)
        self.view_label=label('','detail')
        tabs.addWidget(self.view_label)
        self.timeline=EvidenceSelector(self)
        self.timeline.setObjectName('flat')
        self.timeline.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.timeline.currentIndexChanged.connect(self.jump)
        tabs.addWidget(self.timeline,1)
        self.tabs=[]
        for j,(key,en,cn) in enumerate([('pin','Initial image','初测证据'),('eye','Selected evidence','所选证据'),('compare','Slide','滑动'),('diff','Diff','差异'),('side','Side by side','并排')]):
            b=self.action(lambda j=j:self.switch(j),key,en,cn,words=j>=2)
            b.setCheckable(True)
            if j<2:b.setFixedWidth(38)
            else:b.setMinimumWidth(38)
            tabs.addWidget(b)
            self.tabs.append(b)
        outer.addWidget(self.board,1)
        meta=row(gap=4,margins=(14,0,10,0))
        outer.addLayout(meta)
        self.target_line=ProjectLabel()
        self.target_line.setObjectName('targetLine')
        self.res=EvidenceMetrics()
        self.res.setObjectName('muted')
        self.res.setMinimumHeight(28)
        self.res.setMinimumWidth(max(126,self.res.fontMetrics().horizontalAdvance('1440×3120 Masks 0')+4))
        meta.addWidget(self.res,2)
        meta.addWidget(self.target_line,3)
        self.target_line.hide()
        self.width_button=self.action(self.board.fit_width,'width','Fit width','适应宽度','link',keys='    W')
        self.pixels_button=self.action(self.board.actual_pixels,'','1:1','1:1','link',keys='    1')
        self.area_button=self.action(self.board.choose_area,'magnify','Zoom to selection','框选放大',words=False,keys='    Z')
        self.quick_zoom=(self.width_button,self.pixels_button,self.area_button)
        for b in self.quick_zoom:
            b.setCheckable(True)
            meta.addWidget(b)
        self.reapply=self.action(self.apply_initial_marks,'copy','Reuse initial marks','套用初测标记','soft',keys='    Ctrl+Shift+M')
        meta.addWidget(self.reapply)
        from fast18 import compare_marks
        self.compare_areas=self.action(lambda: compare_marks(self),'','Apply + diff','套用并比较','link',keys='    Ctrl+Shift+D')
        meta.addWidget(self.compare_areas)
        self.mask_selected=self.action(self.edit_selected_image,'mask','Redact this image','遮挡本图','soft')
        meta.addWidget(self.mask_selected)
        self.adoptbtn=self.action(self.adopt,'check','Use in report','采用为对照','soft')
        self.dropbtn=self.action(self.drop_image,'archive','Archive image','归档图片',words=False)
        meta.addWidget(self.adoptbtn)
        meta.addWidget(self.dropbtn)
        self.detailPanel=frame('lens')
        lens=row(self.detailPanel,5,(15,0,15,0))
        self.detailTitle=label('','detail')
        self.detail=Detail(self.board.zoom_mark)
        lens.addWidget(self.detailTitle)
        lens.addWidget(self.detail,1)
        self.focus_mark=self.action(self.board.zoom_mark,'magnify','Enlarge detail','放大细节','link')
        meta.addWidget(self.focus_mark)
        outer.addWidget(self.detailPanel)
        outer.addWidget(hr())
        self.film=Filmstrip(self)
        outer.addWidget(self.film)
        end=row(gap=4,margins=(9,2,10,5))
        self.archive=self.action(self.archives,'archive','Archived images','查看归档',words=False)
        self.addref=self.action(self.add_control,'plus','Add comparison image','新增对照')
        self.inspect=self.action(self.review,'review','Review images','逐图复核','soft')
        self.statusText=ProjectLabel()
        self.statusText.setObjectName('muted')
        end.addWidget(self.statusText,1)
        self.send_note18=self.action(self.copy_delivery_message,'copy','Delivery message','交付消息','link')
        self.send_note18.hide()
        end.addWidget(self.send_note18)
        self.support19=self.action(self.supporting19,'folder','Supporting evidence','补充证据','link',False)
        for b in (self.archive,self.support19,self.addref,self.inspect):end.addWidget(b)
        outer.addLayout(end)
        return f

    def build_form(self):
        f=frame('details')
        outer=col(f,0,(1,0,0,0))
        head=row(gap=6,margins=(15,9,10,7))
        self.detail_heading=self.ui(label('','title'),'setText','Issue details','问题详情')
        head.addWidget(self.detail_heading)
        self.judgement=ProjectLabel()
        self.judgement.setObjectName('small')
        self.judgement.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        head.addWidget(self.judgement,1)
        from english18 import choose as phrases
        self.phrases=self.action(lambda:phrases(self,{k:self.fields[k] for k in ('title','steps','expected','actual','note')}),'','English phrases','英文句式','link')
        head.addWidget(self.phrases)
        head.addWidget(self.action(self.decision_history,'clock','Assessment history','判断历史',words=False))
        outer.addLayout(head)
        self.round_summary=frame('round')
        summary=col(self.round_summary,4,(14,7,12,7))
        self.round_heading=ProjectLabel()
        self.round_heading.setObjectName('detail')
        from panels import ReviewLabel
        self.round_description=ReviewLabel()
        summary.addWidget(self.round_heading)
        summary.addWidget(self.round_description)
        self.round_button=self.action(self.round_details,'clock','Retest timeline','复测时间线','link',keys='    Ctrl+Shift+T')
        summary.addWidget(self.round_button,0,Qt.AlignLeft)
        outer.addWidget(self.round_summary)
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        sub=QWidget()
        sub.setObjectName('fields')
        self.scroll.setWidget(sub)
        form=self.field_layout=col(sub,9,(15,1,15,12))
        self.move_button=self.action(self.move_project,'folder','Move issue…','迁移记录…',words=False)
        self.reuse=self.action(self.environment,'retry','Reuse','复用','link')
        self.confirm_project=self.action(self.save,'check','Confirm project    Ctrl+S','确认归属    Ctrl+S','soft')
        def field(k,en,cn,example='',hint='',multi=False,extra=None):
            part=col(gap=3)
            title=row(gap=0)
            if k!='note':
                title.addWidget(self.ui(label('','detail'),'setText',en,cn),1)
            if extra:title.addWidget(extra)
            part.addLayout(title)
            w=QPlainTextEdit() if multi else ProjectEdit() if k=='project' else CategoryEdit() if k=='category' else QLineEdit()
            self.ui(w,'setPlaceholderText',example,hint)
            self.ui(w,'setAccessibleName',en,cn)
            if multi:
                w.setFixedHeight(58)
                w.setTabChangesFocus(True)
            w.setMinimumWidth(0)
            w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
            w.textChanged.connect(self.touch)
            self.fields[k]=w
            part.addWidget(w)
            return part
        project=row(gap=7)
        project.addLayout(field('project','Project','项目','Name + Enter','名称 + 回车',extra=self.move_button),3)
        project.addLayout(field('version','Initial build','初测版本','1.0.0','1.0.0'),2)
        form.addLayout(project)
        form.addWidget(self.confirm_project)
        self.fields['project'].returnPressed.connect(self.save)
        self.environment_box=QWidget()
        self.environment_box.setLayout(field('environment','Environment','测试环境','Device, OS, browser','设备、系统、浏览器',extra=self.reuse))
        self.environment_box.layout().setContentsMargins(0,0,0,0)
        form.addWidget(self.environment_box)
        self.device_info=DeviceInfo()
        form.addWidget(self.device_info)
        form.addLayout(field('steps','Steps to reproduce','复现步骤','One step per line','每行一步，报告自动编号',True))
        form.addLayout(field('expected','Expected result','预期结果','What should happen?','规则不明确可留空',True))
        form.addLayout(field('actual','Initial result','初测实际结果','What happened?','记录实际现象',True))
        self.category_pick=self.action(self.choose_category,'down','Recent','最近','link')
        self.category_pick.setFixedHeight(21)
        form.addLayout(field('category','Category','分类','Functional, UI, performance…','功能、界面、性能…',extra=self.category_pick))
        self.fields['category'].textEdited.connect(self.custom_category)
        from flow19 import categories
        categories(self,form)
        from visual18 import NoteDisclosure
        notes=field('note','Additional notes','补充说明','Included in summaries and reports','会出现在英文摘要和客户报告中',True)
        self.notes_toggle=NoteDisclosure(self.fields['note'])
        notes.itemAt(0).layout().addWidget(self.notes_toggle)
        form.addLayout(notes)
        self.business_button=self.action(self.business_position,'edit','Business impact and actions','业务影响与建议','link',keys='   Ctrl+Alt+I')
        self.business_button.setCheckable(True)
        self.business_section=QWidget()
        extras=col(self.business_section,6)
        intro=self.ui(label('','muted'),'setText',
                       'Optional · Included in client reports. Check each statement before exporting.',
                       '选填，会写入客户报告。导出前请核对内容。')
        intro.setWordWrap(True)
        extras.addWidget(intro)
        self.business_menus={}
        for key,en,cn,placeholder,example in BUSINESS:
            recent=self.action(lambda:None,'','Reuse','复用','reuseText')
            menu=QMenu(recent)
            menu.setToolTipsVisible(True)
            self.business_menus[key]=menu
            recent.setMenu(menu)
            menu.aboutToShow.connect(lambda m=menu,k=key:self.prepare_business_menu(m,k))
            extras.addLayout(field(key,en,cn,placeholder,example,True,extra=recent))
            self.fields[key].setFixedHeight(72)
            self.fields[key].textChanged.connect(self.business_label)
        form.addWidget(self.business_section)
        self.business_section.hide()
        self.business_button.toggled.connect(self.business_section.setVisible)
        hint=self.ui(label('','muted'),'setText','Originals stay in this unencrypted workspace. Review text and images before sharing.','原图仅保存在本机，工作区未加密。交付前请检查文字与截图。')
        hint.setWordWrap(True)
        form.addWidget(hint)
        form.addStretch()
        outer.addWidget(hr())
        extra=row(gap=4,margins=(8,0,8,0))
        extra.addWidget(self.business_button,1)
        from workflow15 import begin
        self.by_rule=self.action(lambda: begin(self,True),'','By rule','按需求','link',keys='    Ctrl+1')
        self.ui(self.by_rule,'setToolTip','Record and assess against a requirement.   Ctrl+1','记录问题并选用需求作为判断来源。   Ctrl+1')
        extra.addWidget(self.by_rule)
        outer.addLayout(extra)
        end=row(gap=4,margins=(8,3,8,8))
        self.decide_button=self.action(self.edit_assessment,'edit','Assess issue','填写判断','primary',keys='    Ctrl+J')
        self.record_button=self.action(self.record_assessment,'check','Record && assess','记录并判断','primary',keys='    Ctrl+Enter')
        from fast18 import save_button
        save_button(self,end)
        end.addWidget(self.record_button,1)
        end.addWidget(self.decide_button)
        outer.addLayout(end)
        for b in (self.move_button,self.reuse,self.confirm_project):b.setFocusPolicy(Qt.ClickFocus)
        return f

    def business_position(self):
        if self.business_button.isChecked():
            self.edit_business()

    def open_proof(self):
        if self.assessment or not self.proof_indexes:return
        current=self.timeline.currentIndex()
        choices=self.proof_indexes
        pos=choices.index(current)+1 if current in choices and self.board.mode==1 else 0
        self.jump(choices[pos%len(choices)])

    def evidence_context(self,index,outcome):
        entries=self.data['evidence']
        self.proof_indexes=closing_images(self.data,outcome) if (outcome and
            self.fields['status'].currentData()=='Verified') else ()
        ids=self.proof_indexes
        self.proof_button.setVisible(bool(ids))
        self.view_label.setVisible(bool(outcome))
        if not outcome:return
        viewing=(tr('Comparing','对比') if self.board.mode>1 else
                 tr('Proof','结案依据') if index in ids else tr('Viewing','查看'))
        self.view_label.setText(viewing)
        self.view_label.setAccessibleName(viewing+'  '+self.timeline.currentText())
        if not ids:return
        self.proof_caption(index)
        note=tr('Closing evidence','结案依据')+'   Alt+End\n'+'\n'.join(
            '  ·  '.join(filter(None,(code(entries[j],j),entries[j]['version'],layout_name(entries[j]),
                                      orientation(entries[j])))) for j in ids)
        from html import escape
        self.proof_button.setToolTip('<qt>'+escape(note).replace('\n','<br>')+'</qt>')

    def proof_caption(self,index):
        ids=self.proof_indexes
        more=index in ids and self.board.mode==1 and len(ids)>1
        next_id=ids[(ids.index(index)+1)%len(ids)] if more else ids[0]
        action=tr('Next proof','下一张依据') if more else tr('Closing evidence','结案依据')
        label=code(self.data['evidence'][next_id],next_id)
        self.proof_button.setAccessibleName(action+' '+label)
        if self.width()<1040:action=tr('Next','下一张') if more else tr('Proof','依据')
        self.proof_button.setText(action+'  '+label+('   +'+str(len(ids)-1) if len(ids)>1 and not more else ''))

    def show_round(self,index):
        entries=self.data['evidence']
        entry=entries[index] if index<len(entries) else None
        self.environment_box.setVisible(not entries or not entries[0].get('android'))
        self.device_info.show_entry(entry,index)
        self.round_summary.setVisible(self.has_retest())
        self.compact_timeline.setVisible(self.form.isHidden() and self.has_retest())
        outcome=resolve(self.data) if self.has_retest() else None
        self.evidence_context(index,outcome)
        if not outcome:return
        target=outcome.target or {}
        from chronology10 import warning as time_warning, warnings as time_warnings
        clocks=time_warnings(self.data)
        dispute=outcome.conflict or bool(clocks)
        current=entry if entry and entry['kind']=='retest' else target
        if dispute!=getattr(self,'_dispute',None):
            self._dispute=dispute
            skin(self.round_summary,'QFrame#round {background:#fff6e6;border-top:1px solid #f8dfb7;border-bottom:1px solid #f8dfb7}' if dispute else '')
            skin(self.round_heading,'color:#8e4908' if dispute else 'color:#23436d')
            self.compact_timeline.setIcon(icon('alert','#a84a09') if dispute else icon('clock'))
        from outcomes import gap_text
        tag=tr('Target','目标')
        version=target.get('version') or tr('Not set','尚未指定')
        self.round_heading.setText('   ·   '.join((tag,version,translated(outcome.status))))
        gap=gap_text(self.data,outcome)
        from closure9 import needs_review, review_note
        self.round_description.line_limit=5 if clocks else 3
        if self.dirty and not dispute and not gap and self.fields['status'].currentData()!=outcome.status:
            self.round_heading.setText('   ·   '.join((tag,version,self.fields['status'].currentText())))
            self.round_description.setText(tr('Unsaved changes. Recheck after saving.','有未保存的更改，保存后请重新核对。'))
            self.round_description.setToolTip(self.round_description.text())
        elif clocks:
            # The selected round can be valid while a different one has an
            # unusable timestamp. Keep the issue status separate from this alert.
            from html import escape
            focus=(time_warning(current) if current else '') or clocks.splitlines()[0]
            if any(e.get('android') for e in outcome.active):
                from facts16 import describe
                focus='   /   '.join(filter(None,(describe(self.data,outcome),focus)))
            self.round_description.setText(focus)
            details=[clocks]
            if gap and gap not in clocks:details.append(gap)
            details.extend('  '.join(filter(None,(code(e,entries.index(e)),layout_name(e),orientation(e),translated(e['conclusion']))))
                           for e in outcome.open)
            self.round_description.setToolTip('<qt>'+'<br>'.join(escape(line) for part in details for line in part.splitlines())+'</qt>')
        elif not dispute and not gap and (outcome.held or needs_review(self.data)):
            note=tr('Manual hold · Retest this target or confirm its status.',
                    '已人工保留，请复测当前目标或主动确认进度。') if outcome.held else review_note()
            if any(e.get('android') for e in outcome.active):
                from facts16 import describe
                note='   /   '.join(filter(None,(note,describe(self.data,outcome))))
            self.round_description.setText(note)
            self.round_description.setToolTip(note)
        elif dispute or gap:
            refs=['  '.join(filter(None,(code(e,entries.index(e)),e['version'],layout_name(e),orientation(e),translated(e['conclusion'])))) for e in outcome.open]
            if gap:refs.append(gap)
            visible=refs[:1]
            if len(outcome.open)>1:
                visible.append('+'+str(len(outcome.open)-1))
            if gap and outcome.open:visible.append(gap)
            self.round_description.setText('   /   '.join(visible))
            from html import escape
            self.round_description.setToolTip('<qt>'+'<br>'.join(map(escape,refs))+'</qt>')
        elif self.proof_indexes:
            from facts16 import limited as scope_limited
            limited=tr('Limited scope','仅限指定范围') if scope_limited(outcome) else ''
            refs=['  '.join(filter(None,(code(entries[j],j),layout_name(entries[j]),orientation(entries[j]) if entries[j].get('android') else ''))) for j in self.proof_indexes]
            self.round_description.setText('  ·  '.join(filter(None,(limited,tr('Proof','依据'),'   /   '.join(refs)))))
            self.round_description.setToolTip(self.proof_button.toolTip())
        elif current:
            from facts16 import limited as scope_limited
            limited=tr('Limited scope','仅限指定范围') if scope_limited(outcome) else ''
            text='  ·  '.join(filter(None,[limited,code(current,entries.index(current)),layout_name(current),orientation(current),translated(current['conclusion'])]))
            self.round_description.setText(text)
            from html import escape
            self.round_description.setToolTip('<qt>'+escape(text)+'<br>'+escape(current['result'])+'</qt>')
        else:self.round_description.setText('')
        from facts16 import describe
        detail=describe(self.data,outcome)
        if detail and not clocks and not outcome.held and not needs_review(self.data):
            prior=self.round_description.text()
            if any(e.get('android') for e in outcome.active):
                from facts16 import limited as limited_scope
                qualifier=tr('Limited scope','限定范围') if limited_scope(outcome) else ''
                self.round_description.setText('   /   '.join(filter(None,(qualifier,detail,gap if gap not in detail else ''))))
                self.round_description.setToolTip(self.round_description.text())
            elif not dispute and not gap:
                self.round_description.setText(detail+'  /  '+prior)
            elif detail not in prior:
                self.round_description.setText(detail+'  /  '+prior)
            else:
                self.round_description.setText(prior[prior.index(detail):] if prior.endswith(detail) else prior)
        self.round_button.setText(tr('Check time','核对时间') if clocks else
                                  tr('Review scope','核对目标与范围') if gap and layout_name(self.data) else
                                  tr('Review conflict','核对冲突') if dispute else tr('Retest timeline','复测时间线'))

    def refresh_target_line(self):
        label=self.target_line
        show=(self.form.isHidden() and self.has_retest() and self.board.mode<2
              and self.workspace_mode in ('standard','focus')
              and not self.can_reuse_marks() and not self.adoptbtn.isVisible()
              and not (self.board.base().height()>self.board.base().width()))
        label.setVisible(show)
        if show:
            label.setText(self.round_description.value)
            label.setToolTip(self.round_description.toolTip())

    def round_details(self):
        if self.assessment or not self.persist() or not self.has_retest():return
        index=self.index if self.board.mode else 0
        dlg=Timeline(self,self.data,index)
        try:
            if not dlg.exec():return
            if dlg.change:
                if dlg.change.get('auto'):
                    from outcomes import revert_scope
                    updated=revert_scope(self.data,dlg.change['reason'],dlg.change['reviewer'])
                else:
                    updated=propose(self.data,**dlg.change)
                self.store.save(self.current,updated)
                self.show_case(self.current)
                self.jump(index)
                self.feedback(tr('Scope signed and saved.','目标范围已署名保存。'))
            elif dlg.jump_index is not None:self.jump(dlg.jump_index)
        except Exception as ex:warning(self,ex)
        finally:dlg.deleteLater()

    def feedback(self,msg):
        self.statusText.setText(msg)
        self.statusText.setToolTip(msg)

    def request_owner(self):
        if self.form.isHidden() and not self.assessment:self.toggle_details()
        self.business_button.setChecked(False)
        self.fields['project'].setFocus()
        self.scroll.ensureWidgetVisible(self.fields['project'])
        self.feedback(tr('Confirm the full project name with Enter or Ctrl+S.','请填写完整项目名并用 Enter 或 Ctrl+S 确认归属。'))
        return False

    def owner_ready(self):
        if not confirmed(self.data):return self.request_owner()
        try:
            row=self.store.current(self.current)
            if confirmed(row) and all(self.data.get(k)==row.get(k) for k in ('project','revision','receipt')):return True
            warning(self,tr('This issue has changed. Reopen it to check its project.','记录已更新，请重新打开并核对所属项目。'))
        except Exception as e:warning(self,e)
        return False



    def settings(self):
        modal=QDialog(self)
        modal.setMinimumWidth(445)
        content=col(modal,6,18)
        row1=row()
        title=label('','title')
        choicebox=Choice()
        choicebox.setMinimumWidth(162)
        choicebox.addItems(['English','简体中文'])
        choicebox.setCurrentIndex(int(zh()))
        choicebox.activated.connect(lambda n:self.toggle_language() if n!=int(zh()) else None)
        row1.addWidget(title,1)
        row1.addWidget(choicebox)
        content.addLayout(row1)
        from theme14 import MODES
        theme_row=row()
        theme_label=label('','title')
        theme_row.addWidget(theme_label,1)
        modes=Choice()
        modes.setObjectName('themePicker')
        modes.setMinimumWidth(162)
        modes.addItems(list(MODES))
        modes.setCurrentIndex(MODES.index(self.appearance.mode))
        theme_row.addWidget(modes)
        content.addLayout(theme_row)
        def change_theme(i):
            if not self.appearance.select(MODES[i]):
                modes.setCurrentIndex(MODES.index(self.appearance.mode))
                warning(modal,tr('Could not save the appearance. Check workspace permissions.','外观未能保存。请检查工作区写入权限。'))
            self.history.viewport().update()
        modes.activated.connect(change_theme)
        note=label('','muted')
        content.addWidget(note)
        content.addWidget(hr())
        keys_scroll=QScrollArea()
        keys_scroll.setWidgetResizable(True)
        body=QWidget()
        listing=col(body,6,(0,3,10,3))
        keys_scroll.setWidget(body)
        keys_scroll.setMinimumHeight(210)
        content.addWidget(keys_scroll,1)
        modal.resize(505,min(655,max(420,self.height()-55)))
        rows=[]
        for en,cn,key in EXTRA_KEYS+[('Save draft and continue','保存草稿并继续','Ctrl+Alt+Enter'),('Apply marks and compare','套用标记并比较','Ctrl+Shift+D'),('Explore sample project','查看示例项目','F1'),('Copy short ticket','复制精简工单','Ctrl+Shift+C'),('Focus evidence','专注看图','Ctrl+Alt+F'),('Redact once','临时遮挡','Shift + drag'),('Ignore difference once','临时忽略差异','Alt + drag'),('Draft · recent category','草稿 · 最近分类','Alt+1 … 5'),('Draft · low to critical','草稿 · 低到严重','Ctrl+Alt+1 … 4'),('Retest layout · compact / wide','复测布局 · 窄屏 / 宽屏','Alt+1 / 2'),('Use recent build','带入最近复测版本','Alt+B'),('Fixed / still failing','修复 / 仍有问题','Alt+F / P'),('New issue','新建问题','Ctrl+N'),('Continue in this project','同项目继续','Ctrl+Shift+N'),('Reuse steps as well','继续并带入步骤','Ctrl+Alt+N'),('New from image / clipboard','新建并导入 / 粘贴','Ctrl+Alt+O / V'),('Save and confirm project','保存并确认项目','Ctrl+S'),('Focus search / toggle list','搜索 / 折叠列表','Ctrl+F / B'),('Switch project','切换项目','Alt+P'),('Initial / closing evidence','初测 / 结案依据','Alt+Home / End'),('Previous / next image','上张 / 下张','Alt+← / →'),('Mark / redact / ignore / pan','标注 / 遮挡 / 忽略 / 平移','B / M / I / H'),('Fit / width / pixels / zoom area','全图 / 适宽 / 原始像素 / 框选放大','0 / W / 1 / Z'),('Toggle issue details','折叠或展开问题详情','Ctrl+Shift+B'),('Assess / record and assess','仅判断 / 记录并判断','Ctrl+J / Ctrl+Enter'),('Reuse initial marks on a retest','复测套用初测标记','Ctrl+Shift+M'),('New retest / capture','发起复测 / 取证','Ctrl+Shift+R / G'),('Android screenshot','Android 截图','Ctrl+Shift+A'),('Retest timeline','复测时间线','Ctrl+Shift+T'),('Export PDF','导出 PDF','Ctrl+E')]:
            line=row()
            left=label('')
            rows.append((left,en,cn))
            line.addWidget(left,1)
            line.addWidget(label(key,'mono'))
            listing.addLayout(line)
        listing.addStretch()
        close=button('',modal.accept,'primary')
        content.addWidget(close,0,Qt.AlignRight)
        def update():
            modal.setWindowTitle(tr('Preferences and shortcuts','设置与快捷键'))
            theme_label.setText(tr('Appearance','外观'))
            for i,text in enumerate([tr('System','跟随系统'),tr('Light','浅色'),tr('Dark','深色')]):modes.setItemText(i,text)
            title.setText(tr('Interface language','界面语言'))
            note.setText(tr('Saved for this workspace. Choose report language at export.','按工作区保存。报告语言在导出时单独选择。'))
            close.setText(tr('Done','完成'))
            for w,en,cn in rows:w.setText(tr(en,cn))
        bind_language(modal,update)
        update()
        modal.exec()
        modal.deleteLater()

    def decision_history(self):
        if not self.persist():return
        dlg=QDialog(self)
        dlg.resize(620,490)
        dlg.setWindowTitle(self.code.text()+'   /   '+tr('Assessment history','判断历史'))
        content=col(dlg,12,15)
        text=QPlainTextEdit()
        text.setReadOnly(True)
        for i,d in enumerate([self.data]+list(reversed(self.data['history']))):
            text.appendPlainText('    ·    '.join(filter(None,(
                tr('Current','当前') if not i else '#'+str(len(self.data['history'])+1-i),
                translated(d.get('decision','')),d.get('reviewer'),d.get('decided_at')))))
            if layout_name(d):text.appendPlainText(tr('Required layout','初测要求布局')+'    '+layout_name(d))
            for field,en,cn in [('project','Project','项目'),('version','Build','版本'),('basis','Basis','依据'),('conditions','Conditions','适用条件'),('expected','Expected','预期'),('actual','Actual','实际'),('reason','Reason','说明')]:
                if d.get(field):text.appendPlainText(tr(en,cn)+'    '+d[field])
            text.appendPlainText('')
        text.moveCursor(QTextCursor.Start)
        content.addWidget(text)
        content.addWidget(button(tr('Done','完成'),dlg.accept,'primary'),0,Qt.AlignRight)
        dlg.exec()
        dlg.deleteLater()

    def record_assessment(self):
        if self.assessment:return
        if self.fields['status'].currentData()=='Draft':
            if not self.persist():return
            self.fields['status'].setCurrentIndex(self.fields['status'].findData('Recorded'))
            if not self.persist():return
        self.edit_assessment()

    def can_reuse_marks(self):
        return (self.board.mode in (1,2,3,4) and 0<self.index<len(self.images) and
                self.data['evidence'][self.index]['kind']=='retest' and not self.board.marks_by_image[1] and
                self.images[0].size()==self.images[self.index].size() and bool(self.data['evidence'][0]['marks']))

    def edit_selected_image(self):
        if self.board.mode<2 or not 0<self.index<len(self.images):return
        self.switch(1)
        self.tool('mask')

    def apply_initial_marks(self):
        if self.board.mode==0:
            from fast18 import copy_regions
            return copy_regions(self)
        if not self.can_reuse_marks():return
        if self.board.mode!=1:self.switch(1)
        if not self.can_reuse_marks():return
        self.board.remember()
        self.board.marks.extend(deepcopy(self.data['evidence'][0]['marks']))
        self.board.change()
        from flow19 import copied
        copied(self,self.images[0])

    def edit_assessment(self):
        if self.assessment or not self.persist():return
        if self.capture_dialog and self.capture_dialog.isVisible():return warning(self,tr("Finish capturing before assessing.","请先结束取证再填写判断。"))
        panel=self.assessment=DecisionPanel(self.form,self.data,refresh=lambda:self.data)
        self.form.addWidget(panel)
        self.form.setCurrentWidget(panel)
        panel.set_next_allowed(confirmed(self.data))
        if self.import_queue and self.reusable_context()==self.import_queue['context']:
            panel.queued=len(self.import_queue['images'])
            panel.buttons()
        panel.committed.connect(self.commit_assessment)
        panel.cancelled.connect(self.exit_assessment)
        self.set_assessing(True)
        panel.source.setFocus()

    def set_assessing(self,on):
        for w in (self.side,self.issue_heading,self.capture_button,self.mobile_button,self.ship,self.rescue,
                  self.addref,self.inspect,self.pastebtn,self.openbtn,self.adoptbtn,self.dropbtn,*self.hot):
            w.setEnabled(not on)
        self.form.setVisible(on or not self.detail_toggle.isChecked())
        for action in self.board.start_actions:action.setEnabled(not on)
        self.board.setAcceptDrops(not on)
        self.fit_shell()
        self.timeline_labels()
        self.info()

    def exit_assessment(self):
        if not self.assessment:return
        self.form.setCurrentIndex(0)
        self.form.removeWidget(self.assessment)
        self.assessment.deleteLater()
        self.assessment=None
        self.set_assessing(False)
        self.decide_button.setFocus()

    def commit_assessment(self,d,advance):
        if not self.assessment:return
        # Stage only the assessment. The canvas owns live mark arrays, including
        # edits made while the panel was open. Publish the change after SQL commits.
        staged=deepcopy(self.data)
        staged['evidence']=self.data['evidence']
        staged['threshold']=self.limit.value()
        if subset(d,FACTS)!=subset(self.data,FACTS):invalidate(staged)
        for k in FACTS+('reason','reviewer','decided_at','reason_user','internal_hint','history'):
            if k in d:staged[k]=deepcopy(d[k])
        if 'layout' not in d:staged.pop('layout',None)
        try:
            self.store.save(self.current,staged,self.images if self.image_dirty else None)
        except Exception as err:
            self.assessment.d=deepcopy(self.data)
            self.assessment.dirty=True
            QMessageBox.warning(self,tr('Assessment not saved','判断未保存'),localize(err))
            return
        self.delay.stop()
        self.data=staged
        self.dirty=self.image_dirty=False
        self.set_fields()
        self.indicate()
        self.refresh()
        self.exit_assessment()
        if advance:
            if self.import_queue:
                from workflow15 import queue_images
                queue_images(self,advance=True)
            else:self.new_related()

    def category_history(self):
        if not confirmed(self.data) or self.fields['project'].text()!=self.data['project']:return ()
        return self.project_categories.get(self.data['project'],())

    def choose_category(self):
        values=self.category_history()
        if not values:
            self.feedback(tr('Record an issue to reuse its category in this project.','记录本项目的问题后，这里可选最近用过的分类。'))
            return
        menu=QMenu(self)
        for i,name in enumerate(values):
            item=menu.addAction(self.category_pick.fontMetrics().elidedText(name,Qt.ElideMiddle,210).replace('&','&&')+'\tAlt+'+str(i+1))
            item.setToolTip(name)
        picked=menu.exec(self.category_pick.mapToGlobal(self.category_pick.rect().bottomLeft()))
        if picked:self.use_category(menu.actions().index(picked),menu=True)
        menu.deleteLater()

    def use_category(self,i,menu=False):
        options=self.category_history()
        if self.assessment or not 0<=i<len(options):return
        if not menu and (self.fields['status'].currentData()!='Draft' or self.data.get('category_user')):return
        self.custom_category()
        self.fields['category'].setText(options[i])
        self.notes_toggle.setChecked(True)
        self.fields['note'].setFocus()
        self.feedback(tr('Category','分类')+'   '+options[i])

    def severity_focus(self,*_):
        if (self.batch_anchor and self.form.isVisible() and not self.assessment
                and self.fields['status'].currentData()=='Draft' and self.fields['title'].toPlainText()
                and not self.fields['steps'].toPlainText()):
            self.fields['steps'].setFocus()

    def quick_severity(self,value):
        if not self.assessment and self.fields['status'].currentData()=='Draft':
            field=self.fields['severity']
            field.setCurrentIndex(field.findData(value))
            if self.fields['title'].hasFocus() and self.fields['title'].toPlainText() and not self.fields['steps'].toPlainText():
                self.fields['steps'].setFocus()

    def custom_category(self):
        self.data['category_user']=True

    def related_menu(self):
        menu=QMenu(self)
        a=menu.addAction(tr('Reuse project, build and environment    Ctrl+Shift+N','带入项目、版本和环境    Ctrl+Shift+N'))
        b=menu.addAction(tr('Also reuse these steps    Ctrl+Alt+N','同时带入本条复现步骤    Ctrl+Alt+N'))
        menu.addSeparator()
        paste=menu.addAction(tr('New from clipboard    Ctrl+Alt+V','新建并粘贴截图    Ctrl+Alt+V'))
        picture=menu.addAction(tr('New from image    Ctrl+Alt+O','新建并导入图片    Ctrl+Alt+O'))
        picked=menu.exec(self.more.mapToGlobal(QPoint(0,self.more.height())))
        if picked in (a,b):self.new_related(picked==b)
        elif picked is paste:self.related_paste()
        elif picked is picture:self.related_import()
        menu.deleteLater()

    def pick_project(self):
        if self.side.isHidden():self.toggle_side()
        self.project_switch.setFocus()
        self.project_switch.showPopup()

    def update_projects(self,index):
        from html import escape
        names=index.counts
        box=self.project_switch
        items=[(tr('All projects','所有项目'),'')]
        items.extend((name,name) for name in sorted(names,key=lambda s:(s.casefold(),s)))
        if self.pinned and self.pinned not in names:items.append((self.pinned,self.pinned))
        if index.unassigned or self.unassigned_only:
            items.append((tr('Unconfirmed projects','项目待确认'),None))
        with QSignalBlocker(box):
            if items!=getattr(self,'_project_items',None):
                box.clear()
                for title,name in items:
                    box.addItem(title,name)
                    box.setItemData(box.count()-1,'<qt>'+escape(title)+'</qt>',Qt.ToolTipRole)
                box.view().setMinimumWidth(min(680,max(260,max(box.fontMetrics().horizontalAdvance(x[0]) for x in items)+80)))
                self._project_items=items
            box.setCurrentIndex(box.count()-1 if self.unassigned_only else box.findData(self.pinned))
        box.setToolTip('<qt>'+escape(box.currentText())+'<br>'+tr('Switch project and reset search','切换项目并重置搜索')+'   Alt+P</qt>')

    def switch_project(self,index):
        if index<0:return
        box=self.project_switch
        name=box.itemData(index)
        # Commit the visual selection only once both saving and loading succeed.
        # Even a second database failure during refresh must retain the old name.
        with QSignalBlocker(box):
            box.setCurrentIndex(box.count()-1 if self.unassigned_only else box.findData(self.pinned))
        if self.busy or self.assessment or self.selecting:return
        if self.fields['project'].composing:
            self.refresh()
            self.feedback(tr('Finish composing the project name first.','请先完成项目名称的输入法组词。'))
            return
        if not self.persist():
            self.refresh()
            return
        try:
            if name!='':
                candidates=[r.issue for r in self.history_index.read(self.store).rows if
                            (r.project==name and r.bound if name else not r.bound)]
                if not candidates:
                    self.refresh()
                    self.feedback(tr('Project changed. Refresh and try again.','项目已变更，请刷新后重试。'))
                    return
                shown=self.data['project'] if confirmed(self.data) else ''
                if self.current not in candidates or shown!=(name or ''):
                    self.show_case(candidates[0],expected_project=name or '')
            self.pinned=name or ''
            self.level=''
            self.unassigned_only=name is None
            with QSignalBlocker(self.search),QSignalBlocker(self.filter):
                self.search.clear()
                self.filter.setCurrentIndex(0)
            self.refresh()
        except Exception as err:
            self.refresh()
            warning(self,err)

    def refine_list(self):
        menu=QMenu(self)
        project=menu.addAction(tr('Current project only','仅当前项目'))
        project.setEnabled(bool(self.pinned or confirmed(self.data)))
        project.setCheckable(True)
        project.setChecked(bool(self.pinned))
        menu.addSeparator()
        hold=menu.addAction(tr('Unconfirmed projects','项目待确认'))
        hold.setCheckable(True)
        hold.setChecked(self.unassigned_only)
        levels={}
        for key in LEVEL:
            item=menu.addAction(tr('Severity    ','严重程度    ')+translated(key))
            item.setCheckable(True)
            item.setChecked(key==self.level)
            levels[item]=key
        menu.addSeparator()
        clear=menu.addAction(tr('Clear all filters','清除所有筛选'))
        picked=menu.exec(self.refine.mapToGlobal(QPoint(0,self.refine.height())))
        if picked is clear:
            self.unassigned_only=False
            self.pinned=self.level=''
            self.filter.setCurrentIndex(0)
            self.search.clear()
        elif picked is hold:
            self.unassigned_only=not self.unassigned_only
            self.pinned=''
        elif picked is project:
            self.unassigned_only=False
            self.pinned='' if self.pinned else self.data['project']
        elif picked in levels:self.level='' if self.level==levels[picked] else levels[picked]
        menu.deleteLater()
        self.refresh()

    def open_first(self):
        if self.history.count():
            self.open_case(self.history.item(0).data(Qt.UserRole))
            self.history.setFocus()
        else:self.statusText.setText(tr('No matches. Change the search or clear filters.','没有符合条件的记录。请清除筛选或更改关键词。'))

    def cycle_image(self,step):
        if len(self.images)>1:
            self.jump((self.timeline.currentIndex()+step)%len(self.images))

    def refresh(self,*args):
        if not hasattr(self,'history'):return
        if self.selecting:return
        query=self.search.text().strip().casefold()
        self.history.blockSignals(True)
        self.history.clear()
        try:index=self.history_index.read(self.store)
        except Exception as err:
            self.history.blockSignals(False)
            self.statusText.setText(tr('Refresh failed. Try again.    ','刷新失败，请重试   ')+localize(err));return
        self.update_projects(index)
        self.refresh_project_actions(index.images)
        state=self.filter.currentData() if self.filter.currentIndex() else None
        for r in index.rows:
            if self.unassigned_only and r.bound:continue
            if self.pinned and (not r.bound or r.project!=self.pinned):continue
            if self.level and r.severity!=self.level:continue
            if state and r.status!=state:continue
            if query and query not in r.search:continue
            item=QListWidgetItem()
            item.setData(Qt.UserRole,r.issue)
            item.setData(Qt.UserRole+3,r.conflict)
            if r.badge:item.setData(Qt.UserRole+4,r.badge)
            item.setData(Qt.UserRole+1,[r.title,r.project,r.status,r.severity,r.version])
            item.setData(Qt.UserRole+2,not r.bound)
            item.setSizeHint(QSize(120,91))
            item.setToolTip(r.tooltip)
            self.history.addItem(item)
            if r.issue==self.current:self.history.setCurrentItem(item)
        self.history.blockSignals(False)
        active='  ·  '.join(filter(None,(self.pinned,translated(self.level),tr('Unconfirmed','项目待确认') if self.unassigned_only else '')))
        self.refine.setText(tr('Filter','筛选')+(' •' if active else ''))
        self.refine.setToolTip(active or tr('Project and severity filters','限定当前项目和严重程度'))
        self.count.setText(str(self.history.count()))
        self.empty_filter.setVisible(not self.history.count() and bool(active or query or self.filter.currentIndex()))
        self.outside.setVisible(self.history.currentItem() is None)
        if self.history.currentItem() is not None:self.history.scrollToItem(self.history.currentItem(),QAbstractItemView.EnsureVisible)
        self.outside.setText(tr('Editing','正在编辑')+f' FL-{self.current:04}   ·   '+tr('Outside current results. Press Enter in search to open the first result.','当前记录不在筛选结果中。可在搜索框按 Enter 打开首条。'))
        if not self.history.count():self.outside.setText(tr('No matches. Still editing','没有匹配结果，正在编辑')+f' FL-{self.current:04}')
        count=index.counts.get(self.data['project'],0)
        self.ship.setToolTip((self.data['project']+'   ·   '+str(count)+tr(' confirmed issues',' 条归属已确认')) if confirmed(self.data) else tr('Confirm the project before exporting.','导出前请先确认项目归属。'))

    def choose(self,item,previous):
        if item is None or self.busy:return
        i=item.data(Qt.UserRole)

        if i==self.current or self.selecting:return
        # Resolve the selected identity now. Only defer rebuilding the list that
        # is emitting the signal, never the record to which actions will apply.
        self.selecting=True
        try:self.open_case(i)
        finally:
            self.selecting=False
            self.redraw.start(0)

    def open_case(self,i):
        if not self.persist():
            self.refresh()
            return
        try:self.show_case(i)
        except Exception as ex:
            self.refresh()
            warning(self,ex)

    def show_case(self,i,expected_project=None):
        d,ims=self.store.load(i)
        if expected_project is not None and (d['project'] if confirmed(d) else '')!=expected_project:
            raise ValueError(tr('This issue changed projects. Please select the project again.',
                                '该记录已转移，请重新选择项目。'))
        self.delay.stop()
        self.current,self.data,self.images=i,d,ims
        self.send_note18.hide()
        from workflow15 import check_session
        check_session(self)
        self.proof_indexes=()
        self.fields["project"].composing=False
        self.business_button.setChecked(False)
        self.current_layout()
        self.dirty=self.image_dirty=False
        self.set_fields()
        self.scroll.verticalScrollBar().setValue(0)
        self.indicate()
        self.refresh()
        self.bind(len(ims)-1 if self.workspace_mode=='compare' and len(ims)>1 else 0)
        self.tool('box')

    def set_fields(self):
        self.busy=True
        try:
            for key,w in self.fields.items():
                if isinstance(w,QComboBox):w.setCurrentIndex(w.findData(self.data[key]))
                elif key=='category' and not self.data.get('category_user') and self.data[key]=='功能':w.setText(tr('Functional','功能'))
                elif isinstance(w,QLineEdit):w.setText(self.data[key]);w.setCursorPosition(0)
                else:w.setPlainText(self.data.get(key,''))
            self.demo.setVisible(self.data['sample'])
            self.code.setText('FL-%04d'%self.current)
            self.limit.setValue(self.data['threshold'])
            self.topTitle.setText(self.data['project'] or tr('New issue','新问题'))
            self.judgement.setText(translated(self.data['decision']))
            signature='  ·  '.join(filter(None,(self.data['reviewer'],self.data['decided_at'])))
            self.judgement.setToolTip('\n'.join(filter(None,(signature,localize(self.data.get('internal_hint') or ''),self.data['reason']))))
            self.fields['version'].setReadOnly(self.has_retest())
            self.verification_option()
        finally:self.busy=False

    def verification_option(self):
        self.fields['project'].setReadOnly(bool(self.data.get('owner_project')))
        self.business_label()
        self.fields['project'].setToolTip(tr('Project locked. Start a blank issue or use Move issue to transfer.','归属已锁定。换项目请空白新建，移动本条请用迁移。') if self.data.get('owner_project') else tr('Type the full name. Confirm ownership with Enter or Ctrl+S.','输入完整项目名称。按 Enter 或 Ctrl+S 确认归属，暂停输入不会锁定。'))
        self.move_button.setVisible(bool(self.data.get('owner_project')))
        self.confirm_project.setVisible(not confirmed(self.data))
        self.confirm_project.setEnabled(bool(self.fields['project'].text().strip()))
        self.next_case.setEnabled(confirmed(self.data))
        mobile=self.data['evidence'][0].get('android') if self.images else None
        self.fields['version'].setReadOnly(self.has_retest() or bool(mobile and mobile['version']))
        self.fields['environment'].setReadOnly(bool(mobile))
        self.reuse.setEnabled(confirmed(self.data) and not mobile)
        self.fields['environment'].setToolTip(self.data['environment'] if mobile else '')
        short={'needs_context':tr('Needs review','待确认'),'defect':tr('Defect','已确认缺陷'),'matches':tr('Matches','符合规则'),'rule_mismatch':tr('Mismatch','不符规则')}
        self.judgement.setText(short.get(self.data['decision'],translated(self.data['decision'])))
        self.judgement.setToolTip('\n'.join(filter(None,(translated(self.data['decision']),self.data['reviewer'],self.data['decided_at'],localize(self.data.get('internal_hint') or ''),self.data['reason']))))
        self.topTitle.setText(self.data['project'] or tr('New issue','新问题'))
        self.queue_shortcut.setEnabled(confirmed(self.data))
        self.project_action_labels()
        self.update_status()
        self.more.setEnabled(self.next_case.isEnabled())
        valid=can_verify(self.data)
        combo=self.fields['status']
        combo.model().item(combo.findData('Verified')).setEnabled(valid)
        combo.setEnabled(not (self.has_retest() and resolve(self.data).conflict))
        from chronology10 import warnings as time_warnings
        clocks=time_warnings(self.data)
        if clocks:
            from html import escape
            note=tr('Only valid evidence can support verification. Check the retest timeline.',
                    '仅有效证据可支持验证。请查看复测时间线。')
            combo.setToolTip('<qt>'+note+'<br>'+escape(clocks).replace('\n','<br>')+'</qt>')
        else:
            combo.setToolTip(tr('Check the target and all unresolved tests in the retest timeline.','请在复测时间线核对目标和全部未解决的复测。') if not valid else tr('Workflow status and assessment are saved separately.','处理进度与判断分开保存'))

    def update_status(self):
        draft=self.fields['status'].currentData()=='Draft'
        self.quick_draft.setVisible(draft and confirmed(self.data) and not self.data.get("sample"))
        self.by_rule.setVisible(draft and bool(self.batch_anchor))
        from fast18 import fit_footer
        fit_footer(self)
        self.record_button.setVisible(draft)
        self.decide_button.setText('' if draft else tr('Edit assessment','修改判断') if self.data.get('reviewer') else tr('Assess issue','填写判断'))
        self.decide_button.setToolTip(tr('Assess without changing status','仅填写判断，保留当前状态')+'    Ctrl+J')
        self.decide_button._glyph=('edit','#2452c9' if draft else '#fafafa',17)
        self.decide_button.setIcon(icon('edit',colour(self,self.decide_button._glyph[1])))
        kind='soft' if draft else 'primary'
        if self.decide_button.objectName()!=kind:
            self.decide_button.setObjectName(kind)
            self.decide_button.style().unpolish(self.decide_button)
            self.decide_button.style().polish(self.decide_button)
        key,color=status_icon(self.fields['status'].currentData())
        self.status_icon.setPixmap(icon(key,color,16).pixmap(16,16))

    def has_retest(self):
        return any(e['kind']=='retest' for e in self.data['evidence'])

    def bind(self,index):
        # History selector sets the right-hand side. The left always stays the original.
        self.index=max(1,index) if index else max(1,len(self.images)-1)
        j=self.index
        entries=self.data['evidence']
        a=self.images[0] if self.images else QImage()
        b=self.images[j] if j<len(self.images) else QImage()
        self.busy=True
        self.board.reset([a,b],entries[0]['marks'] if entries else [],self.data['threshold'],
                         entries[j]['marks'] if j<len(entries) else [])
        self.busy=False
        self.timeline_labels()
        self.switch(4 if self.workspace_mode=='compare' and index and index<len(self.images)
                    else 0 if not index else 1)

    def timeline_labels(self):
        self.timeline.blockSignals(True)
        self.timeline.clear()
        from chronology10 import warning as time_warning
        for j,e in enumerate(self.data['evidence']):
            desc='  ·  '.join(v for v in (((tr('Local candidate','本机候选') if usable(self.data,e) else tr('View only','旧候选 · 仅回看')) if e.get('pending') else translated(e['kind'])),'' if e.get('pending') else e['version'],translated(e['conclusion']),
                                         tr('Privacy checked','隐私已核') if e['reviewed'] else tr('Privacy unchecked','隐私待核')) if v)
            if e['kind']=='retest' and layout_name(e):desc=layout_name(e)+'  ·  '+desc
            if e.get('intent')=='history':
                desc=tr('Historical','补录历史')+'  ·  '+desc
            clock=time_warning(e) if e['kind']=='retest' else ''
            if clock:desc=tr('Check time','核对时间')+'  ·  '+desc
            self.timeline.addItem(f'{code(e,j)}   {desc}')
            info='   '.join([e.get('steps',''),e['time'],e['environment'],e['result'],e['reviewer'],e['note']])
            self.timeline.setItemData(j,(clock+'\n' if clock else '')+info,Qt.ToolTipRole)
        if not self.images:self.timeline.addItem(tr('No images yet','尚未添加证据'))
        elif self.index==len(self.images):self.timeline.addItem(tr('+ New comparison','＋ 新对照图'))
        self.timeline.setCurrentIndex(self.index if self.board.mode else 0)
        self.timeline.blockSignals(False)
        self.selection.setVisible(bool(self.images))
        self.film.render()
        self.timeline.setEnabled(bool(self.images))
        self.fit_evidence()
        self.archive.setVisible(bool(self.data['archived']))
        self.inspect.setEnabled(bool(self.images) and not self.assessment)
        self.queue_shortcut.setEnabled(confirmed(self.data))
        self.addref.setEnabled(bool(self.images) and not self.assessment)
        self.retest_button.setEnabled(bool(self.images))
        formal=[e for e in self.data['evidence'] if not e.get('pending')]
        self.inspect.setText(tr('Review images','逐图复核') if not self.images else tr('Review  %d/%d','复核  %d/%d')%(sum(bool(e['reviewed']) for e in formal),len(formal)))
        self.inspect.setToolTip(tr('This issue only. Reviewed / included. Use Project review for all issues.', '仅当前问题，已复核 / 正式证据。点击项目复核可连续检查。'))

    def jump(self,index):
        if self.busy or index<0:return
        if index and index!=self.index:self.bind(index)
        else:self.switch(4 if self.workspace_mode=='compare' and index and index<len(self.images) else 1 if index else 0)

    def add_control(self):
        if self.images:self.bind(len(self.images))

    def touch(self,*args):
        if self.busy:return
        if self.sender() is self.fields['project']:
            self.confirm_project.setEnabled(bool(self.fields['project'].text().strip()))
        self.update_status()
        if self.has_retest() and any(self.sender() is self.fields[k] for k in ('version','environment','steps','actual','expected')):
            status=self.fields['status']
            if status.currentData()=='Verified':self.status_choice('Pending')
            status.model().item(status.findData('Verified')).setEnabled(False)
        self.dirty=True
        if self.proof_indexes and self.fields['status'].currentData()!='Verified':
            self.show_round(self.timeline.currentIndex())
        self.saved.setText(tr('Editing…','编辑中…'))
        self.delay.start()

    def mark_changed(self):
        j=self.index if self.board.mode==1 else 0
        if j<len(self.data['evidence']) and self.data['evidence'][j].get('pending'):
            entry=self.data['evidence'][j]
            if any(m[0]=='mask' for m in entry['marks']):entry['had_mask']=True
            entry['reviewed']=False
            entry.pop('reviewed_at',None)
        else:self.unreview()
        self.touch()
        self.timeline_labels()

    def unreview(self):
        for e in self.data['evidence']:
            if e.get('pending'):continue
            if any(m[0]=='mask' for m in e['marks']):self.data['review_required']=True
            e['reviewed']=False
            e.pop('reviewed_at',None)

    def indicate(self):
        self.saved.setText(tr('Project unconfirmed','项目草稿 · Enter 确认') if self.data.get('project_draft') else tr('Saved locally','●  已保存到本机'))
        self.recover.hide()
        self.rescue.hide()

    def collect(self):
        d=self.data
        incoming={k:(w.currentData() if isinstance(w,QComboBox) else w.text() if isinstance(w,QLineEdit)
                      else w.toPlainText()) for k,w in self.fields.items()}
        for key,*_ in BUSINESS:
            if not incoming[key] and key not in d:incoming.pop(key)
        if not d.get('category_user') and d['category']=='功能' and incoming['category']==tr('Functional','功能'):incoming['category']='功能'
        if any(d[k]!=incoming[k] for k in ('project','version','environment','steps','expected','actual')):
            if d['decision']!='needs_context' or d.get('quantity') or d['reviewer']:
                d['history'].append(subset(d,FACTS+('reviewer','decided_at','reason')))
                d.update(decision='needs_context',reviewer='',decided_at='',quantity={},reason='',reason_user=False,internal_hint='测试条件或结果已修改，请重新核对。')
                self.judgement.setText(tr('Needs context','待确认'))
            if incoming['status']=='Verified':
                incoming['status']='Pending'
                self.status_choice('Pending')
            if self.has_retest():d['verification_invalid']=True
        d.update(incoming)
        if d['evidence']:
            first=d['evidence'][0]
            if not self.has_retest():
                first['version']=d['version']
                first['environment']=d['environment']
        d['threshold']=self.limit.value()

    def status_choice(self,key):
        cb=self.fields['status']
        cb.blockSignals(True)
        cb.setCurrentIndex(cb.findData(key))
        cb.blockSignals(False)

    def persist(self):
        return self.save(auto=True)

    def save(self, *, auto=False):
        self.delay.stop()
        if self.busy:return True
        approve=not auto and not confirmed(self.data) and bool(self.fields['project'].text().strip())
        if approve and self.fields['project'].composing:
            self.feedback(tr('Finish composing the project name first.','请先完成项目名称的输入法组词。'))
            if self.dirty:self.delay.start()
            return False
        if not self.dirty and not approve:return True
        if approve and self.data.get('legacy_hold'):
            msg=tr('Verify this record before including all its evidence in reports for','请核对本条记录与截图。确认后可将本条全部正式证据交付给')
            if not self.confirm(f"{msg}  {self.fields['project'].text()}  ?\nFL-{self.current:04}"):return False
        bound=self.data.get('owner_project')
        if bound and self.fields['project'].text()!=bound:
            self.fields['project'].setText(bound)
            self.statusText.setText(tr('Project locked. Use Move issue to confirm a transfer.','已阻止跨项目改写。请通过“迁移”确认。'))
            return False
        self.collect()
        try:
            self.store.save(self.current,self.data,self.images if self.image_dirty else None,approve=approve)
        except Exception as err:
            self.saved.setText(tr('Unsaved','未保存'))
            self.recover.show()
            self.rescue.show()
            QMessageBox.warning(self,tr('Save failed','保存失败'),localize(err))
            return False
        self.dirty=self.image_dirty=False
        if confirmed(self.data) and self.data['status']!='Draft' and self.data.get('category_user'):
            name=self.data['category']
            if name.strip() and len(name)<=120 and name.isprintable():
                recent=self.project_categories.setdefault(self.data['project'],[])
                if name in recent:recent.remove(name)
                recent.insert(0,name)
                del recent[5:]
        self.status_choice(self.data['status'])
        self.topTitle.setText(self.data['project'] or tr('New issue','新问题'))
        self.indicate()
        self.verification_option()
        self.timeline_labels()
        self.info()
        self.refresh()
        if approve and self.fields['project'].hasFocus() and not self.fields['version'].text():
            self.fields['version'].setFocus()
        return True

    def save_copy(self):
        message=tr('Save your edits in a separate copy? The original issue stays unchanged.',
                   '将当前编辑另存为副本？原记录保持不变。')
        if self.images:
            message+=tr('\n\nThe original may have newer redactions. Confirm the project and review each image before exporting this copy.',
                        '\n\n原记录可能有更新的遮挡。副本交付前需重新确认项目并逐图复核。')
        if not self.confirm(message):return
        try:
            self.collect()
            d=deepcopy(self.data)
            d['archived']=[]
            d.pop('receipt',None)
            d.pop('owner_project',None)
            d['project_draft']=True
            self.show_case(self.store.insert(d,self.images))
        except Exception as ex:warning(self,ex)

    def new(self):
        if not self.persist():return
        self.pinned=self.level=''
        self.unassigned_only=False
        self.filter.setCurrentIndex(0)
        self.search.clear()
        try:self.show_case(self.store.insert(new_case(),[]))
        except Exception as e:return warning(self,e)
        self.fields['project'].setFocus()

    def find(self):
        if self.side.isHidden():self.toggle_side()
        self.search.setFocus()
        self.search.selectAll()

    def reusable_context(self):
        # Never stamp device or package metadata onto an unrelated manual image.
        if self.data['evidence'] and self.data['evidence'][0].get('android'):
            return subset(self.data,('project',))
        return subset(self.data,('project','version','environment'))

    def new_related(self,steps=False):
        if not self.persist():return
        if not self.owner_ready():return
        fresh=new_case()
        context=self.reusable_context()
        fresh.update(context)
        if steps:fresh['steps']=self.data['steps']
        # Reused device details and optional steps belong to this project only.
        approve_owner(fresh,'same_project')
        self.level=''
        if self.pinned and self.pinned!=fresh['project']:self.pinned=''
        self.unassigned_only=False
        self.filter.setCurrentIndex(0)
        self.search.clear()
        try:self.show_case(self.store.insert(fresh,[]))
        except Exception as e:return warning(self,e)
        self.fields['title'].setFocus()
        self.statusText.setText((tr('Reused project, build and environment','已带入项目、版本、环境') if 'version' in context else tr('Reused project. Capture the new build with Android','已带入项目，请用 Android 重新取证'))+(tr(' and steps','和步骤') if steps else '')+tr('. Use Ctrl+N to start in a different project.','。换项目请按 Ctrl+N 空白新建。'))

    def related_import(self):
        if not self.owner_ready():return
        path,_=QFileDialog.getOpenFileName(self,tr('New issue from image','同项目新建并导入'),'',tr('Images (*.png *.jpg *.jpeg *.bmp)','图片 (*.png *.jpg *.jpeg *.bmp)'))
        if not path:return
        try:self.image_case(read_image(path),'Import')
        except Exception as ex:warning(self,ex)

    def related_paste(self):
        if not self.owner_ready():return
        try:self.image_case(normalize(QApplication.clipboard().image()),'Clipboard')
        except ValueError:warning(self,tr('Copy an image first.','请先复制有效截图。'))
        except Exception as ex:warning(self,ex)

    def image_case(self,im,source):
        if im.isNull() or not self.persist() or not self.owner_ready():return
        fresh=new_case()
        fresh.update(self.reusable_context())
        approve_owner(fresh,'same_project')
        fresh['evidence']=[evidence(source=source,version=fresh['version'],environment=fresh['environment'])]
        i=self.store.insert(fresh,[im])
        self.level=''
        if self.pinned and self.pinned!=fresh['project']:self.pinned=''
        self.unassigned_only=False
        self.filter.setCurrentIndex(0)
        self.search.clear()
        self.show_case(i)
        self.fields['title'].setFocus()
        self.statusText.setText(tr('Image saved. Add a title, steps and results.','截图已存为新问题。请填写标题、步骤和结果。'))

    def move_project(self):
        if not self.persist():return
        if self.capture_dialog and self.capture_dialog.isVisible():
            return warning(self,tr('Finish the capture session first.','请先结束当前取证会话。'))
        d=self.data
        source=d['project']
        target,ok=QInputDialog.getText(self,tr('Move issue','迁移当前问题'),tr('Destination project for this issue','目标项目名称（只移动当前问题）'))
        target=target.strip()
        if not ok or not target or source==target:return
        count=len(d['evidence'])
        archived=len(d.get('archived',[]))
        rounds=sum(e['kind']=='retest' for e in d['evidence'])
        prompt=(f'迁移 FL-{self.current:04} 至其他项目？\n\n原项目   {source}\n目标项目   {target}\n'
                f'共 {count} 张证据、{archived} 张归档、{rounds} 轮复测、{len(d["history"])} 条历史判断。\n\n'
                '包括文字、原图与遮挡在内的所有内容将一起移动。目标项目可导出这些内容，需重新核对。')
        if not zh():
            prompt=(f'Move FL-{self.current:04} to a different project?\n\nFrom    {source}\nTo    {target}\n'
                    f'{count} images, {archived} archived, {rounds} retests, {len(d["history"])} past assessments.\n\n'
                    'Text, originals and redactions will move with this issue. The destination can export it after review.')
        if not self.confirm(prompt):return
        try:
            self.store.transfer(self.current,source,target,d.get('revision',0))
            self.clear_filters()
            self.show_case(self.current)
            self.statusText.setText(tr('Issue moved. Review all images and redactions.','已迁移，请逐图核对客户信息及遮挡。'))
        except Exception as ex:warning(self,ex)

    def environment(self):
        if not self.persist() or not self.owner_ready():return
        key=self.fields['project'].text()
        try:
            values=sorted({d['environment'] for i,d in self.store.list() if i!=self.current and key.strip() and
                           confirmed(d) and d['project']==key and d['environment'].strip()})
        except Exception as e:return warning(self,e)
        if not values:return warning(self,tr('No other confirmed issues in this project have an environment yet.','请先输入项目名称，并确认该项目有可用环境。'))
        result,ok=QInputDialog.getItem(self,tr('Reuse environment','同项目环境'),tr('Select an environment from this project','选择已保存的环境'),values,0,False)
        if ok:
            self.fields['environment'].setText(result)
            self.touch()
            self.persist()

    def confirm(self,msg):
        box=QMessageBox(QMessageBox.Question,'FrameLog',msg,QMessageBox.Yes|QMessageBox.No,self)
        box.setTextFormat(Qt.PlainText)
        box.button(QMessageBox.No).setText(tr('Cancel','取消'))
        box.button(QMessageBox.Yes).setText(tr('Confirm','确认'))
        box.setDefaultButton(QMessageBox.No)
        return box.exec()==QMessageBox.Yes

    def remove(self):
        if not self.persist():return
        if not self.confirm(tr('Permanently delete ','永久移除 ')+self.code.text()+tr(', its history and all local images? Exported reports are unaffected.',' 及其全部历史和本地截图？已导出的报告不受影响。')):return
        try:self.store.remove(self.current,self.data.get('revision',0))
        except Exception as e:return warning(self,e)
        self.refresh()
        if self.history.count():
            self.show_case(self.history.item(0).data(Qt.UserRole))
        else:
            self.clear_filters()
            self.show_case(self.store.list()[0][0])

    def clear_marks(self):
        if self.confirm(tr('Clear all marks, ignored regions and redactions on this image? You can undo this here.','清空本图标记、忽略区和遮挡？可在本图撤销。')):self.board.clear()

    def switch(self,index):
        a,b=self.board.ims
        if (index>0 and a.isNull()) or (index>=2 and b.isNull()) or (index in (2,3) and a.size()!=b.size()):index=0
        if self.workspace_mode=='compare' and index!=4 and self._layout_ready:
            self.workspace_mode='focus'
            self.focus_canvas=True
            self.fit_shell()
        self.board.setmode(index)

    def tool(self,name):
        for k,b in self.tools.items():b.setChecked(k==name)
        self.board.settool(name)
        self.info()

    def threshold(self,v):
        if self.busy:return
        self.board.tolerance=v
        self.board.invalidate()
        self.board.update()
        self.touch()
        self.info()

    def info(self):
        if self.busy:return
        board=self.board
        a,b=board.ims
        m=board.mode
        current=0 if m==0 else self.index
        self.timeline.blockSignals(True)
        self.timeline.setCurrentIndex(current)
        self.timeline.blockSignals(False)
        self.timeline.setToolTip(self.timeline.currentText()+'\n'+str(self.timeline.currentData(Qt.ToolTipRole) or ''))
        same=not a.isNull() and not b.isNull() and a.size()==b.size()
        self.selection.setVisible(bool(self.images))
        self.film.render()
        self.show_round(current)
        for j,t in enumerate(self.tabs):
            t.setChecked(m==j)
            t.setEnabled(not j or (j==1 and not a.isNull()) or (j==4 and not b.isNull()) or same)
            t.setToolTip(tr('Requires two images of the same size','需要两张相同尺寸的截图') if j in (2,3) and not same else t.accessibleName())
        for t in (*self.tools.values(),self.undo,self.redo,self.clearbtn):t.setVisible(m<2 and bool(self.images))
        for action in self.tool_actions:action.setEnabled(m<2 and bool(self.images))
        self.undo.setEnabled(bool(board.undo_stack))
        self.redo.setEnabled(bool(board.redo_stack))
        self.clearbtn.setEnabled(bool(board.marks))
        for t in (self.limit,self.limitlab,self.nextzone):t.setVisible(m==3)
        self.zoom.refresh()
        locked=(m==0 and self.has_retest()) or (m==1 and current<len(self.images) and self.data['evidence'][current]['kind']=='retest')
        self.pastebtn.setEnabled(m<2 and not locked and not self.assessment)
        self.openbtn.setEnabled(m<2 and not locked and not self.assessment)
        self.adoptbtn.setVisible(m==1 and current<len(self.images) and bool(self.data['evidence'][current].get('pending')) and usable(self.data,self.data['evidence'][current]))
        from fast18 import refresh_marks
        refresh_marks(self)
        self.mask_selected.setVisible(m>=2 and not b.isNull() and not self.can_reuse_marks())
        self.dropbtn.setVisible(m<2 and not board.base().isNull() and not locked)
        boxes=[k for k in board.marks if k[0]=='box']
        hidden=sum(1 for k in board.marks if k[0]=='mask')
        ignored=sum(1 for k in board.marks if k[0]=='ignore')
        detail=bool(boxes) and m<2 and not board.base().isNull()
        self.fit_evidence()
        if detail:
            im=board.base()
            rect=region(boxes[-1],im.width(),im.height())
            pad=max(12,int(max(im.width(),im.height())*.014))
            self.detail.img=board.shown(m).copy(rect.adjusted(-pad,-pad,pad,pad).intersected(im.rect()))
            self.detailTitle.setText(tr('Detail    /    %02d','标注细节    /    %02d')%len(boxes))
            self.detail.update()
        msg=[tr('Drag to mark. Wheel zoom. Right-drag pan.','拖动框选，滚轮缩放，按住右键平移。'),tr('Marks apply to this image only.','在当前图上独立标注和遮挡。'),tr('Drag to compare. Initial image on the left.','拖动分隔线，左边为初测。'),tr('Red shows changed pixels outside redacted and ignored areas.','已排除两图的遮挡和忽略区。红色仅代表像素变化。'),tr('Initial on the left, selected image on the right.','左边是初测，右边是当前证据。')][m]
        if m<2 and board.tool=='mask':msg=tr('Redacts only this image. Review every image. Originals stay local.','仅遮挡本图。请逐图复核，原图仍保存在本机。')
        elif m<2 and board.tool=='ignore':msg=tr('Ignored areas remain visible. Use Redact for private data.','虚线区域不计入差异，内容仍可见。隐藏隐私请用遮挡。')
        elif m!=4 and not same and not b.isNull():msg=tr('Different sizes. Compare side by side.','尺寸不同，无法逐像素比较。请点「并排」查看。')
        elif locked:msg=tr('Source locked. Add a retest for a new result.','原图已锁定。新结果请发起复测。')
        if not self.images and not confirmed(self.data):msg=tr('Enter the full project name and press Enter to confirm.','填入完整项目名后按 Enter 确认归属。')
        elif not self.images:msg=tr('Add a screenshot or record the steps. Ctrl+Shift+N keeps this project.','添加截图或填写步骤。Ctrl+Shift+N 可在同一项目连续记录。')
        elif self.data.get('verification_invalid'):msg=tr('Initial facts changed or imported. Retest required.','初测依据已变化或来自旧版，请重新复测。')
        elif m==1 and current<len(self.images) and self.data['evidence'][current].get('pending'):
            msg=tr('Local only until used in a report or retest.','本机候选。采用为对照或在复测中选用，才会交付。') if usable(self.data,self.data['evidence'][current]) else tr('Source unknown or test changed. View only. Capture again.','初测条件已变化或来源不明。仅供本机回看，请重新取证。')
        if self.reapply.isVisible():msg=tr('Same dimensions. Check redactions after copying marks.','尺寸相同。套用标记后请核对遮挡。')
        if m>=2 and not b.isNull() and not any(k[0]=='mask' for k in board.marks_by_image[1]):
            msg=tr('Selected image has no redactions. Check it separately.','所选图没有遮挡，请单独核对本图隐私。')
        if board.area_mode:msg=tr('Drag over an area to zoom. Esc cancels.','拖动框选需要放大的区域，按 Esc 取消。')
        elif (board.view=='width' and board.base().height()>board.base().width()
              and board.tool not in ('mask','ignore') and m<2 and not locked and current<len(self.images)
              and not self.data.get('verification_invalid') and not self.data['evidence'][current].get('pending')):
            msg=tr('Scroll to read. Ctrl + wheel to zoom.','滚轮上下阅读，Ctrl + 滚轮缩放。')
        if self.images and m==0 and not locked and not self.assessment and board.tool=='box' and not board.area_mode:
            if not confirmed(self.data):
                msg=tr('Enter the project name and press Enter. Redact private details.','输入项目名并按回车确认。用「遮挡」保护敏感内容。')
            elif self.data.get('status')=='Draft' and not self.data.get('verification_invalid'):
                msg=tr('Mark the issue, redact private details, then record and assess.','框选问题、遮挡隐私，核对步骤后点「记录并判断」。')
        self.feedback(msg)
        if (msg==tr('Drag to mark. Wheel zoom. Right-drag pan.','拖动框选，滚轮缩放，按住右键平移。')
                and self.statusText.fontMetrics().horizontalAdvance(msg)+4>self.statusText.width()):
            self.statusText.setText(tr('Drag to mark · Wheel to zoom','拖动框选 · 滚轮缩放'))
            self.statusText.setToolTip(msg)
        im=board.base()
        if m==3:
            board.shown(3)
            n,total=board.ratio or (0,0)
            self.nextzone.setEnabled(n>0)
            self.nextzone.setText(tr('Find changes','定位差异') if board.focusIndex<0 else tr('Next  %d/%d','下一处  %d/%d')%(board.focusIndex+1,len(board.zones)))
            desc=(tr(f'{n:,} / {total:,} pixels changed   ·   {100*n/total:.3f}%',f'变化 {n:,} / {total:,} 像素   ·   {100*n/total:.3f}%') if total else tr('No comparable pixels','无可比区域'))
            if board.pending:desc=tr('Calculating…','正在计算…')
            if board.failure:desc=localize(board.failure)
        elif im.isNull():desc=tr('PNG, JPEG, BMP    /    Up to 16 MP','PNG、JPEG、BMP  ·  上限 1600 万像素')
        elif m in (2,4):desc=tr('Initial    /    ','初测    /    ')+code(self.data['evidence'][self.index],self.index)
        else:desc=f'{im.width()} × {im.height()}    ·    '+tr(f'Marks {len(boxes)}    Redacted {hidden}    Ignored {ignored}',f'标注 {len(boxes)}    遮挡 {hidden}    忽略 {ignored}')
        self.res.compact=(f'{im.width()}×{im.height()} '+tr(f'Masks {hidden}',f'遮挡 {hidden}')
                          if m<2 and not im.isNull() else '')
        if m>=2 and not b.isNull():
            suffix=tr('Selected masks ','所选图遮挡 ')+str(sum(k[0]=='mask' for k in board.marks_by_image[1]))
            desc=suffix+'    ·    '+desc
            self.res.compact=suffix
        self.res.setText(desc)
        self.res.setToolTip(desc)
        self.refresh_target_line()
        self.size_tools()



    def browse(self):
        if self.board.mode>1:return
        path,_=QFileDialog.getOpenFileName(self,tr('Import screenshot','选择截图'),'',tr('Images (*.png *.jpg *.jpeg *.bmp)','图片 (*.png *.jpg *.jpeg *.bmp)'))
        if path:self.import_image(path)

    def import_image(self,path):
        try:self.replace(read_image(path))
        except Exception as e:warning(self,e)

    def paste(self):
        if self.board.mode>1:return
        try:self.replace(normalize(QApplication.clipboard().image()),'Clipboard')
        except ValueError:warning(self,tr('Copy a valid screenshot first.','请先截图，再粘贴有效图片。'))

    def drop_image(self):self.replace(QImage())

    def replace(self,im,source='Import'):
        m=self.board.mode
        if m>1:return warning(self,tr('Select the initial or comparison image first.','请先选择初测或对照。'))
        if not self.persist():return
        j=self.index if m else 0
        entries=self.data['evidence']
        private=j<len(entries) and entries[j].get('pending')
        mobile=bool(entries and (entries[0].get('android') or (j<len(entries) and entries[j].get('android'))))
        if j<len(entries):
            if (j==0 and self.has_retest()) or entries[j]['kind']=='retest':
                return warning(self,tr('Retest linked. Add another retest or comparison instead.','已关联复测，不可替换。请追加一轮或新建普通对照。'))
            if im.isNull() and j==0 and len(entries)>1:
                return warning(self,tr('Archive other comparisons first, or replace the initial image.','请先归档其他对照或直接替换初测图。'))
            if private and not im.isNull() and not usable(self.data,entries[j]):
                return warning(self,tr('Test conditions have changed. Capture a new image.','本帧的初测条件已失效，请重新取证。'))
            detail=tr(' The new image will remain a local candidate.','新图仍是本机候选，须另行采用。') if private and not im.isNull() else ''
            if j==0 and len(entries)>1:detail=tr(f' Also archives {len(entries)-1} related images.',f'另有 {len(entries)-1} 张关联图片将一同归档。')
            if not self.confirm((tr('Archive','归档') if im.isNull() else tr('Replace','替换'))+' '+code(entries[j],j)+tr('? The original and marks will be archived locally.','？原图与标记仅保留在本机归档。')+detail):return
            stop=len(entries) if not j else j+1
            self.data['archived'].extend(entries[j:stop])
            del entries[j:stop]
            del self.images[j:stop]
            if not j:
                self.reset_fact()
                if mobile:
                    for k in ('version','environment'):
                        self.data[k]=''
                        with QSignalBlocker(self.fields[k]):
                            self.fields[k].clear()
                            self.fields[k].setReadOnly(False)
        if not im.isNull():
            entry=evidence('capture' if private else 'control' if j else 'initial',source=source,
                           version=self.data['version'],environment=self.data['environment'])
            if mobile:entry.update(version='',environment='')
            if private:entry.update(pending=True,anchor=scenario(self.data))
            entries.insert(j,entry)
            self.images.insert(j,im)
        if not private:self.unreview()
        self.bind(min(j,max(0,len(entries)-1)))
        self.image_dirty=True
        self.touch()
        if self.persist() and not j and not im.isNull():
            if not self.data['project'].strip():self.fields['project'].setFocus()
            elif not self.data['title'].strip():self.fields['title'].setFocus()

    def adopt(self):
        if not self.persist() or self.board.mode!=1 or self.index>=len(self.images):return
        e=self.data['evidence'][self.index]
        if not e.get('pending'):return
        if not usable(self.data,e):return warning(self,tr('Test conditions changed. Capture again.','初测条件已改变，请重新取证。'))
        if not self.confirm(tr('Include this candidate as a comparison? Initial and retest conclusions stay unchanged. Its steps will be shared as image notes. Check redactions and text.','将候选图加入报告作为普通对照？此操作不改变初测或复测结论。候选步骤将作为图片备注一并交付，请复核遮挡及文字。')):return
        e.update(kind='control',pending=False,adopted_from=e['uid'],note='\n'.join(filter(None,(e.get('note'),e.get('steps')))))
        self.unreview()
        self.touch()
        self.persist()

    def reset_fact(self):
        if self.data['reviewer'] or self.data['decision']!='needs_context':
            self.data['history'].append(subset(self.data,FACTS+('reviewer','decided_at','reason')))
        self.data.update(decision='needs_context',reviewer='',decided_at='',quantity={},reason='',reason_user=False,
                         internal_hint='初测已变更，请核对判断。')
        self.judgement.setText(tr('Needs context','待确认'))

    def clear_image_queue(self):
        self.import_queue=None
        self.project_action_labels()
        self.feedback(tr('Unopened images removed from the queue. Original files are unchanged.',
                         '已清空未导入的图片队列。原文件保持不变。'))

    def queue_images(self):
        from workflow15 import queue_images
        queue_images(self)

    def review_project(self):
        from project_review15 import review_project
        review_project(self)

    def review(self):
        if not self.persist() or not self.images:return
        j=0 if self.board.mode==0 else min(self.index,len(self.images)-1)
        dlg=Review(self,self.data['evidence'],self.images,j)
        dlg.exec()
        dlg.deleteLater()
        self.touch()
        self.timeline_labels()
        self.info()
        self.persist()

    def archives(self):
        if not self.persist():return
        try:
            entries=self.data['archived']
            dlg=Review(self,entries,[self.store.photo(self.current,e) for e in entries],0,True)
            dlg.exec()
            dlg.deleteLater()
        except Exception as e:warning(self,e)

    def decide(self):
        if not self.persist():return
        dlg=Decision(self,self.data)
        accepted=dlg.exec()
        dlg.deleteLater()
        if accepted and dlg.d!=self.data:
            if subset(dlg.d,FACTS)!=subset(self.data,FACTS):
                invalidate(dlg.d)
            self.data=dlg.d
            self.set_fields()
            self.bind(0 if self.board.mode==0 else self.index)
            self.touch()
            self.persist()

    def android(self):
        if self.assessment or not self.persist():return
        if not self.owner_ready():
            self.feedback(tr('Android capture needs a confirmed project. Enter the full name, press Enter and try again.',
                             'Android 取证需要确认项目。输入完整名称并按 Enter 后重试。'))
            return
        from android_capture import AndroidDialog
        dlg=AndroidDialog(self)
        accepted=dlg.exec()
        index=dlg.retest_index
        dlg.deleteLater()
        if accepted and index is not None:self.retest(index)

    def retest(self,preferred=None):
        if not self.persist():return
        if not self.images or not self.data['version'].strip():
            return warning(self,tr('Add an initial screenshot and build number first.','请先添加初测截图并填写初测版本。'))
        dlg=Retest(self,self.data)
        if preferred is None and self.board.mode==1 and self.index<len(self.images):
            current=self.data['evidence'][self.index]
            if current.get('android') and current.get('pending'):preferred=self.index
        if type(preferred) is int:
            j=dlg.material.findData(preferred)
            if j>0:dlg.material.setCurrentIndex(j)
        from fast18 import run_retest
        accepted=run_retest(self,dlg)
        dlg.deleteLater()
        if not accepted:return
        before=dict(self.data,evidence=list(self.data['evidence']))
        e=dlg.entry
        if dlg.index is not None:
            original=self.data['evidence'].pop(dlg.index)
            if original.get('batch_uid'):e['batch_uid']=original['batch_uid']
            dlg.im=self.images.pop(dlg.index)
        self.images.append(dlg.im)
        self.data['evidence'].append(e)
        e['facts']=fact_digest(self.data,e)
        self.data['verification_invalid']=False
        self.data['internal_hint']=''
        self.unreview()
        result=apply_outcome(self.data,signing=True,previous=before)
        self.status_choice(result.status)
        self.bind(len(self.images)-1)
        self.fields['version'].setReadOnly(True)
        self.image_dirty=True
        self.touch()
        if self.persist():
            if not e.get('android') and not e.get('historical') and not e.get('history_only') and (result.target or {}).get('uid')==e['uid']:
                self.last_retest_build[(self.data['project'],e['environment'])]=e['version']
                from fast18 import remember_build
                remember_build(self,e)
            self.switch(3 if self.images[0].size()==dlg.im.size() else 4)
            from outcomes import gap_text
            gap=gap_text(self.data,result)
            from chronology10 import warning as time_warning
            clock=time_warning(e)
            if clock:
                self.feedback(clock)
            elif gap:
                self.feedback(gap)
            elif result.conflict:
                self.feedback(tr('Conflicting results. Review the retest timeline.','复测结果存在冲突，请核对复测时间线。'))

    def capture(self):
        if self.capture_dialog and self.capture_dialog.isVisible():
            self.capture_dialog.raise_()
            return
        if self.capture_dialog:self.capture_dialog.deleteLater()
        if not self.persist():return
        owner=self.current
        fingerprint=scenario(self.data)
        owner_project=self.data['project']
        anchor=self.data['evidence'][0]['uid'] if self.images else None
        def commit(frames):
            if self.current!=owner:
                return warning(self,tr(f'Return to FL-{owner:04} to save this capture.',f'请回到取证时的记录 FL-{owner:04} 后再保存。'))
            current_anchor=self.data['evidence'][0]['uid'] if self.images else None
            if current_anchor!=anchor:
                return warning(self,tr('Initial image replaced or removed. This capture was not saved.','初测截图已更换或移除。为避免证据错配，未保存本次取证。'))
            if owner_project and self.fields['project'].text()!=owner_project:
                return warning(self,tr('Project changed while capturing. Restore the original project or discard the capture.','取证期间项目名发生改变。请先恢复原项目，或放弃本次取证。'))
            if not self.persist():return False
            if fingerprint!=scenario(self.data):
                return warning(self,tr('Initial conditions changed during capture. Check your steps and environment and capture again.','取证期间初测条件已变化。请核对步骤与环境后重新取证。'))
            d=deepcopy(self.data)
            ims=list(self.images)
            supplement=bool(ims)
            if not frames:return False
            mobile=bool(ims and d['evidence'][0].get('android'))
            from uuid import uuid4
            batch=uuid4().hex
            for image,marks,step,stamp,source in frames:
                d['evidence'].append(evidence('capture' if ims else 'initial',time=stamp,source=source,
                                      steps=step,pending=supplement,batch_uid=batch,environment='' if mobile else d['environment'],
                                      version='' if mobile else d['version'],marks=marks))
                ims.append(image)
                if not supplement:
                    d['steps']=(d['steps'].rstrip()+'\n'+step).strip()
            if not supplement:
                if d['reviewer'] or d['decision']!='needs_context':
                    d['history'].append(subset(self.data,FACTS+('reviewer','decided_at','reason')))
                    d.update(decision='needs_context',reviewer='',decided_at='',quantity={},reason='',reason_user=False)
                d['review_required']=d.get('review_required',False) or any(m[0]=='mask' for e in d['evidence'] for m in e['marks'])
            self.store.save(owner,d,ims)
            self.show_case(owner)
            self.bind(len(ims)-1)
            if supplement:self.statusText.setText(tr('Local candidates saved. Alt+← / → switches images. Unused candidates stay local.','补图已暂存。Alt + ← / → 切换图片，未采用的候选不会交付。'))
            elif not d['project'].strip():self.fields['project'].setFocus()
            elif not d['title'].strip():self.fields['title'].setFocus()
            return True
        self.capture_dialog=CaptureDialog(self,commit)
        self.capture_dialog.show()

    def supporting19(self):
        if self.assessment or not self.persist() or not self.owner_ready():return
        if not self.data['evidence']:return self.feedback(tr('Add a test screenshot first.','请先添加正式测试截图。'))
        try:
            from supplement19 import Manager
            dlg=Manager(self)
            dlg.exec()
            dlg.deleteLater()
        except Exception as err:warning(self,err)

    def copy_delivery_message(self):
        from message15 import show_message
        show_message(self)

    def copy_md(self,compact=False):
        import sqlite3
        from privacy11 import catalog
        self.feedback('')
        if not self.persist() or not self.owner_ready():return
        try:
            # Bind the confirmed revision, client directory and aliases to
            # one transaction. Never touch the clipboard on a failed check.
            with self.store.db:
                self.store.db.execute('BEGIN IMMEDIATE')
                i=self.current
                saved=self.store.current(i)
                if not confirmed(saved) or any(saved.get(k)!=self.data.get(k)
                        for k in ('project','revision','receipt')):
                    raise ValueError(tr('Issue changed. Reopen it before copying.',
                                        '记录已变化，重新打开后再复制。'))
                names=catalog(self.store,saved['project'])
                text=summary(i,saved,forbidden=names,compact=True) if compact else summary(i,saved,forbidden=names)
                QApplication.clipboard().setText(text)
        except Exception as err:
            self.feedback(tr('Summary not copied.','未复制摘要。'))
            if isinstance(err,sqlite3.OperationalError) and ('locked' in str(err).lower() or 'busy' in str(err).lower()):
                return warning(self,tr('Workspace busy. Wait for saving to finish, then copy again.',
                                       '工作区正忙，等待保存完成后再复制。'))
            return warning(self,err)
        self.feedback(tr('English summary copied without images.','已复制英文模板摘要，未包含图片。'))

    def export(self,bundle):
        if not self.persist() or not self.owner_ready():return
        dlg=Delivery(self,bundle)
        if dlg.exec() and dlg.dest:
            self.statusText.setText(tr('Saved   ','已保存   ')+Path(dlg.dest).name)
            self.send_note18.setVisible(self.current in dlg.preview_ids)
        elif getattr(dlg,'edit_target',None):
            self.open_case(dlg.edit_target)
            key=getattr(dlg,'edit_field','')
            if key=='support' and self.current==dlg.edit_target:self.supporting19()
            if key in self.fields and self.current==dlg.edit_target:
                if self.form.isHidden():self.toggle_details()
                if key!='title':self.scroll.ensureWidgetVisible(self.fields[key])
                self.fields[key].setFocus()
            self.statusText.setText(tr('Edit this issue, then reopen Export and restore the same selection.',
                                       '修改后重新打开交付窗口，恢复同一批问题。'))
        dlg.deleteLater()

    def closeEvent(self,e):
        if self.assessment and self.assessment.dirty and not self.confirm(tr('Discard your unsaved assessment and close?','放弃未确认的判断并退出？')):
            e.ignore()
            return
        if self.persist():
            self.redraw.stop()
            if hasattr(self,'window_memory'):self.window_memory.save()
            from projects18 import remember
            try:remember(self)
            except Exception as err:warning(self,tr('Issue saved. Could not remember the window position. ','记录已保存，无法记住上次问题。')+str(err))
            if self.capture_dialog:self.capture_dialog.close()
            self.store.db.close()
            e.accept()
        else:e.ignore()


def launch():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--workspace',type=Path)
    parser.add_argument('--self-check',type=Path)
    parser.add_argument('--walkthrough',action='store_true')
    parser.add_argument('--extended',action='store_true')
    parser.add_argument('--ui',choices=['en','zh'])
    parser.add_argument('--layout-check',type=Path)
    parser.add_argument('--portrait',type=Path)
    parser.add_argument('--android-check',type=Path)
    parser.add_argument('--first-check',type=Path)
    parser.add_argument('--order-check',type=Path)
    parser.add_argument('--ticket-check',type=Path)
    for case in ('live19','client19','business19','display19','bay','stock','studio','saas','privacy15','scope16','first16','angle17','ui17','business18'):
        parser.add_argument('--'+case+'-check',type=Path)
    parser.add_argument('--multi-check',type=Path)
    args=parser.parse_args()
    app=QApplication(sys.argv[:1])
    app.setApplicationName('FrameLog')
    app.setStyle('Fusion')
    app.setFont(ui_font(13))
    if args.client19_check:
        from acceptance_client19 import run
        return run(app,Studio,args.client19_check.resolve(),args.ui or 'en')
    if args.live19_check:
        from acceptance_live19 import run
        return run(app,Studio,args.live19_check.resolve(),args.ui or 'en')
    if args.business19_check:
        from acceptance_business19 import run
        return run(app,Studio,args.business19_check.resolve(),args.ui or 'en')
    if args.display19_check:
        from acceptance_display19 import run
        return run(app,Studio,args.display19_check.resolve(),args.ui or 'en')
    if args.business18_check:
        from acceptance_business18 import run
        return run(app,Studio,args.business18_check.resolve(),args.ui or 'en')
    if args.angle17_check:
        from acceptance_angle17 import run
        return run(app,Studio,args.angle17_check.resolve(),args.ui or 'en')
    if args.ui17_check:
        from acceptance_ui17 import run
        import os as environ_os
        return run(args.ui17_check.resolve(),args.ui or 'en',float(environ_os.environ.get('QT_SCALE_FACTOR','1')))
    if args.scope16_check:
        from acceptance_scope16 import run
        return run(app,Studio,args.scope16_check.resolve(),args.ui or 'en')
    if args.first16_check:
        from acceptance_first16 import run
        return run(app,Studio,args.first16_check.resolve(),args.ui or 'en')
    if args.privacy15_check:
        from acceptance_project15 import run
        return run(app,Studio,args.privacy15_check.resolve(),args.ui or 'en')
    if args.saas_check:
        from acceptance_saas import run
        return run(app,Studio,args.saas_check.resolve(),args.ui or 'en')
    if args.bay_check:
        from acceptance_bay import run
        return run(app,Studio,args.bay_check.resolve(),args.ui or 'en')
    if args.stock_check:
        from acceptance_stock import run
        return run(app,Studio,args.stock_check.resolve(),args.ui or 'en')
    if args.studio_check:
        from acceptance_studio import run
        return run(app,Studio,args.studio_check.resolve(),args.ui or 'en')
    if args.ticket_check:
        from acceptance_ticket import run
        return run(app,Studio,args.ticket_check.resolve(),args.ui or 'en')
    if args.multi_check:
        from acceptance_multi import run
        return run(app,Studio,args.multi_check.resolve(),args.ui or 'en')
    if args.order_check:
        from acceptance_order import run
        return run(app,Studio,args.order_check.resolve(),args.ui or 'en')
    if args.first_check:
        from acceptance_first import run
        return run(app,Studio,args.first_check.resolve(),args.ui or 'en')
    if args.android_check:
        from acceptance_android import run
        return run(app,Studio,args.android_check.resolve(),args.ui or 'en')
    if args.portrait:
        from portrait5 import run
        return run(app,Studio,args.portrait.resolve(),args.ui or 'en')
    if args.layout_check:
        from acceptance_rc4 import layouts
        return layouts(app,Studio,args.layout_check.resolve(),args.ui)
    if args.self_check:
        init_language(args.self_check.resolve())
        if args.ui:
            from i18n import _select
            _select(args.ui)
        from acceptance import run
        return run(app,Studio,args.self_check.resolve(),args.walkthrough,args.extended)
    root=args.workspace or Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    try:
        root.mkdir(parents=True,exist_ok=True)
        init_language(root)
        lock=QLockFile(str(root/'studio.lock'))
        if not lock.tryLock(120):
            QMessageBox.information(None,'FrameLog',tr('Workspace already open. Check the taskbar.','当前工作区已打开，请检查任务栏。'))
            return 1
        studio=Studio(root/'cases.sqlite3',demo=False)
        from projects18 import resume
        try:resume(studio)
        except Exception as err:
            studio.feedback(tr('Could not resume the previous issue. ','未能恢复上次位置。')+str(err))
    except Exception as ex:
        QMessageBox.critical(None,tr('Could not start FrameLog','无法启动 FrameLog'),localize(ex))
        return 1
    from welcome16 import show_workspace
    show_workspace(studio)
    return app.exec()

if __name__=='__main__':sys.exit(launch())

