"""Portable PDF and self-contained evidence package. Never bundle the SQLite project."""
from engine import *
from io import BytesIO
import zipfile, re, sys

def report_font(size,bold=False):
    return font(size,bold,'Segoe UI' if sys.platform=='win32' else 'DejaVu Sans')

def items(d):
    return [line.strip() for line in d['steps'].splitlines() if line.strip()]

def missing(d):
    labels=dict(project='项目',title='标题',environment='环境',steps='复现步骤',expected='预期结果',actual='实际结果')
    return [label for k,label in labels.items() if not d[k].strip()]

def safe_text(v):
    # Keep issue text literal in Markdown readers.
    return re.sub(r'([\\`*_{}\[\]()<>#+.!|~-])',r'\\\1',v.strip())

def _require_legacy_case(d):
    # This v0.1 writer knows neither retest scopes nor image review. Block
    # direct callers too, before inspecting or rendering any workspace image.
    if 'revision' in d or d.get('project_draft') or d.get('evidence') or d.get('scope_history'):
        raise ValueError('Use the workspace delivery flow for persisted evidence.')


def markdown(i,d,ims):
    _require_legacy_case(d)
    rows=['# FL-%04d  '%i+safe_text(d['title']),'',
       '**Project**  '+safe_text(d['project']),'',
       '**Severity**  '+d['severity']+'    |    **Status**  '+d['status'],'',
       '**Environment**  '+safe_text(d['environment']),'','## Steps to reproduce','']
    rows.extend(str(j)+'. '+safe_text(line) for j,line in enumerate(items(d),1))
    for title,key in [('Expected result','expected'),('Actual result','actual'),('Notes','note')]:
        if d[key].strip():rows.extend(['','## '+title,'',safe_text(d[key])])
    for j,im in enumerate(ims):
        if not im.isNull():rows.extend(['','![Evidence '+('A' if not j else 'B')+'](evidence-'+str(j+1)+'.png)'])
    return '\n'.join(rows)+'\n'

def pdf_bytes(i,d,ims,comparison=None):
    _require_legacy_case(d)
    buf=QByteArray()
    stream=QBuffer(buf)
    if not stream.open(QIODevice.WriteOnly):raise IOError('无法创建 PDF 缓冲区')
    pdf=QPdfWriter(stream)
    pdf.setResolution(144)
    pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4),QPageLayout.Portrait,QMarginsF(0,0,0,0),QPageLayout.Millimeter))
    pdf.setTitle('FL-%04d  '%i+d['title'])
    pdf.setCreator('FrameLog '+VERSION)
    p=QPainter(pdf)
    if not p.isActive():raise IOError('PDF 初始化失败')
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    W,H=pdf.width(),pdf.height()
    margin=78; width=W-2*margin
    bottom=H-120
    page=y=0
    def label(x,base,txt,size=21,color=INK,bold=False):
        p.setPen(QColor(color));p.setFont(report_font(size,bold));p.drawText(x,base,txt)
    def fill(x,top,w,h,col):p.fillRect(x,top,w,h,QColor(col))
    def start():
        nonlocal y,page
        if page and not pdf.newPage():raise IOError('无法新增 PDF 页面')
        page+=1
        fill(0,0,W,10,ACCENT)
        label(margin,80,'FRAMELOG     /     ISSUE REPORT',21,ACCENT,True)
        label(W-margin-128,80,'FL-%04d'%i,21,INK,True)
        fill(margin,106,width,2,'#d7e2e5')
        fill(margin,H-91,width,2,'#d7e2e5')
        label(margin,H-48,datetime.now().strftime('%Y-%m-%d')+'     /     '+d['status'].upper()+'     /     '+d['severity'].upper(),17,'#51616b',True)
        label(W-margin-98,H-48,'PAGE   %02d'%page,17,ACCENT,True)
        y=149
    def ensure(h):
        if y+h>bottom:start()
    def section(title):
        nonlocal y
        ensure(88)
        label(margin,y+20,title,19,ACCENT,True)
        y+=36
    def lines(value,size=23,bold=False,offset=0,num=None):
        nonlocal y
        f=report_font(size,bold)
        fm=QFontMetrics(f,p.device())
        gap=max(fm.height()+4,int(size*1.45))
        limit=width-offset-8
        for line in value.strip().splitlines():
            rest=line.strip()
            if not rest:y+=gap//2
            while rest:
                lo,hi=1,min(len(rest),512)
                while lo<hi:
                    mid=(lo+hi+1)//2
                    if fm.horizontalAdvance(rest[:mid])<=limit:lo=mid
                    else:hi=mid-1
                cut=lo
                if cut<len(rest) and rest[cut]!=' ':
                    space=rest.rfind(' ',0,cut+1)
                    if space>cut*0.5:cut=space
                ensure(gap)
                if num is not None:
                    label(margin,y+fm.ascent(),'%02d'%num,19,ACCENT,True);num=None
                label(margin+offset,y+fm.ascent(),rest[:cut],size,INK,bold)
                rest=rest[cut:].lstrip()
                y+=gap
    try:
        start()
        lines(d['title'],37,True)
        y+=14
        lines(d['project']+'   /   '+d['environment'],20)
        y+=29
        section('STEPS TO REPRODUCE')
        for n,v in enumerate(items(d),1):
            lines(v,offset=56,num=n);y+=6
        for title,key in [('EXPECTED RESULT','expected'),('ACTUAL RESULT','actual'),('NOTES','note')]:
            if d[key].strip():
                y+=22;section(title);lines(d[key])
        for j,im in enumerate(ims):
            if im.isNull():continue
            y+=26
            scale=min(width/im.width(),(bottom-230)/im.height())
            w,h=int(im.width()*scale),int(im.height()*scale)
            ensure(h+56)
            section('EVIDENCE   /   '+('B     COMPARISON' if j else 'A     OBSERVED'))
            x=(W-w)//2
            fill(x-2,y+4,w+4,h+4,'#d7e2e5')
            p.drawImage(QRect(x,y+6,w,h),im)
            y+=h+14
            if not j:
                for pos,mk in enumerate((k for k in d['marks'] if k[0]=='box'),1):
                    r=region(mk,im.width(),im.height())
                    pad=max(12, int(max(im.width(),im.height())*.014))
                    detail=im.copy(r.adjusted(-pad,-pad,pad,pad).intersected(im.rect()))
                    z=min(width/detail.width(),210/detail.height(),3.0)
                    dw,dh=int(detail.width()*z),int(detail.height()*z)
                    ensure(dh+65)
                    label(margin,y+26,'DETAIL   /   %02d'%pos,16,ACCENT,True)
                    y+=39
                    fill(margin-2,y-2,dw+4,dh+4,'#d7e2e5')
                    p.drawImage(QRect(margin,y,dw,dh),detail)
                    y+=dh+12
        if comparison is not None:
            im,n,total,zones=comparison
            y+=24
            frac=('%.3f%%'%(100*n/total)) if total else 'N/A'
            scale=min((width-80)/im.width(),(bottom-300)/im.height())
            w,h=int(im.width()*scale),int(im.height()*scale)
            ensure(h+122)
            section('VISUAL DIFFERENCE   /   A AND B')
            lines('%s of %s unmasked pixels changed (%s). RGB threshold %d.'%(format(n,','),format(total,','),frac,d['threshold']),19)
            lines('The comparison highlights pixel changes. It does not establish whether a fix works.',18)
            y+=9
            x=(W-w)//2
            p.drawImage(QRect(x,y,w,h),im)
            p.setPen(QPen(QColor(CORAL),2))
            p.setBrush(Qt.NoBrush)
            if len(zones)<=40:
                for count,r in zones:
                    p.drawRoundedRect(QRectF(x+r.x()*scale-4,y+r.y()*scale-4,r.width()*scale+8,r.height()*scale+8),4,4)
    finally:
        p.end()
    del p,pdf
    stream.close()
    if not bytes(buf).startswith(b'%PDF'):raise IOError('PDF 生成失败')
    return bytes(buf)

def deliver(i,d,images,bundle):
    _require_legacy_case(d)
    if missing(d):raise ValueError('请补充'+ '、'.join(missing(d)))
    if images[0].isNull():raise ValueError('请先添加初测截图')
    ims=[flattened(m,d['marks'],j==0) for j,m in enumerate(images)]
    comparison=None
    if not images[1].isNull() and images[0].size()==images[1].size():
        groups=[]
        diff,n,count=compare(*images,d['marks'],d['threshold'],groups)
        comparison=(diff,n,count,groups)
    doc=pdf_bytes(i,d,ims,comparison)
    if not bundle:return doc
    z=BytesIO()
    with zipfile.ZipFile(z,'w',zipfile.ZIP_DEFLATED) as f:
        f.writestr('FL-%04d.pdf'%i,doc)
        f.writestr('issue.md',markdown(i,d,ims))
        if comparison is not None:
            f.writestr('diff.png',image_bytes(diff))
            f.writestr('comparison.txt','FrameLog - pixel comparison\nChannel threshold: %d\nChanged pixels: %d\nUnmasked pixels: %d\nRed marks differences. A visual change alone does not establish a defect or a fix.\n'%(d['threshold'],n,count))
        for n,m in enumerate(ims,1):
            if not m.isNull():f.writestr('evidence-%d.png'%n,image_bytes(m))
    return z.getvalue()

def write_file(path,data):
    out=QSaveFile(str(path))
    if not out.open(QIODevice.WriteOnly) or out.write(data)!=len(data) or not out.commit():
        raise IOError(out.errorString())
