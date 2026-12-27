"""Read-only, bilingual packing-list example. No path to a user's workspace."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPainter, QColor
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
                               QWidget, QSizePolicy, QButtonGroup)

from engine import new_case
from i18n import tr
from outcomes import apply, resolve
from panels import translated
from provenance import code
from widgets import ui_font
from workspace import Store, evidence, fact_digest


# Parcel ID, number of units, express flag, cancelled flag.
PARCELS = (('A17', 3, True, False), ('B08', 2, False, False), ('C61', 1, True, True))


def run_preview(rule, build):
    """Simulate each historical build with the same manifest."""
    live = [p for p in PARCELS if not p[3]]
    if rule == 0:   # Counting rows instead of pieces.
        return len(live)
    if rule == 1:   # The express filter starts working in 1.1.
        return len(live) if build == 0 else sum(p[2] for p in live)
    if rule == 2:   # Counting cancelled shipments again in 1.2.
        return len(live if build == 1 else PARCELS)
    return sum(p[1] for p in PARCELS)


def scenarios():
    return (
        (tr('Unit count', '商品总件数'), tr('Open the manifest and select Active → Units.', '打开清单，选择有效包裹 → 商品件数。'),
         tr('5 units from A17 and B08', 'A17 与 B08 合计 5 件'),
         tr('Correct the total before printing labels.', '打印标签前需要修正合计数量。')),
        (tr('Express filter', '加急筛选'), tr('In Active, filter by Express and count the rows.', '在有效包裹中筛选加急，核对行数。'),
         tr('1 express parcel, A17', '仅 A17 一票加急包裹'),
         tr('Compare E01 and E02. Build 1.1 now filters the list correctly.', '对照 E01 和 E02，1.1 版已经正确筛选。')),
        (tr('Active parcels', '有效包裹数'), tr('Choose Active and count parcels in the footer.', '选择有效包裹，核对底部包裹数。'),
         tr('2 active parcels, A17 and B08', '有效包裹仅 A17 和 B08 两票'),
         tr('1.1 passed. The error returned in 1.2, so the issue is open again.', '1.1 版已修复，1.2 版再次失败，需要重新处理。')),
        (tr('Daily volume', '当日出货量'), tr('Open Daily summary and check the number of units.', '打开每日汇总，核对出货件数。'),
         tr('Should cancelled units count toward volume?', '出货量是否应包含已取消的件数？'),
         tr('Ask the client before deciding whether 6 is a defect.', '请先向客户确认统计口径，再判断 6 件是否有误。')),
    )


def screenshot(rule, build):
    image = QImage(800, 300, QImage.Format_RGB32)
    image.fill(QColor('#f2f6f7'))
    p = QPainter(image)
    try:
        def text(x, y, value, size=19, strong=False, tint='#203839'):
            p.setPen(QColor(tint))
            p.setFont(ui_font(size, strong))
            p.drawText(x, y, str(value))
        p.fillRect(0, 0, 800, 54, QColor('#173635'))
        text(24, 35, tr('Sample  /  Packing list', '示例  /  装箱清单'), 21, True, '#ffffff')
        text(724, 35, '1.' + str(build), 20, True, '#a7e4ce')
        headings = (tr('Parcel', '包裹'), tr('Units', '件数'), tr('Service', '服务'), tr('Status', '状态'))
        for x, field in zip((24, 190, 360, 590), headings):
            text(x, 86, field, 17, True, '#506970')
        for j, (name, count, express, cancelled) in enumerate(PARCELS):
            y = 123 + j * 39
            p.fillRect(14, y - 26, 772, 37, QColor('#ffffff'))
            text(24, y, name)
            text(190, y, count)
            text(360, y, tr('Express', '加急') if express else tr('Standard', '普通'))
            text(590, y, tr('Cancelled', '已取消') if cancelled else tr('Active', '有效'))
        p.fillRect(14, 228, 772, 58, QColor('#d6ebe7'))
        caption = (tr('Active units', '有效包裹件数'), tr('Active express parcels', '有效加急包裹数'),
                   tr('Active parcels', '有效包裹数'), tr('Daily volume', '当日出货量'))[rule]
        text(26, 265, caption, 22, True)
        text(730, 266, run_preview(rule, build), 26, True)
    finally:
        p.end()
    return image


def examples():
    """Insert initial facts then append signed retests via the same save path as the studio."""
    store = Store(':memory:', demo=False)
    try:
        rows = []
        for rule, (title, steps, expected, action) in enumerate(scenarios()):
            at = '2026-02-12T09:00:00+00:00'
            env = tr('Local training build', '本机演练版本')
            reviewer = tr('Sample QA', '演练测试员')
            d = new_case()
            d.update(project=tr('Sample · Packing list', '示例 · 装箱清单'), title=title, sample=True,
                     version='1.0', environment=env, steps=steps, expected=expected, action=action,
                     actual=str(run_preview(rule, 0)), status='Recorded' if rule == 3 else 'Pending',
                     evidence=[evidence(time=at, version='1.0', environment=env)])
            if rule != 3:
                d.update(decision='defect', reviewer=reviewer, decided_at='2026-02-12T09:02:00+00:00',
                         basis_type='requirement', basis=f'PK-{rule + 1:02} · {expected}')
            key = store.insert(d, [screenshot(rule, 0)])
            for build in range(1, (0, 1, 2, 0)[rule] + 1):
                d, images = store.load(key)
                value = run_preview(rule, build)
                entry = evidence('retest', time=f'2026-02-{12 + build}T09:02:00+00:00',
                                 imported_at=f'2026-02-{12 + build}T09:00:00+00:00',
                                 intent='current', version=f'1.{build}', environment=env,
                                 result=str(value), reviewer=reviewer, steps=steps, basis=d['basis'],
                                 expected=expected, conclusion='fixed' if value == (1 if rule == 1 else 2) else 'persists')
                entry['facts'] = fact_digest(d, entry)
                d['evidence'].append(entry)
                apply(d, signing=True)
                store.save(key, d, images + [screenshot(rule, build)])
            rows.append(store.load(key))
        return rows
    finally:
        store.db.close()


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.image = QImage()
        self.setMinimumSize(295, 114)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def paintEvent(self, event):
        if self.image.isNull():
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            rect = self.image.rect()
            rect.setSize(self.image.size().scaled(self.size(), Qt.KeepAspectRatio))
            rect.moveCenter(self.rect().center())
            painter.drawImage(rect, self.image)
        finally:
            painter.end()


def label(text='', kind=''):
    result = QLabel(text)
    result.setTextFormat(Qt.PlainText)
    result.setObjectName(kind)
    result.setWordWrap(True)
    return result


class Example(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = examples()
        self.setWindowTitle(tr('FrameLog  /  Sample project', 'FrameLog  /  示例项目'))
        self.resize(min(960, parent.width() - 32), min(618, parent.height() - 36))
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)
        root.addWidget(label(self.rows[0][0]['project'], 'title'))
        root.addWidget(label(tr('Read only. These four examples stay out of your workspace and reports.',
                                '四条示例仅供查看，不写入工作区，也不进入客户报告。'), 'muted'))
        body = QHBoxLayout()
        body.setSpacing(21)
        root.addLayout(body, 1)
        left = QVBoxLayout()
        left.setSpacing(4)
        body.addLayout(left)
        self.issues = QButtonGroup(self)
        for j, (d, _) in enumerate(self.rows):
            btn = QPushButton(f'{j+1:02}    ' + d['title'])
            btn.setMinimumWidth(182)
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setObjectName('ghost')
            btn.setCursor(Qt.PointingHandCursor)
            self.issues.addButton(btn, j)
            left.addWidget(btn)
            caption = (tr('Client question', '待客户确认') if d['decision'] == 'needs_context'
                       else translated(resolve(d).status))
            note = label(caption, 'muted')
            note.setAlignment(Qt.AlignCenter)
            note.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
            left.addWidget(note)
            left.addSpacing(18)
        left.addStretch()
        self.issues.idClicked.connect(self.show_case)
        right = QVBoxLayout()
        body.addLayout(right, 1)
        self.steps = label()
        self.expected = label()
        self.meta = label('', 'muted')
        self.preview = Preview()
        self.action = label()
        self.strip = QHBoxLayout()
        self.tabs = QButtonGroup(self)
        self.tabs.idClicked.connect(self.show_round)
        for j in range(3):
            btn = QPushButton()
            btn.setCheckable(True)
            btn.setAutoDefault(False)
            btn.setObjectName('ghost')
            btn.setCursor(Qt.PointingHandCursor)
            self.tabs.addButton(btn, j)
            self.strip.addWidget(btn)
        self.strip.addStretch()
        right.addWidget(self.steps)
        right.addWidget(self.expected)
        right.addLayout(self.strip)
        right.addWidget(self.preview, 1)
        right.addWidget(self.meta)
        right.addWidget(self.action)
        self.done_button = QPushButton(tr('Back to workspace', '返回工作台'))
        self.done_button.setObjectName('primary')
        self.done_button.clicked.connect(self.accept)
        root.addWidget(self.done_button, 0, Qt.AlignRight)
        self.show_case(2)
        self.issues.button(2).setFocus()

    def show_case(self, j):
        self.issues.button(j).setChecked(True)
        d, _ = self.rows[j]
        self.steps.setText(d['steps'])
        self.expected.setText((tr('Client question  ·  ', '待确认  ·  ') if d['decision'] == 'needs_context'
                               else tr('Expected  ·  ', '预期  ·  ')) + d['expected'])
        self.action.setText(d['action'])
        entries = d['evidence']
        for i in range(3):
            button = self.tabs.button(i)
            button.setVisible(i < len(entries))
            if i < len(entries):
                e = entries[i]
                state = translated(e['conclusion']) if i else tr('Initial', '初测')
                button.setText(f"{code(e, i)}   {e['version']}  ·  {state}")
        self.show_round(len(entries) - 1)

    def show_round(self, i):
        self.tabs.button(i).setChecked(True)
        d, images = self.rows[self.issues.checkedId()]
        e = d['evidence'][i]
        self.preview.image = images[i]
        self.preview.update()
        value = e['result'] if i else d['actual']
        reviewer = e['reviewer'] if i else d['reviewer']
        stamp = e['time'] if i else d['decided_at'] or e['time']
        self.meta.setText('   ·   '.join(filter(None, [tr('Actual  ', '实测  ') + value, reviewer,
                                                       stamp[:16].replace('T', ' ') + ' UTC'])))
        self.preview.setAccessibleName(self.meta.text())
