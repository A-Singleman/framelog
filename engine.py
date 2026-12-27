"""Offline case storage and lossless image operations for FrameLog."""
import json, sqlite3, math
from pathlib import Path
from datetime import datetime
import numpy as np
from PySide6.QtCore import *
from PySide6.QtGui import *
from PySide6.QtWidgets import *

VERSION = '0.2.0-rc19'
ACCENT = '#116B59'
INK = '#162630'
CORAL = '#EE4934'
MAX_PIXELS = 16000000
BASE = Path(__file__).resolve().parent
FIELDS = ('project','title','environment','steps','expected','actual','note')
STATUS = ['Draft','Recorded','Pending','Verified','Reopened']
LEVEL = ['Low','Medium','High','Critical']
FONT = 'Microsoft YaHei UI' if __import__('sys').platform == 'win32' else 'Noto Sans CJK SC'

def font(size, bold=False, family=None):
    f = QFont(family or FONT)
    f.setPixelSize(int(size))
    f.setBold(bold)
    return f

def new_case():
    return dict(**dict.fromkeys(FIELDS,''),status='Draft',severity='Medium',marks=[],threshold=24,sample=False,
                version='',category='功能',basis_type='unspecified',basis='',conditions='',
                decision='needs_context',reviewer='',decided_at='',reason='',quantity={},
                evidence=[],archived=[],history=[])

def image_bytes(im):
    if im.isNull(): return None
    a = QByteArray()
    b = QBuffer(a)
    if not b.open(QIODevice.WriteOnly) or not im.save(b, 'PNG'):
        raise OSError('PNG encoding failed')
    b.close()
    return bytes(a)

def normalize(im):
    if im.isNull() or im.width()*im.height()>MAX_PIXELS or max(im.width(),im.height())>16000:
        raise ValueError('图片无效或超过 1600 万像素 / 单边 16000 像素')
    # Copy onto a fresh white surface, flattening alpha and dropping source metadata.
    src=im.copy()
    src.setDevicePixelRatio(1)
    out=QImage(im.size(),QImage.Format_RGB32)
    out.fill(QColor('white'))
    p=QPainter(out)
    p.drawImage(0,0,src)
    p.end()
    return out

def read_image(path):
    r=QImageReader(str(path))
    r.setAutoTransform(True)
    s=r.size()
    if bytes(r.format()).lower() not in (b'png',b'jpeg',b'jpg',b'bmp') or not s.isValid():
        raise ValueError('请选择可读取的 PNG、JPEG 或 BMP 图片')
    if s.width()*s.height()>MAX_PIXELS or max(s.width(),s.height())>16000:
        raise ValueError('图片过大，请先裁剪到 1600 万像素以内')
    return normalize(r.read())

def region(mark,w,h):
    x,y,a,b=mark[1:]
    left,top=max(0,int(x*w)),max(0,int(y*h))
    return QRect(left,top,min(w,math.ceil(a*w))-left,min(h,math.ceil(b*h))-top)

def draw_mark(p,mark,rect,unit,n):
    r=QRectF(rect)
    if mark[0]=='mask':
        p.fillRect(rect,QColor('#101922'))
        return
    color=QColor(CORAL)
    pen=QPen(color,unit,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(r,unit*1.5,unit*1.5)
    radius=unit*4.6
    center=QPointF(r.left(),r.top())
    p.setBrush(color)
    p.setPen(Qt.NoPen)
    p.drawEllipse(center,radius,radius)
    p.setFont(font(max(9,radius*1.25),True))
    p.setPen(QColor('white'))
    p.drawText(QRectF(center.x()-radius,center.y()-radius,radius*2,radius*2),Qt.AlignCenter,str(n))

def flattened(im,marks,numbered=True):
    if im.isNull():return QImage()
    out=normalize(im)
    p=QPainter(out)
    w,h=im.width(),im.height()
    if numbered:
        p.setRenderHint(QPainter.Antialiasing)
        for n,m in enumerate((m for m in marks if m[0]=='box'),1):
            draw_mark(p,m,region(m,w,h),max(2,min(12,max(w,h)/430)),n)
    p.setRenderHint(QPainter.Antialiasing,False)
    for m in marks:
        if m[0]=='mask':draw_mark(p,m,region(m,w,h),1,0)
    p.end()
    return out

def compare(left,right,marks,tolerance,groups=None):
    """Compare equal-size images, excluding redactions from both numerator and denominator."""
    if left.isNull() or right.isNull() or left.size()!=right.size():
        raise ValueError('需要两张尺寸相同的截图')
    a,b=(flattened(i,marks,False) for i in (left,right))
    h,w=a.height(),a.width()
    mask=[region(m,w,h) for m in marks if m[0] in ('mask','ignore')]
    def array(im):return np.frombuffer(im.bits(),dtype=np.uint8,count=w*h*4).reshape(h,w,4)
    one,two=array(a),array(b)
    if groups is not None:tiles=np.zeros(((h+15)//16,(w+15)//16),np.int32)
    changed=visible=0
    for start in range(0,h,128):
        s=one[start:start+128,:,:3]
        t=two[start:start+128,:,:3]
        valid=np.ones(s.shape[:2],bool)
        for r in mask:
            if r.bottom()>=start and r.top()<start+len(s):
                valid[max(0,r.top()-start):r.bottom()-start+1,r.left():r.right()+1]=False
        hit=np.zeros(valid.shape,bool)
        for c in range(3):
            hit |= np.abs(s[:,:,c].astype(np.int16)-t[:,:,c])>tolerance
        hit &= valid
        if groups is not None:
            batch=np.pad(hit,((0,-len(hit)%16),(0,-w%16)))
            counts=batch.reshape(-1,16,batch.shape[1]//16,16).sum(axis=(1,3))
            tiles[start//16:start//16+len(counts)]=counts
        changed+=int(hit.sum())
        visible+=int(valid.sum())
        if not mask or valid.all():
            s[:]=((s.astype(np.uint16)+510)//3).astype(np.uint8)
        else:
            s[valid]=((s[valid].astype(np.uint16)+510)//3).astype(np.uint8)
        s[hit]=[52,73,238] # BGRA on Windows
    if groups is not None:groups.extend(clusters(tiles))
    return a,changed,visible

def sample():
    data=new_case()
    data.update(project='PDF to Word',title='Incorrect plural in OCR page summary',
      severity='Low',sample=True,
      environment='Windows · Chrome · Web v0.1.0-beta.1',
      steps='Switch the interface to English.\nSelect Mixed.pdf, with text on page 1 and a scan on page 2.\nRun Smart conversion and read the summary.',
      expected='Use singular labels for individual pages. For example, “Page 2 was converted to editable text with OCR.”',
      actual='The summary reads “Pages 2 recognized as editable text.” Only one page went through OCR.',
      note='The second screenshot uses Brief.pdf as a control. It shows the same wording pattern for one native page. This is not a retest of a fix.',
      marks=[['box',525/1520,564/715,918/1520,591/715]])
    return data,[read_image(BASE/'examples'/i) for i in ('mixed.jpg','native.jpg')]

def clusters(changes, limit=100):
    """Connected groups of active 16 px tiles. Counts are exact, bounds are approximate."""
    h,w=changes.shape
    ys,xs=np.nonzero(changes)
    active=set(zip(ys.tolist(),xs.tolist()))
    groups=[]
    while active:
        y,x=active.pop()
        top=bottom=y
        left=right=x
        pending=[(y,x)]
        n=0
        while pending:
            y,x=pending.pop()
            n+=int(changes[y,x])
            left,right=min(x,left),max(x,right)
            top,bottom=min(y,top),max(y,bottom)
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    k=(y+dy,x+dx)
                    if k in active:active.remove(k);pending.append(k)
        groups.append((n,QRect(left*16,top*16,(right-left+1)*16,(bottom-top+1)*16)))
    groups.sort(key=lambda g:(-g[0],g[1].top(),g[1].left()))
    return groups[:limit]


def window_area(widget):
    # QWidget.screen() can attach the application-owned screen wrapper to a
    # short-lived dialog in PySide 6.8. Query it through QGuiApplication.
    anchor=widget if widget.isVisible() or not widget.parentWidget() else widget.parentWidget()
    screen=QGuiApplication.screenAt(anchor.mapToGlobal(anchor.rect().center()))
    if screen is None:screen=QGuiApplication.primaryScreen()
    return screen.availableGeometry()
