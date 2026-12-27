"""Workspace colour settings. Evidence, ink and document rendering never enter this module."""
from pathlib import Path
import re, sys
from PySide6.QtCore import Qt,QIODevice,QSaveFile,QEvent,QObject,Slot
from PySide6.QtGui import QPalette,QColor
from PySide6.QtWidgets import QApplication,QWidget,QAbstractButton

MODES=('system','light','dark')
LIGHT={}
DARK={}
def pair(names,day,night):
    for k in names.split():
        LIGHT[k]=day
        DARK[k]=night
pair('white #fff #ffffff','#ffffff','#202529')
pair('#20293b #192536 #1a2231 #182032 #21354f #23436d #222b3e #303d53','#1a2932','#eef3f5')
pair('#5c687b #536580 #51647f #536074 #526178 #606a7e #556078 #596780 #57657d #415675 #4c586e','#506271','#b1bfc6')
pair('#2857db #2654d5 #204bc2 #173caa','#006e64','#008377')
pair('#1d3f9b #204bc3 #204abc #2149b1 #214bbb #214fcf #2452c9','#00675d','#7ee2d4')
pair('#527bf2 #7294f6 #9ab4ff #88a4fa #92a8db','#2c9689','#5ccabd')
pair('#dce1ea #dce2eb #e6eaf0 #e0e3e8 #edf0f5 #d3dbe7','#dfe5e9','#384348')
pair('#d6dce6 #cdd4df #c6d8ff','#cbd6dc','#54656f')
pair('#f5f7fa #f5f7fb #f7f8fb #f7f9fc #f8f9fb #f3f6fa #f4f6f9','#f4f7f8','#191e22')
pair('#e9ecf1 #e9edf3','#e6ebee','#101418')
pair('#e5edff #e4ebff #e9efff #e0e9fd #dae6ff #dfe9ff #dee7fa','#d9f1eb','#18473f')
pair('#f1f5ff #edf2ff #e4ecff #e2eafa #f4f7ff','#e9f7f3','#1d3936')
pair('#f6f8fb #eef1f6 #e9edf4','#e9eff1','#30393f')
pair('#fff4df #fff5de #fff6e6 #fff5dc #fff5e6 #fff3e4 #f7deb7 #f8dfb7','#fff4e3','#482f1c')
pair('#85490d #98520d #975219 #85460e #844508 #873c0d #914606 #9d4b09 #8f4208 #8e4908 #9a431f #70411a #a84a09 #b45309','#874307','#ffc287')
pair('#0c7155 #257054 #0f8563','#087456','#66dcb7')
pair('#ad352a #af3626 #ca5428','#b53925','#ffa58f')
pair('#fff1f0 #f7dedc','#ffefed','#452622')
pair('#c7cfdd #abb7ca','#b8c6cc','#526269')
pair('#929aaa #939cad','#89979f','#829099')
pair('#f5f8fd #f3f6fc #f1f5f9 #f5f8fc #f6f8fc','#f3f7f8','#223034')
pair('#1e406e #516783','#395567','#c3dadb')
pair('#e1e9f6 #e2e8f0','#dfe5e9','#3d4f52')
pair('#8c4409 #96631e','#874307','#ffc287')
pair('#54627a #435473 #546178 #536582','#526574','#b4c7cf')
pair('#204fc9 #173d8f #2248a1','#00675d','#84e4d6')
pair('#edf3ff #eef2fe','#e9f7f3','#18473f')
pair('#dfe5ef #ebeff6 #e2e9f4','#dfe5e9','#384348')
pair('#feece8','#feece8','#452622')
pair('#a33020','#a33020','#ffa58f')
pair('#e5f5ee','#e5f5ee','#18473f')
pair('#12634c','#12634c','#66dcb7')
pair('#045d54','#045d54','#009588')
pair('#99aeb7','#99aeb7','#7f9aa5')
pair('#2a8e80','#117c70','#6adcce')
pair('#a4b3ba','#a4b3ba','#62777e')
pair('#657f88','#657f88','#8fa3ac')
pair('#47666d','#47666d','#b2c3cb')
pair('#71818a','#71818a','#9aabb4')
# Workspace surfaces use a slightly blue graphite in dark mode. Never run
# these colours through image flattening or the client's PDF painter.
pair('#e9ecf1 #e9edf3','#e6ecf2','#171f26')
pair('#eef3f9','#f4f7fa','#1e2831')
pair('#f8fafc','#f7f9fc','#27313a')
pair('#dce7ef','#d9e2eb','#394755')
pair('#435163','#44576a','#c0ceda')
pair('#475973','#42576d','#afc3d4')
pair('#ecf7f5','#e7f5f2','#1c3d3b')
pair('#dae6ff #dfe9ff #e5edff #e4ebff','#daf0ed','#1b4444')
pair('#2452c9 #214fcf #204abc','#00695f','#86dfce')
pair('#af740d','#865400','#ffcb84')
pair('#8b94a4 #64728a','#54677c','#b2c3d1')
pair('#50806d','#146d57','#8adbc1')
pair('#cedae4','#cfdbe5','#495a69')
pair('#e8f1f8','#e8eff5','#344554')
pair('#0d554a','#085a50','#106b63')
pair('#1b7766','#087263','#0d7568')
pair('#e3efef','#e1f1ef','#1e4545')
pair('#3d6270','#3e606f','#a9c9cf')
TOKEN=re.compile(r'#[0-9a-fA-F]{6}\b|#fff\b|\bwhite\b')
def night(w):
    while w is not None:
        if hasattr(w,'_framelog_dark'):return w._framelog_dark
        w=w.parentWidget()
    return False
def colour(w,value):
    return (DARK if night(w) else LIGHT).get(value.lower(),value)
def resolve_css(text,dark):
    mapping=DARK if dark else LIGHT
    style=TOKEN.sub(lambda m:mapping.get(m[0].lower(),m[0]),text)
    if dark:
        style=style.replace('color:#202529', 'color:#ffffff')
        # Keep document sheets and the call to action readable.
        style=style.replace('background:#20293b','background:#15191d')
        style=style.replace('color:#008377','color:#78dccc')
    return style

class LocalStyle(QObject):
    def eventFilter(self,obj,event):
        # Child widgets are often styled before a modal adopts their layout.
        if event.type()==QEvent.Show:
            css=resolve_css(obj._framelog_style,night(obj))
            if obj.styleSheet()!=css:obj.setStyleSheet(css)
        return False

def skin(w,style):
    if not hasattr(w,'_framelog_style'):
        w._theme_resolver=LocalStyle(w)
        w.installEventFilter(w._theme_resolver)
    w._framelog_style=style
    w.setStyleSheet(resolve_css(style,night(w)))

def read(base):
    p=base/'.framelog-theme'
    try:value=p.read_bytes()[:12].decode('ascii').strip() if p.is_file() and not p.is_symlink() and p.stat().st_size<12 else 'system'
    except (OSError,UnicodeError):value='system'
    return value if value in MODES else 'system'

class Appearance(QObject):
    def __init__(self,studio,folder):
        super().__init__(studio)
        if sys.platform=='win32' and QApplication.platformName()=='offscreen':
            from PySide6.QtGui import QFontDatabase
            if not QFontDatabase.families():
                # A standalone Qt run needs the same system fonts as a
                # full run. The Windows offscreen plugin starts without any.
                from publication import _load_fonts
                _load_fonts()
        self.root=studio
        self.folder=Path(folder)
        self.mode=read(self.folder)
        self.source=(Path(__file__).parent/'style.qss').read_text('utf8')
        self.apply()
        QApplication.styleHints().colorSchemeChanged.connect(self.follow)

    @Slot()
    def follow(self):
        if self.mode=='system':self.apply()

    def select(self,mode):
        if mode not in MODES:raise ValueError(mode)
        if (self.folder/'.framelog-theme').is_symlink():return False
        f=QSaveFile(str(self.folder/'.framelog-theme'))
        if not f.open(QIODevice.WriteOnly) or f.write(mode.encode('ascii'))!=len(mode) or not f.commit():
            return False
        self.mode=mode
        self.apply()
        return True

    def apply(self):
        w=self.root
        dark=self.mode=='dark' or self.mode=='system' and QApplication.styleHints().colorScheme()==Qt.ColorScheme.Dark
        w._framelog_dark=dark
        pal=QPalette()
        for role,val in {'Window':'#fff','Base':'#fff','Text':'#20293b','Button':'#f7f8fb','ButtonText':'#20293b',
                         'WindowText':'#20293b','AlternateBase':'#f7f8fb','PlaceholderText':'#606a7e',
                         'Highlight':'#2857db','Mid':'#c7cfdd','ToolTipBase':'#fff','ToolTipText':'#20293b'}.items():
            pal.setColor(getattr(QPalette,role),QColor(colour(w,val)))
        pal.setColor(QPalette.HighlightedText,Qt.white)
        w.setPalette(pal)
        w.setStyleSheet(resolve_css(self.source,dark))
        for child in w.findChildren(QWidget):
            if hasattr(child,'_framelog_style'):skin(child,child._framelog_style)
            if isinstance(child,QAbstractButton) and hasattr(child,'_glyph'):
                from icons import icon
                name,col,size=child._glyph
                child.setIcon(icon(name,('#d8e2e7' if dark else '#374951') if col=='ink' else colour(w,col),size))
            QWidget.update(child)
        # Reapplying QSS resets the editor minimum to the generic control
        # height. Restore the title's own one- or two-line layout immediately.
        if hasattr(w,'issue_heading'):w.fit_title()
        w.update()
