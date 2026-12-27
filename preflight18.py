"""Fast selection checks. The final generator and save transaction revalidate live inputs."""
from html import escape
from PySide6.QtCore import Qt,QSignalBlocker,QTimer,QMargins
from PySide6.QtWidgets import QDialog,QListWidget,QListWidgetItem,QHBoxLayout,QLabel
from i18n import tr
from workspace import confirmed,pending_reviews,validate_state
from projects18 import profile,unchecked
from privacy11 import check_fields,catalog,note_text
from publication import _numbered,_client_view,_limited

def findings(dlg):
    owner=dlg.project
    ids=dlg.selected()
    store=dlg.studio.store
    from clients19 import for_delivery,changed
    names=for_delivery(store,owner,dlg.presentation)
    if getattr(dlg,'link19',names.link_stamp)!=names.link_stamp:yield (0,None,'',changed())
    client=profile(store.db,owner).get('client') or owner
    if dlg.presentation and dlg.presentation.client:client=dlg.presentation.client
    dest='   /   '.join(dict.fromkeys([client,owner,dlg.lang.currentText()]))
    yield (2,None,'',dest)
    if not ids:
        yield (0,None,'',tr('Select at least one issue.','请先选择问题。'))
        return
    try:
        check_fields([],dlg.scope.text(),names,'Scope')
        if dlg.presentation:dlg.presentation.validate(owner,names)
        for name,blob in dlg.config()[3]:note_text(name,blob,names)
    except ValueError as e:yield (0,None,'',str(e))
    if not dlg.scope.text().strip():yield (1,None,'scope',tr('Describe the scope of this delivery.','建议说明本次交付的测试范围。'))
    from supplement19 import count,stale
    for i in ids:
        try:
            count(store,i,names)
            if stale(store,i):yield (1,i,'support',tr('Previous supporting items stay local. Review replacements for this assignment.',
                    '旧关联的补充材料仅保留在本机。请检查当前归属是否需要重新添加。'))
        except ValueError as exc:yield (0,i,'support',str(exc))
        d=dlg.meta[i]
        if not confirmed(d) or d['project']!=owner:
            yield (0,i,'project',tr('Owner changed. Reopen export.','归属已变化，请重新打开交付。'))
            continue
        try:
            validate_state(d)
            check_fields([(i,d)],'',names,tr('Report','报告'))
        except ValueError as e:yield (0,i,'',str(e))
        for k,en,zh in [('title','Title','标题'),('environment','Environment','环境'),('steps','Steps','复现步骤'),
                       ('expected','Expected result','预期结果'),('actual','Initial result','初测实际')]:
            if not d.get(k,'').strip():
                yield (int(k=='expected' and d.get('decision')=='needs_context'),i,k,tr(en+' is missing.',zh+'未填写。'))
        if not d['evidence'] or d['evidence'][0]['kind']!='initial':
            yield (0,i,'',tr('Add the initial screenshot.','请添加初测截图。'))
        elif pending_reviews(d):
            for uid,ref in pending_reviews(d):
                yield (0,i,'image:'+uid,ref+' · '+tr('Privacy review needed. Inspect the image and confirm the masks.', '还未复核。请检查图片与遮挡，再确认。'))
        elif unchecked(d):
            yield (1,i,'',tr('Check unreviewed images for sensitive details.','建议核查未经确认的图片是否有敏感信息。'))
        if d['status']=='Draft':yield (1,i,'title',tr('Draft included. It has no final decision.','已包含草稿，尚无正式结论。'))
        clean=_client_view(_numbered(d))
        result=clean['_outcome']
        if clean['_timing'] or d.get('verification_invalid'):
            yield (1,i,'',tr('Check the evidence timeline. Do not rely on invalid rounds.','请核对证据时间线，异常轮次不可作为结案依据。'))
        if result.gap or result.conflict or result.held:
            from facts16 import describe
            detail=describe(clean,result,tr('en','zh'))
            yield (1,i,'',tr('Verify the target and remaining conditions. ','请核对目标版本和未满足的条件。')+detail)
        if _limited(result):
            reason=(result.scope or {}).get('reason','').strip()
            yield (1 if reason else 0,i,'',tr('Scope exception','限定范围')+'   ·   '+(reason or tr('Missing reason','缺少理由')))

class Checks(QDialog):
    def __init__(self,dlg):
        from panels import shell,action
        from supplement19 import count
        from letter16 import category
        from clients19 import for_delivery,ident
        super().__init__(dlg)
        self.outcome=None
        items=list(findings(dlg))
        flags=sorted([row for row in items if row[0]<2],key=lambda a:a[0])
        errors=sum(r==0 for r,*_ in flags)
        ids=dlg.selected()
        shell(self,'Delivery checks','交付前检查',735,490 if flags else 355)
        self.ui_language.hide()
        self.context.setText(tr(f'{errors} required   /   {len(flags)-errors} to review',f'必须处理 {errors}    建议核对 {len(flags)-errors}') if flags else tr('Ready for preview','可生成预览'))
        store=dlg.studio.store
        owner=dlg.project
        p=profile(store.db,owner)
        uid=ident(store.db,owner)
        tag='  ·  '+uid[:8].upper() if uid else ''
        client=(dlg.presentation and dlg.presentation.client) or p.get('client') or tr('Not specified','未填写')
        docs=[dlg.meta[i] for i in ids]
        total=sum(not e.get('pending') for d in docs for e in d['evidence'])
        reviewed=total-sum(unchecked(d) for d in docs)
        n=images=0
        names=for_delivery(store,owner,dlg.presentation)
        for i in ids:
            try:
                a,b=count(store,i,names)
                n+=a
                images+=b
            except ValueError:pass
        active=sum(category(_client_view(_numbered(d))) not in ('verified','limited','expected') for d in docs)
        def line(text,em=False):
            lab=QLabel(text)
            lab.setTextFormat(Qt.PlainText)
            lab.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lab.setWordWrap(True)
            if em:
                font=lab.font()
                font.setBold(True)
                lab.setFont(font)
            self.body.addWidget(lab)
        order=p.get('order_ref') or '—'
        line(tr('Client   ','客户   ')+client+tag+'     /     '+tr('Order   ','订单   ')+order,True)
        line(tr('Project   ','项目   ')+owner)
        line(dlg.format.currentText()+'     ·     '+dlg.lang.currentText())
        line(tr(f'{len(ids)} issues   ·   {active} open   ·   {n} supporting items   ·   {len(dlg.config()[3])} text attachments',
                f'{len(ids)} 条问题    ·    未关闭 {active} 条    ·    补充材料 {n} 份    ·    文本附件 {len(dlg.config()[3])} 份'),True)
        line(tr(f'Images reviewed   {reviewed+images} / {total+images}    ·    Local candidates excluded',
                f'图片已复核   {reviewed+images} / {total+images}    ·    本地候选图不交付'))
        self.rows=QListWidget()
        self.rows.setWordWrap(True)
        self.rows.setSpacing(3)
        self.body.addWidget(self.rows,1)
        self.rows.itemDoubleClicked.connect(self.go)
        for rank,i,key,text in flags:
            prefix=tr('Required','必须处理') if rank==0 else tr('Review','建议核对')
            item=QListWidgetItem(prefix+'    '+(f'FL-{i:04}   ' if i else '')+text)
            item.setData(Qt.UserRole,(i,key))
            item.setToolTip(escape(text))
            self.rows.addItem(item)
        self.rows.setVisible(bool(flags))
        if not flags:self.body.addStretch()
        line(tr('File checks do not certify fixes or coverage. Verify the recipient, evidence and masks in preview.',
                '文件检查不代表问题已修复或测试范围已覆盖。请在预览中核对收件方、证据与遮挡。'))
        end=QHBoxLayout()
        self.body.addLayout(end)
        end.addWidget(action('Back','返回',self.reject))
        end.addStretch()
        self.jump=action('Go to item','定位条目',self.go,bool(errors))
        end.addWidget(self.jump)
        self.jump.hide()
        self.rows.currentItemChanged.connect(lambda it,*_:self.jump.setVisible(bool(it and any(it.data(Qt.UserRole)))))
        self.rows.setCurrentRow(0)
        self.preview=action('Generate preview','生成预览',self.generate,True)
        self.preview.setVisible(not errors)
        end.addWidget(self.preview)
        if not errors:self.preview.setFocus()
    def generate(self):
        self.outcome=(None,'preview')
        self.accept()
    def go(self,*_):
        item=self.rows.currentItem()
        if item and any(item.data(Qt.UserRole)):
            self.outcome=item.data(Qt.UserRole)
            self.accept()

def open_checks(dlg):
    from panels import warning
    try:
        dialog=Checks(dlg)
        if dialog.exec():
            i,key=dialog.outcome
            if key=='preview':
                dlg.make.click()
            elif not i:
                dlg.scope.setFocus()
            elif key.startswith('image:'):
                dlg.review_picker.setCurrentIndex(dlg.review_picker.findData(key[6:]))
                dlg.review_selected()
            else:
                if dlg.studio.store.current(i)!=dlg.meta[i]:
                    raise ValueError(tr('Selection changed. Reopen export.','选择已变化，请重新打开交付。'))
                dlg.edit_target=i
                dlg.edit_field=key
                dlg.studio.pending_delivery=((dlg.project,i,tuple(dlg.selected())),
                    dlg.format.currentIndex(),dlg.lang.currentIndex(),dlg.scope.text(),i)
                dlg.studio.resume18=dlg.studio.pending_delivery
                dlg.studio.return19=(dlg.studio.pending_delivery,dlg.link19,dlg.notes,dlg.presentation)
                dlg.review_interrupted=False
                dlg.reject()
        dialog.deleteLater()
    except Exception as err:warning(dlg,err)

def pick_retests(dlg):
    with QSignalBlocker(dlg.rows):
        for j in range(dlg.rows.count()):
            row=dlg.rows.item(j)
            d=dlg.meta[row.data(Qt.UserRole)]
            yes=d['status']!='Draft' and any(e['kind']=='retest' and not e.get('pending') for e in d['evidence'])
            row.setCheckState(Qt.Checked if yes else Qt.Unchecked)
    dlg.count()

def connect(dlg,settings):
    from panels import action
    values=profile(dlg.studio.store.db,dlg.project)
    if values:
        dlg.scope.setText(values['scope'])
        dlg.lang.setCurrentIndex(int(values['language']=='zh'))
    dlg.check18=action('Delivery checks','交付前检查',lambda:open_checks(dlg))
    dlg.retests18=action('Select retested issues','仅选复测问题',lambda:pick_retests(dlg))
    settings.insertWidget(0,dlg.check18)
    settings.insertWidget(1,dlg.retests18)
    def refresh():
        if dlg.busy or dlg.stack.currentIndex()!=0:return
        try:
            items=list(findings(dlg))
            fail=sum(r==0 for r,*_ in items)
            warn=sum(r==1 for r,*_ in items)
            state=tr(f'{fail} required · {warn} to review',f'必须处理 {fail} · 建议核对 {warn}') if fail or warn else tr('Ready for preview','可生成预览')
            dlg.check18.setText(tr('Checks','检查')+'   /   '+state)
            dlg.check18.setToolTip(escape('\n'.join((f'FL-{i:04}   ' if i else '')+s for _,i,_,s in items[:8])))
        except Exception as err:
            dlg.check18.setText(tr('Check unavailable','无法检查'))
            dlg.check18.setToolTip(str(err))
    timer=dlg.check_timer18=QTimer(dlg)
    timer.setSingleShot(True)
    timer.setInterval(130)
    timer.timeout.connect(refresh)
    dlg.scope.textChanged.connect(lambda:timer.start())
    dlg.lang.currentIndexChanged.connect(lambda:timer.start())
    dlg.format.currentIndexChanged.connect(lambda:timer.start())

def restore(dlg):
    previous=getattr(dlg.studio,'resume18',None)
    if not previous or previous!=dlg.studio.pending_delivery:return
    owner,i,ids=previous[0]
    if (owner,i)!=(dlg.project,dlg.anchor):return
    dlg.studio.resume18=None
    if not set(ids)<=set(dlg.meta):return
    if any(dlg.meta[n]['status']=='Draft' for n in ids):
        # Never opt a user into draft delivery as a side effect of navigation.
        return
    with QSignalBlocker(dlg.rows):
        for j in range(dlg.rows.count()):
            row=dlg.rows.item(j)
            row.setCheckState(Qt.Checked if row.data(Qt.UserRole) in ids else Qt.Unchecked)
    dlg.restore_settings()
    returned=getattr(dlg.studio,'return19',None)
    dlg.studio.return19=None
    if returned and returned[:2]==(previous,dlg.link19):
        dlg.notes,dlg.presentation=returned[2:]
        dlg.describe_format()
