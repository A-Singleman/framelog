from theme14 import skin, colour
"""Android details and a signed, previewable retest scope. No write occurs in this window."""
from copy import deepcopy
from datetime import datetime, timezone
from html import escape

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QSizePolicy, QStackedWidget, QTableWidget, QTableWidgetItem, QTextBrowser,
    QVBoxLayout, QWidget,
)

from i18n import tr, bind_language, localize
from layout11 import layout_of, layout_label, strip_layout
from icons import icon
from signing13 import SigningNotice
from panels import (Choice, ProjectLabel, ReviewLabel, action, checkbox, divider, field, hint,
                    horizontal, label, shell, translated)
from provenance import code
from outcomes import is_import
from outcomes import orientation as direction_of


def direction(width, height):
    return 'portrait' if width < height else 'landscape' if width > height else 'square'


def orientation(entry):
    key = direction_of(entry)
    return {'portrait': tr('Portrait', '竖屏'), 'landscape': tr('Landscape', '横屏'),
            'square': tr('Square', '方形')}.get(key, '')


def layout_name(entry):
    key = layout_of(entry)
    return layout_label(key) if key else ''


def step_note(d, entry, *, signed=False):
    """Advisory only. A rotation in a procedure can be intentional."""
    from coverage7 import _directions
    steps = entry.get('steps', '').strip()
    now = direction_of(entry)
    if not steps:
        return ''
    original = d.get('steps', '').strip()
    extra = entry.get('capture_step', '').strip()
    inherited = original and steps in (original, original + '\n' + extra)
    tested=layout_of(entry)
    required=layout_of(d)
    step_layout=layout_of({'conditions':steps})
    if (tested and step_layout in ('compact','wide') and tested!=step_layout) or (
            inherited and tested and required in ('compact','wide') and tested!=required):
        if inherited:
            return (tr('Same steps · Check layout', '步骤与初测相同，请核对布局') if signed else
                    tr('Initial steps · Check layout', '沿用初测步骤，请核对布局'))
        return tr('Check the layout in steps', '请核对步骤中的布局')
    if not now:return ''
    directions = _directions(steps)
    before = direction_of(d['evidence'][0]) if d.get('evidence') else ''
    opposite = bool(directions and now not in directions)
    if inherited and (opposite or (before and before != now)):
        if signed:
            # Old records cannot establish whether matching text was typed by hand.
            return tr('Matches initial steps · Check orientation', '步骤与初测相同，请核对方向')
        return tr('Initial steps · Check orientation', '沿用初测步骤，请核对方向')
    if opposite:
        return tr('Check orientation in steps', '请核对步骤中的方向')
    return ''


class StepHint(QLabel):
    def __init__(self):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        skin(self,'font-size:12px;color:#85460e;font-weight:600;')
        self.hide()

    def update_note(self, note):
        self.setText(note)
        self.setVisible(bool(note))


def _plain(name=''):
    w = QLabel()
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    w.setWordWrap(True)
    w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return w


class DeviceInfo(QFrame):
    """Compact, local-only source facts for the image actually being inspected."""
    def __init__(self):
        super().__init__()
        self.entry = None
        self.setObjectName('deviceFacts')
        skin(self,
            'QFrame#deviceFacts{background:#f5f8fd;border-radius:5px;border:1px solid #e2e9f4;}'
            'QLabel{font-size:12px;} QLabel#deviceTitle{font-weight:600;color:#1e406e;}'
            'QLineEdit{font-size:12px;background:#fff;padding:3px 5px;}')
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        box = QVBoxLayout(self)
        box.setContentsMargins(10, 6, 9, 7)
        box.setSpacing(3)
        head = horizontal(box, 4)
        self.glyph = QLabel()
        self.glyph.setPixmap(icon('phone', '#315880', 16).pixmap(16, 16))
        head.addWidget(self.glyph)
        self.device = _plain('deviceTitle')
        head.addWidget(self.device, 1)
        self.more = action('Package', '包名', self.expand)
        self.more.setObjectName('link')
        self.more.setCheckable(True)
        self.more.setMinimumWidth(75)
        self.more.setIcon(icon('down', '#2452c9', 13))
        head.addWidget(self.more)
        self.model = _plain()
        self.build = _plain()
        self.screen = _plain('muted')
        box.addWidget(self.model)
        box.addWidget(self.build)
        box.addWidget(self.screen)
        self.package_box = QWidget()
        row = QHBoxLayout(self.package_box)
        row.setContentsMargins(0, 3, 0, 0)
        row.setSpacing(5)
        self.package = QLineEdit()
        self.package.setReadOnly(True)
        self.package.setMinimumWidth(0)
        self.package.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        row.addWidget(self.package, 1)
        self.copy = action('Copy', '复制', self.copy_package)
        self.copy.setIcon(icon('copy', '#2452c9', 14))
        self.copy.setObjectName('link')
        self.copy.setMinimumWidth(79)
        row.addWidget(self.copy)
        box.addWidget(self.package_box)
        self.package_box.hide()
        bind_language(self, self.render)
        self.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.glyph.setVisible(event.size().width() >= 245)

    def expand(self):
        self.package_box.setVisible(self.more.isChecked())
        self.render()

    def copy_package(self):
        if self.entry and self.package.text():
            QApplication.clipboard().setText(self.package.text())
            self.copy.setText(tr('Copied', '已复制'))

    def show_entry(self, entry, index=0):
        if not entry or not entry.get('android'):
            self.entry = None
            self.package.clear()
            self.package.setToolTip('')
            self.hide()
            return
        if not self.entry or self.entry.get('uid') != entry.get('uid'):
            self.more.setChecked(False)
            self.package_box.hide()
        self.entry, self.index = entry, index
        self.render()
        self.show()

    def render(self):
        if not self.entry:
            return
        a = self.entry['android']
        mode = {'emulator': tr('Emulator', '模拟器'), 'physical': tr('Device', '真机')}.get(a['kind'], 'ADB')
        self.device.setText(f"{code(self.entry, self.index)} · Android {a['android'] or '—'}")
        self.model.setText(a.get('model') or tr('Unknown model', '型号未知'))
        build = self.entry.get('version') or tr('Unknown', '未知')
        self.build.setText(tr('Build  ', '构建  ') + build + '   ·   ' + mode)
        self.screen.setText(f"{orientation(self.entry)}   ·   {a['width']} × {a['height']} px")
        self.screen.setToolTip(tr('Local candidate', '本机候选') if self.entry.get('pending')
                               else translated(self.entry['kind']))
        package = a.get('package', '')
        if self.package.text() != package:
            self.package.setText(package)
            self.package.home(False)
        self.package.setToolTip('<qt>' + escape(package) + '</qt>')
        self.package.setAccessibleName(tr('App package', '应用包名'))
        self.more.setText(tr('Hide', '收起') if self.more.isChecked() else tr('Package', '包名'))
        self.more.setAccessibleName(tr('Show or hide the app package', '显示或隐藏应用包名'))
        self.copy.setText(tr('Copy', '复制'))
        self.copy.setAccessibleName(tr('Copy app package', '复制应用包名'))


def _event(e):
    return e.get('captured_at') or e.get('imported_at') or ''


def _chronology(e):
    stamp = _event(e)
    try:
        dt = datetime.fromisoformat(stamp)
        if dt.tzinfo:
            return (0, dt.astimezone(timezone.utc).replace(tzinfo=None))
        return (1, dt)
    except (ValueError, TypeError, OverflowError):
        return (2, datetime.max)


def _round_label(e, i):
    return '  ·  '.join(filter(None, (code(e, i), e.get('version'), layout_name(e), orientation(e), translated(e['conclusion']))))


class Timeline(QDialog):
    """Select by UID, never by presentation order. Return intent to the workspace owner."""
    def __init__(self, parent, d, index=0):
        from outcomes import resolve, valid_facts
        super().__init__(parent)
        self.d = deepcopy(d)
        self.result_now = resolve(self.d)
        self.rows = sorted(((j, e) for j, e in enumerate(self.d['evidence'])
                            if e['kind'] == 'retest' and not e.get('pending')),
                           key=lambda row: _chronology(row[1]))
        self.refs = {e['uid']: code(e, j) for j, e in self.rows}
        self.overall = self.result_now.status
        self.stale = {e['uid'] for _, e in self.rows if self.d.get('verification_invalid') or not valid_facts(self.d,e)}
        self.jump_index = self.change = None
        self.editing = False
        self.excluded = set((self.result_now.scope or {}).get('excluded', []))
        self.open_ids = {e['uid'] for e in self.result_now.open}
        self.target_uid = (self.result_now.target or {}).get('uid')
        shell(self, 'Retest timeline', '复测时间线', 1032, 682)
        self.body.setSpacing(8)
        self.context.setText('    /    '.join(filter(None, (d['project'], d['title'].replace('\n', ' ')))))
        head = horizontal(self.body, 12)
        self.badge = QLabel()
        self.badge.setTextFormat(Qt.PlainText)
        head.addWidget(self.badge)
        self.target_label = ReviewLabel()
        skin(self.target_label,'font-weight:600;color:#21354f;')
        head.addWidget(self.target_label, 1)
        self.edit = action('Review scope', '核对目标与范围', self.begin)
        self.edit.setIcon(icon('settings', colour(self,'#2452c9')))
        self.edit.setObjectName('soft')
        self.edit.setEnabled(len(self.stale) < len(self.rows))
        head.addWidget(self.edit)
        self.warning = ReviewLabel()
        skin(self.warning,'background:#fff4df;color:#85460e;padding:3px 9px;border-radius:4px;')
        self.body.addWidget(self.warning)
        self.table = QTableWidget(len(self.rows), 7)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(51)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        skin(self.table,
            'QHeaderView::section{background:#f5f7fb;color:#54627a;font-size:12px;font-weight:600;'
            'border:0;border-bottom:1px solid #dfe5ef;padding:7px 5px;text-align:left;}'
            'QTableWidget::item{padding:0px 4px;border-bottom:1px solid #ebeff6;font-size:12px;}'
            'QTableWidget::item:selected{background:#edf3ff;color:#173d8f;}'
            'QTableWidget::item:hover:!selected{background:#f7f9fc;}'
            'QTableWidget:focus{border:1px solid #89a7e8;}')
        hdr = self.table.horizontalHeader()
        hdr.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hdr.setHighlightSections(False)
        for col, width in enumerate((92, 108, 112, 145, 139, 139, 125)):
            self.table.setColumnWidth(col, width)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        hdr.setMinimumSectionSize(67)
        for row, (i, e) in enumerate(self.rows):
            for col in range(self.table.columnCount()):
                item = QTableWidgetItem()
                item.setFlags(Qt.ItemIsSelectable | Qt.ItemIsEnabled)
                item.setData(Qt.UserRole, e['uid'])
                self.table.setItem(row, col, item)
        self.table.setMinimumHeight(92 if len(self.rows)==1 else 132)
        self.table.setMaximumHeight(max(156, 42+51*len(self.rows)))
        self.table.currentCellChanged.connect(self.details)
        self.table.cellDoubleClicked.connect(self.jump)
        self.table.itemChanged.connect(self.checked)
        self.body.addWidget(self.table, 5)
        self.pages = QStackedWidget()
        self.pages.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.pages.setMinimumHeight(124)
        self.body.addWidget(self.pages, 4)
        self.read = QWidget()
        read_box = QVBoxLayout(self.read)
        read_box.setContentsMargins(0, 0, 0, 0)
        read_box.setSpacing(4)
        row = horizontal(read_box)
        self.caption = ProjectLabel()
        skin(self.caption,'font-weight:600;')
        row.addWidget(self.caption, 1)
        self.step_hint = StepHint()
        self.step_hint.setWordWrap(False)
        row.addWidget(self.step_hint)
        self.history = action('Scope history', '范围调整记录', self.toggle_history)
        self.history.setObjectName('link')
        self.history.setCheckable(True)
        self.history.setMinimumWidth(121)
        self.audit=''
        row.addWidget(self.history)
        self.browser = QTextBrowser()
        self.browser.setOpenLinks(False)
        self.browser.setOpenExternalLinks(False)
        skin(self.browser,'QTextBrowser{background:#f7f9fc;border:0;border-radius:5px;padding:5px 8px;}')
        read_box.addWidget(self.browser, 1)
        self.pages.addWidget(self.read)
        self.build_editor()
        self.sign_notice = SigningNotice(self.reviewer)
        self.sign_notice.bind_workspace(parent,d.get('project'))
        self.body.addWidget(self.sign_notice)
        self.body.addWidget(divider())
        end = horizontal(self.body, 10)
        self.note = hint('', '')
        end.addWidget(self.note, 1)
        self.back = action('Done', '完成', self.cancel)
        self.back.setMinimumWidth(max(82, self.back.fontMetrics().horizontalAdvance('Cancel')+30))
        end.addWidget(self.back)
        self.view = action('Show evidence', '查看证据', self.jump, True)
        self.view.setIcon(icon('eye', 'white'))
        end.addWidget(self.view)
        self.save = action('Apply scope', '确认调整', self.commit, True)
        self.save.hide()
        end.addWidget(self.save)
        row = next((r for r, (j, _) in enumerate(self.rows) if j == index), None)
        if row is None:
            row = next((r for r, (_, e) in enumerate(self.rows) if e['uid'] in self.open_ids),
                       self.target.currentIndex())
        if row < 0 and self.rows:
            row=0
        self.table.setCurrentCell(row, 0)
        self.render()
        bind_language(self, self.render)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, 'table'):
            return
        short = event.size().height() < 610
        self.table.verticalHeader().setDefaultSectionSize(42 if short else 51)
        compact = event.size().width() < 887
        widths = (78, 76, 98, None, 119, 98, 90) if compact else (92,108,112,None,139,139,125)
        if compact != getattr(self, '_compact', None):
            self._compact = compact
            for col, width in enumerate(widths):
                if width:
                    self.table.setColumnWidth(col,width)

    def build_editor(self):
        editor = QWidget()
        box = QVBoxLayout(editor)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(5)
        row = horizontal(box)
        row.addWidget(label('Target', '目标', 'detail'))
        self.target = Choice()
        self.target.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for _, e in self.rows:
            self.target.addItem('', e['uid'])
        self.target.setCurrentIndex(-1 if self.target_uid in self.stale else self.target.findData(self.target_uid))
        self.target.currentIndexChanged.connect(self.target_changed)
        row.addWidget(self.target, 2)
        self.auto=action('Restore automatic scope','恢复自动范围',self.toggle_auto)
        self.auto.setCheckable(True)
        self.auto.setObjectName('link')
        self.auto.setVisible(bool(self.result_now.scope))
        row.addWidget(self.auto)
        row.addWidget(label('Reviewer', '判定人', 'detail'))
        self.reviewer = field('Name or ID', '对外姓名或代号')
        row.addWidget(self.reviewer, 1)
        row = horizontal(box)
        row.addWidget(label('Reason', '调整依据', 'detail'))
        self.reason = field('Explain the release, rollback or change in test coverage', '说明目标发布版本、回滚或测试范围调整依据')
        row.addWidget(self.reason, 1)
        self.impact = QTextBrowser()
        self.impact.setOpenLinks(False)
        self.impact.setOpenExternalLinks(False)
        skin(self.impact,'QTextBrowser{color:#70411a;background:#fff5e6;border:0;padding:2px 4px;border-radius:4px;}')
        self.impact.setMinimumHeight(42)
        self.impact.setMaximumHeight(106)
        box.addWidget(self.impact,1)
        self.rule = hint('The target stays pinned. All signed results remain in the report.',
                         '确认后固定目标。已签署的全部复测仍会列入报告。')
        box.addWidget(self.rule)
        self.override_initial=checkbox('Approve an exception to E01. Limit the conclusion to this scope.',
                                       '批准初测 E01 的覆盖例外，结论仅适用于本次指定范围。')
        skin(self.override_initial,'color:#85460e;font-size:12px;font-weight:600;')
        self.override_initial.hide()
        self.override_initial.toggled.connect(self.preview)
        box.addWidget(self.override_initial)
        self.confirm = checkbox('I reviewed the target, the excluded evidence and the resulting status.',
                                '我已核对目标、排除的证据及调整后的整体状态。')
        self.confirm.toggled.connect(self.enable_save)
        self.reviewer.textChanged.connect(self.reset_consent)
        self.reason.textChanged.connect(self.reset_consent)
        box.addWidget(self.confirm)
        box.addStretch()
        self.pages.addWidget(editor)

    def render(self):
        from closure9 import audit_text, needs_review
        from chronology10 import warning as time_warning, warnings as time_warnings
        self.audit=audit_text(self.d)
        self.history.setVisible(bool(self.audit or self.d.get('scope_history')))
        out = self.result_now
        bg, fg = {'Verified': ('#e5f5ee', '#12634c'), 'Reopened': ('#feece8', '#a33020')}.get(
            self.overall, ('#eef2fe', '#2248a1'))
        self.badge.setText(translated(self.overall))
        skin(self.badge,f'background:{bg};color:{fg};font-weight:600;padding:5px 10px;border-radius:4px;')
        target_label = tr('Pinned target ', '固定目标 ') if out.scope else tr('Target ', '当前目标 ')
        from outcomes import initial_build, initial_directions, gap_text
        directions = ' + '.join(orientation({'orientation':key}) for key in initial_directions(self.d))
        initial = ' · '.join(filter(None, (initial_build(self.d),layout_name(self.d),directions)))
        self.target_label.setText(tr('Initial ', '初测 ') + initial + '  →  ' +
                                  target_label + self.describe_target(out))
        gap=gap_text(self.d,out)
        from facts16 import limited as is_limited, describe
        limited=is_limited(out)
        status_note=''
        if out.held:
            status_note=tr('Status retained. Retest this target or explicitly confirm verification.',
                           '已保留人工状态。请复测当前目标，或明确确认已验证。')
        elif self.audit and needs_review(self.d):
            status_note=self.audit
        self.clocks=time_warnings(self.d)
        self.warning.setVisible(bool(self.open_ids or out.conflict or self.stale or gap or limited or status_note or self.clocks))
        alert = tr('Conflicting results', '复测结论冲突') if out.conflict else tr('Needs review', '待核对')
        items = [_round_label(e, i) for i, e in self.rows if e['uid'] in self.open_ids]
        if self.clocks:
            lines=self.clocks.splitlines()
            details=[gap] if gap and gap not in lines else []
            if items:details.extend(items)
            visible=[lines[0]]
            if len(lines)>1:visible.append('+'+str(len(lines)-1))
            if details:visible.append(details[0])
            self.warning.setText('   /   '.join(visible))
            self.warning.setToolTip('<qt>'+'<br>'.join(escape(s) for s in lines+details)+'</qt>')
        elif not limited and not self.stale and any(e.get('android') for e in out.active) and (facts:=describe(self.d,out)):
            self.warning.setText('   /   '.join(filter(None,(facts,gap if gap not in facts else '',status_note))))
        elif gap:
            self.warning.setText('     /     '.join([gap,*items]))
        elif limited:
            self.warning.setText('     /     '.join([tr('Limited scope','限定范围')+' · '+describe(self.d,out),*items]))
        elif self.stale and not items:
            self.warning.setText(tr('Initial facts changed. Earlier results remain in the history. Run a new test for current conditions.',
                                    '初测事实已变化。旧轮次保留在历史中，请按当前条件重新复测。')
                                 if not self.edit.isEnabled() else
                                 tr('Earlier results linked to prior conditions are kept as history.',
                                    '基于先前测试条件的结果已保留为历史。'))
        elif status_note and not items:
            self.warning.setText(status_note)
        else:
            self.warning.setText(alert + '     /     ' + '     /     '.join(items or [tr('Review the scope', '请核对范围')]))
        self.table.setHorizontalHeaderLabels([
            tr('Include', '纳入') if self.editing else tr('Evidence', '证据'),
            tr('Build', '构建'), tr('Round result', '本轮结论'), tr('Conditions', '测试条件'),
            tr('Evidence time', '证据时间'), tr('Signed', '签署时间'),
            tr('Proposed', '调整后') if self.editing else tr('Scope', '范围')])
        self.table.setAccessibleName(tr('Retests by evidence time', '按证据时间排列的复测列表'))
        self.target.setPlaceholderText(tr('Select a current retest', '请选择当前条件下的复测'))
        previous_passes = {passed['uid'] for _,passed in out.uncovered}
        with QSignalBlocker(self.table), QSignalBlocker(self.target):
            for row, (i, e) in enumerate(self.rows):
                uid = e['uid']
                self.target.setItemText(row, _round_label(e, i))
                self.target.model().item(row).setEnabled(uid not in self.stale)
                self.target.setItemData(row, '<qt>' + escape(_round_label(e, i)) + '</qt>', Qt.ToolTipRole)
                item = self.table.item(row, 0)
                if self.editing:
                    flags=Qt.ItemIsEnabled | Qt.ItemIsSelectable
                    item.setFlags(flags if self.auto.isChecked() else flags | Qt.ItemIsUserCheckable)
                    if item.checkState() == Qt.Unchecked and item.data(Qt.CheckStateRole) is None:
                        item.setCheckState(Qt.Unchecked if uid in self.excluded else Qt.Checked)
                else:
                    item.setData(Qt.CheckStateRole, None)
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                if uid in self.excluded:
                    scope = tr('Excluded', '已排除')
                elif uid in self.stale:
                    scope = tr('Prior facts', '早期条件')
                elif uid == self.target_uid:
                    scope = tr('Target', '当前目标')
                elif uid in self.open_ids:
                    scope = tr('Open', '待核对')
                elif uid in previous_passes:
                    scope = tr('Prior pass', '旧版通过')
                elif e.get('intent') == 'history':
                    scope = tr('Historical', '补录历史')
                else:
                    scope = tr('Included', '已纳入')
                condition = e.get('conditions') or e.get('environment') or '—'
                layout=layout_name(e)
                if layout:
                    condition='  ·  '.join(filter(None,(layout,strip_layout(e.get('conditions','')))))
                rotation = orientation(e)
                if rotation:
                    # The untouched, signed condition remains in the detail pane.
                    names = {'portrait':('portrait','竖屏'), 'landscape':('landscape','横屏'),
                             'square':('square','方形')}[direction_of(e)]
                    parts = [part.strip() for part in condition.split('·')
                             if part.strip().casefold() not in names]
                    condition = '  ·  '.join(filter(None, (rotation, *parts)))
                clock=time_warning(e)
                event = _event(e)
                moment = self.time_text(event)
                if is_import(e):
                    moment = event[:10] + '\n' + tr('Import', '导入') + ' ' + event[11:19]
                if not event:
                    moment = tr('Unknown', '未知')
                signed = self.time_text(e['time'])
                cells = [code(e, i), e['version'], translated(e['conclusion']), condition, moment, signed, scope]
                for col, value in enumerate(cells):
                    item = self.table.item(row, col)
                    item.setText(value)
                    item.setToolTip('<qt>' + escape([event, e['time']][col-4] if col in (4,5) else value) + '</qt>')
                    if col == 2:
                        item.setIcon(icon('alert',colour(self,'#ad352a'),14) if e['conclusion']=='persists' else QIcon())
                        item.setForeground(QColor(colour(self,{'persists':'#ad352a', 'fixed':'#0c7155'}.get(e['conclusion'], '#96631e'))))
                    if clock and col in (0,4,5):
                        item.setToolTip('<qt>'+escape(clock)+'</qt>')
                        item.setForeground(QColor(colour(self,'#914606')))
                        # Keep the evidence number readable beside the inclusion checkbox.
                        if col==0:item.setIcon(QIcon() if self.editing else icon('alert','#914606',14))
                    if clock and col==2 and e['conclusion']=='fixed':
                        item.setForeground(QColor(colour(self,'#914606')))
                        item.setToolTip('<qt>'+escape(clock)+'</qt>')
                    if col == 6:
                        item.setForeground(QColor(colour(self,'#204bc3' if uid == self.target_uid else '#536580')))
        self.back.setText(tr('Cancel', '取消调整') if self.editing else tr('Done', '完成'))
        if self.editing:
            self.note.setText(tr('Check the rounds to include. Client reports show your reason and signature.',
                                 '勾选要纳入的轮次。调整依据和署名会进入客户报告。'))
            self.preview()
        else:
            self.details()

    @staticmethod
    def time_text(stamp):
        return stamp[:10] + '\n' + stamp[11:19]

    def describe_target(self, out):
        e = out.target
        if not e:
            return tr('Not set', '尚未指定')
        return ' · '.join(filter(None, (self.refs.get(e['uid']),e['version'],layout_name(e),orientation(e))))

    def toggle_history(self):
        self.details()

    def details(self, *args):
        if self.editing or not hasattr(self, 'view'):
            return
        row = self.table.currentRow()
        self.view.setEnabled(row >= 0 and not self.history.isChecked())
        fields = []
        self.step_hint.update_note('')
        name=tr('Scope history', '范围调整记录')
        if self.audit:
            name=(tr('Scope and status', '范围与状态') if self.d.get('scope_history')
                  else tr('Status history', '状态记录'))
        self.history.setText(tr('Back to details', '返回详情') if self.history.isChecked() else name)
        self.note.setText(tr('Return to details to inspect a signed retest.', '返回详情可查看各轮签署内容。')
                          if self.history.isChecked() else
                          tr('Sorted by evidence time. Select a row to inspect the signed details.',
                             '按证据时间排列。选择一行查看当次签署详情。'))
        if self.history.isChecked():
            self.caption.setText(name)
            if self.audit:
                latest=(tr('Latest entry','最近记录') if self.d.get('closure_history')
                        else tr('Review','核对'))
                for j,line in enumerate(self.audit.splitlines()):
                    fields.append((tr('Earlier','先前记录') if j else latest, line))
            for item in reversed(self.d.get('scope_history', [])):
                fields.append((tr('Scope change','范围调整'), item['time']))
                exclude = ', '.join(self.refs.get(uid, '—') for uid in item['excluded']) or tr('None', '无')
                target=(tr('Automatic scope','自动范围') if item.get('auto') else self.refs.get(item['target'], '—'))
                if 'previous_target' in item:
                    before=self.refs.get(item['previous_target'],tr('Not set','尚未指定'))
                    before+='   ·   '+translated(item.get('previous_status'))
                    if item.get('previous_override') or item.get('previous_excluded'):
                        before+=tr('   ·   Limited scope','   ·   限定范围')
                    excluded_before=', '.join(self.refs.get(uid,'—') for uid in item.get('previous_excluded',[]))
                    from facts16 import before_review
                    fields.append((tr('Previous target','原目标'),before))
                    fields.append((tr('Before review','调整前'),before_review(self.d,item)))
                    if excluded_before:fields.append((tr('Previously excluded','原先排除'),excluded_before))
                    if item.get('auto'):
                        target+='   ·   '+self.refs.get(item.get('result_target'),tr('Not set','尚未指定'))
                    target+='   ·   '+translated(item.get('result_status'))
                fields.extend([(tr('Target', '目标'), target),
                               (tr('E01 coverage','初测覆盖'),tr('Exception approved for this scope','本范围已批准初测例外')
                                if item.get('override_initial') else tr('Initial requirements apply','按初测条件判断')),
                               (tr('Excluded', '排除'), exclude),
                               (tr('Reason', '依据'), item['reason']),
                               (tr('Signed by', '署名'), item['reviewer'])])
        elif row >= 0:
            i, e = self.rows[row]
            self.caption.setText(_round_label(e, i))
            self.step_hint.update_note(step_note(self.d, e, signed=True))
            from chronology10 import warning as time_warning
            fields = [(tr('Check time', '核对时间'), time_warning(e)),
                      (tr('Observed', '实际结果'), e['result']),
                      (tr('Required layout','初测要求布局'),layout_name(self.d)),
                      (tr('Layout tested','本次实测布局'),layout_name(e) or
                       (layout_label('unknown') if layout_of(self.d) else '')),
                      (tr('Steps', '操作步骤'), e['steps']),
                      (tr('Conditions', '条件'), e.get('conditions')),
                      (tr('Captured', '采集时间'), tr('Unknown', '未知') if is_import(e) else e.get('captured_at') or tr('Unknown', '未知')),
                      (tr('Imported', '导入时间'), _event(e) if is_import(e) else ''),
                      (tr('Signed by', '署名'), e['reviewer'] + '   ·   ' + e['time']),
                      (tr('Environment', '测试环境'), e['environment']),
                      (tr('Expected', '预期'), e['expected']),
                      (tr('Reference', '判断依据'), e['basis'])]
        else:
            self.caption.setText(tr('No signed retests', '暂无已签署的复测'))
        def html(value):
            return escape(value).replace('\n', '<br>')
        muted=colour(self,"#536580")
        self.browser.setHtml('<table cellspacing="4">' + ''.join(
            f'<tr><td width="116"><b style="color:{muted}">{html(k)}</b></td><td>{html(v)}</td></tr>'
            for k, v in fields if v) + '</table>')

    def jump(self, *args):
        if not self.editing and self.table.currentRow() >= 0 and not self.history.isChecked():
            self.jump_index = self.rows[self.table.currentRow()][0]
            self.accept()

    def begin(self):
        if not self.rows or not self.edit.isEnabled():
            return
        self.editing = True
        self.edit.hide()
        self.view.hide()
        self.save.show()
        self.pages.setCurrentIndex(1)
        if self.clocks:
            # A wrapped time warning needs space. The history table can
            # scroll, but the scope consent must always remain visible.
            self.table.setMinimumHeight(92)
            self.pages.setMinimumHeight(201)
        else:
            self.pages.setMinimumHeight(182)
        self.render()
        if self.table.currentItem():
            if self.clocks:
                self.layout().activate()
                self.table.scrollToItem(self.table.currentItem(),QAbstractItemView.PositionAtCenter)
            else:
                self.table.scrollToItem(self.table.currentItem())
        self.target.setFocus()

    def toggle_auto(self):
        auto=self.auto.isChecked()
        self.target.setEnabled(not auto)
        with QSignalBlocker(self.target):
            if auto:
                self._chosen_target=self.target.currentIndex()
                self.target.setCurrentIndex(-1)
                self.target.setPlaceholderText(tr('Automatic','自动'))
            else:
                self.target.setPlaceholderText(tr('Select a current retest', '请选择当前条件下的复测'))
                self.target.setCurrentIndex(self._chosen_target)
        with QSignalBlocker(self.table):
            for j,(_,entry) in enumerate(self.rows):
                item=self.table.item(j,0)
                if auto:
                    item.setCheckState(Qt.Checked)
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable)
                else:
                    item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Unchecked if entry['uid'] in self.excluded else Qt.Checked)
        self.reset_override()
        self.preview()

    def reset_override(self):
        with QSignalBlocker(self.override_initial):
            self.override_initial.setChecked(False)

    def target_changed(self):
        if self.editing:
            row = self.target.currentIndex()
            if row >= 0:
                with QSignalBlocker(self.table):
                    self.table.item(row, 0).setCheckState(Qt.Checked)
                self.table.setCurrentCell(row, 0)
            self.reset_override()
            self.preview()

    def checked(self, item):
        if self.editing and item.column() == 0:
            self.reset_override()
            self.preview()

    def inputs(self):
        fields=dict(reason=self.reason.text().strip(), reviewer=self.reviewer.text().strip())
        if self.auto.isChecked():
            return dict(fields,auto=True)
        values=dict(fields,target=self.target.currentData(), included=[
            e['uid'] for r, (_, e) in enumerate(self.rows)
            if self.table.item(r, 0).checkState() == Qt.Checked])
        if self.override_initial.isChecked():
            values['override_initial']=True
        return values

    def preview(self):
        from outcomes import propose, resolve, revert_scope, gap_text
        from chronology10 import problem, warning as time_warning
        fields=self.inputs()
        auto=bool(fields.get('auto'))
        include=set(self.refs if auto else fields['included'])
        excluded=[code(e,i) for i,e in self.rows if e['uid'] not in include]
        self.valid=False
        self.reset_consent()
        actual=fields.get('target')
        candidate=next((e for _,e in self.rows if e['uid']==actual),{})
        can_override=False
        uncovered=False
        if not auto and (not actual or actual not in include):
            text=tr('Select a target and include its row in the scope.', '请选择目标，并勾选该轮证据。')
        else:
            try:
                if auto:
                    result=resolve(revert_scope(self.d,'-','-'))
                    actual=(result.target or {}).get('uid')
                else:
                    limited=dict(fields,reason='-',reviewer='-')
                    limited.pop('override_initial',None)
                    before=propose(self.d,**limited)
                    initial_gap=before['scope_history'][-1].get('initial_gap')
                    can_override=bool(initial_gap and initial_gap not in ('target','clock') and
                                      candidate.get('conclusion')=='fixed' and not problem(candidate))
                    if can_override and self.override_initial.isChecked():
                        result=resolve(propose(self.d,**limited,override_initial=True))
                    else:
                        result=resolve(before)
                self.valid=True
                uncovered=bool(result.uncovered)
                if auto:
                    self.target.setPlaceholderText(tr('Automatic','自动'))
                text=(tr('Preview   ', '调整后   ') + translated(self.overall) +
                      '  →  ' + translated(result.status) + '   /   ' + tr('Target  ', '目标  ') +
                      self.describe_target(result) + '   /   ' + tr('Excluded  ', '排除  ') +
                      (', '.join(excluded) or tr('None', '无')))
                if result.open:
                    text+=tr('     /     Review   ', '     /     待核对   ') + ', '.join(
                        self.refs[e['uid']] for e in result.open)
                from facts16 import describe
                prior=describe(self.d,resolve(self.d))
                approved=describe(self.d,result)
                if prior:text+='\n'+tr('Before review  ·  ','调整前  ·  ')+prior
                if approved:text+='\n'+tr('After review  ·  ','调整后  ·  ')+approved
                limited=can_override and self.override_initial.isChecked()
                if limited:
                    # Identify precisely what would be waived. The separate
                    # target gap must remain prominent after an E01 exception.
                    from dataclasses import replace
                    initial=gap_text(self.d, replace(resolve(before), uncovered=()))
                    text+='\n'+tr('E01 exception only  ·  ', '仅豁免 E01  ·  ')+(initial if initial and initial not in text else tr('Limited scope','限定范围'))
                gap=gap_text(self.d,result)
                clock=time_warning(result.target)
                if clock and clock!=gap:
                    text+='\n'+clock
                if gap and gap not in text:
                    text+='\n'+gap
            except ValueError as err:
                text=localize(str(err))
        if not can_override:
            self.reset_override()
        self.override_initial.setVisible(can_override)
        self.rule.setVisible(not can_override)
        if auto:
            self.rule.setText(tr('Restore initial requirements and automatic targeting. Include all past rounds.',
                                 '恢复初测要求及自动目标判定，重新纳入全部历史轮次。'))
        elif uncovered:
            self.rule.setText(tr('A previous pass does not cover this build. Retest the indicated conditions on the target.',
                                 '旧版通过不能证明当前版本已通过。请在目标构建上补测所列条件。'))
        elif self.valid and result.held:
            self.rule.setText(tr('Changing the scope alone will not clear the retained status.',
                                 '调整范围不会自动解除已保留的人工状态。'))
        else:
            self.rule.setText(tr('The target stays pinned. All signed results remain in the report.',
                                 '确认后固定目标。已签署的全部复测仍会列入报告。'))
        with QSignalBlocker(self.table):
            for row, (_, e) in enumerate(self.rows):
                uid=e['uid']
                value=(tr('Excluded', '排除') if uid not in include else
                       tr('Prior facts', '早期条件') if uid in self.stale else
                       tr('Target', '目标') if uid==actual else
                       tr('Historical', '补录历史') if e.get('intent')=='history' else tr('Included', '纳入'))
                item=self.table.item(row, 6)
                item.setText(value)
                item.setToolTip(value)
                item.setForeground(QColor(colour(self,'#204bc3' if uid==actual else '#536580')))
        self.impact.setPlainText(text)
        self.impact.setToolTip('<qt>'+escape(text).replace('\n','<br>')+'</qt>')
        self.confirm.setEnabled(self.valid)
        self.enable_save()

    def reset_consent(self):
        self.confirm.setChecked(False)
        self.enable_save()

    def enable_save(self):
        self.save.setEnabled(bool(getattr(self, 'valid', False) and self.confirm.isChecked() and
                                  self.reviewer.text().strip() and self.reason.text().strip()
                                  and not self.sign_notice.invalid()))

    def commit(self):
        if not self.editing or not self.sign_notice.allow() or not self.save.isEnabled():
            return
        from outcomes import propose, revert_scope
        values = self.inputs()
        try:
            if values.get('auto'):
                revert_scope(self.d,values['reason'],values['reviewer'])
            else:
                propose(self.d, **values)
        except ValueError as err:
            self.impact.setPlainText(localize(str(err)))
            self.reset_consent()
            return
        self.change = values
        self.accept()

    def cancel(self):
        if not self.editing:
            self.reject()
            return
        self.editing = False
        self.reason.clear()
        self.reviewer.clear()
        self.confirm.setChecked(False)
        self.auto.setChecked(False)
        self.target.setEnabled(True)
        self.reset_override()
        self.target.setCurrentIndex(-1 if self.target_uid in self.stale else self.target.findData(self.target_uid))
        self.pages.setCurrentIndex(0)
        self.table.setMinimumHeight(92 if len(self.rows)==1 else 132)
        self.pages.setMinimumHeight(124)
        self.edit.show()
        self.view.show()
        self.save.hide()
        self.render()
