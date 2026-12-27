"""Offline package gate. Text supplements are reviewed as immutable byte snapshots.
Only the report generator can supply binary assets. No OCR, no external tools.
"""
from hashlib import sha256
from io import BytesIO,StringIO
from pathlib import PurePosixPath
import csv,html,re,unicodedata
from urllib.parse import unquote
from zipfile import ZipFile,BadZipFile,ZIP_DEFLATED
from i18n import tr

MAX_NOTES=12
MAX_NOTE=1024*1024
NOTE_TYPES=('.csv','.md','.txt')
_EMAIL=re.compile(r'(?<![\w.+-])[\w.+-]+@[\w.-]+\.(?:[^\W\d_]{2,}|xn--[a-z0-9-]+)',re.I)
_PRIVATE=re.compile(r'(?:[a-z]:[/\\]+(?:users|documents and settings)[/\\]|(?:^|[\s"\'(])(?:~|/users|/home|%userprofile%|\$home)[/\\]|file://|(?:password|passwd|(?:api|access|private|secret)[_ -]?key|(?:(?:access|refresh|auth|api)[_ -]?)?token|client[_ -]?secret|authorization|密码|密钥)\s*[:=]\s*\S|-----BEGIN [A-Z ]*PRIVATE KEY-----)',re.I)
from identity12 import Audience, key, customer_column, norm as _norm, terms, load_aliases, save_aliases, catalog

def _raise(where,en,zh):
    raise ValueError(where+' · '+tr(en,zh))

def _views(text):
    # Compare both the source and its visible form. Decode encoded separators
    # before testing paths, email addresses and names in every channel.
    raw=_norm(text)
    shown=re.sub(r'<[^>\n]*>', '',raw)
    shown=re.sub(r'\[([^\]]+)\]\([^)]*\)',r'\1',shown)
    shown=re.sub(r'[*~\x60\\]|(?<!\w)_{1,2}|_{1,2}(?!\w)', '',shown)
    views=[raw]
    if raw!=shown:views.append(shown)
    if '_' in shown:views.append(shown.replace('_',''))
    return views

def reviewer_email(value):
    return bool(value) and any('@' in s and _EMAIL.search(s.replace('\\','')) for s in _views(value))

def _check(text,forbidden,where,source='text',labels=()):
    if not text:return
    for view in _views(text):
        if '\x00' in view or _PRIVATE.search(view):
            _raise(where,'Private path or secret. Remove it before export.','包含私人路径或机密信息，请移除后再交付。')
        if '@' in view and _EMAIL.search(view.replace('\\','')):
            _raise(where,'Email address. Remove or redact the address.','包含邮箱，请删除或遮挡地址。')
        if isinstance(forbidden,Audience):
            hit=forbidden.identity(view,source,labels)
        else:
            hit='name' if any(_norm(s).strip() in view for s in forbidden if s.strip()) else ''
        if hit=='private':
            _raise(where,'Private note or order ID from a different project. Remove the reference.','包含其他项目订单号或私有备注，请移除该引用。')
        if hit=='alias':
            _raise(where,'Another client’s alias. Remove it or correct the project alias.','含其他客户别名，请移除或核对该项目别名。')
        if hit=='reference':
            _raise(where,'Possible customer reference. Check the short name and replace it with a neutral label.','疑似其他客户简称，请核对并改用通用描述。')
        if hit:
            _raise(where,'Other project name or internal label. Remove it or correct the selected project.','包含其他项目名或内部标记，请移除或核对所选项目。')

def _invalid():
    return ValueError(tr('Unverified attachment. Only UTF-8 CSV, Markdown and text files are supported.',
                         '附件无法核验。请使用 UTF-8 的 CSV、Markdown 或纯文本。'))

_NAMES={
 'project':('Project','项目'),'version':('Build','版本'),'environment':('Environment','环境'),
 'category':('Category','分类'),'title':('Title','标题'),'conditions':('Conditions','测试条件'),'steps':('Steps','步骤'),
 'actual':('Observed','实际'),'expected':('Expected','预期'),'basis':('Reference','依据'),
 'impact':('Business impact','业务影响'),'action':('Recommended action','建议措施'),
 'workaround':('Workaround','临时解决方案'),
 'reviewer':('Reviewer','判定人'),'reason':('Rationale','判断说明'),'note':('Notes','备注'),
 'result':('Retest result','复测结果'),'source':('Source','来源'),'question':('Question','提问')
}

def check_fields(records,scope,forbidden,output):
    _check(scope,forbidden,output+' / '+tr('Test scope','测试范围'),'field')
    def values(d,where):
        for k,(en,zh) in _NAMES.items():
            v=d.get(k)
            if v and isinstance(v,str):
                field=where+' / '+tr(en,zh)
                if k=='reviewer' and reviewer_email(v):
                    _raise(field,'Email address in a signature. Keep the original. Use a separate client record and sign with an approved name or ID.',
                           '签署中含邮箱。请保留原记录，另建客户记录并用获准公开的姓名或代号重新签署。')
                _check(v,forbidden,field,'environment' if k=='environment' else 'field')
    for i,d in records:
        label=f'{output} / FL-{i:04}'
        values(d,label)
        for j,e in enumerate(d.get('evidence',[])):
            if e.get('pending'):continue
            values(e,label+f' / E{e.get("number",j+1):02}')
            for k,v in (e.get('android') or {}).items():
                if isinstance(v,str):
                    _check(v,forbidden,label+' / Android / '+k,'environment')
        for item in d.get('scope_history',()):
            values(item,label+' / '+tr('Signed scope','签署范围'))

def check_rendered(text,forbidden,where,labels=()):
    # Fixed labels only belong to this rendering. Always check the fields
    # before calling this final guard, including signed and excluded rounds.
    _check(text,forbidden,where,'generated',frozenset(key(x) for x in labels))

def filename(name,forbidden):
    _check(name,forbidden,tr('File name','文件名'),'filename')

PACKAGE_GUIDES=('Start with Executive.pdf for the outcome, scope and next steps.\nOpen Issues.csv to sort findings by status and severity. Page numbers refer to report.pdf.\nSelect an issue in report.pdf to see reproduction steps and signed retests.\nKeep report.md beside the evidence folders for offline links. Each FL folder belongs to one issue.\nIf included, Supplement/ contains additional test records or handover notes.\nOnly the builds and conditions in this report were assessed.',
             '从 Executive.pdf 查看结论、测试范围与建议。\n用 Issues.csv 按状态或严重程度整理问题。页码对应 report.pdf。\n在 report.pdf 目录中选择问题，查看复现步骤和复测签署。\nreport.md 与各 FL 编号的证据文件夹须保留原有相对位置。\n如有 Supplement/ 目录，请查阅其中的补充记录或交付说明。\n结论仅适用于报告中的测试版本与条件。')

def note_text(name,data,forbidden=(),*,_generated_labels=None):
    ext=PurePosixPath(name).suffix.casefold()
    if ext not in NOTE_TYPES or not 0<len(data)<=MAX_NOTE or any(c in name for c in '/\\:') or '..' in name or _norm(name)!=name.casefold() or len(name)>160:
        _raise(tr('File name','文件名'),'Choose a simple UTF-8 .csv, .md or .txt file up to 1 MB.','请选择普通文件名的 UTF-8 文本、CSV 或 Markdown，大小不超过 1 MB。')
    built_in=_generated_labels is not None
    try:
        if not built_in:filename(name,forbidden)
    except ValueError as exc:
        raise ValueError(str(exc)+tr(' Rename the file, then select it again.',' 请重命名文件后重新选择。')) from None
    try:
        text=data.decode('utf-8-sig')
        if not text.strip() or any(ord(c)<32 and c not in '\t\n\r' for c in text):raise UnicodeError()
        if built_in and name=='Readme.txt':
            # Only the fixed guide after the project heading is renderer text.
            # The digest is checked in inspect_generated. Never apply this to
            # a user file under Supplement/ or to a client-supplied heading.
            heading,separator,guide=text.partition('\n\n')
            if not separator:raise _invalid()
            _check(heading,forbidden,name+' / '+tr('Project','项目'),'field')
            if guide.rstrip('\n') not in PACKAGE_GUIDES:raise _invalid()
            filenames=('Executive.pdf','Issues.csv','report.pdf','report.md')
            fixed={part for fn in filenames if fn in guide for part in (fn,*fn.split('.'))}
            # Only an exact locally rendered template can have heading collisions.
            # Do not use dynamic output labels or exempt any part of the heading.
            if isinstance(forbidden,Audience):
                fixed.update(word for word in forbidden if word in key(guide))
            check_rendered(guide,forbidden,name+' / '+tr('Guide','阅读说明'),fixed)
            return text
        if ext=='.csv':
            identity_columns=set()
            for rowno,row in enumerate(csv.reader(StringIO(text,newline=''),strict=True),1):
                if rowno==1:identity_columns={j for j,title in enumerate(row,1) if customer_column(title)}
                for col,v in enumerate(row,1):
                    where=name+' / '+tr(f'Row {rowno}, column {col}',f'第 {rowno} 行第 {col} 列')
                    if v.lstrip().startswith(('=','+','@','-')) and not re.fullmatch(r'[+-]?\d+(?:\.\d+)?',v.strip()):
                        _raise(where,'Convert spreadsheet formulas to plain values.','请将电子表格公式改为普通值。')
                    if built_in:check_rendered(v,forbidden,where,_generated_labels)
                    else:_check(v,forbidden,where,'identity' if rowno>1 and col in identity_columns else 'cell')
        else:
            for i,line in enumerate(text.splitlines(),1):
                where=name+' / '+tr(f'Line {i}',f'第 {i} 行')
                if built_in:check_rendered(line,forbidden,where,_generated_labels)
                else:_check(line,forbidden,where)
        where=name+' / '+tr('Contents','正文')
        if built_in:check_rendered(text,forbidden,where,_generated_labels)
        else:_check(text,forbidden,where)
        if ext=='.md' and re.search(r'!\[|<(?:img|iframe|object|script|embed)\b|(?:javascript|data):',text,re.I):
            _raise(name,'Remove active content and embedded images from Markdown.','请从 Markdown 正文移除活动内容和嵌图。')
        return text
    except (UnicodeError,csv.Error):
        _raise(name,'Check the contents and save as valid UTF-8 text or CSV.','请检查正文或 CSV 格式并另存为 UTF-8。')

def scan_handover(blob,forbidden=(),trusted=None,*,generated=(),labels=()):
    """Inspect an assembled archive, including nested archives. trusted maps
    renderer-owned SHA-256 to PDF source text or None for reviewed PNGs.
    """
    trusted=trusted or {}
    names=[]
    def visit(payload,prefix='',depth=0):
        if depth>2:raise _invalid()
        with ZipFile(BytesIO(payload)) as z:
            seen=set()
            if z.comment or len(z.infolist())>50000:raise _invalid()
            for entry in z.infolist():
                n=entry.filename
                key=_norm(n)
                if (entry.comment or entry.is_dir() or entry.flag_bits&1 or entry.orig_filename!=n
                    or key in seen or any(x in ('','.','..') for x in key.split('/'))
                    or ':' in key or '\\' in key):raise _invalid()
                seen.add(key)
                own=not depth and n in generated
                rendered=getattr(forbidden,'rendered19',forbidden) if own else forbidden
                if not own:filename(n,forbidden)
                names.append(prefix+n)
                p=PurePosixPath(n)
                ext=p.suffix.casefold()
                if ext in NOTE_TYPES and n!='report.md' and entry.file_size>MAX_NOTE:raise _invalid()
                data=z.read(entry)
                if ext=='.zip':
                    visit(data,prefix+n+'/',depth+1)
                elif ext in ('.png','.pdf'):
                    digest=sha256(data).hexdigest()
                    if digest not in trusted:raise _invalid()
                    extracted=trusted[digest]
                    if ext=='.pdf':
                        if not data.startswith(b'%PDF-') or not isinstance(extracted,str) or not extracted.strip():raise _invalid()
                        check_rendered(extracted,rendered,n+' / '+tr('Report text','报告正文'),labels if own else ())
                    elif extracted is not None or not data.startswith(b'\x89PNG\r\n\x1a\n'):raise _invalid()
                elif own and n=='report.md':
                    check_rendered(data.decode('utf-8-sig'),rendered,n+' / '+tr('Report text','报告正文'),labels)
                elif own and n in ('Issues.csv','Readme.txt'):
                    note_text(n,data,rendered,_generated_labels=labels)
                else:note_text(p.name,data,forbidden)
    try:visit(blob)
    except (BadZipFile,UnicodeError,RuntimeError,NotImplementedError):raise _invalid() from None
    if not names:raise _invalid()
    return tuple(names)

def attach(blob,notes,forbidden=()):
    """Accept only explicitly selected text files, before preview."""
    if not notes:return blob
    if len(notes)>MAX_NOTES:raise _invalid()
    seen=set()
    stream=BytesIO(blob)
    with ZipFile(stream,'a') as z:
        seen.update(_norm(n.split('/',1)[1]) for n in z.namelist() if n.startswith('Supplement/'))
        for index,(n,data) in enumerate(notes,1):
            if _norm(n) in seen:raise _invalid()
            seen.add(_norm(n))
            try:note_text(n,data,forbidden)
            except ValueError as exc:
                raise ValueError(tr(f'Attachment {index}',f'附件 {index}')+' / '+str(exc)) from None
            z.writestr('Supplement/'+n,data,compress_type=ZIP_DEFLATED)
    return stream.getvalue()

def inspect_generated(blob,pages,forbidden=(),*,fields_checked=False,complete=None):
    """Bind every image to a draw command in these exact flattened pages."""
    paths={cmd[-1] for page in pages for cmd in page[1:] if cmd[0]=='image'}
    text='\n'.join(cmd[3] for page in pages for cmd in page[1:] if cmd[0]=='label')
    trusted={}
    with ZipFile(BytesIO(blob)) as z:
        if not {'report.md','report.pdf'}<=set(z.namelist()):raise _invalid()
        if {n for n in z.namelist() if n.endswith('.png')}!=paths:raise _invalid()
        fixed=paths|{'report.md','report.pdf'}
        assets=getattr(pages[0],'assets',{}) if pages else {}
        if set(assets)!=fixed:raise _invalid()
        for n in fixed:
            digest=sha256(z.read(n)).digest()
            if digest!=assets[n]:raise _invalid()
            if n!='report.md':trusted[digest.hex()]=text if n=='report.pdf' else None
        if complete:
            brief,expected=complete
            extra={'Executive.pdf','Issues.csv','Readme.txt'}
            if not brief or set(expected)!=extra or not extra<=set(z.namelist()):raise _invalid()
            for name in extra:
                if sha256(z.read(name)).digest()!=expected[name]:raise _invalid()
            trusted[sha256(z.read('Executive.pdf')).hexdigest()]='\n'.join(
                cmd[3] for page in brief for cmd in page[1:] if cmd[0]=='label')
            fixed.update(extra)
        if any(n not in fixed and not (n.startswith('Supplement/') and n.count('/')==1 and PurePosixPath(n).suffix.casefold() in NOTE_TYPES) for n in z.namelist()):raise _invalid()
    labels=getattr(pages[0],'labels',()) if pages and fields_checked else ()
    if fields_checked and complete:
        labels=set(labels)|getattr(brief[0],'labels',frozenset())
    return scan_handover(blob,forbidden,trusted,generated=fixed,labels=labels)
