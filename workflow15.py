"""Explicit, session-only productivity controls. No signature or image on a timer."""
from collections import deque
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QFileDialog, QPushButton

from engine import read_image
from i18n import tr,bind_language
from workspace import confirmed


def setup(w):
    import fast18
    fast18.setup(w)
    w.my_id=None
    w.import_queue=None
    for seq,fn in [('Ctrl+Alt+R',w.review_project), ('Ctrl+Shift+O',w.queue_images),
                   ('Ctrl+1',lambda:begin(w,True)), ('Ctrl+Shift+1',lambda:begin(w,False))]:
        k=QShortcut(QKeySequence(seq),w)
        k.setAutoRepeat(False)
        k.activated.connect(fn)
        w.hot.append(k)


def session_project(d):
    return d['project'] if confirmed(d) and not d.get('sample') else None


def check_session(w):
    w.prior_regions=w.batch_anchor=None
    w.category19.hide()
    w.copied19=None
    project=session_project(w.data)
    if w.my_id and w.my_id[0]!=project:w.my_id=None
    if w.import_queue and w.import_queue['context']!=w.reusable_context():
        w.import_queue=None


def begin(w,requirement):
    if w.assessment or w.fields['status'].currentData()!='Draft':return
    w.record_assessment()
    if w.assessment:
        if requirement:w.assessment.select_requirement()
        else:w.assessment.conditions.setFocus()


def install_signer(owner,row,*,retest=False):
    """Alias is user-entered for this session only. Never prefill or infer from signed records."""
    from panels import shortcut
    studio=owner.parentWidget() if retest else owner.window()
    if not hasattr(studio,'my_id'):return
    project=session_project(owner.d)
    if not project:return
    owner.sign_notice.bind_workspace(studio,project)
    field=owner.reviewer
    button=owner.session_sign=QPushButton()
    button.setAutoDefault(False)
    button.setFocusPolicy(Qt.ClickFocus)
    button.setObjectName('link')
    row.addWidget(button)
    owner.typed_id=None

    def active():
        return (session_project(studio.data)==project and studio.fields['project'].text()==project
                and studio.current==anchor)

    anchor=studio.current
    def usable():
        item=studio.my_id
        return item[1] if item and item[0]==project and active() else ''

    def entered(text):
        owner.typed_id=text.strip()
        if usable() and usable()!=owner.typed_id:studio.my_id=None
        refresh()

    def refresh(*_):
        typed=field.text().strip()
        candidate=usable()
        if candidate and not typed:
            from layout11 import layout_label
            same=retest and hasattr(owner,'sign_same') and not owner.sign_same.isHidden()
            label=(tr('Sign ','签署')+layout_label(owner.initial_layout)+' · ') if same else tr('Sign · ','署名 · ')
            button.setText(label+candidate.replace('&','&&'))
            button.setToolTip(tr('Sign this decision as ','以此身份签署本次结果 ')+candidate+
               '   Alt+Enter\n'+tr('Type a different ID to replace it.','输入其他署名即可清除。'))
            button.setEnabled(True)
        else:
            enabled=bool(typed and owner.typed_id==typed and typed.isprintable() and
                         not owner.sign_notice.invalid() and button.fontMetrics().horizontalAdvance(typed)<=(184 if retest else 78))
            button.setText(tr('Forget','清除') if typed and candidate==typed else tr('My ID','设为本人'))
            button.setToolTip(tr('Forget my ID for this project.','清除此项目的本次署名。') if typed and candidate==typed
                else tr('Remember this ID until you leave this project. Click Sign or press Alt+Enter to sign each time.',
                        '仅在本次项目会话记住此署名。每次签署需点击署名按钮或按 Alt+Enter。'))
            button.setEnabled(enabled)

    def sign(advance=False):
        candidate=usable()
        if not candidate or field.text().strip() or owner.sign_notice.invalid():return
        from flow19 import customer,forget
        from panels import warning
        try:
            bound=getattr(studio,'identity19',None)
            if bound and bound!=(project,customer(studio)):
                forget(studio,project)
                refresh()
                return warning(studio,tr('Client or order changed. Recheck the issue and enter your ID again.',
                                         '客户或订单已变化。请核对问题并重新输入署名。'))
        except Exception as exc:
            return warning(studio,exc)
        if not retest and owner.verdict.currentData()=='needs_context':return
        if advance and (retest or not owner.next_allowed):return
        if retest and not owner.ok.isEnabled():return
        same=retest and owner.sign_same.isVisible()
        if same:
            from layout11 import layout_label
            if layout_label(owner.initial_layout) not in button.text():return
        if not button.isVisible() or not button.isEnabled():return
        # Check again here in case another window registered a new project or alias.
        from privacy11 import _check,catalog
        try:_check(candidate,catalog(studio.store,project),tr('Reviewer','判定人'),'field')
        except Exception as exc:
            studio.my_id=None
            refresh()
            owner.sign_notice.setText(str(exc))
            owner.sign_notice.show()
            return
        # Populate the blank editor only while responding to this explicit action.
        # Never leave a pending signature behind on a validation or write failure.
        field.setText(candidate)
        try:
            if same:owner.use_initial_layout()
            elif retest:owner.apply()
            else:owner.apply(advance)
        finally:
            if owner.isVisible() and field.text()==candidate:field.clear()

    if not retest and getattr(studio,'import_queue',None):
        from theme14 import skin
        nxt=owner.sign_next=QPushButton()
        nxt.setAutoDefault(False)
        nxt.setFocusPolicy(Qt.ClickFocus)
        nxt.setObjectName('primary')
        skin(nxt,'padding:5px 8px')
        owner.footer.addWidget(nxt)
        def sync_next(*_):
            candidate=usable()
            ready=bool(candidate and not field.text().strip() and studio.import_queue and
                       owner.next_allowed and owner.verdict.currentData()!='needs_context')
            owner.next_button.setVisible(not ready)
            nxt.setVisible(ready)
            name=candidate if ready else ''
            title=tr('Sign + next · ','署名并继续 · ')+name
            nxt.setAccessibleName(title)
            if nxt.fontMetrics().horizontalAdvance(title)>140:
                title=tr('Sign · ','署名 · ')+name+'  →'
            nxt.setText(title.replace('&','&&'))
            nxt.setToolTip(tr('Sign as this reviewer and open the next image.    Alt+Shift+Enter',
                              '以此身份签署并打开下一张图。    Alt+Shift+Enter'))
        nxt.clicked.connect(lambda:sign(True))
        field.textChanged.connect(sync_next)
        owner.verdict.currentIndexChanged.connect(sync_next)
        bind_language(nxt,sync_next)
        sync_next()
        from flow19 import decision
        decision(owner,studio,usable,sign)

    def choose():
        name=field.text().strip()
        if not name:return sign()
        if not active() or owner.typed_id!=name or not owner.sign_notice.allow():return
        from flow19 import customer
        try:studio.identity19=(project,customer(studio))
        except Exception as exc:
            from panels import warning
            return warning(studio,exc)
        studio.my_id=None if usable()==name else (project,name)
        refresh()

    field.textEdited.connect(entered)
    field.textChanged.connect(refresh)
    field.textChanged.connect(lambda s: setattr(owner,'typed_id',None) if not s else None)
    button.clicked.connect(choose)
    for suffix in ('Return','Enter'):
        shortcut(owner,'Alt+'+suffix,sign,True,repeat=False)
        if not retest:shortcut(owner,'Alt+Shift+'+suffix,lambda:sign(True),True,repeat=False)
    if retest:owner.refresh_sign=refresh
    bind_language(button,refresh)
    refresh()


def queue_images(w,*,advance=False):
    """Explicit per-image triage, bound to one confirmed project, initial build and environment."""
    from panels import warning
    if w.assessment or not w.persist() or not w.owner_ready():return
    project=session_project(w.data)
    context=w.reusable_context()
    if (not project or not context.get('version','').strip() or not context.get('environment','').strip()
            or (w.capture_dialog and w.capture_dialog.isVisible())):
        w.feedback(tr('Finish capture and enter a project, initial build and environment first.',
                      '请先结束取证并确认项目、初测构建和环境。'))
        return
    if w.import_queue and w.import_queue['context']!=context:
        w.import_queue=None
        w.project_action_labels()
        w.feedback(tr('Project or build changed. Queue cleared.','项目或构建变化，已清空待导入队列。'))
        return
    anchor=(w.current,w.data.get('revision'))
    from flow19 import customer,batch_current
    try:
        bound=customer(w)
    except Exception as exc:
        return warning(w,exc)
    if not w.import_queue:
        if advance:return
        names,_=QFileDialog.getOpenFileNames(w,
            tr('One issue per image, by filename  ·  ','按文件名每图新建一条问题  ·  ')+project+'  /  '+context['version'],
            '',tr('Images (*.png *.jpg *.jpeg *.bmp)','图片 (*.png *.jpg *.jpeg *.bmp)'))
        if not names:return
        if len(names)>60:
            return warning(w,tr('Choose up to 60 images at a time.','一次最多可选 60 张图片。'))
        # Freeze decoded pixels before the first import. Never read a delayed path
        # from a different folder or import a replacement with the same filename.
        pending=deque()
        total=0
        try:
            for name in sorted(names,key=lambda f:(Path(f).name.casefold(),f)):
                image=read_image(name)
                total+=image.sizeInBytes()
                if total>256*1024*1024:
                    return warning(w,tr('Over 256 MiB decoded. Select fewer images.',
                                        '解码后超过 256 MiB，请减少图片数量。'))
                pending.append(image)
        except Exception as exc:
            return warning(w,exc)
        w.import_queue=dict(context=context,images=pending,owner=bound)
        w.project_action_labels()
    queue=w.import_queue
    try:
        owner=w.store.current(w.current)
        if (not batch_current(w,queue) or (w.current,w.data.get('revision'))!=anchor or w.dirty or context!=w.reusable_context() or w.fields['project'].text()!=project or
                session_project(owner)!=project or owner.get('revision')!=w.data.get('revision') or
                any(owner.get(key)!=val for key,val in context.items())):
            w.import_queue=None
            w.project_action_labels()
            return warning(w,tr('The active issue changed. Select the images again.',
                                '当前问题发生变化，请重新选择图片。'))
        image=queue['images'][0]
        previous=w.current
        import fast18
        prior=fast18.previous(w,queue)
        if not w.images and not any(w.data.get(k) for k in ('title','steps','actual','basis','reviewer','history')) and w.data['status']=='Draft':
            w.replace(image)
        else:
            w.image_case(image,'Import')
            if previous==w.current:return
        if w.dirty or not w.images or w.images[0]!=image:return
        queue['images'].popleft()
        fast18.advance(w,queue,prior)
        left=len(queue['images'])
        if not left:w.import_queue=None
        w.project_action_labels()
        w.feedback(tr(f'Image added  ·  {left} waiting. Next image  /  Ctrl+Shift+O' if left else 'Queue complete.',
                      f'已导入一张，待导入 {left} 张。点击下一张或按 Ctrl+Shift+O。' if left else '图片队列完成。'))
    except Exception as exc:
        warning(w,exc)
