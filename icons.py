"""Small scalable glyphs for the desktop shell. No web or icon fonts."""
from functools import lru_cache
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap,QPainter,QIcon
from PySide6.QtSvg import QSvgRenderer

_STROKES={
'imageplus':'M5 4h9M20 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2M3 17l6-6 5 5 2-2 4 4M19 2v6M16 5h6',
'phone':'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2M10 5h4M11 19h2',
'rightpanel':'M2 4h20v16H2zM15 4v16',
'width':'M3 4v16M21 4v16M6 12h12M10 8l-4 4 4 4M14 8l4 4-4 4',
'magnify':'M10 3a7 7 0 1 0 .01 0M15 15l6 6M10 7v6M7 10h6',
'logo':'M3 1H21Q23 1 23 3V21Q23 23 21 23H3Q1 23 1 21V3Q1 1 3 1Z',
'plus':'M4 12h16M12 4v16','minus':'M5 12h14','down':'M6 9l6 6 6-6',
'close':'M5 5l14 14M5 19L19 5','left':'M15 6l-6 6 6 6','right':'M9 6l6 6-6 6',
'box':'M3 4h18v16H3z','mask':'M3 5h18v14H3zM4 12l7-7M5 19L18 6M12 19l9-9M19 19l2-2',
'ignore':'M3 8V4h5M16 4h5v4M3 16v4h5M16 20h5v-4M3 3l18 18',
'pan':'M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3',
'undo':'M4 10h11a5 5 0 0 1 0 10H9M9 5l-5 5 5 5','redo':'M20 10H9a5 5 0 0 0 0 10h6M15 5l5 5-5 5',
'trash':'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4 0v-7',
'check':'M4 12l5 5 11-11','import':'M3 4h18v16H3zM4 16l5-5 4 4 3-3 5 5M15 8h.2',
'play':'M6 3v18l15-9z','stop':'M5 5h14v14H5z',
'globe':'M12 2a10 10 0 1 0 .01 0M2 12h20M12 2c-6 4-6 16 0 20 6-4 6-16 0-20',
'search':'M10 3a7 7 0 1 0 .01 0 M15 15l6 6',
'eye':'M2 12Q12-3 22 12Q12 27 2 12M12 9a3 3 0 1 0 .01 0',
'retry':'M20 9a8.5 8.5 0 0 0-14-3L3 9m0-6v6h6M4 15a8.5 8.5 0 0 0 14 3l3-3m0 6v-6h-6',
'back':'M21 12H3l7-7M3 12l7 7',
'camera':'M3 7h4l2-3h6l2 3h4v13H3zM12 9a4 4 0 1 0 .01 0',
'capture':'M3 8V4h5M16 4h5v4M3 16v4h5M16 20h5v-4M12 8a4 4 0 1 0 .01 0',
'clock':'M12 3a9 9 0 1 0 .01 0M12 7v5l3 2','export':'M12 15V3M7 8l5-5 5 5M4 14v6h16v-6',
'pin':'M6 3h12M8 3v8l-4 5h16l-4-5V3M12 16v6',
'panel':'M2 4h20v16H2zM9 4v16','fit':'M4 8V4h4M16 4h4v4M4 16v4h4M16 20h4v-4',
'copy':'M8 8h12v13H8zM4 16V3h11','paste':'M8 5H4v16h16V5h-4M8 3h8v5H8zM9 13h6M9 17h6',
'more':'M5 12h.1M12 12h.1M19 12h.1','edit':'M4 16L16 4l4 4L8 20H4zM13 7l4 4',
'review':'M12 3a9 9 0 1 0 .01 0 M8 12l3 3 5-6',
'open':'M4 9a8.5 8.5 0 1 1 1 9 M4 3v6h6','record':'M12 4a8 8 0 1 0 .01 0',
'settings':'M3 7h6m4 0h8M3 17h10m4 0h4M9 4h4v6H9zM13 14h4v6h-4z',
'archive':'M3 4h18v5H3zM5 9v11h14V9M10 13h4',
'filter':'M3 5h18l-7 8v6l-4 2v-8z','compare':'M12 2v20M9 5H3v14h6M15 5h6v14h-6',
'diff':'M4 4h12v12H4zM8 19v1h12V8h-1','side':'M2 5h8v14H2zM14 5h8v14h-8z',
'alert':'M12 3L2 21h20zM12 9v5M12 17v.2','folder':'M3 5h7l2 2h9v13H3zM4 10h16',
'addfile':'M5 2h10l5 5v15H5zM12 10v8M8 14h8','list':'M7 5h14M7 12h14M7 19h14M3 5h.1M3 12h.1M3 19h.1'
}

@lru_cache(maxsize=160)
def icon(name,color='#222b3e',size=17):
    path=_STROKES[name]
    pen=3.5 if name=='more' else 0 if name=='logo' else 1.75
    svg=(f'<svg width="24" height="24" viewBox="0 0 24 24"><path d="{path}" stroke="{color}" '
         f'stroke-width="{pen}" stroke-linejoin="round" stroke-linecap="round" '
         f'fill="{color if not pen else "none"}"/></svg>')
    if name=='logo':
        svg=('<svg width="24" height="24" viewBox="0 0 24 24">'
             '<rect width="24" height="24" rx="5" fill="#006e64"/>'
             '<path d="M5 5H19V8H8V11H15V14H8V19H5Z" fill="white"/>'
             '<path d="M16 16H19V19H16Z" fill="#85f1ca"/></svg>')
    pix=QPixmap(size*2,size*2)
    pix.fill(Qt.transparent)
    p=QPainter(pix)
    QSvgRenderer(svg.encode()).render(p)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)
