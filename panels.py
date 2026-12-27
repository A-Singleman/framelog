from theme14 import skin, colour
"""Dialogs for business review, evidence, retest and final offline delivery."""
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

from engine import *
from provenance import usable, code
from icons import icon
from signing13 import SigningNotice
from i18n import tr, zh, localize, bind_language, set_language
from workspace import confirmed, evidence, now, quantity_check, validate_state, invalidate, FACTS, subset, hydrate
from workspace import pending_reviews, review_key, review_required
from publication import build, NAMES, render_preview, issue_pages
from layout11 import layout_of, layout_label, strip_layout

from html import escape


def translated(key):
    return tr(*NAMES[key]) if key in NAMES else localize(key) if key else ''


def live(widget, callback):
    callback()
    bind_language(widget, callback)
    return widget


def label(en, cn, name=''):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    return live(w, lambda: w.setText(tr(en, cn)))


def hint(en, cn):
    w = label(en, cn, 'muted')
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.setWordWrap(True)
    return w


def action(en, cn, slot, primary=False):
    button = QPushButton()
    button.setAutoDefault(False)
    button.setCursor(Qt.PointingHandCursor)
    button.clicked[()].connect(slot)
    if primary:
        button.setObjectName('primary')
    return live(button, lambda: button.setText(tr(en, cn)))


def checkbox(en, cn):
    field = QCheckBox()
    return live(field, lambda: field.setText(tr(en, cn)))


def warning(parent, text):
    m = QMessageBox(QMessageBox.Warning, tr('Check details', '请检查'), localize(str(text)),
                    QMessageBox.Ok, parent)
    m.setTextFormat(Qt.PlainText)
    m.button(QMessageBox.Ok).setText(tr('OK', '确定'))
    m.exec()


def switch_ui(parent):
    if not set_language('en' if zh() else 'zh'):
        warning(parent, tr('The language changed for this session only.', '本次界面语言已切换，但未能保存设置。'))


def language_toggle(button):
    button.setText(tr('English  /  简体中文', '简体中文  /  English'))
    tip = tr('Current language: English. Switch to 简体中文.', '当前语言为简体中文。点击切换到 English。')
    button.setToolTip(tip)
    button.setAccessibleName(tip)


def divider():
    line = QFrame()
    line.setFixedHeight(1)
    skin(line,'background:#dce2eb;border:none')
    return line


def horizontal(parent, gap=8):
    row = QHBoxLayout()
    row.setSpacing(gap)
    parent.addLayout(row)
    return row


def shell(dialog, en, cn, width, height):
    skin(dialog,'QDialog {background:white}')
    available = window_area(dialog)
    dialog.resize(min(width, available.width()-36), min(height, available.height()-60))
    dialog.body = QVBoxLayout(dialog)
    dialog.body.setSpacing(12)
    dialog.body.setContentsMargins(20, 14, 20, 16)
    header = horizontal(dialog.body, 14)
    dialog.title = label(en, cn, 'title')
    header.addWidget(dialog.title)
    dialog.context = ProjectLabel()
    dialog.context.setObjectName('muted')
    header.addWidget(dialog.context, 1)
    dialog.ui_language = action('', '', lambda: switch_ui(dialog))
    live(dialog.ui_language, lambda:language_toggle(dialog.ui_language))
    dialog.ui_language.setIcon(icon('globe',colour(dialog,'#303d53')))
    dialog.ui_language.setObjectName('ghost')
    dialog.ui_language.setFocusPolicy(Qt.TabFocus)
    header.addWidget(dialog.ui_language)
    live(dialog, lambda: dialog.setWindowTitle(tr(en, cn)))
    dialog.body.addWidget(divider())


def shortcut(owner, key, slot, local=False, *, repeat=True):
    item = QShortcut(QKeySequence(key), owner)
    item.setAutoRepeat(repeat)
    if local:
        item.setContext(Qt.WidgetWithChildrenShortcut)
    item.activated.connect(slot)


def field(en, cn, initial='', lines=0):
    if lines:
        w = QPlainTextEdit(initial)
        # The application theme also sets min-height. Keep at least the
        # requested number of lines visible when this form needs scrolling.
        skin(w,f'min-height:{20*lines+8}px; max-height:{20*lines+8}px')
        w.setTabChangesFocus(True)
    else:
        w = QLineEdit(initial)
        w.setCursorPosition(0)
    w.setMinimumWidth(0)
    return live(w, lambda: w.setPlaceholderText(tr(en, cn)))


class FormArea(QScrollArea):
    """Keep the active editor visible when resizing or switching languages."""
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().isValid() and event.size() != event.oldSize():
            QTimer.singleShot(0, self, self.reveal_editor)

    def reveal_editor(self):
        focus = QApplication.focusWidget()
        if self.widget() and focus and self.widget().isAncestorOf(focus):
            self.ensureWidgetVisible(focus, 0, 18)


def form_area(panel):
    panel.area = FormArea()
    panel.area.setWidgetResizable(True)
    panel.area.setFrameShape(QFrame.NoFrame)
    panel.inner = QWidget()
    panel.area.setWidget(panel.inner)
    panel.form = QVBoxLayout(panel.inner)
    panel.form.setContentsMargins(0, 2, 10, 5)
    panel.form.setSpacing(8)


def group(layout, en, cn, widget):
    column = QVBoxLayout()
    column.setSpacing(4)
    title = label(en, cn, 'detail')
    title.setBuddy(widget)
    column.addWidget(title)
    column.addWidget(widget)
    layout.addLayout(column)
    return widget


def two_fields(parent, a, b):
    row = horizontal(parent)
    for en, cn, w in [a, b]:
        col = QVBoxLayout()
        row.addLayout(col, 1)
        group(col, en, cn, w)


def project_display(text,metrics,width):
    """Reserve the trailing environment/order before eliding the common prefix."""
    shown=metrics.elidedText(text,Qt.ElideMiddle,width)
    if shown==text:return shown
    for separator in (' — ',' · ',' - ',' / ',' '):
        if separator not in text:continue
        main,tail=text.rsplit(separator,1)
        if not main or not tail:continue
        remaining=width-metrics.horizontalAdvance(' '+tail)-3
        if remaining>=metrics.horizontalAdvance('…'):
            return (metrics.elidedText(main,Qt.ElideRight,remaining)+' '+tail).strip()
    return shown


class ProjectLabel(QLabel):
    # Keep both ends visible, including customer codes at the end of a long name.
    def __init__(self):
        super().__init__()
        self.value=''
        self.setTextFormat(Qt.PlainText)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)

    def setText(self,text):
        from html import escape
        self.value=text
        self.setToolTip('<qt>'+escape(text)+'</qt>')
        self.setAccessibleName(text)
        self.elide()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.elide()

    def elide(self):
        width=max(0,self.contentsRect().width()-2)
        text=self.value
        prefix=getattr(self,'optional_prefix','')
        if prefix and self.fontMetrics().horizontalAdvance(text)>width:
            text=text.removeprefix(prefix)
        if self.objectName()=='projectName' or prefix:
            super().setText(project_display(text,self.fontMetrics(),width))
        else:
            super().setText(self.fontMetrics().elidedText(text,Qt.ElideMiddle,width))


class ReviewLabel(ProjectLabel):
    """Wrap short notices within the available details rail."""
    line_limit=3
    def __init__(self):
        super().__init__()
        self.setWordWrap(True)

    def elide(self):
        width=max(1,self.contentsRect().width()-2)
        metrics=self.fontMetrics()
        lines=metrics.lineSpacing()*self.line_limit+4
        bounds=metrics.boundingRect(QRect(0,0,width,lines),Qt.TextWordWrap,self.value)
        if bounds.height()<=lines and bounds.width()<=width:
            QLabel.setText(self,self.value)
        else:
            super().elide()
        margins = self.contentsMargins()
        self.setMaximumHeight(lines + margins.top() + margins.bottom())


class Choice(QComboBox):
    def wheelEvent(self, event):
        if self.view().isVisible():
            super().wheelEvent(event)
        else:
            # Scrolling past a selector must not change the signed verdict.
            event.ignore()

    def paintEvent(self,event):
        painter=QStylePainter(self)
        option=QStyleOptionComboBox()
        self.initStyleOption(option)
        area=self.style().subControlRect(QStyle.CC_ComboBox,option,QStyle.SC_ComboBoxEditField,self)
        display=self.placeholderText() if self.currentIndex()<0 else option.currentText
        option.currentText=self.fontMetrics().elidedText(display,Qt.ElideMiddle if self.property('project19') else Qt.ElideRight,max(0,area.width()-6))
        if self.property('project19') and self.currentData()==display:
            option.currentText=project_display(display,self.fontMetrics(),max(0,area.width()-8))
        painter.drawComplexControl(QStyle.CC_ComboBox,option)
        painter.drawControl(QStyle.CE_ComboBoxLabel,option)
        painter.setRenderHint(QPainter.Antialiasing)
        x,y=self.width()-15,self.height()//2
        painter.setPen(QPen(QColor(colour(self,'#57657d')),1.6,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
        painter.drawPolyline(QPolygon([QPoint(x-4,y-2),QPoint(x,y+2),QPoint(x+4,y-2)]))
        painter.end()

def choice(keys):
    widget = Choice()
    for key in keys:
        widget.addItem('', key)
    def update():
        with QSignalBlocker(widget):
            for i, key in enumerate(keys):
                if widget.itemData(i) == key:
                    widget.setItemText(i, translated(key))
    return live(widget, update)


def options(pairs):
    w = Choice()
    for i in range(len(pairs)):
        w.addItem('', i)
    def update():
        with QSignalBlocker(w):
            for i, pair in enumerate(pairs):
                w.setItemText(i, tr(*pair))
            w.setToolTip(w.currentText())
    w.currentTextChanged.connect(w.setToolTip)
    return live(w, update)


def layout_picker(owner, *, actual=False):
    """A signed condition uses a stable key independent of the interface language."""
    selector = Choice()
    keys = ('unknown','compact','wide') if actual else ('','compact','wide','both')
    optional = actual and not owner.initial_layout
    for key in keys:
        selector.addItem('', key)
    selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    selector.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    # Preserve the established keyboard route through the text fields.
    selector.setFocusPolicy(Qt.ClickFocus)
    def edit():
        selector.setFocus()
        selector.showPopup()
    shortcut(owner, 'Alt+L', edit, True)
    if actual:
        for n,key in enumerate(('compact','wide'),1):
            shortcut(owner,'Alt+'+str(n),lambda k=key: selector.setCurrentIndex(selector.findData(k)) if selector.isVisible() and selector.isEnabled() else None, True)
    def update():
        with QSignalBlocker(selector):
            for i,key in enumerate(keys):
                text=layout_label(key) if key else tr('Any layout','不限布局')
                if optional and key=='unknown':
                    text=tr('Optional','可选')
                selector.setItemText(i,text)
            selector.setPlaceholderText(tr('Check details','请核对说明'))
        name = tr('Layout tested', '本次实测布局') if actual else tr('Required layout', '初测要求布局')
        tip = (tr('Select the layout shown in this image. An unconfirmed layout cannot prove a required layout.',
                  '选择截图中实际测试的布局。未确认的布局不能证明已覆盖要求。') if actual else
               tr('Which layout must a fix cover? Choose both to require a separate test for each.',
                  '确认修复需覆盖哪种布局？选择两种时，各需独立的验证证据。'))
        selector.setAccessibleName(name)
        selector.setAccessibleDescription(tip)
        selector.setToolTip(name+'   Alt+L\n'+tip+(tr('\nCompact   Alt+1     /     Wide   Alt+2','\n窄屏   Alt+1     /     宽屏   Alt+2') if actual else ''))
    return live(selector, update)


def show_layout(selector, key):
    with QSignalBlocker(selector):
        selector.setCurrentIndex(selector.findData(key))


def retest_default(text):
    """Never let a legacy indicator survive copying as a fresh declaration."""
    if not layout_of({'conditions':text}):
        return text
    other = strip_layout(text)
    return '' if layout_of({'conditions':other}) else other


class DecisionPanel(QWidget):
    """One assessment editor used both beside evidence and in a modal dialog."""
    committed = Signal(object, bool)
    cancelled = Signal()

    def __init__(self, parent, d, refresh=None, *, embedded=True):
        super().__init__(parent)
        self.d = deepcopy(d)
        self.refresh = refresh
        self.dirty = False
        self.setAutoFillBackground(True)
        palette = self.palette()
        palette.setColor(QPalette.Window, QColor(colour(self,"white")))
        self.setPalette(palette)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*((14, 12, 10, 12) if embedded else (0, 0, 0, 0)))
        self.body.setSpacing(5 if embedded else 10)
        if embedded:
            row = horizontal(self.body)
            row.addWidget(label('Assessment', '判断', 'title'))
            row.addStretch()
            row.addWidget(label('Ctrl + Enter', 'Ctrl + Enter', 'muted'))
            self.body.addWidget(divider())
        picks=horizontal(self.body,4)
        self.requirement_pick=action('Requirement  Ctrl+1','需求依据  Ctrl+1',self.select_requirement)
        self.defect_pick=action('Defect  Ctrl+2','选为缺陷  Ctrl+2',self.select_defect)
        for pick in (self.requirement_pick,self.defect_pick):
            pick.setObjectName('link')
            pick.setFocusPolicy(Qt.ClickFocus)
            skin(pick,'padding:3px 5px')
            picks.addWidget(pick,1)
        form_area(self)
        if embedded:
            self.form.setSpacing(3 if d['reviewer'] else 5)
        self.body.addWidget(self.area, 1)
        self.source = choice(['unspecified','requirement','interface','customer','inference'])
        self.source.setCurrentIndex(self.source.findData(d['basis_type']))
        self.basis = field('Quote the expected behavior or cite a test case', '写明预期行为，或引用需求、测试用例编号', d['basis'], 2)
        self.conditions = field('Settings, limits', '配置和例外情况', d['conditions'])
        self.layout_choice = layout_picker(self)
        self.layout_choice.setMinimumWidth(158)
        self.layout_key = d.get('layout') or None
        for en, cn, widget in [('Rule source', '依据类型', self.source),
                               ('Reference', '文本或引用', self.basis)]:
            if embedded and widget is not self.basis:
                row = horizontal(self.form)
                caption = label(en, cn, 'detail')
                caption.setBuddy(widget)
                row.addWidget(caption)
                widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                row.addWidget(widget, 1)
            else:
                group(self.form, en, cn, widget)
        two_fields(self.form, ('Required layout','初测要求布局',self.layout_choice),
                   ('Other conditions','其他适用条件',self.conditions))
        self.layout_note=hint('','')
        skin(self.layout_note,'color:#85460e;font-size:12px;')
        self.form.addWidget(self.layout_note)
        self.conditions.textChanged.connect(self.show_requirement)
        self.layout_choice.currentIndexChanged.connect(self.change_layout)
        self.expected = field('What the rule specifies', '规则未说明时可留空', d['expected'], 2)
        self.actual = field('What happened', '可观察到的事实', d['actual'], 2)
        two_fields(self.form, ('Expected', '预期', self.expected), ('Observed', '实际', self.actual))
        self.quantity = checkbox('Check a quantity change', '核对数量变化')
        self.form.addWidget(self.quantity)
        self.block = QWidget()
        box = QVBoxLayout(self.block)
        box.setContentsMargins(0, 0, 0, 0)
        self.inputs = {}
        q = d.get('quantity', {})
        self.measure = choice(['cart_badge_unknown','sku_pieces'])
        self.measure.setCurrentIndex(max(0, self.measure.findData(q.get('observed_metric'))))
        self.measure.activated.connect(lambda: self.inputs['before'].setFocus() if not self.inputs['before'].text() else None)
        group(box, 'Unit of measure', '计量口径', self.measure)
        for k in ('before', 'requested', 'pieces_per_unit', 'after'):
            x = field('Unknown', '未知请留空')
            x.setValidator(QIntValidator(0, 2147483647, x))
            if q.get(k) is not None:
                x.setText(str(q[k]))
            self.inputs[k] = x
        two_fields(box, ('Start', '初值', self.inputs['before']), ('Added units', '操作量', self.inputs['requested']))
        two_fields(box, ('Pieces per unit', '每单位件数', self.inputs['pieces_per_unit']),
                   ('Final count', '实际件数', self.inputs['after']))
        self.applicable = checkbox('Rule applies without conflicts', '已核对规则适用且无冲突')
        self.applicable.setChecked(q.get('applicable', False))
        box.addWidget(self.applicable)
        self.calc = action('Calculate and fill results', '计算建议并填入结果', self.suggest)
        box.addWidget(self.calc)
        self.form.addWidget(self.block)
        self.quantity.toggled.connect(self.block.setVisible)
        self.quantity.setChecked(bool(q))
        self.block.setVisible(bool(q))
        self.form.addWidget(divider())
        self.verdict = choice(['needs_context','matches','rule_mismatch','defect','not_defect'])
        self.verdict.setCurrentIndex(self.verdict.findData(d['decision']))
        group(self.form, 'Your assessment', '人工判断', self.verdict)
        self.reason = group(self.form, 'Reason or open question', '判断说明或待确认问题',
                            field('What needs clarification?', '还缺什么信息？', d['reason'], 2))
        self.user_reason = d.get('reason_user', False)
        self.generated = d['reason']
        self.previous = ProjectLabel()
        self.previous.setObjectName('muted')
        self.form.addWidget(self.previous)
        self.previous.setVisible(bool(d['reviewer']))
        self.form.addStretch()
        self.body.addWidget(divider())
        sign = horizontal(self.body)
        sign.addWidget(label('Reviewer', '判定人', 'detail'))
        self.reviewer = field('Client-visible name or ID', '对外姓名或代号', d['reviewer'])
        sign.addWidget(self.reviewer, 1)
        self.sign_notice = SigningNotice(self.reviewer)
        self.body.addWidget(self.sign_notice)
        self.footer = horizontal(self.body, 6)
        self.cancel = action('Cancel', '取消', self.cancelled.emit)
        self.ok = action('Confirm', '确认', self.apply, not embedded)
        self.next_button = action('Confirm && next', '确认并下一条', self.advance, True)
        self.footer.addStretch()
        for w in (self.cancel, self.ok, self.next_button):
            if embedded:
                skin(w,'padding:5px 8px')
            self.footer.addWidget(w)
        self.next_button.setVisible(embedded)
        self.reviewer.textChanged.connect(self.sign_ready)
        self.set_next_allowed(embedded)
        if embedded:
            from workflow15 import install_signer
            install_signer(self,sign)
        self.reason.textChanged.connect(self.edited_reason)
        self.verdict.currentIndexChanged.connect(self.require_signature)
        self.verdict.currentIndexChanged.connect(self.buttons)
        self.source.activated.connect(self.focus_basis)
        self.verdict.activated.connect(self.focus_verdict)
        self.reason.textChanged.connect(self.require_signature)
        self.reviewer.textChanged.connect(self.changed)
        for x in [*self.inputs.values(), self.conditions, self.actual, self.expected, self.basis]:
            x.textChanged.connect(self.reset_decision)
        for x in [self.source, self.measure]:
            x.currentIndexChanged.connect(self.reset_decision)
        for x in [self.applicable, self.quantity]:
            x.toggled.connect(self.reset_decision)
        self.quantity.toggled.connect(lambda on: on and QTimer.singleShot(0, self, lambda: self.area.ensureWidgetVisible(self.calc)))
        shortcut(self, 'Ctrl+1', self.select_requirement, embedded)
        shortcut(self, 'Ctrl+2', self.select_defect, embedded)
        for key in ('Return', 'Enter'):
            shortcut(self, 'Ctrl+'+key, self.apply, embedded)
            if embedded:
                shortcut(self, 'Ctrl+Shift+'+key, self.advance, True)
        live(self, self.translate)

    def set_next_allowed(self, allowed):
        self.next_allowed = allowed
        self.sign_ready()

    def sign_ready(self):
        allowed = not self.sign_notice.invalid()
        self.ok.setEnabled(allowed)
        self.next_button.setEnabled(allowed and self.next_allowed)

    def focus_basis(self):
        self.basis.setFocus()
        self.area.ensureWidgetVisible(self.basis, 0, 15)

    def focus_verdict(self):
        if self.verdict.currentData()=='needs_context':
            self.reason.setFocus()
            self.area.ensureWidgetVisible(self.reason, 0, 15)
        elif not self.reviewer.text().strip():
            self.area.ensureWidgetVisible(self.verdict, 0, 15)
            self.reviewer.setFocus()

    def select_requirement(self):
        self.source.setCurrentIndex(self.source.findData('requirement'))
        self.focus_basis()

    def select_defect(self):
        self.verdict.setCurrentIndex(self.verdict.findData('defect'))
        self.focus_verdict()

    def changed(self):
        self.dirty = True

    def show_requirement(self):
        inputs = dict(self.d,conditions=self.conditions.text(),layout=self.layout_key or '')
        actual = layout_of(inputs)
        show_layout(self.layout_choice,self.layout_key if self.layout_key is not None else actual)
        mismatch=actual=='unknown' or (self.layout_key=='' and actual)
        self.layout_note.setVisible(bool(mismatch))
        self.layout_note.setText(tr('Check the layout in Conditions and Environment before signing.',
                                    '布局与条件或环境不一致，请核对后再签署。') if mismatch else '')

    def change_layout(self):
        self.layout_key = self.layout_choice.currentData()
        self.reset_decision()
        self.show_requirement()

    def buttons(self):
        signed = self.verdict.currentData() != 'needs_context'
        self.ok.setText(tr('Confirm', '确认判断') if signed else tr('Save', '存为待确认'))
        self.next_button.setText(tr('Confirm && new', '确认并新建') if signed else tr('Save && new', '保存并新建'))
        if getattr(self,'queued',0):
            self.next_button.setText(tr('Save + next','保存并下一图')+f' · {self.queued}')
        self.ok.setToolTip(self.ok.text()+'   Ctrl+Enter')
        self.next_button.setToolTip(tr('Save and create the next issue in this project',
                                       '保存判断并新建同项目问题')+'   Ctrl+Shift+Enter')
        if getattr(self,'queued',0):
            self.next_button.setToolTip(tr('Save this assessment and import the next image as a new issue.',
                                            '保存本次判断并将队列下一张图作为新问题导入。')+'   Ctrl+Shift+Enter')

    def translate(self):
        self.buttons()
        self.show_requirement()
        self.source.setToolTip(tr('Choose Requirement and edit the reference', '选择需求并填写依据')+'   Ctrl+1')
        self.verdict.setToolTip(tr('Select defect and sign to confirm', '选择缺陷，署名后确认')+'   Ctrl+2')
        self.previous.setText(tr('Last signed by ', '上次确认    ')+self.d['reviewer']+'   '+self.d['decided_at'])
        if not self.user_reason:
            with QSignalBlocker(self.reason):
                message = localize(self.generated)
                if message != self.reason.toPlainText():
                    pos = self.reason.textCursor().position()
                    self.reason.setPlainText(message)
                    cursor = self.reason.textCursor()
                    cursor.setPosition(min(len(message), pos))
                    self.reason.setTextCursor(cursor)

    def advance(self):
        if self.next_button.isEnabled():
            self.apply(True)

    def submit(self, new, advance):
        self.d = new
        self.dirty = False
        self.committed.emit(new, advance)

    def edited_reason(self):
        if self.d['reviewer'] and self.reviewer.text().strip()==self.d['reviewer'].strip():
            self.verdict.setCurrentIndex(0)
        self.user_reason=True

    def require_signature(self,*unused):
        self.changed()
        if self.d['reviewer'] and self.reviewer.text().strip()==self.d['reviewer'].strip():
            self.reviewer.clear()

    def reset_decision(self,*unused):
        self.require_signature()
        self.verdict.setCurrentIndex(0)
        self.reason.clear()

    def calculation(self):
        q={k:int(x.text()) if x.text().isdigit() else None for k,x in self.inputs.items()}
        q.update(observed_metric=self.measure.currentData(),applicable=self.applicable.isChecked())
        ref=self.basis.toPlainText() if self.source.currentData() in ('requirement','interface','customer') else ''
        answer=quantity_check(q['before'],q['after'],q['requested'],q['observed_metric'],
                              dict(ref=ref,applicable=q['applicable'],pieces_per_unit=q['pieces_per_unit']))
        return q,answer

    def suggest(self):
        q,answer=self.calculation()
        value=answer['expected_after']
        self.expected.setPlainText('' if value is None else str(value))
        if q['after'] is not None:
            self.actual.setPlainText(str(q['after']))
        self.verdict.setCurrentIndex(self.verdict.findData(answer['conclusion']))
        self.generated = answer['reason']
        self.reason.setPlainText(localize(self.generated))
        self.user_reason=False
        self.area.ensureWidgetVisible(self.reason)

    def apply(self, advance=False):
        if not self.sign_notice.allow() or (advance and not self.next_allowed):
            return
        live_data = self.refresh() if self.refresh else self.d
        signature = FACTS + ('reason','reviewer','decided_at','history')
        if not live_data or subset(live_data,signature) != subset(self.d,signature):
            return warning(self,tr('Issue details changed. Reopen the assessment.', '问题信息已更新，请重新打开判断。'))
        d = deepcopy(live_data)
        q={}
        verdict=self.verdict.currentData()
        if self.quantity.isChecked():
            q,answer=self.calculation()
            if (answer['conclusion']=='needs_context' and verdict!='needs_context') or (
                    verdict in ('matches','rule_mismatch') and verdict!=answer['conclusion']):
                return warning(self,localize(answer['reason'])+tr(' Recalculate or disable quantity checks.', ' 请重新计算或改用文字判断。'))
            if verdict!='needs_context' and (self.expected.toPlainText().strip()!=str(answer['expected_after'])
                                              or self.actual.toPlainText().strip()!=str(q['after'])):
                return warning(self,tr('Recalculate to match the observed and expected quantities.', '预期或实际与数量输入不一致，请重新计算。'))
            if not self.reason.toPlainText().strip():
                self.generated = answer['reason']
                self.reason.setPlainText(localize(self.generated))
                self.user_reason=False
        reviewer=self.reviewer.text().strip()
        if verdict!='needs_context' and not reviewer:
            self.reviewer.setFocus()
            return warning(self,tr('Enter the reviewer name again to sign the revised assessment.', '判断或依据变更后，请重新填写本次判定人。'))
        before=subset(d,FACTS+('reason','reviewer','decided_at'))
        if self.layout_key:
            d['layout']=self.layout_key
        elif self.layout_key=='':
            d.pop('layout',None)
        d.update(reason_user=self.user_reason,internal_hint='',basis_type=self.source.currentData(),basis=self.basis.toPlainText(),conditions=self.conditions.text(),
                 expected=self.expected.toPlainText(),actual=self.actual.toPlainText(),reviewer=reviewer,
                 decision=verdict,decided_at=now() if reviewer else '',reason=self.reason.toPlainText() if self.user_reason else self.generated,quantity=q)
        if subset(before,FACTS+('reason','reviewer'))==subset(d,FACTS+('reason','reviewer')):
            return self.submit(deepcopy(live_data), advance)
        if subset(before,FACTS)!=subset(d,FACTS):invalidate(d)
        try:validate_state(d)
        except ValueError as err:return warning(self,err)
        if before['reviewer'] or before['decision']!='needs_context':
            d['history'].append(before)
        self.submit(d, advance)


class Decision(QDialog):
    def __init__(self, parent, d):
        super().__init__(parent)
        shell(self, 'Assessment', '预期依据与判断', 570, 806)
        self.context.setText(d['title'])
        self.editor = DecisionPanel(self, d, embedded=False)
        self.body.addWidget(self.editor, 1)
        self.editor.cancelled.connect(self.reject)
        self.editor.committed.connect(self.finish)
        self.d = self.editor.d
        for key in ('source', 'basis', 'conditions', 'layout_choice', 'expected', 'actual', 'quantity', 'block',
                    'inputs', 'measure', 'applicable', 'calc', 'verdict', 'reason', 'reviewer',
                    'previous', 'cancel', 'ok', 'area', 'form', 'apply', 'calculation', 'suggest', 'sign_notice'):
            setattr(self, key, getattr(self.editor, key))
        self.source.setFocus()

    def finish(self, d, advance):
        self.d = d
        self.accept()


def mobile_source(entry):
    """Short, non-identifying display text for choosing an Android frame."""
    a=entry.get('android')
    if not a:
        return ''
    device={'emulator':tr('Emulator','模拟器'),'physical':tr('Device','真机')}.get(a.get('kind'),'ADB')
    build=entry.get('version') or tr('Unknown build','版本未知')
    from timeline6 import orientation
    return f"{device}   ·   {build}   ·   {orientation(entry)}   ·   {a['width']}×{a['height']}"


class Retest(QDialog):
    def __init__(self, parent, d):
        super().__init__(parent)
        shell(self, 'New retest', '新一轮复测', 1060, 807)
        self.body.setSpacing(8)
        # The source selector belongs to this session. Adoption changes the
        # parent's list before Qt processes deferred dialog deletion.
        self.d = deepcopy(d)
        self.images = tuple(getattr(parent, 'images', ()))
        from outcomes import resolve
        self.current_outcome = resolve(self.d)
        self.heading = self.context
        self.im = QImage()
        self.imported_at = None
        self.index = None
        self.drafts = {}
        self.initial_layout = layout_of(d)
        self.layout_key = None
        self.material = Choice()
        self.material.addItem('', None)
        for j, e in enumerate(d['evidence']):
            if usable(d, e):
                self.material.addItem('', j)
        self.material.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.material.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row = horizontal(self.body)
        row.addWidget(label('Evidence', '证据来源', 'detail'))
        row.addWidget(self.material, 1)
        self.open = action('Choose image…', '选择复测截图…', self.browse)
        self.open.setIcon(icon('import',colour(self,'#303d53')))
        row.addWidget(self.open)
        import_row=row
        self.preview_button = action('Preview', '查看截图', self.swap)
        row.addWidget(self.preview_button)
        self.checks = QFrame()
        self.checks.setObjectName('coverage')
        skin(self.checks,
            'QFrame#coverage{background:#f5f8fd;border:1px solid #e1e9f6;border-radius:5px;}'
            'QLabel{color:#1e406e;font-weight:600;}'
            'QLabel#muted{color:#516783;font-weight:400;font-size:12px;}')
        columns = QHBoxLayout(self.checks)
        columns.setContentsMargins(12,5,12,6)
        columns.setSpacing(14)
        def metric(en,cn,stretch):
            box=QVBoxLayout()
            box.setSpacing(2)
            box.addWidget(label(en,cn,'muted'))
            value=ProjectLabel()
            box.addWidget(value)
            columns.addLayout(box,stretch)
            return value
        self.initial_check = metric('Initial build  ·  E01','初测构建  ·  E01',3)
        self.required_check = metric('Required for verification','验证所需条件',4)
        self.round_check = metric('This round','本轮复测',3)
        self.layout_choice = layout_picker(self,actual=True)
        self.layout_choice.setMinimumWidth(140)
        picker=QVBoxLayout()
        picker.setSpacing(2)
        picker.addWidget(label('Layout tested','本次实测布局','muted'))
        picker.addWidget(self.layout_choice)
        columns.addLayout(picker,3)
        self.body.addWidget(self.checks)
        self.split = QHBoxLayout()
        self.split.setSpacing(20)
        self.body.addLayout(self.split, 1)
        self.inspector = QFrame()
        side = QVBoxLayout(self.inspector)
        side.setContentsMargins(0, 0, 0, 0)
        bar = horizontal(side)
        self.source_label = ProjectLabel()
        self.source_label.setObjectName('detail')
        bar.addWidget(self.source_label, 1)
        self.photo = Photo()
        bar.addWidget(zoom_action(self.photo))
        side.addWidget(self.photo, 1)
        self.caption = ProjectLabel()
        self.caption.setObjectName('muted')
        side.addWidget(self.caption)
        self.split.addWidget(self.inspector, 5)
        form_area(self)
        self.split.addWidget(self.area, 4)
        self.version = field('A different build', '需区别于初测')
        # Only a selected ADB frame can supply its device and app details.
        # A newly imported or replaced image must describe its own environment.
        mobile_initial = d['evidence'] and d['evidence'][0].get('android')
        # Reuse the platform, never the layout that happened to fail on E01.
        env=retest_default(d['environment'])
        self.env = field('Device, OS', '设备、系统', '' if mobile_initial else env)
        from timeline6 import DeviceInfo
        self.device_info = DeviceInfo()
        self.form.addWidget(self.device_info)
        self.build_fields = QWidget()
        version_row = QHBoxLayout(self.build_fields)
        version_row.setContentsMargins(0,0,0,0)
        for en, cn, item in [('Tested build', '本轮构建', self.version), ('Environment', '环境', self.env)]:
            wrap = QWidget()
            box = QVBoxLayout(wrap)
            box.setContentsMargins(0,0,0,0)
            group(box, en, cn, item)
            version_row.addWidget(wrap,1)
            if item is self.env:self.env_wrap = wrap
        self.form.addWidget(self.build_fields)
        from timeline6 import StepHint
        self.steps = field('Steps in this round', '本轮操作过程', d['steps'], 3)
        steps_box = QVBoxLayout()
        steps_box.setSpacing(4)
        steps_header = horizontal(steps_box)
        steps_title = label('Retest steps', '复测步骤', 'detail')
        steps_title.setBuddy(self.steps)
        steps_header.addWidget(steps_title)
        self.step_hint = StepHint()
        steps_header.addWidget(self.step_hint, 1)
        self.select_steps=action('Select all','全选步骤',self.select_step_text)
        self.select_steps.setObjectName('link')
        self.select_steps.setFocusPolicy(Qt.ClickFocus)
        skin(self.select_steps,'padding:0 4px; min-height:18px;')
        steps_header.addWidget(self.select_steps)
        steps_box.addWidget(self.steps)
        self.form.addLayout(steps_box)
        self.rule = group(self.form, 'Rule or reference', '本轮依据',
                          field('Required to verify a fix', '确认修复需填写依据', d['basis'], 2))
        notes=retest_default(d['conditions'])
        self.conditions = group(self.form, 'Other test conditions', '本轮其他测试条件',
                                field('Check version, settings and exceptions', '请核对版本、开关和例外规则', notes))
        self.expected = field('Expected result', '预期结果', d['expected'], 2)
        self.result = field('What happened in this build?', '此版本实际表现如何？', lines=2)
        two_fields(self.form, ('Expected', '预期', self.expected), ('Observed', '实际', self.result))
        from english18 import choose
        self.phrases18=action('English phrases','英文句式',lambda:choose(self,{'result':self.result,'steps':self.steps,'expected':self.expected}))
        self.form.addWidget(self.phrases18,0,Qt.AlignRight)
        self.conclusion = choice(['uncertain','persists','cannot_reproduce','fixed'])
        self.reviewer = field('Client-visible name or ID', '本轮对外姓名或代号')
        self.conclusion.activated.connect(self.focus_signature)
        self.form.addStretch()
        self.fields = (self.version, self.env, self.steps, self.rule, self.conditions, self.expected, self.result)
        self.defaults = self.values()
        self.material.currentIndexChanged.connect(self.select)
        self.body.addWidget(divider())
        self.intent = options([('Current release line', '当前发布线'),
                               ('Historical / other branch', '补录历史或其他分支')])
        self.intent.setMinimumWidth(224)
        self.intent.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        self.intent.currentIndexChanged.connect(self.set_intent)
        # Multi-condition histories can produce a long list. Retain the full
        # accessible text and tooltip without displacing the signature controls.
        self.intent_tip = QLabel()
        self.intent_tip.setTextFormat(Qt.PlainText)
        self.intent_tip.setWordWrap(True)
        self.intent_tip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.scope = QWidget()
        controls = QHBoxLayout(self.scope)
        controls.setContentsMargins(0,0,0,0)
        controls.addWidget(label('Scope', '测试范围', 'detail'))
        controls.addWidget(self.intent)
        controls.addWidget(self.intent_tip,1)
        self.body.addWidget(self.scope)
        for field_widget in (*self.fields,self.reviewer):
            field_widget.textChanged.connect(self.intent_help)
        self.layout_choice.currentIndexChanged.connect(self.change_layout)
        self.conclusion.currentIndexChanged.connect(self.intent_help)
        result_row = horizontal(self.body)
        result_row.addWidget(label('Round result', '本轮结论', 'detail'))
        result_row.addWidget(self.conclusion, 1)
        result_row.addWidget(label('Reviewer', '判定人', 'detail'))
        result_row.addWidget(self.reviewer, 1)
        self.sign_notice = SigningNotice(self.reviewer)
        from workflow15 import install_signer
        install_signer(self,result_row,retest=True)
        self.body.addWidget(self.sign_notice)
        self.footer = horizontal(self.body)
        self.build_cache=getattr(parent,'last_retest_build',{})
        self.recent_build=QPushButton()
        self.recent_build.setAutoDefault(False)
        self.recent_build.clicked.connect(self.apply_recent_build)
        self.footer.addWidget(self.recent_build)
        self.version.textChanged.connect(self.build_action)
        self.env.textChanged.connect(self.build_action)
        self.material.currentIndexChanged.connect(self.build_action)
        live(self.recent_build,self.build_action)
        shortcut(self,'Alt+B',self.apply_recent_build)
        shortcut(self,'Alt+F',lambda:self.choose_result('fixed'))
        shortcut(self,'Alt+P',lambda:self.choose_result('persists'))
        live(self.conclusion,lambda:self.conclusion.setToolTip(tr('Still failing   Alt+P     /     Fixed   Alt+F','仍有问题   Alt+P     /     已修复   Alt+F')))
        self.footer.addWidget(hint('Each image keeps its draft. Choose the verdict and sign again after switching.',
                                   '每张图单独保留草稿，切换后需重新选择结论并署名。'), 1)
        self.cancel = action('Cancel', '取消', self.reject)
        self.sign_same = action('', '', self.use_initial_layout)
        self.ok = action('Save retest', '确认复测并保存', self.apply, True)
        self.ok.setToolTip('Ctrl+Enter')
        self.reviewer.textChanged.connect(self.sign_ready)
        self.footer.addWidget(self.cancel)
        self.footer.addWidget(self.sign_same)
        self.footer.addWidget(self.ok)
        shortcut(self, 'Ctrl+Return', self.apply)
        shortcut(self, 'Ctrl+Enter', self.apply)
        from fast18 import install_import
        install_import(self,import_row)
        self.showing_photo = False
        live(self, self.translate)
        self.version.setFocus()

    def sign_ready(self):
        allowed = not self.sign_notice.invalid()
        self.ok.setEnabled(allowed)
        self.sign_same.setEnabled(allowed)

    def set_intent(self):
        # A changed declaration must not retain a signature from the previous branch.
        self.reviewer.clear()
        self.intent_help()

    def change_layout(self):
        self.layout_key=self.layout_choice.currentData()
        self.intent_help()

    def tested_layout(self):
        if self.layout_key:return self.layout_key
        return layout_of({'kind':'retest','conditions':self.conditions.text(),'environment':self.env.text()})

    def select_step_text(self):
        self.steps.setFocus()
        self.steps.selectAll()

    def use_initial_layout(self):
        # This explicit action combines the layout selection and ordinary
        # signature. A matching image size alone must never establish a fact.
        if not self.sign_notice.allow():return
        if self.sign_same.isHidden() or self.tested_layout():return
        self.layout_key=self.initial_layout
        self._signed_layout=(self.layout_key,self.layout_key)
        self.intent_help()
        self.apply()

    def intent_help(self):
        if getattr(self,'_restoring',False):
            return
        from outcomes import initial_build, initial_directions, preview_gap, is_frame_tag, gap_text
        from timeline6 import orientation, step_note
        from closure9 import preview as closure_preview
        from chronology10 import warning as time_warning, warnings as time_warnings
        out=self.current_outcome
        chosen=self.d['evidence'][self.index] if self.index is not None else {}
        initial=self.d['evidence'][0] if self.d['evidence'] else {}
        required=[orientation({'orientation':key}) for key in initial_directions(self.d)]
        if self.initial_layout:required.insert(0,layout_label(self.initial_layout))
        conditions=' '.join(self.d['conditions'].split())
        if self.initial_layout:conditions=retest_default(conditions)
        if conditions and conditions.casefold() not in {'portrait','landscape','square','横屏','竖屏','方形','方屏'}:
            required.append(conditions)
        self.required_check.setText('  ·  '.join(required) or tr('Check steps and reference','核对操作步骤与依据'))
        self.initial_check.setText('  ·  '.join(filter(None, (initial_build(self.d), orientation(initial)))) or '—')
        version=self.version.text().strip()
        have_image=self.index is not None or not self.im.isNull()
        tested=self.tested_layout()
        show_layout(self.layout_choice,tested or 'unknown')
        current=self.round_entry() if have_image else {}
        # A change to the declaration or its meaning invalidates a name
        # entered for another layout, even if it came from a free-text edit.
        layout=(tested,layout_of(current) if have_image else tested)
        previous=getattr(self,'_signed_layout',layout)
        self._signed_layout=layout
        if previous!=layout and self.reviewer.text():
            self.reviewer.clear()
            return
        image=self.im if self.index is None else (self.images[self.index] if self.index<len(self.images) else QImage())
        shortcut_available=bool(not tested and self.initial_layout in ('compact','wide') and
            self.images and not image.isNull() and image.size()==self.images[0].size())
        self.sign_same.setVisible(shortcut_available)
        if hasattr(self,'refresh_sign'):self.refresh_sign()
        self.ok.setText(tr('Save without layout','布局未确认，仍保存') if shortcut_available
                        else tr('Save retest','确认复测并保存'))
        if shortcut_available:
            name=layout_label(self.initial_layout)
            self.sign_same.setText(tr('Sign as '+name,'按'+name+'签署'))
            self.sign_same.setToolTip(tr('Declare the layout shown here and sign this round.',
                                         '声明此图为该布局并签署本轮。'))
        closure=closure_preview(self.d,current) if have_image else ''
        # Use the draft's own sample of signing time. Never compare a
        # previously signed capture to the clock of this later round.
        draft_time=time_warning(current) if current else ''
        earlier=time_warnings(self.d)
        clock=draft_time or (earlier.splitlines()[0] if earlier else '')
        self.step_hint.update_note(step_note(self.d,current))
        self.round_check.setText('  ·  '.join(filter(None, (version, orientation(current)))) or
                                 tr('Choose evidence', '请选择复测证据'))
        tip=''
        alert=False
        if self.intent.currentIndex():
            tip=tr('Historical evidence stays in the timeline. It cannot set the current target.',
                   '历史证据保留在时间线中，不会自动成为当前目标。')
        elif version and have_image:
            # The signed-time banner below identifies the draft exactly once.
            # An ineligible observation cannot be a projected passing test.
            if not draft_time:tip=preview_gap(self.d,current)
            alert=bool(tip)
        elif not have_image:
            from coverage7 import layout_results
            tip=gap_text(self.d,out) or layout_results(self.d,out)
            alert=bool(tip and out.conflict)
        if have_image and layout_of(current)=='unknown' and tested and (
                tested!='unknown' or self.layout_key is None):
            mismatch=tr('Layout unclear. Check the layout, environment and notes.',
                        '布局不明确，请核对所选布局、环境和条件说明。')
            tip='  '.join(filter(None,(mismatch,tip)))
            alert=True
        if not tip and (not (closure or clock) or chosen.get('batch_uid') or out.scope):
            if out.scope:
                tip=tr('This target is pinned. Review changes in the timeline.',
                       '已固定目标。如需调整，请打开复测时间线。')
            elif chosen.get('batch_uid') and is_frame_tag(chosen.get('steps','').strip()):
                tip=tr('Frame label only. Enter the actual test actions in Steps.',
                       '帧标签不代替操作步骤，请在步骤中填写实际操作。')
            elif chosen.get('batch_uid'):
                tip=tr('A higher build can resolve a failure in this recording only under the same conditions.',
                       '同批录屏中，较高构建的通过结果可解除相同条件的低版本失败。')
            elif out.open:
                tip=tr('Recheck the outstanding conditions. One pass may leave other failures open.',
                       '请复测仍未解决的条件。单轮通过可能仍有其他失败。')
            else:
                tip=tr('Check this build against the initial conditions. Sign only what you observed.',
                       '请按初测条件核对本轮构建，只签署本轮观察到的结果。')
        target=out.target['version'] if out.target else tr('Not set','尚未指定')
        compact=self.intent_tip.fontMetrics().elidedText(target,Qt.ElideMiddle,125)
        title=tr('Target  ·  ', '当前目标  ·  ')
        if version and have_image and not self.intent.currentIndex():
            if not out.target:
                title=tr('Testing ', '本次测试 ')
                target=version
                compact=self.intent_tip.fontMetrics().elidedText(target,Qt.ElideMiddle,125)
            elif target!=version:
                title=tr('Target before signing  ·  ', '签署前目标  ·  ')
        prefix=title+compact+'    /    '
        # Keep the decision and any independent timing/coverage warning
        # visible together. Elide each separately, never a concatenated string.
        alert=alert or bool(closure or clock)
        if getattr(self,'_alert',None)!=alert:
            self._alert=alert
            skin(self.intent_tip,
                'color:#8c4409;font-size:12px;background:#fff4df;border-radius:4px;padding:5px 8px;' if alert else
                'color:#536580;font-size:12px;')
        if tip==clock or (draft_time and tip==time_warning(dict(current,conclusion='fixed'))):
            tip=''
        if draft_time:
            clock=tr('If signed now · ', '若现在签署 · ')+clock
        notes=[s for s in (clock,closure,tip) if s]
        self.intent_tip.setText(prefix+'  '.join(s if len(s)<=160 else s[:156].rstrip()+'…' for s in notes))
        full=title+target+'   ·   '+'  '.join(notes)
        if earlier and (draft_time or earlier!=clock):
            full+='   ·   '+(earlier if draft_time else '  '.join(earlier.splitlines()[1:]))
        self.intent_tip.setAccessibleName(full)
        self.intent_tip.setToolTip('<qt>'+escape(full)+'</qt>')
        self.intent.setAccessibleName(tr('Release line for this round', '本轮所属发布线'))

    def translate(self):
        self.heading.setText(self.d['title'].replace('\n',' '))
        with QSignalBlocker(self.material):
            self.material.setItemText(0, tr('Import a new image', '导入新图片'))
            for n in range(1, self.material.count()):
                j = self.material.itemData(n)
                e = self.d['evidence'][j]
                desc = tr('Candidate', '候选') if e.get('pending') else translated(e['kind'])
                step = e.get('steps','').replace('\n',' ')
                mobile=mobile_source(e)
                details='   '.join(filter(None,(desc,mobile,e['time'][11:19],step[:44])))
                self.material.setItemText(n, f'{code(e,j)}   {details}')
                tip='   '.join(filter(None,(e['time'],mobile,e.get('environment') if mobile else '',step)))
                self.material.setItemData(n, '<qt>'+escape(tip)+'</qt>', Qt.ToolTipRole)
        self.preview()
        self.layout_mode()

    def swap(self):
        self.showing_photo = not self.showing_photo
        self.layout_mode()

    def build_action(self,*_):
        value=self.build_cache.get((self.d['project'],self.env.text()),'')
        self.recent_build.setVisible(bool(value and not self.version.text() and not self.version.isReadOnly() and self.material.currentIndex()==0))
        self.recent_build.setToolTip(tr('Use recent build in this project and environment','带入本项目同一环境的最近构建')+'    Alt+B')
        self.recent_build.setText(tr('Use ','复用 ')+self.recent_build.fontMetrics().elidedText(value,Qt.ElideMiddle,88).replace('&','&&'))

    def apply_recent_build(self):
        if self.recent_build.isHidden() or self.version.text() or self.version.isReadOnly() or self.material.currentIndex()!=0:return
        version=self.build_cache.get((self.d['project'],self.env.text()),'')
        if version:
            self.version.setText(version)
            self.result.setFocus()
            self.area.ensureWidgetVisible(self.result,0,12)

    def choose_result(self,value):
        if self.conclusion.isEnabled():
            self.conclusion.setCurrentIndex(self.conclusion.findData(value))
            self.focus_signature()

    def focus_signature(self):
        if not self.reviewer.text().strip():
            self.reviewer.setFocus()

    def layout_mode(self):
        narrow = self.width() < 790
        self.preview_button.setVisible(narrow)
        self.preview_button.setText(tr('Edit', '填写') if self.showing_photo else tr('Preview', '查看截图'))
        self.inspector.setVisible(not narrow or self.showing_photo)
        self.area.setVisible(not narrow or not self.showing_photo)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'showing_photo'):
            self.layout_mode()

    def preview(self):
        if hasattr(self,'refresh_imports'):self.refresh_imports()
        self.intent_help()
        view = self.im
        title = tr('Retest screenshot', '本轮截图')
        hint_text = tr('Choose an image or existing evidence above.', '请从上方选择本轮截图或已有证据。')
        self.open.setText(tr('Choose image…', '选择复测截图…') if self.im.isNull() else tr('Replace image…','更换截图…'))
        self.material.setToolTip(self.material.currentData(Qt.ToolTipRole) or '<qt>'+escape(self.material.currentText())+'</qt>')
        images = self.images
        chosen = self.d['evidence'][self.index] if self.index is not None else None
        auto = chosen and chosen.get('android')
        self.device_info.show_entry(chosen, self.index)
        self.build_fields.setVisible(not (auto and auto.get('version')))
        self.env_wrap.setVisible(not auto)
        if self.index is not None:
            entry = self.d['evidence'][self.index]
            title = code(entry,self.index)+'    '+(tr('Local candidate', '本机候选') if entry.get('pending') else translated(entry['kind']))
            view = flattened(images[self.index], entry['marks']) if self.index < len(images) else QImage()
            hint_text = entry['time'][:19].replace('T',' ')+'    '+entry.get('steps','')
            if entry.get('android'):
                from timeline6 import orientation
                title+='   /   '+orientation(entry)
                hint_text=tr('Captured   ','采集时间   ')+entry['time'].replace('T',' ')
        elif not view.isNull():
            hint_text = (tr('Imported   ', '导入时间   ')+(self.imported_at or '')[:19].replace('T',' ')+
                         f'    ·    {view.width()} × {view.height()} px')
        elif images:
            title = tr('Initial reference', '初测参考')+'    /    E01'
            view = flattened(images[0], self.d['evidence'][0]['marks'])
        self.caption.setText(hint_text)
        self.source_label.setText(title)
        self.env.setToolTip('<qt>'+escape(self.env.text())+'</qt>' if self.index is not None else '')
        self.photo.display(view)

    def values(self):
        return [x.text() if isinstance(x,QLineEdit) else x.toPlainText() for x in self.fields]+[self.layout_key]

    def restore(self,values):
        self._restoring=True
        try:
            self.layout_key=values[-1]
            for x,value in zip(self.fields,values):
                if isinstance(x,QLineEdit):x.setText(value)
                else:x.setPlainText(value)
            self.reviewer.clear()
            self.conclusion.setCurrentIndex(0)
            self.intent.setCurrentIndex(0)
        finally:
            self._restoring=False
        self.preview()

    def select(self):
        self.drafts[self.index]=self.values()
        self.index=self.material.currentData()
        self.open.setEnabled(self.index is None)
        values=self.defaults.copy()
        if self.index is not None:
            source=self.d['evidence'][self.index]
            extra=source.get('steps','') if source.get('pending') else ''
            values[2]='\n'.join(filter(None,(values[2].rstrip(),extra.strip())))
            if source.get('android'):
                values[0],values[1]=source['version'],source['environment']
        self.restore(self.drafts.get(self.index,values))
        mobile = self.d['evidence'][self.index].get('android') if self.index is not None else None
        self.version.setReadOnly(bool(mobile and mobile.get('version')))
        self.env.setReadOnly(bool(mobile))
        if mobile:
            self.env.home(False)
        self.photo.verticalScrollBar().setValue(0)
        self.photo.horizontalScrollBar().setValue(0)

    def browse(self):
        path,_=QFileDialog.getOpenFileName(self,tr('Retest screenshot','复测截图'),'',tr('Images','图片')+' (*.png *.jpg *.jpeg *.bmp)')
        if path:
            try:self.attach(read_image(path))
            except Exception as e:warning(self,e)

    def attach(self,im):
        if self.index is not None:self.material.setCurrentIndex(0)
        if not self.im.isNull():
            self.drafts.pop(None,None)
            self.restore(self.defaults)
        self.im=im
        self.imported_at=now() if not im.isNull() else None
        self.import_uid=evidence('retest')['uid'] if self.imported_at else None
        self.preview()
        self.photo.verticalScrollBar().setValue(0)
        self.photo.horizontalScrollBar().setValue(0)
        if not im.isNull() and not self.version.text().strip():
            self.showing_photo = False
            self.layout_mode()
            self.version.setFocus()
            self.area.ensureWidgetVisible(self.version, 0, 15)

    def round_entry(self):
        """Preview and signature share evidence identity, provenance and conditions.

        Only the signing timestamp is sampled again when the user saves.
        """
        entry=evidence('retest',version=self.version.text().strip(),environment=self.env.text(),
            steps=self.steps.toPlainText(),basis=self.rule.toPlainText(),conditions=self.conditions.text(),
            result=self.result.toPlainText(),reviewer=self.reviewer.text().strip(),
            expected=self.expected.toPlainText(),conclusion=self.conclusion.currentData())
        tested=self.tested_layout()
        if tested or self.initial_layout:entry['layout']=tested or 'unknown'
        if self.index is not None:
            old=self.d['evidence'][self.index]
            entry['adopted_from']=old['uid']
            for key in ('number','candidate_number','anchor','had_mask','batch_uid'):
                if key in old:entry[key]=old[key]
            for key in ('uid','marks','source','note'):
                entry[key]=old[key]
            if old.get('android'):
                entry['android']=deepcopy(old['android'])
            event='imported_at' if old.get('source') in ('Import','Clipboard') and not old.get('android') else 'captured_at'
            entry[event]=old['time']
            entry['capture_step']=old.get('steps','')
            entry['capture_version']=old.get('version','')
        elif self.imported_at:
            entry['uid']=self.import_uid
            entry['imported_at']=self.imported_at
        image=self.im if self.index is None else self.images[self.index]
        from timeline6 import direction
        entry['orientation']=direction(image.width(),image.height())
        entry['intent']='history' if self.intent.currentIndex() else 'current'
        if 'number' not in entry:
            remaining=[e for j,e in enumerate(self.d['evidence']) if j!=self.index]
            numbers=[e.get('number',j+1) for j,e in enumerate(remaining) if not e.get('pending')]
            entry['number']=max([self.d.get('last_number',0),*numbers])+1
        return entry

    def apply(self):
        if not self.sign_notice.allow():return
        if self.index is None and self.im.isNull():
            return warning(self,tr('Choose a screenshot for this retest.', '请选择本次复测截图'))
        if self.index is not None and not usable(self.d,self.d['evidence'][self.index]):
            return warning(self,tr('Initial conditions changed. Capture new evidence.', '截图对应的初测条件已变化，请重新取证。'))
        if hasattr(self,'inline_owner'):
            studio,anchor,revision=self.inline_owner
            try:
                if (studio.current!=anchor or studio.dirty or studio.data.get('revision')!=revision
                        or studio.store.current(anchor).get('revision')!=revision):
                    raise ValueError(tr('The issue changed. Cancel and reopen it before signing.',
                                        '记录已更改。请取消并重新打开后再签署。'))
            except Exception as exc:return warning(self,exc)
        entry=self.round_entry()
        remaining=[e for j,e in enumerate(self.d['evidence']) if j!=self.index]
        new=dict(self.d,evidence=remaining+[entry],status='Pending')
        try:validate_state(new)
        except ValueError as e:return warning(self,e)
        self.entry=entry
        self.accept()


class Photo(QScrollArea):
    """Flattened evidence and PDF pages. Report physical, not layout, pixels."""
    zoomChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setAlignment(Qt.AlignCenter)
        self.setFrameShape(QFrame.NoFrame)
        skin(self.viewport(),'background:#e9edf3')
        self.img = QImage()
        self.view = QLabel()
        self.view.setCursor(Qt.PointingHandCursor)
        self.view.installEventFilter(self)
        self.setWidget(self.view)
        self.zoomed = False
        self.mode = 'fit'
        self.pixel_ratio = 0.
        self._rendered = None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumSize(90, 80)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        live(self, self.describe)

    def describe(self):
        self.view.setToolTip(tr('Click to inspect this spot at 1:1 or return to fit.  0 Fit   W Width   1 Actual pixels',
                                '单击查看局部原始像素或返回全图。  0 全图   W 适宽   1 原始像素'))
        self.setAccessibleName(tr('Image preview','图片预览'))

    def keyPressEvent(self, event):
        if event.modifiers()==Qt.NoModifier and not self.img.isNull():
            modes={Qt.Key_0:self.fit,Qt.Key_W:self.fit_width,Qt.Key_1:self.actual_pixels}
            if event.key() in modes:
                modes[event.key()]()
                event.accept()
                return
            if event.key() in (Qt.Key_Home,Qt.Key_End):
                bar=self.verticalScrollBar()
                bar.setValue(0 if event.key()==Qt.Key_Home else bar.maximum())
                event.accept()
                return
        super().keyPressEvent(event)

    def eventFilter(self, obj, event):
        if obj is self.view and event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self.setFocus(Qt.MouseFocusReason)
            self.toggle(event.position())
            return True
        return super().eventFilter(obj, event)

    def display(self, img, *, reset=False):
        self.img = img
        self.paint_image()
        if reset:
            self.horizontalScrollBar().setValue(0)
            self.verticalScrollBar().setValue(0)

    def paint_image(self):
        if self.img.isNull():
            self.view.clear()
            self.view.resize(1,1)
            self.mode='fit'
            self.zoomed=False
            self.pixel_ratio=0.
            self._rendered=None
            self.zoomChanged.emit()
            return
        scale = self.devicePixelRatioF()
        target = ((self.maximumViewportSize()-QSize(18,18))*scale).expandedTo(QSize(1,1))
        size=self.img.size()
        if self.mode=='fit':
            size=size.scaled(target,Qt.KeepAspectRatio).expandedTo(QSize(1,1))
        elif self.mode=='width':
            desired_h=max(1,round(target.width()*size.height()/size.width()))
            # A 1×16000 screenshot must not allocate a multi-gigabyte pixmap
            # when matching a wide monitor. Keep 1:1 available at any size.
            if desired_h>32000 or desired_h*target.width()>MAX_PIXELS:
                self.mode='pixel'
                self.zoomed=True
            else:
                size=QSize(target.width(),desired_h)
        key=(self.img.cacheKey(),self.mode,size.width(),size.height(),scale)
        if self._rendered==key:return
        pix=QPixmap.fromImage(self.img.scaled(size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation))
        pix.setDevicePixelRatio(scale)
        self._rendered=key
        self.pixel_ratio = (pix.height()/self.img.height() if self.img.height()>self.img.width()
                            else pix.width()/self.img.width())
        self.view.setPixmap(pix)
        self.view.resize(pix.deviceIndependentSize().toSize())
        self.zoomChanged.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.paint_image()

    def event(self,event):
        result=super().event(event)
        if event.type()==QEvent.DevicePixelRatioChange and hasattr(self,'_rendered'):
            self.paint_image()
        return result

    def set_mode(self,mode):
        if self.img.isNull():return
        self.mode=mode
        self.zoomed=mode=='pixel'
        self.paint_image()
        self.horizontalScrollBar().setValue(0)
        self.verticalScrollBar().setValue(0)

    def fit(self):
        self.set_mode('fit')

    def fit_width(self):
        self.set_mode('width')

    def actual_pixels(self):
        self.set_mode('pixel')

    def toggle(self, point=None):
        x = point.x()/max(self.view.width(),1) if point else .5
        y = point.y()/max(self.view.height(),1) if point else .5
        self.set_mode('fit' if self.zoomed else 'pixel')
        if self.zoomed:
            self.horizontalScrollBar().setValue(round(x*self.view.width()-self.viewport().width()/2))
            self.verticalScrollBar().setValue(round(y*self.view.height()-self.viewport().height()/2))


def zoom_action(photo):
    b=QPushButton()
    b.setAutoDefault(False)
    b.setObjectName('zoomPicker')
    b.setCursor(Qt.PointingHandCursor)
    picker=QMenu(b)
    b.setMenu(picker)
    b.options={}
    choices=[('fit','fit','Fit to window','适应窗口','0',photo.fit),
             ('width','width','Fit width','适应宽度','W',photo.fit_width),
             ('pixel','import','Actual pixels (1:1)','原始像素 (1:1)','1',photo.actual_pixels)]
    for mode,glyph,_,_,_,callback in choices:
        item=picker.addAction(icon(glyph),'')
        item.triggered.connect(callback)
        item.triggered.connect(lambda:photo.setFocus(Qt.OtherFocusReason))
        b.options[mode]=item
    def update():
        for mode,_,en,cn,key,_ in choices:
            b.options[mode].setText(tr(en,cn)+'\t'+key)
        b.setEnabled(not photo.img.isNull())
        mode={'fit':tr('Fit','全图'),'width':tr('Width','适宽'),'pixel':'1:1'}[photo.mode]
        ratio=photo.pixel_ratio*100
        percentage=f'{ratio:.1f}'.removesuffix('.0')+'%' if ratio<100 else f'{ratio:.0f}%'
        b.setText(mode if photo.img.isNull() else mode+'  '+percentage)
        b.setAccessibleName(tr('Image zoom','图像缩放')+'   '+b.text())
        b.setToolTip(b.accessibleName()+'\n'+photo.view.toolTip())
    photo.zoomChanged.connect(update)
    return live(b, update)


class Review(QDialog):
    def __init__(self, parent, entries, images, index, read_only=False, *, required=None):
        super().__init__(parent)
        name = ('Archived evidence','归档证据') if read_only else ('Review redactions','逐图核对遮挡')
        shell(self, *name, 1060, 770)
        # Keep the entries writable, with a stable index for the thumbnail
        # strip even if the workspace later adds or archives another image.
        self.entries, self.images = tuple(entries), tuple(images)
        self.required = review_required(parent.data) if required is None and hasattr(parent,'data') else required
        context = getattr(parent, 'data', {})
        title = context.get('title', '')
        if type(getattr(parent,'current',None)) is int:
            title = '    ·    '.join(filter(None,(f'FL-{parent.current:04}',title,context.get('project'))))
        self.context.setText(title)
        self.photo = Photo()
        self.selector = Choice()
        self.selector.addItems(['']*len(entries))
        self.selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.selector.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        nav = horizontal(self.body)
        self.previous = action('Previous','上一张',lambda: self.turn(-1))
        self.next = action('Next','下一张',lambda: self.turn(1))
        self.previous.setToolTip('PgUp')
        self.next.setToolTip('PgDown')
        nav.addWidget(self.previous)
        nav.addWidget(self.selector, 1)
        nav.addWidget(self.next)
        self.redactions = label('', '', 'detail')
        nav.addWidget(self.redactions)
        nav.addWidget(zoom_action(self.photo))
        self.body.addWidget(self.photo, 1)
        self.meta = ProjectLabel()
        self.meta.setObjectName('muted')
        self.body.addWidget(self.meta)
        self.strip = QListWidget()
        self.strip.setFlow(QListView.LeftToRight)
        self.strip.setWrapping(False)
        self.strip.setFixedHeight(76)
        self.strip.setIconSize(QSize(64, 44))
        self.strip.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        skin(self.strip,"""
            QListWidget {background:white;border:none}
            QListWidget::item {color:#435473;padding:4px;margin-right:4px;border-radius:5px;border:1px solid #dce2eb}
            QListWidget::item:selected {background:#edf2ff;color:#204fc9;border-color:#2857db}
            QListWidget::item:hover:!selected {background:#f5f7fb}""")
        if len(entries)>1:
            for j, e in enumerate(entries):
                flat = flattened(images[j], e['marks'])
                thumb = flat.scaled(152, 88, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                self.strip.addItem(QListWidgetItem(QIcon(QPixmap.fromImage(thumb)), ''))
            self.strip.currentRowChanged.connect(self.selector.setCurrentIndex)
        self.body.addWidget(self.strip)
        self.strip.setVisible(len(entries)>1)
        for k, delta in [('PgUp',-1), ('PgDown',1)]:
            shortcut(self, k, lambda n=delta:self.turn(n))
        self.body.addWidget(hint(
            'Check the final image. Ignored areas remain visible. Originals stay on this device. Review notes separately.',
            '请核对合成图的实际遮挡位置。忽略区仍可见，原图保留在本机，备注需另行检查。'))
        line = horizontal(self.body)
        line.addWidget(label('Note','备注','detail'))
        self.note = QLineEdit()
        self.note.setReadOnly(read_only)
        self.note.textEdited.connect(self.annotate)
        line.addWidget(self.note, 1)
        self.body.addWidget(divider())
        foot = horizontal(self.body)
        self.status = hint('', '')
        foot.addWidget(self.status, 1)
        foot.addWidget(action('Close','关闭', self.accept))
        self.confirm = action('Confirm && next','确认此图并继续',self.check,True)
        if not read_only:
            self.confirm.setToolTip('Ctrl+Enter')
            foot.addWidget(self.confirm)
            shortcut(self, 'Ctrl+Return', self.check, repeat=False)
            shortcut(self, 'Ctrl+Enter', self.check, repeat=False)
        self.selector.setCurrentIndex(index)
        self.selector.currentIndexChanged.connect(self.show_one)
        self.show_one(index)
        live(self, self.translate)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'strip'):
            self.strip.setVisible(len(self.entries)>1 and self.height()>=540)
            self.body.setSpacing(7 if self.height()<600 else 10)

    def translate(self):
        with QSignalBlocker(self.selector):
            for j, e in enumerate(self.entries):
                desc = tr('Local candidate', '本机候选') if e.get('pending') else translated(e['kind'])+'   '+e['version']
                if e.get('android'):
                    desc=(tr('Local candidate','本机候选') if e.get('pending') else translated(e['kind']))+'   '+mobile_source(e)
                text = f'{code(e,j)}    {desc}    '+e['time'][:19].replace('T', ' ')
                self.selector.setItemText(j, text)
                if self.strip.count():
                    item = self.strip.item(j)
                    item.setToolTip('<qt>'+escape(text)+'</qt>')
                    status = tr('Local', '本机') if e.get('pending') else (
                        tr('Reviewed', '已复核') if e['reviewed'] else tr('To review','待复核'))
                    item.setText(code(e,j)+'\n'+status)
        self.describe()

    def describe(self):
        index = self.selector.currentIndex()
        if index < 0:
            return
        e = self.entries[index]
        self.selector.setToolTip('<qt>'+escape(self.selector.itemText(index))+'</qt>')
        masks = sum(m[0]=='mask' for m in e['marks'])
        unmasked = self.required and not masks and not e.get('pending')
        self.redactions.setText(tr('No redaction', '未遮挡') if unmasked else tr(f'Redactions  {masks}', f'遮挡  {masks}'))
        skin(self.redactions,'color:#975219' if unmasked else '')
        from publication import _SOURCES
        source = e.get('source','')
        msg = [tr(*_SOURCES[source]) if source in _SOURCES else source, e.get('environment',''),
               translated(e.get('conclusion','')), e.get('result',''), e.get('reviewer','')]
        if e.get('pending'):
            msg.insert(0, tr('Local candidate · excluded from report', '本机候选 · 不随报告交付'))
        self.meta.setText('   ·   '.join(filter(None, msg)))
        formal = [x for x in self.entries if not x.get('pending')]
        reviewed = sum(int(x['reviewed']) for x in formal)
        if self.note.isReadOnly():
            self.note.setPlaceholderText(tr('No note', '无备注'))
            self.status.setText(tr('Read-only archive', '本机归档，只读'))
            return
        self.note.setPlaceholderText(tr('Included only after adoption', '采用后才随报告导出') if e.get('pending') else
                                     tr('Included in the report', '本张证据的备注，将随报告导出'))
        state = tr('Reviewed', '已复核') if e['reviewed'] else (
            tr('Confirm only if safe to share unredacted', '确认前请检查原内容是否可交付') if unmasked
            else tr('To review', '待复核'))
        self.status.setText(state+'    /    '+tr(f'{reviewed} of {len(formal)} report images checked',
                                             f'交付图已核对 {reviewed} / {len(formal)}'))
        more = any(not x['reviewed'] for x in self.entries if x is not e)
        self.confirm.setText(tr('Confirm unredacted','确认无需遮挡') if unmasked else
                             tr('Confirm && next', '确认此图并继续') if more else tr('Confirm && finish','确认此图并完成'))

    def turn(self, step):
        self.selector.setCurrentIndex(min(len(self.entries)-1,max(0,self.selector.currentIndex()+step)))

    def annotate(self, text):
        self.entries[self.selector.currentIndex()]['note'] = text

    def show_one(self, index):
        if index < 0:
            return
        self.previous.setEnabled(index>0)
        self.next.setEnabled(index+1<len(self.entries))
        if self.strip.count():
            self.strip.setCurrentRow(index)
            self.strip.scrollToItem(self.strip.item(index))
        e = self.entries[index]
        self.note.setText(e.get('note',''))
        self.photo.display(flattened(self.images[index],e['marks']),reset=True)
        self.describe()

    def check(self):
        if self.note.isReadOnly():
            return
        index = self.selector.currentIndex()
        self.entries[index]['reviewed'] = True
        self.entries[index]['reviewed_at'] = now()
        if self.required and not self.entries[index].get('pending'):
            self.entries[index]['review_key'] = review_key(self.entries[index])
        self.translate()
        for k in range(1,len(self.entries)+1):
            j = (index+k)%len(self.entries)
            if not self.entries[j]['reviewed']:
                self.selector.setCurrentIndex(j)
                return
        self.accept()


def verify_issue(i, d, project, expected, snapshots=None):
    if (not confirmed(d) or not project or d['project'] != project or
            d.get('revision') is None or expected.get(i) != d['revision'] or
            (snapshots is not None and snapshots.get(i)!=d)):
        raise ValueError(f'FL-{i:04} 归属或内容已更新，请重新选择并核对')


class Printer(QThread):
    increment=Signal(int,int)
    def __init__(self,path,selection,language,scope):
        super().__init__()
        self.path,self.selection,self.language,self.scope=path,list(selection),language,scope
        self.brief=False
        self.presentation=None
        self.complete_set=False
        self.executive=[]
        self.extra_check=None
        self.project=None
        self.anchor=None
        self.expected={}
        self.snapshots=None
        self.error=''
        self.result=None
        self.pages=[]

    @Slot()
    def interrupt_and_wait(self):
        if self.isRunning():
            self.requestInterruption()
            self.wait()

    def run(self):
        import sqlite3, json
        from workspace import decode
        try:
            db=None
            from privacy11 import check_fields
            names=getattr(self,'other_names',())
            output=getattr(self,'client_file','report.pdf')
            check_fields((),self.scope,names,output)
            def records():
                nonlocal db
                # Only read the explicitly checked rows from the current workspace.
                db=sqlite3.connect(Path(self.path).resolve().as_uri()+'?mode=ro',uri=True,timeout=.5)
                try:
                    db.execute('BEGIN')
                    if self.anchor is not None and self.anchor not in self.selection:
                        row = db.execute('SELECT body FROM issues WHERE id=?', (self.anchor,)).fetchone()
                        if not row:
                            raise ValueError('记录已删除，请重新核对')
                        verify_issue(self.anchor, hydrate(json.loads(row[0])), self.project, self.expected, self.snapshots)
                    for i in self.selection:
                        if self.isInterruptionRequested():raise InterruptedError('已取消')
                        row=db.execute('SELECT body FROM issues WHERE id=?',(i,)).fetchone()
                        if not row:raise ValueError('记录已删除，请重新核对')
                        d=hydrate(json.loads(row[0]))
                        verify_issue(i, d, self.project, self.expected, self.snapshots)
                        # Assign legacy positional references before skipping candidates.
                        selected=[dict(e,number=e.get('number',j+1))
                                  for j,e in enumerate(d['evidence']) if not e.get('pending')]
                        if any(e.get('pending') and e.get('kind')!='capture' for e in d['evidence']):
                            raise ValueError('无效的候选证据')
                        def pictures(i=i,selected=selected):
                            result=[]
                            for e in selected:
                                if self.isInterruptionRequested():raise InterruptedError('已取消')
                                row=db.execute('SELECT png FROM pictures WHERE owner=? AND uid=?',(i,e['uid'])).fetchone()
                                if not row:raise ValueError(f'FL-{i:04} 缺少原始证据')
                                result.append(decode(row[0]))
                            return result
                        current=dict(d,evidence=selected)
                        check_fields([(i,current)],'',names,output)
                        yield i,current,pictures
                except Exception:
                    db.close()
                    raise
            def progress(n,total):
                if self.isInterruptionRequested():raise InterruptedError('已取消')
                self.increment.emit(n,total)
            try:
                custom={}
                if self.presentation is not None:
                    self.presentation.validate(self.project,names)
                    custom['presentation']=self.presentation
                rows=list(records())
                from supplement19 import collect
                supporting,self.support_stamp=collect(db,rows,names)
                if supporting:custom['supplements']=supporting
                args=(rows,self.language,self.scope,progress,self.pages)
                rendered=build(*args,brief=True,**custom) if self.brief else build(*args,**custom)
                if self.complete_set:
                    from dispatch14 import complete_package
                    executive=build(rows,self.language,self.scope,None,self.executive,brief=True,detail_pages=issue_pages(self.pages),**custom)
                    rendered,proof=complete_package(rendered,executive,rows,self.pages,self.language,self.project,
                                                     self.presentation.client if self.presentation else '')
                    self.extra_check=(self.executive,proof)
                from privacy11 import attach,inspect_generated
                package=attach(rendered,getattr(self,'notes',()),getattr(self,'other_names',()))
                self.checked=inspect_generated(package,self.pages,names,fields_checked=True,complete=self.extra_check)
                self.result=package
            finally:
                if db is not None:db.close()
        except Exception as err:
            self.error=str(err) or type(err).__name__


def write_file(path,data):
    target=QSaveFile(str(path))
    target.setDirectWriteFallback(False)
    if not target.open(QIODevice.WriteOnly):
        raise IOError(target.errorString())
    if target.write(data)!=len(data):
        cause=target.errorString()
        target.cancelWriting()
        raise IOError(cause)
    if not target.commit():raise IOError(target.errorString())


class PreviewFiles(Choice):
    # One PDF entry in the popup. Keep linear keyboard traversal of the entire
    # package, including each page, for reviewers checking every item in order.
    def showPopup(self):
        if hasattr(self,'page_start'):
            visible=max(self.page_start,self.currentIndex())
            boundary=getattr(self,'second_pdf',self.count())
            for j in range(self.page_start,self.count()):
                lead=self.page_start if j<boundary else boundary
                chosen=visible if (j<boundary)==(visible<boundary) else lead
                self.view().setRowHidden(j,j!=chosen)
        super().showPopup()

    def hidePopup(self):
        super().hidePopup()
        if hasattr(self,'page_start'):
            for j in range(self.page_start,self.count()):self.view().setRowHidden(j,False)


class IssueRows(QStyledItemDelegate):
    """Keep the title, issue ID and status visible in a narrow export window."""
    def sizeHint(self, option, index):
        return QSize(180, 56)

    def paint(self, painter, option, index):
        painter.save()
        area = option.rect
        selected = option.state & QStyle.State_Selected
        if selected or option.state & QStyle.State_MouseOver:
            painter.fillRect(area, QColor(colour(self.parent(),'#e9efff' if selected else '#f5f7fb')))
        painter.setPen(QColor(colour(self.parent(),'#e6eaf0')))
        painter.drawLine(area.bottomLeft(), area.bottomRight())
        self.initStyleOption(option, index)
        indicator = self.parent().style().subElementRect(QStyle.SE_ItemViewItemCheckIndicator, option, self.parent())
        indicator.setWidth(16)
        indicator.setHeight(16)
        indicator.moveCenter(QPoint(area.x()+20, area.center().y()))
        checkbox_opt = QStyleOptionButton()
        checkbox_opt.rect = indicator
        checkbox_opt.state = QStyle.State_Enabled | (QStyle.State_On if index.data(Qt.CheckStateRole) == Qt.Checked.value else QStyle.State_Off)
        QApplication.style().drawPrimitive(QStyle.PE_IndicatorCheckBox, checkbox_opt, painter, self.parent())
        details = index.data(Qt.UserRole+1)
        if details:
            title, meta, draft = details
            line = QRect(area.left()+40, area.top()+6, max(1,area.width()-48), 21)
            f = QFont(option.font)
            f.setWeight(QFont.DemiBold)
            painter.setFont(f)
            painter.setPen(QColor(colour(self.parent(),'#2149b1' if selected else '#192536')))
            painter.drawText(line, Qt.AlignVCenter, painter.fontMetrics().elidedText(title, Qt.ElideRight, line.width()))
            f.setWeight(QFont.Normal)
            f.setPixelSize(12)
            painter.setFont(f)
            painter.setPen(QColor(colour(self.parent(),'#975219' if draft else '#526178')))
            painter.drawText(line.translated(0,22), Qt.AlignVCenter, painter.fontMetrics().elidedText(meta, Qt.ElideRight, line.width()))
        painter.restore()

    def editorEvent(self, event, model, option, index):
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.MouseButtonRelease):
            if event.button() == Qt.LeftButton and event.position().x() < option.rect.left()+40:
                if event.type() == QEvent.MouseButtonRelease:
                    checked = index.data(Qt.CheckStateRole) == Qt.Checked.value
                    return model.setData(index, Qt.Unchecked if checked else Qt.Checked, Qt.CheckStateRole)
                return True
            return False
        return super().editorEvent(event, model, option, index)


from preview15 import Proofing

class Delivery(QDialog, Proofing):
    @property
    def studio(self):
        # Keeping a Python reference to the owner here can destroy it during
        # deferred deletion of its last child when workspaces close in sequence.
        return self.parentWidget()

    def __init__(self, studio, bundle):
        super().__init__(studio)
        shell(self, 'Export report', '交付报告', 1090, 780)
        self.project = studio.data['project'] if confirmed(studio.data) else ''
        self.anchor = studio.current
        self.expected = {}
        self.meta = {}
        self.thread = None
        self.dest = None
        self.busy = False
        self.failed = ''
        self.stack = QStackedWidget()
        self.body.addWidget(self.stack, 1)
        first = QWidget()
        self.stack.addWidget(first)
        self.split = QBoxLayout(QBoxLayout.LeftToRight, first)
        self.split.setContentsMargins(0,0,0,0)
        self.split.setSpacing(18)
        left = QVBoxLayout()
        self.split.addLayout(left, 1)
        nav = horizontal(left)
        self.lookup = field('Find issue, build or status', '定位问题、版本或状态')
        self.lookup.addAction(icon('search',colour(self,'#536580')), QLineEdit.LeadingPosition)
        self.lookup.setClearButtonEnabled(True)
        self.lookup.textChanged.connect(self.locate)
        self.lookup.returnPressed.connect(lambda:self.locate(self.lookup.text(),True))
        nav.addWidget(self.lookup, 1)
        self.all_button = action('Select all', '全选', self.select_all)
        nav.addWidget(self.all_button)
        self.rows = QListWidget()
        skin(self.rows,'QListWidget {background:white;border:1px solid #dce2eb;outline:none}')
        self.rows.setUniformItemSizes(True)
        self.rows.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.rows.setItemDelegate(IssueRows(self.rows))
        left.addWidget(self.rows,1)
        records = dict(reversed(studio.store.list())) if self.project else {}
        from privacy11 import catalog
        self.other_names=catalog(studio.store,self.project,records.values())
        self.link19=self.other_names.link_stamp
        self.notes=()
        self.presentation=None
        anchor = records.get(self.anchor,{})
        if (not confirmed(anchor) or anchor.get('project')!=self.project or
                anchor.get('revision')!=studio.data.get('revision')):
            self.project = ''
            records.clear()
        for i, d in records.items():
            if not confirmed(d) or d['project'] != self.project:
                continue
            self.expected[i] = d.get('revision')
            self.meta[i] = d
            row = QListWidgetItem()
            row.setData(Qt.UserRole, i)
            row.setCheckState(Qt.Checked if i==studio.current and d['status']!='Draft' else Qt.Unchecked)
            self.rows.addItem(row)
            if i==studio.current:
                self.rows.setCurrentItem(row)
        self.include_drafts = checkbox('Include drafts when selecting all', '全选时允许包含草稿')
        self.include_drafts.toggled.connect(self.draft_mode)
        left.addWidget(self.include_drafts)
        QTimer.singleShot(0,self,lambda:self.rows.scrollToItem(self.rows.currentItem()) if self.rows.currentItem() else None)
        self.rows.itemChanged.connect(self.count)
        # Keep the list and footer usable on short, scaled laptop displays.
        # Only the settings column may scroll, including extra ZIP controls.
        self.settings = QWidget()
        self.settings_area = FormArea()
        self.settings_area.setWidgetResizable(True)
        self.settings_area.setFrameShape(QFrame.NoFrame)
        self.settings_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.settings_area.setWidget(self.settings)
        self.split.addWidget(self.settings_area)
        settings = QVBoxLayout(self.settings)
        settings.setContentsMargins(0,0,0,0)
        settings.setSpacing(10)
        self.format = options([('ZIP · Full report + evidence','ZIP · 完整报告与合成图'),
                               ('PDF · Full report', 'PDF · 完整证据报告'),
                               ('PDF · Executive summary','PDF · 管理简报'),
                               ('ZIP · Complete package','ZIP · 完整交付包')])
        self.format.setCurrentIndex(0 if bundle else 1)
        self.lang = options([('English', '英文'),('Simplified Chinese','简体中文')])
        self.scope = field('Optional · What did you test?', '可选 · 本次测试了什么？')
        for w in (self.lang, self.format):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        group(settings, 'Export format', '交付格式', self.format)
        group(settings, 'Report language', '报告语言', self.lang)
        group(settings, 'Test scope', '测试范围', self.scope)
        self.alias_button=action('Protect client aliases…','保护客户别名…',self.edit_aliases)
        self.alias_button.setEnabled(bool(self.project))
        self.brand_button=action('Report details…','报告设置…',self.customize_report)
        self.brand_button.setToolTip(tr('Title, project name, author, team, logo and date for this export',
                                       '仅设置本次导出的标题、客户项目名、测试人员、团队、标志图和日期'))
        self.brand_button.setEnabled(bool(self.project))
        settings.addWidget(self.brand_button)
        settings.addWidget(self.alias_button)
        self.instructions = hint(
            'Search keeps your selections. Local candidates stay private.',
            '查找保留已选问题。候选图不会交付。')
        settings.addWidget(self.instructions)
        self.review_interrupted=False
        self.restore_export=action('Restore export settings','恢复交付设置',self.restore_settings)
        self.restore_export.setToolTip(tr('Same issue selection only. Restores format, language and scope, without reusing approvals, branding or files.',
                                           '须选中同一批问题。只恢复格式、语言和范围，不沿用复核、署名或文件。'))
        self.restore_export.hide()
        settings.addWidget(self.restore_export)
        self.description = hint('','')
        self.format.currentIndexChanged.connect(self.describe_format)
        settings.addWidget(self.description)
        self.add_notes=action('Add text files…','附加文本文件…',self.choose_notes)
        self.clear_notes=action('Clear','清空',self.remove_notes)
        self.note_box=QWidget()
        note_row=QHBoxLayout(self.note_box)
        note_row.setContentsMargins(0,0,0,0)
        note_row.addWidget(self.add_notes,1)
        note_row.addWidget(self.clear_notes)
        settings.addWidget(self.note_box)
        self.clear_notes.hide()
        settings.addStretch()
        second = QWidget()
        self.stack.addWidget(second)
        page = QVBoxLayout(second)
        page.setContentsMargins(0,0,0,0)
        rail = horizontal(page)
        self.jump_issue = Choice()
        self.jump_issue.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.jump_issue.activated.connect(self.go_issue)
        rail.addWidget(self.jump_issue,4)
        self.files = PreviewFiles()
        self.files.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        rail.addWidget(self.files,3)
        self.previous_page = action('Previous','上一页',lambda:self.turn_page(-1))
        self.next_page = action('Next','下一页',lambda:self.turn_page(1))
        self.previous_page.setToolTip('PgUp')
        self.next_page.setToolTip('PgDown')
        self.page_number = QSpinBox()
        self.page_number.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.page_number.setKeyboardTracking(False)
        self.page_number.valueChanged.connect(self.go_page)
        self.page_total = QLabel()
        for button in (self.previous_page,self.page_number,self.page_total,self.next_page):
            rail.addWidget(button)
        for key, delta in [('PgUp',-1),('PgDown',1)]:
            shortcut(second, key, lambda n=delta:self.turn_page(n))
        self.content = QStackedWidget()
        page.addWidget(self.content,1)
        self.md = QPlainTextEdit()
        self.md.setReadOnly(True)
        self.content.addWidget(self.md)
        self.photo = Photo()
        self.setup_proofing(page,second)
        page.removeWidget(self.content)
        page.addWidget(self.content,1)
        self.files.currentIndexChanged.connect(self.inspect)
        self.bar = QProgressBar()
        self.body.addWidget(self.bar)
        self.bar.hide()
        self.review_bar = QWidget()
        skin(self.review_bar,'QWidget#reviewBar {background:#fff5dc;border-radius:5px}')
        self.review_bar.setObjectName('reviewBar')
        guard = QHBoxLayout(self.review_bar)
        guard.setContentsMargins(12,7,8,7)
        self.review_count = QLabel()
        skin(self.review_count,'color:#844508;font-weight:600')
        guard.addWidget(self.review_count)
        self.review_picker = Choice()
        self.review_picker.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        self.review_picker.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.review_picker.currentTextChanged.connect(
            lambda text:self.review_picker.setToolTip('<qt>'+escape(text)+'</qt>'))
        guard.addWidget(self.review_picker,1)
        self.open_review = action('Review image','逐图核对',self.review_selected,True)
        self.open_review.setIcon(icon('review','white'))
        guard.addWidget(self.open_review)
        self.body.addWidget(self.review_bar)
        self.review_targets = ()
        self.status = hint('','')
        self.status.setTextFormat(Qt.PlainText)
        self.status.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.body.addWidget(self.status)
        self.body.addWidget(divider())
        buttons = horizontal(self.body)
        self.back = action('Back to selection','返回选择',self.reset)
        self.zoom = zoom_action(self.photo)
        self.zoom.setMinimumWidth(112)
        buttons.addWidget(self.back)
        buttons.addWidget(self.zoom)
        self.quantity = QLabel()
        self.quantity.setObjectName('detail')
        buttons.addWidget(self.quantity)
        buttons.addStretch()
        buttons.addWidget(action('Cancel','取消',self.reject))
        self.make = action('Preview','生成预览',self.prepare,True)
        self.make.setIcon(icon('eye','white'))
        buttons.addWidget(self.make)
        self.pdf_copy=action('Save PDF copy…','另存 PDF 副本…',lambda:self.write(pdf_copy=True))
        buttons.addWidget(self.pdf_copy)
        self.csv18=action('Save CSV…','另存 CSV…',lambda:self.write(csv_copy=True))
        buttons.addWidget(self.csv18)
        self.save = action('Save locally…','保存到本机…',self.write,True)
        self.save.setIcon(icon('export','white'))
        buttons.addWidget(self.save)
        from preflight18 import connect,restore
        connect(self,settings)
        self.reset()
        restore(self)
        live(self, self.translate)
        self.lookup.setFocus()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,'settings'):
            self.settings_area.setFixedWidth(236 if self.width() < 820 else 286)
            self.settings.layout().setSpacing(6 if self.height()<600 else 10)
            self.instructions.setVisible(self.height() > 638)
            self.description.setVisible(self.height() > 550)

    def customize_report(self):
        from dispatch14 import Presentation,PresentationDialog
        if self.busy or self.stack.currentIndex()!=0 or not self.project:return
        dialog=PresentationDialog(self,self.presentation or Presentation(self.project))
        if dialog.exec():
            self.presentation=dialog.value
            self.check_timer18.start()
            self.brand_button.setText(tr('Edit report details…','编辑报告设置…'))
        dialog.deleteLater()

    def edit_aliases(self):
        from privacy11 import load_aliases,save_aliases,catalog
        try:
            store=self.studio.store
            existing=load_aliases(store).get(self.project,[])
            dialog=QInputDialog(self)
            dialog.setWindowTitle(tr('Protect client aliases','保护客户别名'))
            dialog.setInputMode(QInputDialog.TextInput)
            dialog.setOption(QInputDialog.UsePlainTextEditForTextInput)
            dialog.setLabelText(tr('Aliases for '+self.project+'  ·  One per line. Blocked when exporting other projects in this workspace.',
                                   self.project+' 的客户别名。每行一个。在此工作区交付其他项目时拦截。'))
            for text in dialog.findChildren(QLabel):text.setTextFormat(Qt.PlainText)
            dialog.setTextValue('\n'.join(existing))
            dialog.setOkButtonText(tr('Save aliases','保存别名'))
            dialog.setCancelButtonText(tr('Cancel','取消'))
            dialog.resize(500,260)
            if not dialog.exec():return
            if existing!=load_aliases(store).get(self.project,[]):
                raise ValueError(tr('Aliases changed. Open them again.', '别名有变化，请重新打开。'))
            save_aliases(store,self.project,dialog.textValue().splitlines())
            self.other_names=catalog(store,self.project)
            self.status.setText(tr('Client aliases saved locally.','客户别名已保存到当前工作区。'))
        except Exception as err:warning(self,err)

    def remove_notes(self):
        self.notes=()
        self.describe_format()

    def choose_notes(self):
        items=QFileDialog.getOpenFileNames(self,tr('Choose UTF-8 checklists or notes','选择 UTF-8 检查清单或说明'),
                                          '', 'UTF-8 (*.csv *.md *.txt)')[0]
        if not items:return
        try:
            from privacy11 import note_text, MAX_NOTES, MAX_NOTE, catalog
            self.other_names=catalog(self.studio.store,self.project)
            picked=[]
            for index,item in enumerate(items,1):
                path=Path(item)
                if not path.is_file() or path.stat().st_size>MAX_NOTE or len(picked)>=MAX_NOTES:
                    raise ValueError(tr('Choose up to 12 text files, 1 MB each.','最多 12 份文本，每份不超过 1 MB。'))
                with path.open('rb') as stream:raw=stream.read(MAX_NOTE+1)
                try:note_text(path.name,raw,self.other_names)
                except ValueError as exc:
                    raise ValueError(tr(f'Attachment {index}',f'附件 {index}')+' / '+str(exc)) from None
                if any(name.casefold()==path.name.casefold() for name,_ in picked):
                    raise ValueError(tr('Two files have the same name.','附件名称重复。'))
                picked.append((path.name,raw))
            self.notes=tuple(picked)
            self.describe_format()
        except OSError:
            warning(self,tr('Unable to open an attachment.','无法打开所选附件。'))
        except ValueError as exc:warning(self,exc)

    def describe_format(self):
        self.note_box.setVisible(self.format.currentIndex() in (0,3))
        self.clear_notes.setVisible(bool(self.notes))
        self.add_notes.setText(tr(f'Replace files ({len(self.notes)})…',f'替换附件（{len(self.notes)}）…')
                               if self.notes else tr('Add text files…','附加文本文件…'))
        self.add_notes.setToolTip('\n'.join(tr(f'Attachment {i}',f'附件 {i}')+' / '+name
                         for i,(name,_) in enumerate(self.notes,1)) or
                   tr('Optional UTF-8 CSV, TXT or Markdown. Check the text preview before sharing.',
                      '可选 UTF-8 CSV、TXT 或 Markdown。请在交付前核对附件预览。'))
        text = [
            tr('PDF, Markdown and redacted images. Save a PDF copy from the preview before saving the ZIP.',
               '内含 PDF、Markdown 和遮挡后的图片。在预览中可先另存 PDF 副本，再保存 ZIP。'),
            tr('A single PDF with steps, results and evidence images.',
               '一个 PDF 文件，包含步骤、结果和证据图片。'),
            tr('A single PDF without screenshots. The image count refers to the source evidence.',
               '简报 PDF 不含截图。首页图片数仅统计原记录中的证据。'),
            tr('Both PDFs, evidence, Markdown, CSV and a reading guide in one ZIP.',
               '一次生成完整报告、管理简报、证据、Markdown、CSV 与阅读说明。')
        ][self.format.currentIndex()]
        self.description.setText(text)
        self.format.setToolTip(text)

    def translate(self):
        self.context.optional_prefix = tr('Project   /   ', '项目   /   ')
        self.context.setText(self.context.optional_prefix+self.project if self.project else
                             tr('No confirmed project','项目尚未确认'))
        skin(self.context,'color:#1d3f9b;font-size:15px;font-weight:600')
        self.jump_issue.setAccessibleName(tr('Jump to issue', '跳到问题'))
        self.jump_issue.setPlaceholderText(tr('Jump to issue…','跳到问题…'))
        self.page_number.setAccessibleName(tr('PDF page', 'PDF 页码'))
        self.files.setAccessibleName(tr('View report or attachment','预览报告正文或附件'))
        self.lookup.setToolTip(tr('Press Enter for the next match. Your selections stay checked.',
                                  '按回车定位下一项，不改变已选条目。'))
        self.describe_format()
        with QSignalBlocker(self.rows):
            for j in range(self.rows.count()):
                item = self.rows.item(j)
                i = item.data(Qt.UserRole)
                d = self.meta[i]
                from outcomes import resolve, gap_text
                outcome = resolve(d)
                target = outcome.target['version'] if outcome.target else ''
                if not target and any(e['kind']=='retest' and not e.get('pending') for e in d['evidence']):
                    target=tr('Target not set','目标尚未指定')
                versions = d['version']+(' → '+target if target else '')
                title = d['title'].replace('\n',' ') or tr('Untitled', '未命名')
                notice = gap_text(d,outcome) or (tr('Conflicting results', '结论冲突') if outcome.conflict else '')
                from facts16 import limited as scope_limited
                if scope_limited(outcome):
                    notice='   ·   '.join(filter(None,(tr('Limited scope','仅限指定范围'),notice)))
                meta = '    ·    '.join(filter(None, (f'FL-{i:04}', translated(outcome.status),
                                                          translated(d['severity']), versions, notice)))
                item.setText(meta+'    '+title)
                item.setData(Qt.UserRole+1, (title, meta, d['status']=='Draft'))
                item.setToolTip('<qt>'+escape(item.text())+'</qt>')
        if self.stack.currentIndex()==1:
            self.preview_labels()
        else:
            self.count()

    def locate(self,text,advance=False):
        total=self.rows.count()
        if not total or not text.strip():return self.count()
        start=self.rows.currentRow()+int(advance)
        for j in range(total):
            item=self.rows.item((start+j)%total)
            if text.strip().casefold() in item.text().casefold():
                self.rows.setCurrentItem(item)
                self.rows.scrollToItem(item)
                self.count()
                return
        self.count()
        self.status.setText(tr('No match    /    ','无匹配    /    ')+self.status.text())

    def go_page(self,page):
        if self.stack.currentIndex()==1:
            short=self.short_preview
            limit=len(self.thread.executive if short else self.thread.pages)
            if 1<=page<=limit:
                self.files.setCurrentIndex((self.executive_start if short else self.first_page)+page-1)

    def go_issue(self,index):
        if index>=0:
            self.go_page(self.jump_issue.itemData(index))
            self.jump_issue.setCurrentIndex(index)
            self.edit_current.setEnabled(self.current_issue() is not None)

    def turn_page(self,delta):
        if self.stack.currentIndex()==1 and self.files.currentIndex()>=self.first_page:self.go_page(self.page_number.value()+delta)

    def selected(self):
        return [self.rows.item(j).data(Qt.UserRole) for j in range(self.rows.count())
                if self.rows.item(j).checkState()==Qt.Checked]

    def draft_mode(self,enabled):
        if not enabled:
            self.rows.blockSignals(True)
            for j in range(self.rows.count()):
                row=self.rows.item(j)
                if self.meta[row.data(Qt.UserRole)]['status']=='Draft':row.setCheckState(Qt.Unchecked)
            self.rows.blockSignals(False)
        self.count()

    def select_all(self):
        eligible=[]
        for j in range(self.rows.count()):
            row=self.rows.item(j)
            if self.include_drafts.isChecked() or self.meta[row.data(Qt.UserRole)]['status']!='Draft':
                eligible.append(row)
        checking=any(row.checkState()!=Qt.Checked for row in eligible)
        self.rows.blockSignals(True)
        for j in range(self.rows.count()):
            row=self.rows.item(j)
            draft=self.meta[row.data(Qt.UserRole)]['status']=='Draft'
            row.setCheckState(Qt.Checked if checking and (not draft or self.include_drafts.isChecked()) else Qt.Unchecked)
        self.rows.blockSignals(False)
        self.count()

    def draft_key(self):
        return self.project,self.anchor,tuple(self.selected())

    def restore_settings(self):
        pending=getattr(self.studio,'pending_delivery',None)
        if not pending or pending[0]!=self.draft_key() or self.busy:return
        try:self.check_anchor(self.expected,self.meta)
        except ValueError as err:return warning(self,err)
        self.format.setCurrentIndex(pending[1])
        self.lang.setCurrentIndex(pending[2])
        self.scope.setText(pending[3])
        if len(pending)>4:self.resume_issue=pending[4]
        self.studio.pending_delivery=None
        self.restore_export.hide()
        self.count()

    def list_reviews(self, ids):
        targets = tuple((i,uid,name) for i in ids for uid,name in pending_reviews(self.meta[i]))
        self.review_bar.setVisible(bool(targets) and self.stack.currentIndex()==0)
        self.review_count.setText(tr(f'Review before export   {len(targets)}',f'交付前待复核   {len(targets)}'))
        self.review_picker.setAccessibleName(tr('Issues and images to review','待复核的问题和证据图号'))
        if targets != self.review_targets:
            last = self.review_picker.currentData()
            self.review_targets = targets
            self.review_picker.clear()
            for i,uid,name in targets:
                title = self.meta[i]['title'].replace('\n',' ')
                self.review_picker.addItem(f'FL-{i:04}    /    {name}    ·    {title}',uid)
                if uid == last:
                    self.review_picker.setCurrentIndex(self.review_picker.count()-1)
        return bool(targets)

    def check_anchor(self, expected, snapshots):
        # Even unsaved edits (for example a pending autosave) invalidate consent.
        w = self.studio
        if w.current!=self.anchor or getattr(w,'dirty',False):
            raise ValueError('归属或内容已更新，请重新选择并核对')
        verify_issue(self.anchor, w.data, self.project, expected)
        def overlay(d):
            return (d.get('review_required'), [(review_key(e),e.get('reviewed'),e.get('pending'))
                    for e in d['evidence']])
        if overlay(w.data)!=overlay(snapshots[self.anchor]):
            raise ValueError('内容、遮挡或项目已变化。请关闭本窗口并重新核对交付。')

    def review_selected(self):
        # Work from a detached, revision-checked issue. Keep the selection,
        # report language, filters, and the underlying canvas undo stack.
        j = self.review_picker.currentIndex()
        if self.busy or self.stack.currentIndex()!=0 or not 0<=j<len(self.review_targets):
            return
        i,uid,_ = self.review_targets[j]
        if i not in self.selected():
            return
        store = self.studio.store
        try:
            self.check_anchor(self.expected,self.meta)
            if i!=self.anchor:
                verify_issue(self.anchor,store.current(self.anchor),self.project,self.expected,self.meta)
            row = store.current(i)
            verify_issue(i,row,self.project,self.expected,self.meta)
            entries = [e for e in row['evidence'] if not e.get('pending')]
            images = [store.photo(i,e) for e in entries]
            index = next(k for k,e in enumerate(entries) if e['uid']==uid)
            dialog = Review(self,entries,images,index,required=True)
            dialog.context.setText(f'FL-{i:04}    ·    '+row['title']+'    ·    '+self.project)
            if not dialog.exec():self.review_interrupted=True
            dialog.deleteLater()
            if row==self.meta[i]:
                return
            self.check_anchor(self.expected,self.meta)
            if i!=self.anchor:
                verify_issue(self.anchor,store.current(self.anchor),self.project,self.expected,self.meta)
            verify_issue(i,store.current(i),self.project,self.expected,self.meta)
            store.save(i,row)
            self.expected[i] = row['revision']
            self.meta[i] = row
            if i==self.anchor:
                w = self.studio
                for live,saved in zip(w.data['evidence'],row['evidence']):
                    for key in ('reviewed','reviewed_at','review_key','note'):
                        if key in saved:
                            live[key]=saved[key]
                        else:
                            live.pop(key,None)
                w.data['revision'] = row['revision']
                w.timeline_labels()
                w.info()
            self.failed = ''
            self.count()
            (self.open_review if self.review_targets else self.make).setFocus()
        except Exception as err:
            warning(self,err)

    def count(self):
        from publication import client_question
        self.check_timer18.start()
        ids = self.selected()
        pending=getattr(self.studio,'pending_delivery',None)
        self.restore_export.setVisible(bool(pending and pending[0]==self.draft_key() and not self.busy and self.stack.currentIndex()==0))
        pending_review = self.list_reviews(ids)
        rows = [self.meta[i] for i in ids]
        drafts = sum(d['status']=='Draft' for d in rows)
        missing = sum(d['decision']=='needs_context' and not client_question(d) for d in rows)
        pending = sum(bool(e.get('pending')) for d in rows for e in d['evidence'])
        total = sum(d['status']=='Draft' for d in self.meta.values())
        eligible = self.include_drafts.isChecked()
        available = len(self.meta)-(0 if eligible else total)
        checked = len(rows)-(0 if eligible else drafts)
        self.all_button.setText(tr('Clear all','清空') if available==checked and available else tr('Select all','全选'))
        self.all_button.setEnabled(bool(available) and not self.busy)
        self.quantity.setText(tr(f'{len(rows)} selected',f'已选 {len(rows)} 条'))
        self.make.setText(tr('Review drafts','预览并核对草稿') if drafts else tr('Preview','生成预览'))
        self.make.setEnabled(bool(rows) and not self.busy and not pending_review)
        skin(self.status,'color:#98520d;font-weight:600' if drafts or self.failed else 'color:#546178')
        if self.busy:
            message = (tr('Canceling after the current image…', '正在取消，等待当前图片处理结束…') if self.cancelled
                       else tr('Checking records and preparing the report…','正在核对记录并生成报告…'))
        elif self.failed:
            message = tr('Preview failed    /    ', '生成失败    /    ')+localize(self.failed)
        elif not self.project:
            message = tr('Confirm the full project name in the workspace before exporting.',
                         '请返回工作台确认完整项目名称后再交付。')
        elif not ids:
            message = (tr('Select issues to preview. Select all skips drafts by default.',
                          '请勾选要预览的问题。“全选”默认跳过草稿。') if available else
                       tr('Only drafts here. Record an issue or enable draft review.',
                          '当前只有草稿。请先记录问题，或勾选包含草稿后核对。'))
        else:
            message = tr(f'Drafts {drafts} / {total}    ·    Missing question {missing}    ·    Local candidates skipped {pending}',
                         f'草稿 {drafts} / {total}    ·    尚无具体提问 {missing}    ·    跳过 {pending} 张候选')
            if drafts:
                message += tr('    ·    Selected drafts will be exported.', '    ·    草稿将交付，请逐条核对')
        self.status.setText(message)

    def reset(self):
        if self.busy:
            return
        if self.stack.currentIndex()==1:
            # A later, failed run must not leave an older report available.
            self.saved_place=(self.preview_ids,self.preview_config[0],self.files.currentIndex())
            self.archive.close()
            self.archive = None
            self.package = None
            self.thread.result = None
            self.thread.pages.clear()
            self.preview_ids = ()
            self.md.clear()
            self.photo.display(QImage())
            self.files.clear()
            self.jump_issue.clear()
        self.failed = ''
        self.stack.setCurrentIndex(0)
        for w in (self.zoom,self.back,self.save,self.pdf_copy,self.csv18):
            w.hide()
        self.all_button.show()
        self.make.show()
        self.count()

    def config(self):
        return (self.format.currentIndex(),self.lang.currentIndex(),self.scope.text(),
                self.notes if self.format.currentIndex() in (0,3) else (),self.presentation)

    def prepare(self):
        if self.busy or self.stack.currentIndex()!=0:
            return
        ids = self.selected()
        if not ids:
            return warning(self, tr('Select at least one issue.', '请勾选至少一条问题'))
        if self.list_reviews(ids):
            self.review_picker.setFocus()
            return
        self.failed = ''
        try:
            from clients19 import for_delivery,stamp,changed
            if stamp(self.studio.store.db,self.project)!=self.link19:raise ValueError(changed())
            self.other_names=for_delivery(self.studio.store,self.project,self.presentation)
        except Exception as err:return warning(self,err)
        self.busy = True
        self.cancelled = False
        self.stack.setEnabled(False)
        self.count()
        self.bar.setRange(0, len(ids))
        self.bar.setValue(0)
        self.bar.show()
        self.preview_config = self.config()
        self.thread = Printer(self.studio.path, ids, 'zh' if self.lang.currentIndex() else 'en', self.scope.text())
        self.thread.brief = self.format.currentIndex()==2
        self.thread.complete_set=self.format.currentIndex()==3
        self.thread.presentation=self.presentation
        self.thread.notes=self.preview_config[3]
        self.thread.other_names=self.other_names
        self.thread.client_file='report.md + report.pdf' if self.format.currentIndex() in (0,3) else 'report.pdf'
        self.thread.project = self.project
        self.thread.expected = dict(self.expected)
        self.thread.snapshots = {i:self.meta[i] for i in set(ids) | {self.anchor}}
        self.thread.anchor = self.anchor
        self.destroyed.connect(self.thread.interrupt_and_wait)
        self.thread.increment.connect(self.update_progress)
        self.thread.finished.connect(self.complete)
        self.thread.start()

    def update_progress(self, n, total):
        self.bar.setValue(n)

    def check_preview(self):
        # The worker reads a consistent snapshot. Detect a writer that
        # reassigns an issue or changes a redaction while the PDF renders.
        ids = tuple(self.thread.selection)
        if tuple(self.selected())!=ids or self.config()!=self.preview_config:
            raise ValueError('选择已变化，请重新预览')
        self.check_anchor(self.thread.expected,self.thread.snapshots)
        for i in set(ids) | {self.anchor}:
            verify_issue(i,self.studio.store.current(i),self.project,self.thread.expected,self.thread.snapshots)

    def check_privacy(self):
        from privacy11 import catalog,check_fields,inspect_generated
        from clients19 import for_delivery,changed
        names=for_delivery(self.studio.store,self.project,self.presentation)
        if names.link_stamp!=self.link19:raise ValueError(changed())
        from supplement19 import verify
        verify(self.studio.store,self.thread.selection,names,getattr(self.thread,'support_stamp',()))
        if self.presentation:self.presentation.validate(self.project,names)
        if names.policy!=self.thread.other_names.policy:
            check_fields(((i,self.meta[i]) for i in self.thread.selection),self.thread.scope,names,self.thread.client_file)
            inspect_generated(self.thread.result,self.thread.pages,names,fields_checked=True,complete=self.thread.extra_check)
        return names

    def complete(self):
        self.thread.wait()
        self.busy = False
        self.bar.hide()
        self.stack.setEnabled(True)
        if self.cancelled:
            super().reject()
            return
        self.failed = self.thread.error
        if not self.failed:
            try:
                self.check_preview()
                self.check_privacy()
            except Exception as err:
                self.failed = str(err)
                self.thread.result = None
                self.thread.error = self.failed
        self.count()
        if self.failed:
            return
        self.preview_ids = tuple(self.thread.selection)
        self.package = self.thread.result
        self.archive = ZipFile(BytesIO(self.package))
        with QSignalBlocker(self.files):
            self.files.clear()
            self.files.addItem('')
            self.files.addItems([n for n in self.archive.namelist() if n.endswith('.png')])
            self.first_note = self.files.count()
            self.files.addItems([n for n in self.archive.namelist() if n.startswith('Supplement/')])
            if self.thread.complete_set:self.files.addItems(['Issues.csv','Readme.txt'])
            self.first_page = self.files.count()
            self.files.page_start = self.first_page
            self.files.addItems(['']*len(self.thread.pages))
            self.executive_start=self.files.count()
            self.files.second_pdf=self.executive_start
            self.files.addItems(['']*len(self.thread.executive))
        self.short_preview=False
        self.jump_issue.clear()
        self.jump_issue.addItem('',1)
        for i, n in issue_pages(self.thread.pages).items():
            self.jump_issue.addItem(f'FL-{i:04}    '+self.meta[i]['title'].replace('\n',' '),n)
        with QSignalBlocker(self.page_number):
            self.page_number.setRange(1,len(self.thread.pages))
            self.page_number.setValue(1)
        self.page_total.setText('/  '+str(len(self.thread.pages)))
        self.md.setPlainText(self.archive.read('report.md').decode('utf8'))
        self.stack.setCurrentIndex(1)
        self.all_button.hide()
        self.make.hide()
        self.back.show()
        self.save.show()
        self.csv18.setVisible(self.preview_config[0]==3)
        self.pdf_copy.setVisible(self.preview_config[0] in (0,3))
        self.preview_labels()
        self.init_proofing()
        place=self.saved_place
        resume=place and place[:2]==(self.preview_ids,self.preview_config[0]) and 0<=place[2]<self.files.count()
        index=place[2] if resume else self.first_page
        focus=getattr(self,'resume_issue',None)
        if focus in self.preview_ids:
            index=self.first_page+issue_pages(self.thread.pages).get(focus,1)-1
        self.resume_issue=None
        if self.files.currentIndex()==index:self.inspect(index)
        else:self.files.setCurrentIndex(index)
        self.files.setFocus()

    def preview_labels(self):
        self.jump_issue.setItemText(0,tr('Overview and index','概览与目录'))
        with QSignalBlocker(self.files):
            self.files.setItemText(0, tr('Report text', '报告正文')+'    /    report.md')
            total = len(self.thread.pages)
            for n in range(total):
                self.files.setItemText(self.first_page+n, tr('PDF preview', 'PDF 排版预览')+f'    {n+1} / {total}')
            for n in range(len(self.thread.executive)):
                self.files.setItemText(self.executive_start+n,tr('Executive PDF','管理简报 PDF')+f'    {n+1} / {len(self.thread.executive)}')
            self.files.setToolTip(self.files.currentText())
        count = len(self.preview_ids)
        self.quantity.setText(tr(f'{count} issue' if count==1 else f'{count} issues', f'{count} 条问题'))
        drafts = sum(self.meta[i]['status']=='Draft' for i in self.preview_ids)
        message = self.format.currentText()+'    /    '+self.lang.currentText()
        if self.first_note>1:
            pictures = self.first_note-1
            sources=sum('/evidence-' in n for n in self.archive.namelist())
            message += tr(f'    ·    Source images {sources} / {pictures} total', f'    ·    证据 {sources} 张，含派生图共 {pictures} 张')
        if self.preview_config[3]:
            n=len(self.preview_config[3])
            message+=tr(f'    ·    Review {n} text '+('file' if n==1 else 'files'),f'    ·    附件 {n} 份，请核对正文。')
        if drafts:
            message += tr(f'    ·    Drafts included {drafts}. Check before saving.', f'    ·    含 {drafts} 条草稿，请确认可交付')
        else:
            message += tr('    ·    Check project, text and redactions.', '    ·    请核对项目、文字及遮挡。')
        self.status.setText(message)

    def inspect(self,j):
        if j<0:return
        self.update_pair(j)
        if j>=self.first_page:
            short=j>=self.executive_start
            pages=self.thread.executive if short else self.thread.pages
            if self.short_preview!=short:
                self.short_preview=short
                self.jump_issue.clear()
                self.jump_issue.addItem(tr('Overview and index','概览与目录'),1)
                for i,n in issue_pages(pages).items():
                    self.jump_issue.addItem(f'FL-{i:04}    '+self.meta[i]['title'].replace('\n',' '),n)
                self.page_total.setText('/  '+str(len(pages)))
            page=j-(self.executive_start if short else self.first_page)+1
            self.page_number.blockSignals(True)
            self.page_number.setMaximum(len(pages))
            self.page_number.setValue(page)
            self.page_number.blockSignals(False)
            self.jump_issue.setCurrentIndex(max(k for k in range(self.jump_issue.count()) if self.jump_issue.itemData(k)<=page))
        else:self.jump_issue.setCurrentIndex(-1)
        self.edit_current.setEnabled(self.current_issue() is not None)
        self.jump_issue.setToolTip('<qt>'+escape(self.jump_issue.currentText())+'</qt>')
        reading=j>=self.first_page
        self.previous_page.setEnabled(reading and self.page_number.value()>1)
        self.next_page.setEnabled(reading and self.page_number.value()<self.page_number.maximum())
        self.page_number.setVisible(reading)
        self.page_total.setVisible(reading)
        self.previous_page.setVisible(reading)
        self.next_page.setVisible(reading)
        self.files.setToolTip(self.files.itemText(j))
        self.photo.verticalScrollBar().setValue(0)
        if self.first_note<=j<self.first_page or j==0:
            key='report.md' if j==0 else self.files.itemText(j)
            self.md.setPlainText(self.archive.read(key).decode('utf-8-sig'))
            self.content.setCurrentIndex(0)
            self.zoom.hide()
            return
        self.content.setCurrentIndex(1)
        self.zoom.setVisible(True)
        if j>=self.first_page:self.photo.display(render_preview(pages[page-1],self.archive),reset=True)
        elif j>0:self.photo.display(QImage.fromData(self.archive.read(self.files.itemText(j))),reset=True)

    def choose_destination(self, stem, ext):
        return QFileDialog.getSaveFileName(self, tr('Save report', '保存交付材料'),
                                           stem+'.'+ext, ext.upper()+' (*.'+ext+')')[0]

    def write(self,*,pdf_copy=False,csv_copy=False):
        if self.stack.currentIndex()!=1 or self.busy:
            return
        ids = self.preview_ids
        if pdf_copy and self.preview_config[0] not in (0,3):return
        if csv_copy and (self.preview_config[0]!=3 or pdf_copy):return
        kind = 4 if csv_copy else 1 if pdf_copy else self.preview_config[0]
        ext = 'csv' if csv_copy else 'pdf' if kind in (1,2) else 'zip'
        prefix='Report-' if self.presentation and not self.presentation.credit else 'FrameLog-'
        stem = f'FL-{ids[0]:04}' if len(ids)==1 else prefix+datetime.now().strftime('%Y%m%d-%H%M%S')
        if kind==2 or (pdf_copy and self.files.currentIndex()>=self.executive_start):
            stem += '-brief'
        if kind==3:stem+='-package'
        dest = self.choose_destination(stem, ext)
        if not dest:
            return
        if not dest.lower().endswith('.'+ext):
            dest += '.'+ext
            if Path(dest).exists() and not self.studio.confirm(tr(f'Replace {dest}?', f'确认覆盖 {dest} ？')):
                return
        try:
            store = self.studio.store
            with store.db:
                store.db.execute('BEGIN IMMEDIATE')
                self.check_preview()
                if self.package is not self.thread.result:
                    raise ValueError(tr('Preview changed. Generate it again.','预览内容已变化，请重新生成。'))
                from privacy11 import filename
                names=self.check_privacy()
                filename(Path(dest).name,names)
                key='Issues.csv' if csv_copy else 'Executive.pdf' if pdf_copy and self.files.currentIndex()>=self.executive_start else 'report.pdf'
                from message15 import DeliveryRecord
                content=self.archive.read(key) if ext in ('pdf','csv') else self.package
                record=DeliveryRecord.saved(self,2 if key=='Executive.pdf' else kind,dest,content)
                if self.presentation and self.presentation.client:
                    from clients19 import remember_recipient
                    remember_recipient(store.db,self.project,self.presentation.client)
                write_file(dest,content)
        except OSError as err:
            return warning(self,tr('Could not save this file. Choose an existing, writable folder and try again. Your preview is still available.',
                                   '文件未保存。请重新选择已有且可写的文件夹再试，当前预览已保留。')+'\n'+str(err))
        except Exception as err:
            return warning(self, err)
        self.studio.last_delivery=record
        from projects18 import receipt
        try:receipt(self.studio.store.db,record)
        except Exception as err:warning(self,tr('File saved. Export history could not be updated. ','文件已保存，未能更新交付历史。')+str(err))
        if csv_copy:
            self.status.setText(tr('Issue list saved. You can still save the package.','问题清单已保存，仍可保存完整交付包。'))
            return
        if pdf_copy:
            self.status.setText(tr('PDF copy saved. You can still save this ZIP.', 'PDF 副本已保存，仍可保存本次 ZIP。'))
            return
        self.studio.pending_delivery=None
        self.dest = dest
        self.accept()

    def reject(self):
        if self.busy:
            self.cancelled = True
            self.thread.requestInterruption()
            self.count()
            return
        if self.project and self.review_interrupted and self.selected():
            self.studio.pending_delivery=(self.draft_key(),self.format.currentIndex(),self.lang.currentIndex(),self.scope.text())
        super().reject()

