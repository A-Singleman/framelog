"""Render optional items alongside, or after, signed evidence in the same PDF pass."""
from dataclasses import dataclass
import json
from math import ceil
from zipfile import ZIP_DEFLATED

from PySide6.QtGui import QFontMetricsF
from publication import code, font, literal, joined, INK, TEAL, MUTED, RULE
from supplement19 import PURPOSE, rounds, parse_table, _changed


@dataclass(frozen=True)
class Reference:
    tag: str
    path: str
    item: object


class SupportPages:
    def __init__(self,r,groups):
        self.r=r
        self.entries={}
        self.done=set()
        for i,group in groups.items():
            entries=self.entries[code(i)]=[]
            for n,v in enumerate(group,1):
                tag=f'S{n:02}'
                ext='csv' if v.kind=='table' else 'txt'
                path=(f'{code(i)}/support-{n:02}.png' if v.png else
                      f'Supplement/{code(i)}-{tag}.{ext}')
                entries.append(Reference(tag,path,v))

    def index(self,i):
        t=self.r.t
        for ref in self.entries.get(code(i),()):
            v=ref.item
            desc=joined([t('Supporting material','补充材料'),f'E{v.anchor:02}',
                         t(*PURPOSE[v.kind]),v.version])
            yield ref.tag,desc,ref.path

    def pending(self,key):
        return (a for a in self.entries.get(key,()) if a.path not in self.done)

    def before(self,key,num):
        # Never silently rearrange a user's chosen sequence. An out-of-order
        # item stays in the appendix with a link back to its exact round.
        ref=next(self.pending(key),None)
        if ref and ref.item.anchor==num and ref.item.kind=='before':return ref

    def pair(self,key,num,display,caption,crops,comparison):
        """Fit a portrait starting state beside the signed Android result."""
        r=self.r
        t=r.t
        ref=self.before(key,num)
        if not ref or len(crops)>1:return False
        before=ref.item.picture()
        if before.width()>=before.height():return False
        eid=f'E{num:02}'
        left=round(.35*r.w)
        right=r.w-left-38
        label=ref.tag+'   /   '+t('Before action','操作前')
        after=eid+'   /   '+t('After action','操作后')
        heads=[(f'{key}/evidence-{num:02}.png',after,display)]
        if crops:
            heads.append((f'{key}/detail-{num:02}-01.png',
                          eid+'   /   '+t('Detail','放大细节')+'  01',display.copy(crops[0])))
        if isinstance(comparison,tuple):
            heads.append(comparison[:3])
        desc=ref.tag+'   /   '+t('Supporting image','补充截图')+'   ·   '+ref.item.caption
        notes=[desc,eid+'   /   '+caption]
        if comparison:notes.append(comparison[3] if isinstance(comparison,tuple) else comparison)
        fm=QFontMetricsF(font(18),r.writer)
        step=max(26,ceil(fm.height())+2)
        lines=sum(sum(1 for _ in r.wrapped(line,fm,0)) for line in notes)
        budget=r.bottom-r.y-lines*step-24
        if display.width()<display.height():
            # Two portrait states and, if available, a diff aligned to the same
            # height. Put the magnified detail under this sequence.
            frames=[(ref.path,label,before),heads[0]]
            if isinstance(comparison,tuple):frames.append(heads[-1])
            gutter=24
            width=(r.w+gutter)//len(frames)-gutter
            font_title=QFontMetricsF(font(20,True),r.writer)
            if any(font_title.horizontalAdvance(title)>width for _,title,_ in frames):return False
            needed=0
            if crops:
                crop=heads[1][2]
                needed=68+min(round(crop.height()*min(3.,r.w/crop.width())),178)
            max_h=min(budget-98-needed,1040)
            if max_h<485 or min(max_h*im.width()/im.height() for _,_,im in frames)<218:return False
            for j,note in enumerate(notes):
                r.lines(note,18,color=INK if j==0 else MUTED,compact=True)
                r.md.extend([literal(note),''])
            origin=end=r.y
            for j,args in enumerate(frames):
                r.y=origin
                r.image(*args,left=j*(width+gutter),available=width,max_height=max_h)
                end=max(r.y,end)
            r.y=end
            if crops:r.image(*heads[1],max_height=needed-68)
            self.done.add(ref.path)
            return True
        heights=[min(right/img.width(),3.)*img.height() for _,_,img in heads]
        factor=min(1.,(budget-68*len(heads)-28)/sum(heights))
        # Prioritize the 'after' screenshot over placing everything on one page.
        if factor<.70 or budget<650:return False
        for j,note in enumerate(notes):
            r.lines(note,18,color=INK if j==0 else MUTED,compact=True)
            r.md.extend([literal(note),''])
        origin=r.y
        r.image(ref.path,label,before,available=left,max_height=budget-98)
        end=r.y
        r.y=origin
        for args,h in zip(heads,heights):
            r.image(*args,left=r.w-right,available=right,max_height=max(1,int(h*factor)))
        r.y=max(r.y,end)
        self.done.add(ref.path)
        return True

    def appendix(self,i):
        r=self.r
        t=r.t
        for ref in self.pending(code(i)):
            v=ref.item
            title=joined([ref.tag,t('Supporting material','补充材料'),t(*PURPOSE[v.kind]),f'E{v.anchor:02}'])
            img=v.picture() if v.png else None
            reserve=min(962,ceil(img.height()*min(3.,r.w/img.width())))+116 if img else 280
            r.ensure(reserve+286)
            if not img:r.anchor(ref.path,r.y)
            r.section(title)
            r.field(t('Build','版本'),v.version,target=f'{code(i)}/evidence-{v.anchor:02}.png',
                    compact=True,indent=160)
            r.lines(v.caption,20)
            r.md.extend([literal(v.caption),''])
            if img:
                r.image(ref.path,ref.tag+'   /   '+t(*PURPOSE[v.kind]),img,max_height=962)
                continue
            r.archive.writestr(ref.path,v.text.encode('utf-8'),compress_type=ZIP_DEFLATED)
            r.md.extend([f'[{ref.path}]({ref.path})',''])
            r.lines(ref.path,18,color=MUTED,compact=True)
            r.y+=12
            if v.kind=='table':self.table(title,parse_table(v.text))
            else:r.text(v.text)

    def table(self,title,rows):
        r=self.r
        t=r.t
        for j,row in enumerate(rows):
            r.md.append('| '+' | '.join(literal(c) for c in row)+' |')
            if not j:r.md.append('| '+' | '.join('---' for c in row)+' |')
        r.md.append('')
        regular,heading=(QFontMetricsF(font(18,bold),r.writer) for bold in (False,True))
        step=max(ceil(fm.height())+3 for fm in (heading,regular))
        n=len(rows[0])
        weights=[min(242,max(82,ceil(max(regular.horizontalAdvance(c) for c in col)))) for col in zip(*rows)]
        widths=[82+int((r.w-82*n)*weight/sum(weights)) for weight in weights]
        widths[-1]+=r.w-sum(widths)

        def wrap(row,fm):
            return [list(r.wrapped(c,fm,0,w-20)) for c,w in zip(row,widths)]
        def draw(cells,start,length,shade,head=False):
            height=length*step+18
            r.box(0,r.y,r.w,height,shade)
            x=0
            for cell,w in zip(cells,widths):
                for j,line in enumerate(cell[start:start+length]):
                    if line:r.label(x+10,r.y+9+j*step+ceil(heading.ascent()),line,18,
                                    TEAL if head else INK,head)
                x+=w
            r.y+=height
            r.box(0,r.y-1,r.w,1,RULE)

        headers=wrap(rows[0],heading)
        header_lines=max(map(len,headers))
        header_h=header_lines*step+18
        head=True
        if header_h+2*step+18>r.bottom-220:
            raise ValueError(t('Shorten the column headings before exporting the data check.',
                               '请缩短数据核对表的列名后再导出。'))
        for j,row in enumerate(rows[1:]):
            cells=wrap(row,regular)
            lines=max(map(len,cells))
            start=0
            while start<lines:
                need=min(lines-start,max(1,(r.bottom-220-header_h)//step))*step+18
                if r.y+need+(header_h if head else 0)>r.bottom:
                    r.start()
                    r.lines(title,21,True,TEAL)
                    r.y+=8
                    head=True
                if head:
                    draw(headers,0,header_lines,'#E7F2EF',True)
                    head=False
                length=min(lines-start,(r.bottom-r.y-18)//step)
                if length<1:raise ValueError(t('Shorten the column headings.','请缩短表头。'))
                draw(cells,start,length,'#F4F7F9' if j%2 else '#FFFFFF')
                start+=length
        r.y+=12


def validate(groups,records):
    """Do not let a direct report call substitute a different issue or round."""
    pending=set(groups)
    for i,d,images,view in records:
        if i not in groups:continue
        pending.remove(i)
        keys=set(rounds(d))
        used=set()
        for v in groups[i]:
            if (v.issue!=i or v.removed or not v.chosen or not v.approved()
                or (v.anchor,v.uid,v.version) not in keys or v.sid in used
                or json.loads(v.route)[:3]!=[d['project'],d['receipt'],len(d.get('transfers',[]))]):
                raise _changed()
            v.validate(())
            used.add(v.sid)
    if pending:raise _changed()
