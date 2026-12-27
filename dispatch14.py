"""Snapshot-bound customer presentation and complete offline reports.

Branding belongs only to this delivery and its confirmed owner. Never cache images,
client names or author fields globally or reuse a historical signature.
"""
import csv
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from io import BytesIO, StringIO
from zipfile import ZipFile, ZIP_DEFLATED
from PySide6.QtCore import Qt,QBuffer,QIODevice
from PySide6.QtGui import QImage,QImageReader,QPainter,QPixmap
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QVBoxLayout,QFormLayout,QHBoxLayout,
                              QLabel,QPushButton,QLineEdit,QCheckBox,QFileDialog,QDateEdit)
from pathlib import Path
from i18n import tr
from privacy11 import _check,filename

@dataclass(frozen=True)
class Presentation:
    project: str
    title: str=''
    client: str=''
    author: str=''
    team: str=''
    issued: str=''
    credit: bool=True
    logo: bytes=b''
    approved: bool=False
    report_id: str=''
    contact: str=''
    footer: str=''

    def validate(self,project,names):
        if not project or self.project!=project:
            raise ValueError(tr('Project changed. Reopen export.','项目已变化，请重新打开交付。'))
        for key,label in fields().items():
            value=getattr(self,key)
            if len(value)>120 or any(ord(c)<32 for c in value):
                raise ValueError(label+tr(' · Use a single line of up to 120 characters.',' · 请使用不超过 120 字的单行文字。'))
            if key=='footer' and len(value)>42:
                raise ValueError(tr('Use at most 42 characters in the footer.','页脚最多 42 个字符。'))
            permitted=getattr(names,'rendered19',names) if key=='client' and value==getattr(names,'previous19',None) else names
            _check(value,permitted,tr('Report details / ','报告设置 / ')+label,'identity' if key=='client' else 'field')
        if self.issued:
            try:date.fromisoformat(self.issued)
            except ValueError:raise ValueError(tr('Check the report date.','请核对报告日期。')) from None
            _check(self.issued,names,tr('Report date','报告日期'),'field')
        if self.logo and (not self.approved or not self.logo.startswith(b'\x89PNG\r\n\x1a\n')):
            raise ValueError(tr('Review the logo before exporting.','请先核对标志图，再导出。'))

def fields():
    return dict(title=tr('Report title','报告标题'),client=tr('Client project','客户项目名'),
                author=tr('Prepared by','测试人员'),team=tr('Team','团队'),
                report_id=tr('Report ID','报告编号'),contact=tr('Public contact','公开联系渠道'),
                footer=tr('Footer','页脚'))

def artwork(path,names):
    # Decode only static PNG/JPEG and flatten onto clean opaque pixels. No filename,
    # external references, hidden RGB, profiles, comments or metadata in the PDF.
    path=Path(path)
    filename(path.name,names)
    bad=tr('Use a static PNG or JPEG, up to 4 MB and 4 MP.','请选择不超过 4 MB、400 万像素的静态 PNG 或 JPEG。')
    with path.open('rb') as f:raw=f.read(4194305)
    if len(raw)>4194304 or not raw.startswith((b'\x89PNG\r\n\x1a\n',b'\xff\xd8\xff')):raise ValueError(bad)
    device=QBuffer()
    device.setData(raw)
    device.open(QIODevice.ReadOnly)
    reader=QImageReader(device)
    size=reader.size()
    if (bytes(reader.format()) not in (b'png',b'jpeg') or size.isEmpty() or
        max(size.width(),size.height())>8192 or size.width()*size.height()>4000000 or
        reader.imageCount()!=1):raise ValueError(bad)
    src=reader.read()
    if src.isNull() or src.size()!=size:raise ValueError(bad)
    dimensions=size.scaled(512,128,Qt.KeepAspectRatio)
    if dimensions.isEmpty():raise ValueError(bad)
    result=QImage(dimensions,QImage.Format_RGB32)
    result.fill(Qt.white)
    painter=QPainter(result)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    painter.drawImage(result.rect(),src)
    painter.end()
    from engine import image_bytes
    return image_bytes(result)

class ReportDate(QDateEdit):
    def wheelEvent(self,event):
        # Scrolling a form must not change a customer-facing date.
        if self.hasFocus():super().wheelEvent(event)
        else:event.ignore()

    def paintEvent(self,event):
        super().paintEvent(event)
        from icons import icon
        from theme14 import colour
        from PySide6.QtCore import QRect
        painter=QPainter(self)
        icon('down',colour(self,'#303d53'),16).paint(painter,QRect(self.width()-23,(self.height()-16)//2,16,16))
        painter.end()


class PresentationDialog(QDialog):
    def __init__(self,parent,presentation):
        super().__init__(parent)
        self.value=presentation
        self.logo=presentation.logo
        self.setWindowTitle(tr('Report details','报告设置'))
        self.resize(562,596)
        column=QVBoxLayout(self)
        column.setContentsMargins(20,16,20,16)
        column.setSpacing(10)
        intro=QLabel(tr('Only for this export · ','仅用于本次交付 · ')+presentation.project)
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.PlainText)
        column.addWidget(intro)
        from panels import FormArea
        from PySide6.QtWidgets import QWidget,QFrame
        self.area=FormArea()
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        form_body=QWidget()
        self.area.setWidget(form_body)
        column.addWidget(self.area,1)
        form=QFormLayout(form_body)
        form.setContentsMargins(0,0,12,0)
        form.setVerticalSpacing(7)
        self.editors={}
        for key,label in fields().items():
            line=self.editors[key]=QLineEdit(getattr(presentation,key))
            line.setPlaceholderText(tr('Optional','选填'))
            if key=='contact':line.setPlaceholderText(tr('Public team handle or site · no email','公开团队代号或网站，不填邮箱'))
            elif key=='footer':line.setPlaceholderText(tr('Optional · up to 42 characters','选填，最多 42 个字符'))
            form.addRow(label,line)
        self.issued=ReportDate(date.fromisoformat(presentation.issued) if presentation.issued else date.today())
        self.issued.setDisplayFormat('yyyy-MM-dd')
        self.issued.setCalendarPopup(True)
        form.addRow(tr('Report date','报告日期'),self.issued)
        self.credit=QCheckBox(tr('Show FrameLog in the page header','页眉显示 FrameLog'))
        self.credit.setChecked(presentation.credit)
        column.addWidget(self.credit)
        line=QHBoxLayout()
        self.sample=QLabel()
        line.addWidget(self.sample,1)
        self.choose=QPushButton(tr('Choose logo…','选择标志图…'))
        self.choose.clicked.connect(self.pick)
        line.addWidget(self.choose)
        self.clear=QPushButton(tr('Remove','移除'))
        self.clear.clicked.connect(lambda:self.show_image(b''))
        line.addWidget(self.clear)
        column.addLayout(line)
        self.approved=QCheckBox(tr('I checked the logo and approve it for this client.','已核对标志图，允许交付给本客户。'))
        column.addWidget(self.approved)
        self.show_image(self.logo)
        self.approved.setChecked(presentation.approved)
        note=QLabel(tr('These details do not change signed observations. Check visible text in the logo yourself.',
                       '报告设置不改变签署记录。请人工检查标志图中的文字。'))
        note.setWordWrap(True)
        note.setObjectName('muted')
        column.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText(tr('Apply','应用'))
        buttons.button(QDialogButtonBox.Ok).setDefault(True)
        buttons.button(QDialogButtonBox.Ok).setObjectName('primary')
        buttons.button(QDialogButtonBox.Cancel).setText(tr('Cancel','取消'))
        buttons.accepted.connect(self.apply)
        buttons.rejected.connect(self.reject)
        column.addWidget(buttons)
    def show_image(self,data):
        self.logo=data
        self.approved.setChecked(False)
        self.approved.setVisible(bool(data))
        self.clear.setVisible(bool(data))
        if data:
            self.sample.setPixmap(QPixmap.fromImage(QImage.fromData(data)).scaled(225,65,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        else:self.sample.setText(tr('No logo','未设置标志图'))
    def names(self):
        from privacy11 import catalog
        return catalog(self.parent().studio.store,self.parent().project)
    def pick(self):
        from panels import warning
        name=QFileDialog.getOpenFileName(self,tr('Choose logo','选择标志图'),'','PNG, JPEG (*.png *.jpg *.jpeg)')[0]
        if not name:return
        try:self.show_image(artwork(name,self.names()))
        except OSError:warning(self,tr('Cannot read the logo.','无法读取标志图。'))
        except ValueError as ex:warning(self,ex)
    def apply(self):
        from panels import warning
        try:
            config=Presentation(self.value.project,**{k:v.text().strip() for k,v in self.editors.items()},
                    issued=self.issued.date().toString('yyyy-MM-dd'),credit=self.credit.isChecked(),
                    logo=self.logo,approved=self.approved.isChecked())
            from clients19 import for_delivery
            config.validate(self.parent().project,for_delivery(self.parent().studio.store,self.parent().project,config))
        except ValueError as ex:return warning(self,ex)
        self.value=config
        self.accept()

def cell(value):
    # A spreadsheet may evaluate an imported issue title as a formula. Escape
    # the CSV cell only; the PDF and signed record keep the original text.
    from identity12 import norm
    raw=str(value)
    return "'"+raw if norm(raw).lstrip().startswith(('=','+','-','@')) else raw

def complete_package(blob,executive,rows,pages,issue_language,owner,display=''):
    from publication import Labels,_client_view,_numbered,_target_build,_has_retests,code,issue_pages,_coverage_note,trend_field
    text=StringIO(newline='')
    t=Labels(issue_language)
    dest=csv.writer(text,quoting=csv.QUOTE_ALL)
    dest.writerow([t('Issue','编号'),t('Title','标题'),t('Severity','严重程度'),t('Status','处理进度'),
                    t('Initial build','初测版本'),t('Target build','目标版本'),t('Latest checks','验证情况'),
                    t('Evidence IDs','证据编号'),t('PDF page','详报页码')])
    refs=issue_pages(pages)
    for i,raw,_ in sorted(rows,key=lambda r:refs[r[0]]):
        d=_client_view(_numbered(raw))
        if d['project']!=owner:raise ValueError(tr('Project changed.','项目已改变。'))
        result=d['_outcome']
        facts=[_coverage_note(d,t)]
        if d['decision']=='needs_context':
            facts.append(t('Please clarify','请确认')+'  '+t.question(d))
        if not d['_uses_layout'] and result.status=='Verified' and result.proof_target:
            facts.append(f"E{result.proof_target['number']:02} "+t.name(result.proof_target['conclusion']))
        if trend:=trend_field(d,t):facts.append('  '.join(trend))
        facts+=[f"E{e['number']:02} "+t.name(e['conclusion']) for e in result.open]
        if d['_uses_layout'] or (result.scope or {}).get('excluded') or any(e.get('android') or e.get('orientation') for e in result.active):
            from facts16 import describe
            facts.append(describe(d,result,issue_language))
        from facts16 import limited
        status=t.name(d['status'])
        if limited(result) and d['status']=='Verified':
            status=t('Verified in limited scope','仅限定范围内通过')
        dest.writerow([cell(x) for x in (code(i),d['title'],t.name(d['severity']),status,d['version'],
                       _target_build(d,t) if _has_retests(d) else '', ' / '.join(filter(None,facts)),
                       ' '.join(f"E{e['number']:02}" for e in d['evidence']),refs[i])])
    from privacy11 import PACKAGE_GUIDES
    readme=t(*PACKAGE_GUIDES)
    with ZipFile(BytesIO(executive)) as summary:
        items={'Executive.pdf':summary.read('report.pdf'),'Issues.csv':text.getvalue().encode('utf-8-sig'),
               'Readme.txt':((display or owner)+'\n\n'+readme+'\n').encode('utf-8-sig')}
    out=BytesIO(blob)
    # Only renderer-supplied labels belong in the overlap set. Check every
    # field (including the display name) before treating this as generated.
    pages[0].labels |= frozenset(t.labels)
    with ZipFile(out,'a') as z:
        for n,data in items.items():z.writestr(n,data,compress_type=ZIP_DEFLATED)
    return out.getvalue(),{n:sha256(data).digest() for n,data in items.items()}

