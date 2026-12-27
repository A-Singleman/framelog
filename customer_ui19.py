"""Client picker for independent local projects. No implicit name matching."""
from PySide6.QtWidgets import (QDialog,QHBoxLayout,QLabel,QLineEdit,QListWidget,QFormLayout,
                              QVBoxLayout,QInputDialog,QWidget)
from PySide6.QtCore import Qt,QSignalBlocker
from i18n import tr
from clients19 import binding,stamp,linked,rename,directory,ident,changed
from projects18 import profile

def populate(d):
    db=d.parent().store.db
    d.token19=stamp(db,d.owner)
    d.clients19=directory(db)
    with QSignalBlocker(d.picker):
        pick=d.picker
        pick.clear()
        pick.addItem(tr('New client · separate identity','新客户 · 独立身份'),'')
        for uid,name in d.clients19.items():
            pick.addItem(name+'   ·   '+uid[:8].upper(),uid)
        pick.addItem(tr('Unlink · keep the project','解除关联 · 保留本项目'),'-')
        pick.setCurrentIndex(max(0,pick.findData(ident(db,d.owner))))
    choose(d)

def choose(d):
    key=d.picker.currentData()
    line=d.inputs['client']
    db=d.parent().store.db
    line.setReadOnly(bool(key))
    if key:line.setText(d.clients19.get(key,''))
    else:line.setText(profile(db,d.owner).get('client','') if not ident(db,d.owner) else '')
    d.rename19.setEnabled(bool(key in d.clients19 and key==ident(db,d.owner)))
    d.peer19.clear()
    for n in linked(db,key):
        item=profile(db,n)
        d.peer19.addItem(n+'   ·   '+(item.get('order_ref') or '—'))
    d.peer19.setVisible(d.peer19.count()>0)
    d.help19.setText(tr('Unlinking keeps the local project and every signed issue. Save to apply.',
                        '解除关联会保留本地项目和签署记录，保存后生效。') if key=='-' else
        tr('Linked projects below share only the client name. Save to apply.','下列项目只共用客户名称。保存后生效。') if key else
        tr('Select an existing client above for repeat orders. The same name alone creates a separate identity.',
           '老客户请在上方选择已有客户。仅填写相同名称将新建独立客户。'))

def install(d,form):
    from panels import action,Choice
    d.picker=Choice()
    d.picker.setProperty('project19',True)
    d.picker.view().setTextElideMode(Qt.ElideMiddle)
    d.picker.view().setMinimumWidth(365)
    d.picker.setMinimumContentsLength(10)
    d.picker.setSizeAdjustPolicy(Choice.AdjustToMinimumContentsLengthWithIcon)
    box=QHBoxLayout()
    box.addWidget(d.picker,1)
    d.rename19=action('Rename…','改名…',lambda:edit_name(d))
    box.addWidget(d.rename19)
    form.insertRow(0,tr('Client link','关联客户'),box)
    d.help19=QLabel()
    d.help19.setWordWrap(True)
    d.help19.setTextFormat(Qt.PlainText)
    form.insertRow(1,'',d.help19)
    d.peer19=QListWidget()
    d.peer19.setFixedHeight(72)
    d.peer19.setTextElideMode(Qt.ElideMiddle)
    form.insertRow(3,'',d.peer19)
    d.picker.currentIndexChanged.connect(lambda *_:choose(d))
    populate(d)

def edit_name(d):
    from panels import warning
    store=d.parent().store
    db=store.db
    uid=d.picker.currentData()
    old=d.clients19[uid]
    if d.original!=d.values():return warning(d,tr('Save your project edits before renaming.','请先保存项目资料再改名。'))
    value,ok=QInputDialog.getText(d,tr('Rename client','客户改名'),
        tr(f'Change the display name for all {len(linked(db,uid))} linked projects.',
           f'修改全部 {len(linked(db,uid))} 个关联项目的客户显示名。'),text=old)
    if not ok or value.strip()==old:return
    try:
        if stamp(db,d.owner)!=d.token19:raise ValueError(changed())
        rename(store,uid,old,value)
        from flow19 import forget
        for project in linked(db,uid):forget(d.parent(),project)
        populate(d)
        d.original=d.values()
        d.tip.setText(tr('Name updated. Previous previews are no longer current.','已改名。原有预览已失效。'))
    except Exception as err:warning(d,err)

def create(w):
    from engine import new_case
    from workspace import approve_owner
    from panels import warning,action,shell
    if w.assessment or not w.persist():return
    dlg=QDialog(w)
    shell(dlg,'Create project','新建项目',540,300)
    dlg.ui_language.hide()
    name=QLineEdit()
    tag=QLineEdit()
    info=QLabel(tr('Each project has its own records. For the same project name, add the order ID as a local identifier.',
        '每个项目独立保存。项目重名时请填写订单编号作为本地标识。'))
    info.setWordWrap(True)
    info.setTextFormat(Qt.PlainText)
    dlg.body.addWidget(info)
    form=QFormLayout()
    form.addRow(tr('Project','项目'),name)
    form.addRow(tr('Order ID','订单编号'),tag)
    dlg.body.addLayout(form)
    prompt=QLabel()
    prompt.setWordWrap(True)
    prompt.setTextFormat(Qt.PlainText)
    dlg.body.addWidget(prompt)
    buttons=QHBoxLayout()
    dlg.body.addLayout(buttons)
    buttons.addStretch()
    buttons.addWidget(action('Cancel','取消',dlg.reject))
    def submit():
        from clients19 import put,profiles
        from privacy11 import _check,catalog
        try:
            title=name.text().strip()
            ref=tag.text().strip()
            if not title:raise ValueError(tr('Enter a project name.','请输入项目名称。'))
            owner=title+(' · '+ref if ref else '')
            db=w.store.db
            if owner in profiles(db) or any(d['project']==owner for _,d in w.store.list()):
                raise ValueError(tr('Already in this workspace. Use a unique order ID or open the existing project.',
                                    '本工作区已有该项目。请使用独立订单编号，或打开原项目。'))
            names=catalog(w.store,owner)
            _check(owner,names,tr('Project','项目'),'field')
            _check(ref,names,tr('Order ID','订单号'),'field')
            record=new_case()
            record.update(project=owner)
            approve_owner(record,'explicit')
            i=w.store.insert(record,[])
            dlg.accept()
            w.show_case(i)
            w.clear_filters()
            if ref:put(w.store,owner,dict(order_ref=ref,language='en'))
        except Exception as err:
            if dlg.isVisible():prompt.setText(str(err))
            else:warning(w,err)
    ok=action('Create project','新建项目',submit,True)
    buttons.addWidget(ok)
    ok.setDefault(True)
    name.setFocus()
    if dlg.exec():
        from projects18 import Project
        pane=Project(w)
        pane.tabs.setCurrentIndex(1)
        pane.exec()
        pane.deleteLater()
    dlg.deleteLater()
