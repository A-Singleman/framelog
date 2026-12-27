"""0.1.0 QA probe. All pixels and strings are synthetic. No screen or personal files read.
Run from the project directory with python handoff/probe_shift.py.
Output 'exposed' is a diagnostic of a shared mask. Do not distribute the generated ZIP.
"""
import os
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

os.environ['QT_QPA_PLATFORM']='offscreen'
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine import QApplication, QImage, QPainter, QColor, font, new_case
from reports import deliver

def fixture(shift):
    img=QImage(800,480,QImage.Format_RGB32)
    img.fill(QColor('#f4f7f8'))
    p=QPainter(img)
    try:
        p.setPen(QColor('#233744'));p.setFont(font(23,True))
        p.drawText(42,55,'Synthetic checkout   /   QA only')
        p.setFont(font(17))
        if shift:p.drawText(40,114,'New notice moved the customer details down.')
        p.fillRect(80,144+shift,416,64,QColor('#ed3c82'))
        p.setPen(QColor('#ffffff'))
        p.drawText(100,184+shift,'Demo customer: user-418@example.invalid')
        p.setPen(QColor('#233744'));p.drawText(80,264+shift,'Cart quantity: 3')
    finally:p.end()
    return img

def main():
    app=QApplication.instance() or QApplication([])
    data=new_case()
    data.update(project='Synthetic checkout',title='Shifted customer field',
        environment='Offline Qt fixture',steps='Open the cart.\nShow the notice.',
        expected='Both exports should conceal the demo field after review.',
        actual='The field moves down by 112 pixels.',marks=[['mask',.09,.28,.64,.45]])
    result=deliver(42,data,[fixture(0),fixture(112)],True)
    with ZipFile(BytesIO(result)) as z:
        for member,y in [('evidence-1.png',158),('evidence-2.png',270)]:
            img=QImage.fromData(z.read(member))
            if img.isNull():raise RuntimeError('Unreadable evidence')
            color=img.pixelColor(92,y).name()
            print(member,color,'exposed' if color=='#ed3c82' else 'inspect')
    # This is a baseline diagnostic, not an acceptance test. Adapt for the new data model.
    return app is not None
if __name__=='__main__':main()
