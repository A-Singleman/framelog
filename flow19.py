"""Bounded shortcuts for a live, explicitly started batch. No automatic approval."""
from collections import Counter
from copy import deepcopy
from PySide6.QtWidgets import QHBoxLayout, QWidget, QLabel, QPushButton, QSizePolicy
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from i18n import tr, bind_language
from theme14 import skin


def customer(w):
    from clients19 import binding
    return tuple(binding(w.store.db, w.data['project']))


def batch_current(w, queue):
    return queue.get('owner') == customer(w)


def forget(w, owner):
    """Drop every project-scoped convenience when the recipient changes."""
    if w.my_id and w.my_id[0]==owner:w.my_id=None
    if getattr(w,'identity19',None) and w.identity19[0]==owner:w.identity19=None
    for cache in (w.build_options,w.last_retest_build):
        for key in list(cache):
            if key[0]==owner:del cache[key]
    w.project_categories.pop(owner,None)
    if w.import_queue and w.import_queue['context'].get('project')==owner:
        w.import_queue=None
    if w.data.get('project')==owner:
        w.prior_regions=w.batch_anchor=None
        w.category19.hide()
        w.draw19.setChecked(False)
        w.project_action_labels()
        w.info()


def changed(a, b, regions):
    """Detect large visual shifts and smaller shifts within copied areas.
    A negative result never means safe. Compare bounded in-memory samples only.
    """
    import numpy as np
    if a.isNull() or a.size()!=b.size():return True
    def sample(im):
        # Keep the image alive until numpy owns a compact signed copy.
        raw=im.scaled(160,96,Qt.IgnoreAspectRatio,Qt.SmoothTransformation).convertToFormat(QImage.Format_RGB32)
        return np.frombuffer(raw.constBits(),np.uint8).reshape(96,160,4)[:,:,:3].astype(np.int16)
    delta=np.max(np.abs(sample(a)-sample(b)),axis=2)>32
    if delta.mean()>.045:return True
    for tool,x,y,r,t in regions:
        part=delta[int(y*96):int(t*96)+1,int(x*160):int(r*160)+1]
        if part.size and part.mean()>(.07 if tool=='mask' else .23):return True
    return False


def button(row, callback, main=False):
    b=QPushButton()
    b.setCursor(Qt.PointingHandCursor)
    b.setFocusPolicy(Qt.ClickFocus)
    b.setAutoDefault(False)
    b.setObjectName('soft' if main else 'link')
    skin(b,'padding:2px 5px;min-height:18px')
    b.clicked.connect(lambda checked=False:callback())
    row.addWidget(b)
    return b


def line(spacing=3):
    panel=QWidget()
    row=QHBoxLayout(panel)
    row.setContentsMargins(0,0,0,0)
    row.setSpacing(spacing)
    return panel,row


def categories(w, form):
    w.category19=QWidget()
    from PySide6.QtWidgets import QGridLayout
    g=QGridLayout(w.category19)
    g.setContentsMargins(0,0,0,0)
    g.setSpacing(3)
    w.recent19=[]
    def choose(i):
        values=w.category_history()
        if i<len(values) and values[i]==w.recent19[i].toolTip():w.use_category(i)
    for i in range(5):
        b=QPushButton()
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.ClickFocus)
        b.setAutoDefault(False)
        b.setObjectName('soft')
        skin(b,'padding:2px 3px;min-height:18px;font-size:12px')
        b.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        b.clicked.connect(lambda checked=False,i=i:choose(i))
        g.addWidget(b,i//3,i%3)
        w.recent19.append(b)
    form.addWidget(w.category19)
    w.category19.hide()


def setup(w):
    parent=w.board.parentWidget().layout()
    w.copied19=None
    w.alert19,row=line()
    w.alert19.hide()
    row.setContentsMargins(10,0,10,0)
    w.notice19=QLabel()
    w.notice19.setTextFormat(Qt.PlainText)
    w.notice19.setWordWrap(True)
    skin(w.notice19,'color:#924510;font-size:12px;font-weight:600')
    row.addWidget(w.notice19,1)
    w.redraw19=button(row,lambda:redraw(w),True)
    parent.insertWidget(parent.indexOf(w.board)+1,w.alert19)
    meta=parent.itemAt(parent.indexOf(w.alert19)+1).layout()
    w.copy_rule19=button(meta,lambda:copy_rule(w),True)
    w.copy_rule19.hide()
    w.draw19=button(meta,lambda:toggle(w))
    w.draw19.setCheckable(True)
    w.draw19.hide()
    w.board.edited.connect(lambda:follow(w))
    w.fields['project'].textChanged.connect(lambda: w.category19.hide())
    w.fields['category'].textEdited.connect(lambda: w.category19.hide())


def follow(w):
    """Advance only a sequence the tester enabled, never draw anything here."""
    if not w.draw19.isChecked() or w.board.mode!=0 or not w.batch_anchor:return
    from fast18 import anchor
    if anchor(w)!=w.batch_anchor:return
    tools=['mask','box','ignore']
    order=[m[0] for m in w.board.marks]
    if order==tools[:len(order)] and len(order)<3:w.tool(tools[len(order)])


def toggle(w):
    if w.import_queue:w.import_queue['sequence']=w.draw19.isChecked()
    if w.draw19.isChecked():follow(w)


def advance(w, queue):
    w.draw19.setChecked(bool(queue.get('sequence')))
    follow(w)
    options=w.category_history()
    for i,b in enumerate(w.recent19):
        name=options[i] if i<len(options) else ''
        b.setToolTip(name)
        b.setText(b.fontMetrics().elidedText(name,Qt.ElideMiddle,74).replace('&','&&'))
        b.setVisible(bool(name))
    w.category19.setVisible(bool(options and w.batch_anchor))


def copy_rule(w):
    from fast18 import copy_regions
    from workflow15 import begin
    if w.copy_rule19.isVisible() and copy_regions(w):begin(w,True)


def identify(w):
    j=w.index if w.board.mode else 0
    if not w.images or j>=len(w.data['evidence']):return
    return w.current,w.data['evidence'][j]['uid']


def copied(w, source):
    marks=deepcopy(w.board.marks)
    risk=changed(source,w.images[w.index if w.board.mode else 0],marks)
    w.copied19=identify(w),marks,risk
    refresh_notice(w)
    w.feedback(w.notice19.text())


def refresh_notice(w):
    current=w.copied19
    j=int(w.board.mode>0)
    on=bool(current and current[0]==identify(w) and current[1]==w.board.marks_by_image[j][:len(current[1])])
    w.alert19.setVisible(on)
    if not on:return
    n=Counter(m[0] for m in current[1])
    a,b,c=n['box'],n['mask'],n['ignore']
    check=tr('Layout may differ. Check placement','疑似布局变化，请核对位置') if current[2] else tr('Check copied areas','请核对套用区域位置')
    w.notice19.setText(check+tr(f'  ·  Marks {a}    Masks {b}    Ignored {c}',f'  ·  标注 {a}    遮挡 {b}    忽略 {c}'))
    w.notice19.setToolTip(tr('Only masks hide content. Verify every image before delivery.',
                             '只有遮挡会隐藏内容。请在交付前逐图复核。'))
    w.redraw19.setText(tr('Undo && redraw','撤销重画'))
    stack=w.board.stacks[j][0]
    w.redraw19.setVisible(bool(stack and not stack[-1]))


def redraw(w):
    refresh_notice(w)
    if not w.redraw19.isVisible():return
    if w.board.mode>=2:w.switch(1)
    if w.board.undo_stack and not w.board.undo_stack[-1]:
        w.board.undo()
        w.tool('mask')


def refresh(w, eligible):
    if not hasattr(w,'draw19'):return
    from fast18 import anchor
    on=bool(w.batch_anchor and anchor(w)==w.batch_anchor and
            w.board.mode==0 and not w.assessment and w.data['status']=='Draft')
    w.copy_rule19.setVisible(eligible and w.board.width()>=560)
    w.copy_rule19.setText(tr('Copy + assess','套用并判断'))
    w.copy_rule19.setToolTip(tr('Copy areas and assess against a requirement. Check every mask.    Ctrl+Alt+M',
                                  '套用区域后按需求判断。逐图核对遮挡。    Ctrl+Alt+M'))
    w.draw19.setVisible(on and (not eligible or w.draw19.isChecked()) and w.board.width()>=500)
    w.draw19.setText(tr('Redact → Mark → Ignore','遮挡 → 标注 → 忽略'))
    w.draw19.setToolTip(tr('Switch tools after each drag on each new image in this queue. Drag all three areas by hand.',
                            '本队列后续新图按顺序切换工具。每个区域都需手动绘制。'))
    refresh_notice(w)


def decision(owner, studio, usable, sign):
    """An explicit, named defect signature. No default choice or prefilled reviewer."""
    from panels import shortcut
    area,row=line()
    owner.body.insertWidget(owner.body.count()-1,area)
    identity=QLabel()
    identity.setTextFormat(Qt.PlainText)
    identity.setObjectName('detail')
    row.addWidget(identity,1)
    def offer(*_):
        candidate=usable()
        ready=bool(candidate and not owner.reviewer.text().strip() and studio.batch_anchor and
                   owner.d['decision']=='needs_context' and not owner.d['reviewer'] and not owner.quantity.isChecked() and
                   owner.source.currentData()=='requirement' and owner.verdict.currentData()=='needs_context' and
                   not owner.reason.toPlainText().strip() and owner.expected.toPlainText().strip() and
                   owner.actual.toPlainText().strip() and owner.basis.toPlainText().strip() and studio.import_queue)
        area.setVisible(ready)
        owner.session_sign.setVisible(not ready)
        if not ready:return
        identity.setText(tr('Defect · ','缺陷 · ')+candidate)
        owner.sign_defect19.setText(tr('Sign','签署'))
        owner.sign_defect_next19.setText(tr('Sign + next','签署并继续'))
        owner.sign_defect_next19.setVisible(owner.next_allowed)
        for i,b in enumerate((owner.sign_defect19,owner.sign_defect_next19)):
            desc=tr('Classify as defect and sign as ','判定为缺陷并署名 ')+candidate
            if i:desc+=tr(', then import the next image','，然后导入下一图')
            b.setAccessibleName(desc)
            b.setToolTip(desc+('    Alt+Shift+D' if i else '    Alt+D'))
    def submit(advance):
        offer()
        if area.isHidden() or not area.isVisible() or not owner.session_sign.isEnabled():return
        if advance and not owner.next_allowed:return
        try:
            current=batch_current(studio,studio.import_queue)
        except Exception as exc:
            from panels import warning
            return warning(studio,exc)
        if not current:
            from panels import warning
            forget(studio,studio.data['project'])
            offer()
            return warning(studio,tr('Client or order changed. Recheck the issue before signing.',
                                     '客户或订单已变化。请核对问题后再签署。'))
        owner.verdict.setCurrentIndex(owner.verdict.findData('defect'))
        sign(advance)
    owner.sign_defect19=button(row,lambda:submit(False),True)
    owner.sign_defect_next19=button(row,lambda:submit(True),True)
    owner.defect_id19=identity
    for edit in (owner.reviewer,owner.basis,owner.expected,owner.actual,owner.reason):
        edit.textChanged.connect(offer)
    for field in (owner.source,owner.verdict):field.currentIndexChanged.connect(offer)
    owner.quantity.toggled.connect(offer)
    shortcut(owner,'Alt+D',lambda:submit(False),True,repeat=False)
    shortcut(owner,'Alt+Shift+D',lambda:submit(True),True,repeat=False)
    bind_language(area,offer)
    offer()


def observed(d):
    """Explicit short-value transcription. Never select a conclusion here."""
    bar,row=line()
    index=d.form.indexOf(d.phrases18)
    d.form.removeWidget(d.phrases18)
    d.form.insertWidget(index,bar)
    def choose(b):
        if not b.isVisible() or d.result.isReadOnly() or d.result.toPlainText():return
        d.result.setPlainText(b.toolTip())
        d.result.setFocus()
    d.initial_value19=button(row,lambda:choose(d.initial_value19),True)
    d.expected_value19=button(row,lambda:choose(d.expected_value19),True)
    row.addStretch(1)
    d.quick_verdict19={key:button(row,lambda k=key:d.choose_result(k),True)
                       for key in ('persists','fixed')}
    row.addWidget(d.phrases18)
    def update(*_):
        vacant=not d.result.toPlainText() and not d.reviewer.text() and d.conclusion.currentData()=='uncertain'
        for key,b in d.quick_verdict19.items():
            b.setText(tr('Still fails','仍有问题') if key=='persists' else tr('Fixed','已修复'))
            b.setToolTip('Alt+P' if key=='persists' else 'Alt+F')
            b.setVisible(bool(d.result.toPlainText().strip() and d.conclusion.currentData()=='uncertain' and not d.reviewer.text()))
        for b,title,value in [(d.initial_value19,tr('Initial','初测'),d.d['actual']),
                              (d.expected_value19,tr('Expected','预期'),d.expected.toPlainText())]:
            enabled=bool(vacant and value.strip() and '<' not in value and value.isprintable() and b.fontMetrics().horizontalAdvance(value)<88)
            b.setVisible(enabled)
            b.setText(title+' · '+(value if enabled else '').replace('&','&&'))
            b.setToolTip(value if enabled else '')
    for x in (d.result,d.expected,d.reviewer):x.textChanged.connect(update)
    d.conclusion.currentIndexChanged.connect(update)
    bind_language(bar,update)
    update()


def layouts(d,row,studio,key):
    """Only for a two-layout requirement. Both choices remain explicit."""
    from fast18 import import_build
    d.layout_import19={}
    if d.initial_layout!='both' or not d.import_builds:return
    latest=next(iter(d.import_builds))
    def take(kind):
        if d.tested_layout() or not d.layout_choice.isEnabled():return
        if import_build(d,studio,key,latest) and not d.tested_layout():
            d.layout_choice.setCurrentIndex(d.layout_choice.findData(kind))
    for k in ('compact','wide'):
        d.layout_import19[k]=button(row,lambda k=k:take(k),True)
    def refresh(*_):
        on=(d.im.isNull() and not d.tested_layout() and d.material.currentIndex()==0 and
            not d.version.text() and d.env.text()==key[1])
        for k,b in d.layout_import19.items():
            title=tr('Compact','窄屏') if k=='compact' else tr('Wide','宽屏')
            b.setVisible(on)
            b.setText(title+' '+latest.replace('&','&&')+'…')
            b.setToolTip(tr('Choose an image and set the tested layout · ','选择截图并指定实测布局 · ')+title+' '+latest)
    d.version.textChanged.connect(refresh)
    d.conditions.textChanged.connect(refresh)
    d.layout_choice.currentIndexChanged.connect(refresh)
    d.env.textChanged.connect(refresh)
    d.material.currentIndexChanged.connect(refresh)
    bind_language(d,refresh)
    refresh()
