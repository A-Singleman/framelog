"""Workspace controls and client wording. Layout preferences never hold project data."""
from pathlib import Path
import json
from html import escape
from PySide6.QtCore import Qt,QIODevice,QSaveFile,QRect,QTimer
from PySide6.QtGui import QColor,QPainter
from PySide6.QtWidgets import QWidget,QMenu,QStyle,QStyleOptionComboBox
from panels import Choice,translated,warning
from i18n import tr
from workspace import confirmed
from theme14 import colour, skin
from icons import icon
from provenance import code
from timeline6 import layout_name

WORKSPACES = (
    ('standard','Standard','标准工作台','panel','Ctrl+Alt+S'),
    ('focus','Focus evidence','专注看图','fit','Ctrl+Alt+F'),
    ('compare','Compare images','双图对比','side','Ctrl+Alt+D'),
    ('entry','Continuous entry','连续录入','addfile','Ctrl+Alt+E'),
)
BUSINESS = (
    ('impact','Business impact','业务影响','Who or what is affected?','会影响哪些用户或业务？'),
    ('action','Recommended action','建议措施','What should the client do next?','建议下一步做什么？'),
    ('workaround','Workaround','临时解决方案','An alternative until a fix is available','修复前可采用的替代方案'),
)
def queue_tip():
    return tr('One issue per image, in filename order. Reuse project, build and environment. '
              'Up to 60 images or 256 MiB decoded per batch.',
              '按文件名顺序逐图新建，沿用项目、版本和环境。每批最多 60 张或解码后 256 MiB。')+'    Ctrl+Shift+O'

EXTRA_KEYS = [
    ('Read full issue title','查看完整问题标题','F2'),
    ('Standard / compare / continuous entry','标准 / 双图对比 / 连续录入','Ctrl+Alt+S / D / E'),
    ('Copy full summary','复制完整摘要','Ctrl+Alt+C'),
    ('Business impact and actions','业务影响与建议','Ctrl+Alt+I'),
    ('Review project images','连续复核项目图片','Ctrl+Alt+R'),
    ('Queue images in this project','同项目逐图新建','Ctrl+Shift+O'),
    ('Assess against a requirement','按需求判断','Ctrl+1'),
    ('Request clarification','待客户确认','Ctrl+Shift+1'),
    ('Confirm with session ID','以本次授权署名确认','Alt+Enter'),
    ('Confirm and continue','以本次授权署名确认并继续','Alt+Shift+Enter'),
    ('Assess and open next queued image','保存判断并打开队列下一张','Ctrl+Shift+Enter'),
]
def read_layout(folder):
    """Ignore damaged files, invalid modes and dimensions outside the UI limits."""
    defaults = dict(mode='standard',left=0,right=0,list_hidden=False,details='auto')
    path=Path(folder)/'.framelog-layout'
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size>512:
            return defaults
        settings=json.loads(path.read_text('ascii'))
        if (isinstance(settings,dict) and settings.keys()==defaults.keys()
                and settings['mode'] in tuple(x[0] for x in WORKSPACES)
                and settings['details'] in ('auto','show','hide')
                and type(settings['list_hidden']) is bool
                and all(type(settings[k]) is int and (settings[k]==0 or a<=settings[k]<=b)
                        for k,a,b in [('left',198,400),('right',260,520)])):
            return settings
    except (OSError,ValueError,RecursionError):
        pass
    return defaults

def save_layout(w):
    path=Path(w.path).parent/'.framelog-layout'
    if not path.is_symlink():
        data=json.dumps(w.view_settings,separators=(',',':')).encode('ascii')
        f=QSaveFile(str(path))
        if f.open(QIODevice.WriteOnly) and f.write(data)==len(data) and f.commit():
            return True
    w.feedback(tr('Layout applies to this session only. Check workspace permissions.',
                  '本次布局暂无法保存，请检查工作区写入权限。'))
    return False

class PaneHandle(QWidget):
    """The layout retains fixed edge sizes. Only intentional dragging updates preferences."""
    origin=None
    def __init__(self,studio,key):
        super().__init__()
        self.studio=studio
        self.key=key
        self.setFixedWidth(5)
        self.setCursor(Qt.SplitHCursor)
        self.setAttribute(Qt.WA_Hover)
        studio.ui(self,'setToolTip','Drag to resize · Double-click to reset','拖动调整宽度，双击复位')

    def paintEvent(self,event):
        p=QPainter(self)
        edge='#527bf2' if self.origin is not None or self.underMouse() else '#dce1ea'
        p.fillRect(QRect(1 if self.origin is not None else 2,0,3 if self.origin is not None else 1,self.height()),QColor(colour(self,edge)))
        p.end()

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            pane=self.studio.side if self.key=='left' else self.studio.form
            self.origin=event.globalPosition().x(),pane.width()
            self.update()

    def mouseMoveEvent(self,event):
        if self.origin is None or not event.buttons()&Qt.LeftButton:return
        x,width=self.origin
        change=round(event.globalPosition().x()-x)
        new=width+change if self.key=='left' else width-change
        low,high=(198,400) if self.key=='left' else (260,520)
        self.studio.view_settings[self.key]=max(low,min(high,new))
        self.studio.fit_shell()

    def mouseReleaseEvent(self,event):
        if self.origin is not None:
            self.origin=None
            self.update()
            save_layout(self.studio)

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.origin=None
            self.studio.view_settings[self.key]=0
            self.studio.fit_shell()
            save_layout(self.studio)

class EvidenceSelector(Choice):
    """The popup retains the full reference. Closed text prioritises result and privacy."""
    def __init__(self,studio):
        super().__init__()
        self.studio=studio

    def visible_caption(self,raw,width):
        w=self.studio
        i=self.currentIndex()
        if i<0 or i>=len(w.images):return raw
        e=w.data['evidence'][i]
        ref=code(e,i)
        if e.get('pending'):
            # Candidates must never be mistaken for a signed round.
            return raw if self.fontMetrics().horizontalAdvance(raw)<=width else ref+'  '+tr('Local only','仅本机')
        from chronology10 import warning as clock
        caution=(tr('Check time','核对时间') if e['kind']=='retest' and clock(e) else
                 tr('History','补录') if e.get('intent')=='history' else '')
        state=translated(e.get('conclusion') or e['kind'])
        privacy=tr('Privacy checked','隐私已核') if e.get('reviewed') else tr('Review privacy','隐私待核')
        brief=tr('Checked','已核') if e.get('reviewed') else tr('Check','待核')
        version=e['version']
        layout=layout_name(e)
        compact=(tr('Failed','失败') if e.get('conclusion')=='persists' else state)
        for values in ((caution,version,layout,state,privacy),
                       (caution,version,layout,compact,privacy),
                       (caution,version,compact,privacy),
                       (caution,compact,privacy),
                       (caution,compact,brief)):
            text=ref+'    '+'  ·  '.join(filter(None,values))
            if self.fontMetrics().horizontalAdvance(text)<=width:return text
        return '  '.join(filter(None,(ref,caution,compact,brief)))

    def initStyleOption(self,option):
        super().initStyleOption(option)
        if hasattr(self,'studio') and hasattr(self.studio,'images') and self.width()>0:
            area=self.style().subControlRect(QStyle.CC_ComboBox,option,QStyle.SC_ComboBoxEditField,self)
            option.currentText=self.visible_caption(option.currentText,max(1,area.width()-9))

    def caption(self):
        option=QStyleOptionComboBox()
        self.initStyleOption(option)
        return option.currentText

class WorkspaceModes:
    """Manage local layout state independently of case or business decisions."""
    def setup_layout(self):
        self.view_settings=read_layout(Path(self.path).parent)
        self.workspace_mode='standard'
        self.previous_mode='standard'
        self.focus_canvas=False
        self._open_form=False
        self._open_side=False
        self._layout_ready=False

    def restore_layout(self):
        self._layout_ready=True
        mode=self.view_settings['mode']
        if mode=='compare' and len(self.images)<2:mode='standard'
        if mode=='focus' and not self.images:mode='standard'
        self.set_workspace_mode(mode,remember=False)
        if not self.images and self.form.isHidden():
            self._open_form=True
            self.fit_shell()

    def set_workspace_mode(self,mode,*,remember=True):
        if self.assessment:return
        if mode not in tuple(item[0] for item in WORKSPACES):raise ValueError(mode)
        if mode=='compare' and len(self.images)<2:
            self.feedback(tr('Add a second image to compare with the initial image.',
                             '添加第二张图片后可与初测证据并排对比。'))
            return
        if mode in ('focus','compare') and self.workspace_mode not in ('focus','compare'):
            self.previous_mode=self.workspace_mode
        self.workspace_mode=mode
        self.focus_canvas=mode=='focus'
        self._open_form=self._open_side=False
        if mode=='standard' and remember:
            self.view_settings.update(list_hidden=False,details='auto')
        if mode=='compare':
            if self.index>=len(self.images):
                self.bind(len(self.images)-1)
            self.switch(4)
        elif self.board.mode>=2:
            self.switch(1)
        self.fit_shell()
        self.info()
        if remember:
            self.view_settings['mode']=mode
            if mode=='entry':
                self.fields['title' if confirmed(self.data) else 'project'].setFocus()
            elif mode in ('compare','focus'):
                self.board.setFocus()
            save_layout(self)

    def toggle_focus(self):
        if self.assessment:return
        if self.focus_canvas:
            mode=self.previous_mode
            if mode=='standard':
                # Restore custom edge visibility rather than forcing a fresh layout.
                self.set_workspace_mode(mode,remember=False)
                self.view_settings['mode']=mode
                save_layout(self)
            else:self.set_workspace_mode(mode)
        else:self.set_workspace_mode('focus')

    def setup_project_actions(self,side):
        self.batch_entry=self.action(self.queue_images,'import','Batch import','批量导入','link')
        self.project_check=self.action(self.review_project,'review','Project review','项目复核','soft')
        for button in (self.batch_entry,self.project_check):
            skin(button,'padding:4px 5px')
            side.addWidget(button)
        self.project_counts=(None,0,0)

    def refresh_project_actions(self,images):
        # Use the existing unfiltered project snapshots. Never include local candidates.
        project=self.data['project'] if confirmed(self.data) else None
        total,waiting=images.get(project,(0,0))
        self.project_counts=(project,total,waiting)
        self.project_action_labels()

    def project_action_labels(self):
        available=confirmed(self.data) and not self.data.get('sample')
        project,total,waiting=self.project_counts
        active=available and self.data['project']==project
        self.project_check.setEnabled(bool(active and total))
        caption=tr('Project review','项目复核')
        if active and waiting:
            pending=tr(f' · {waiting} left',f' · 待查 {waiting} 张')
            if self.project_check.fontMetrics().horizontalAdvance(caption+pending)>158:
                pending=f' · {waiting}'
            caption+=pending
        self.project_check.setText(caption)
        self.project_check.setAccessibleName(tr(f'Review project images, {waiting} unchecked',f'项目复核，待复核 {waiting} 张') if active else tr('Project review','项目复核'))
        self.project_check.setToolTip(
            (tr(f'{waiting} of {total} unchecked, including filtered issues. Start review to require '
                'each image to be checked before export.',
                f'共 {total} 张，待复核 {waiting} 张，含筛选外的问题。开始后须逐张确认才能导出对应问题。')
             if active and total else tr('Add evidence to a confirmed project to review it here.',
                                        '确认项目并添加证据后可在这里连续复核。'))+'   Ctrl+Alt+R')
        self.batch_entry.setEnabled(available)
        queue=getattr(self,'import_queue',None)
        left=len(queue['images']) if queue and available and queue['context']==self.reusable_context() else 0
        for button in (self.batch_entry,self.queue_shortcut):
            button.setText(tr('Next image','下一张')+f'  ·  {left}' if left else
                           tr('Batch import','批量导入') if button is self.batch_entry else tr('Queue images','逐图新建'))
            button.setAccessibleName(button.text())
            button.setToolTip(queue_tip())
        mobile=bool(self.data['evidence'] and self.data['evidence'][0].get('android'))
        self.next_case.setToolTip((tr('Reuse this project. Capture the new device details with the next image.',
                                      '沿用项目。下次截图时重新获取设备信息。') if mobile else
                                   tr('Start another issue with this project, build and environment.',
                                      '沿用当前项目、版本和环境，新建一条问题。'))+'    Ctrl+Shift+N')

    def set_edges(self):
        if not self._layout_ready:return
        size=self.width()
        options=self.view_settings
        mode=self.workspace_mode
        hidden=mode in ('focus','compare')
        right=options['details']
        slim=size<1150 and self.has_retest()
        show_details=(mode=='entry' or (not hidden and (right=='show' or right=='auto' and not slim)))
        show_list=not hidden and (mode=='entry' or not options['list_hidden'])
        if self._open_form:show_details=True
        if self._open_side:show_list=True
        self.detail_toggle.setChecked(not show_details)
        self.focus_button.setChecked(self.focus_canvas)
        show_details=bool(self.assessment) or show_details
        if self.assessment and size<1050:show_list=False
        self.form.setVisible(show_details)
        self.side.setVisible(show_list)
        self.left_grip.setVisible(show_list and not self.assessment)
        self.right_grip.setVisible(show_details and not self.assessment)
        # Keep canvas usable after moving a previously wide window to a smaller screen.
        left=options['left'] or (198 if size<1040 else 230 if size<1230 else min(360,size//5))
        right=options['right'] or max(260,min(420,int(size*.239)))
        if self.assessment:right=330 if size<1140 else 395
        room=size-410
        self.side.setFixedWidth(min(left,max(198,room-(right if show_details else 0))))
        self.form.setFixedWidth(min(right,max(260,room-(self.side.width() if show_list else 0))))
        self.mode_button.setText(tr(*next((en,cn) for key,en,cn,_,_ in WORKSPACES if key==mode))
                                 if size>=1140 else tr({'standard':'Layout','focus':'Focus','compare':'Compare','entry':'Entry'}[mode],
                                                        {'standard':'布局','focus':'专注','compare':'双图','entry':'连录'}[mode]))
        self.mode_button.setEnabled(not self.assessment)
        self.focus_button.setEnabled(not self.assessment)
        self.batch_entry.setVisible(mode!='entry')
        self.queue_shortcut.setVisible(mode=='entry')
        self.queue_shortcut.setEnabled(confirmed(self.data))

    def current_layout(self):
        # For a newly created issue, reveal required fields without forgetting
        # the user's reading preference for other cases.
        if not self._layout_ready:return
        self._open_form=not self.images and self.workspace_mode=='standard'
        if ((self.workspace_mode=='compare' and len(self.images)<2)
                or (self.workspace_mode=='focus' and not self.images)):
            self.workspace_mode='standard'
            self.focus_canvas=False
            self._open_form=True
        self.fit_shell()

    def toggle_side(self):
        if self.assessment:return
        default=self.side.isHidden()
        if self.workspace_mode!='standard':
            self._open_side=default
            if not default and self.workspace_mode=='entry':
                self.workspace_mode='standard'
                self.view_settings.update(mode='standard',list_hidden=True)
                save_layout(self)
        else:
            self._open_side=False
            self.view_settings['list_hidden']=not default
            save_layout(self)
        self.fit_shell()

    def toggle_details(self):
        if self.assessment:return
        default=self.form.isHidden()
        if self.workspace_mode!='standard':
            self._open_form=default
            if not default and self.workspace_mode=='entry':
                self.workspace_mode='standard'
                self.view_settings.update(mode='standard',details='hide')
                save_layout(self)
        else:
            self._open_form=False
            self.view_settings['details']='show' if default else 'hide'
            save_layout(self)
        self.fit_shell()

    def workspace_actions(self):
        menu=self.mode_button.menu()
        menu.clear()
        for mode,en,cn,glyph,key in WORKSPACES:
            action=menu.addAction(icon(glyph,colour(self,'#303d53')),tr(en,cn)+'\t'+key)
            action.setCheckable(True)
            action.setChecked(self.workspace_mode==mode)
            action.triggered.connect(lambda _,key=mode:self.set_workspace_mode(key))
            if mode=='compare' and len(self.images)<2:action.setEnabled(False)
        menu.addSeparator()
        for label,callback in [
            (tr('Toggle issues','折叠或展开列表')+'\tCtrl+B',self.toggle_side),
            (tr('Toggle issue details','折叠或展开问题详情')+'\tCtrl+Shift+B',self.toggle_details),
            (tr('Reset panel widths','恢复默认栏宽'),self.reset_widths)]:
            menu.addAction(label,callback)

    def reset_widths(self):
        self.view_settings.update(left=0,right=0)
        self.fit_shell()
        save_layout(self)

    def refresh_copy_menu(self):
        self.copy_menu.clear()
        for en,cn,key,callback in [
                ('Copy short ticket','复制精简英文工单','Ctrl+Shift+C',lambda:self.copy_md(True)),
                ('Copy full summary','复制完整英文摘要','Ctrl+Alt+C',self.copy_md),
                ('Copy delivery message…','复制交付消息…','',lambda:self.copy_delivery_message())]:
            self.copy_menu.addAction(tr(en,cn)+'\t'+key,callback)

    def business_label(self):
        n=sum(bool(self.fields[k].toPlainText().strip()) for k,*_ in BUSINESS)
        self.business_button.setText(tr('Impact and actions','业务影响与建议')+(f'  ·  {n}/3' if n else ''))
        self.business_button.setToolTip(tr('Optional client-facing details · Ctrl+Alt+I','选填，写入客户报告 · Ctrl+Alt+I'))

    def edit_business(self):
        if self.assessment:return
        if self.form.isHidden():self.toggle_details()
        self.business_button.setChecked(True)
        self.business_section.show()
        field=self.fields['impact']
        field.setFocus()
        # Wait until the scroll area has recomputed its range. Don't scroll
        # a different case or override a quick return to a required field.
        current=self.current
        def reveal():
            if self.current==current and self.business_section.isVisible() and field.hasFocus():
                top=self.business_section.mapTo(self.scroll.widget(),self.business_section.rect().topLeft()).y()
                self.scroll.verticalScrollBar().setValue(top-6)
        QTimer.singleShot(0,field,reveal)

    def prepare_business_menu(self,menu,key):
        menu.clear()
        if self.data.get('sample'):
            menu.addAction(tr('Not available in a sample','演练样例不可复用')).setEnabled(False)
            return
        if not confirmed(self.data):
            menu.addAction(tr('Confirm the project first','请先确认项目归属')).setEnabled(False)
            return
        if not self.persist() or not self.owner_ready():return
        owner=self.data['project']
        dest=self.current
        try:rows=self.store.list()
        except Exception as err:
            warning(self,err)
            return
        seen=set()
        for i,d in rows:
            if (i==dest or d.get('sample') or not confirmed(d) or d['project']!=owner
                    or not isinstance(d.get(key),str) or not d[key].strip() or d.get('transfers')):continue
            value=d[key]
            if value in seen:continue
            seen.add(value)
            text=' '.join(value.split())
            short=menu.fontMetrics().elidedText(text,Qt.ElideRight,340).replace('&','&&')
            item=menu.addAction(f'FL-{i:04}  ·  '+short)
            item.setToolTip('<qt>'+escape(value).replace('\n','<br>')+'</qt>')
            item.triggered.connect(lambda _,i=i,t=value,r=d.get('revision'):
                                   self.insert_business(dest,owner,i,r,key,t))
            if len(seen)>=12:break
        if not seen:menu.addAction(tr('No other entries in this project','当前项目未填写过此项')).setEnabled(False)

    def insert_business(self,dest,owner,src,revision,key,text):
        if (self.current!=dest or self.data.get('sample') or not confirmed(self.data) or self.data['project']!=owner
                or not self.owner_ready()):return
        try:
            row=self.store.current(src)
            if (not confirmed(row) or row['project']!=owner or row.get('revision')!=revision
                    or row.get('sample') or row.get('transfers') or row.get(key)!=text):
                raise ValueError(tr('This text changed. Open the list again.','来源文字已变更，请重新选择。'))
        except Exception as err:
            warning(self,err)
            return
        field=self.fields[key]
        field.setFocus()
        # Add to existing wording. Never silently override a note or any test facts.
        field.appendPlainText(text)
