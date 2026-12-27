"""Optional supporting material: separate storage, no authority to sign a test.

Only reviewed snapshots for an explicitly chosen issue and round leave this
workspace. No source filenames, source folders or image metadata are exported.
"""
import csv
from dataclasses import dataclass
from hashlib import sha256
from io import StringIO
import json
import math

from clients19 import binding
from projects18 import profile,exists
from workspace import confirmed,decode,now
from engine import normalize,image_bytes,flattened
from i18n import tr
from privacy11 import _check,note_text,catalog

PURPOSE={
    'before':('Before action','操作前'),
    'after':('After action','操作后'),
    'extra':('Supporting image','补充截图'),
    'detail':('Detail','局部细节'),
    'control':('Control image','对照截图'),
    'table':('Data check','数据核对表'),
    'export':('File result','文件导出结果'),
    'context':('Test conditions','测试条件说明'),
}
PHOTOS=('before','after','extra','detail','control')
LIMIT=32

def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS supports19(
        sid INTEGER PRIMARY KEY AUTOINCREMENT,
        issue INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
        route TEXT NOT NULL, anchor INTEGER NOT NULL,
        uid TEXT NOT NULL, version TEXT NOT NULL, kind TEXT NOT NULL,
        caption TEXT NOT NULL, text TEXT NOT NULL, png BLOB NOT NULL,
        masks TEXT NOT NULL, position INTEGER NOT NULL,
        consent TEXT NOT NULL DEFAULT '', reviewed_at TEXT NOT NULL DEFAULT '',
        chosen INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0,
        revision INTEGER NOT NULL DEFAULT 1)""")
    db.execute('CREATE INDEX IF NOT EXISTS support_order19 ON supports19(issue,removed,position)')

def _json(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))

def _route(db,d):
    if not confirmed(d):
        raise ValueError(tr('Confirm the issue project first.','请先确认问题归属的项目。'))
    p=d['project']
    meta=profile(db,p)
    return _json([p,d['receipt'],len(d.get('transfers',[])),binding(db,p),
                  meta.get('client',''),meta.get('order_ref','')])

def rounds(d):
    # Never offer a local candidate, retired image or unrelated control
    # in place of the formal first test or a saved retest.
    for j,e in enumerate(d['evidence'],1):
        if e.get('pending') or e['kind'] not in ('initial','retest'):continue
        v=e.get('version') or (d.get('version') if e['kind']=='initial' else '')
        if v and v.strip():yield e.get('number',j),e['uid'],v

def _changed():
    return ValueError(tr('The recipient, evidence or selection changed. Reopen supporting material and generate another preview.',
                         '客户、证据或选择有变化。请重新打开补充材料核对，再生成预览。'))

def _check_masks(masks):
    if len(masks)>500:raise ValueError(tr('Too many masks.','遮挡区域过多。'))
    for m in masks:
        if (len(m)!=4 or any(type(x) not in (float,int) or not math.isfinite(x) for x in m)
            or not 0<=m[0]<m[2]<=1 or not 0<=m[1]<m[3]<=1):
            raise ValueError(tr('Redraw the invalid mask.','请重画无效的遮挡区域。'))

def parse_table(text):
    try:
        rows=list(csv.reader(StringIO(text,newline=''),strict=True))
        if (2<=len(rows)<=101 and 2<=len(rows[0])<=8
            and all(cell.strip() for cell in rows[0])
            and all(len(row)==len(rows[0]) and any(c.strip() for c in row) and
                    all(len(c)<=180 and '\n' not in c and '\r' not in c for c in row) for row in rows)):
            return rows
    except csv.Error:
        pass
    raise ValueError(tr('Provide a CSV header and 1–100 data rows with 2–8 columns. Use up to 180 characters per cell.',
                        '请填写 CSV 表头和 1–100 行数据，每行 2–8 列，每格至多 180 字且不能换行。'))

@dataclass(frozen=True)
class Item:
    sid:int
    issue:int
    route:str
    anchor:int
    uid:str
    version:str
    kind:str
    caption:str
    text:str
    png:bytes
    masks:str
    position:int
    consent:str
    reviewed_at:str
    chosen:int
    removed:int
    revision:int

    def digest(self):
        body=[self.sid,self.issue,self.route,self.anchor,self.uid,self.version,
              self.kind,self.caption,self.text,self.masks,sha256(self.png).hexdigest()]
        return sha256(_json(body).encode()).hexdigest()

    def approved(self):
        return bool(self.reviewed_at and self.consent and self.consent==self.digest())

    def picture(self):
        masks=json.loads(self.masks)
        _check_masks(masks)
        return flattened(decode(self.png),[['mask',*m] for m in masks])

    def validate(self,names):
        path=f'FL-{self.issue:04} / E{self.anchor:02} / '+tr('Supporting material','补充材料')
        _check(self.caption,names,path+' / '+tr('Caption','说明'),'field')
        _check(self.version,names,path+' / '+tr('Build','版本'),'field')
        if self.kind not in PURPOSE or not self.caption.strip() or len(self.caption)>180:
            raise ValueError(path+tr(' · Add a caption of up to 180 characters.',' · 请填写不超过 180 字的说明。'))
        if self.kind in PHOTOS:
            if self.text or not self.png:raise _changed()
            _check_masks(json.loads(self.masks))
        else:
            if self.png or self.masks!='[]' or not self.text.strip() or len(self.text)>24000:
                raise ValueError(path+tr(' · Provide up to 24,000 characters of plain text.',' · 请填写不超过 24000 字的正文。'))
            if self.kind=='table':parse_table(self.text)
            ext='.csv' if self.kind=='table' else '.txt'
            try:note_text(f'FL-{self.issue:04}'+ext,self.text.encode(),names)
            except ValueError as ex:raise ValueError(path+' · '+str(ex)) from None

_COLS=','.join(Item.__annotations__)

def _rows(db,i,*,removed=False,selected=False):
    if not exists(db,'supports19'):return []
    stmt='SELECT '+_COLS+' FROM supports19 WHERE issue=? AND removed=?'
    if selected:stmt+=' AND chosen<>0'
    return [Item(*row) for row in db.execute(stmt+' ORDER BY position,sid',(i,int(removed)))]

def _current(db,d,rows):
    if not rows:return []
    route=_route(db,d)
    anchors=set(rounds(d))
    return [v for v in rows if v.route==route and (v.anchor,v.uid,v.version) in anchors]

def items(store,i):
    return _current(store.db,store.current(i),_rows(store.db,i))

def stale(store,i):
    if not exists(store.db,'supports19'):return 0
    rows=_rows(store.db,i)
    return len(rows)-len(_current(store.db,store.current(i),rows))

def add(store,i,evidence_number,kind,caption,*,image=None,text='',masks=(),expected=None):
    """Save a local snapshot only. Even text has no initial consent."""
    if kind not in PURPOSE or (image is not None)!=(kind in PHOTOS):
        raise ValueError(tr('Select a matching image or text type.','请选取与材料相符的图片或文本类型。'))
    if type(evidence_number) is not int:raise _changed()
    if not isinstance(caption,str) or any(ord(c)<32 for c in caption):raise _changed()
    masks=list(masks)
    _check_masks(masks)
    raw=image_bytes(normalize(image)) if image is not None else b''
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        d=store.current(i)
        route=_route(db,d)
        if expected is not None and expected!=(route,d.get('revision')):raise _changed()
        target=next((r for r in rounds(d) if r[0]==evidence_number),None)
        if not target:
            raise ValueError(tr('Choose a saved first test or retest with a build number.',
                                '请选择有版本信息且已保存的初测或复测。'))
        _schema(db)
        active=items(store,i)
        if len(active)>=LIMIT:raise ValueError(tr(f'Keep up to {LIMIT} supporting items per issue.',
                                                 f'每条问题最多可保留 {LIMIT} 份补充材料。'))
        pos=1+max((x.position for x in active),default=0)
        sid=db.execute("""INSERT INTO supports19
                (issue,route,anchor,uid,version,kind,caption,text,png,masks,position)
                VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (i,route,*target,kind,caption.strip(),text.strip(),raw,_json(masks),pos)).lastrowid
        v=_lookup(store,sid)
        v.validate(catalog(store,d['project']))
    return sid

def _lookup(store,sid,*,removed=False,expected=None):
    row=store.db.execute('SELECT '+_COLS+' FROM supports19 WHERE sid=? AND removed=?',
                         (sid,int(removed))).fetchone()
    if not row:raise _changed()
    v=Item(*row)
    if expected is not None and v!=expected:raise _changed()
    if not _current(store.db,store.current(v.issue),[v]):raise _changed()
    return v

def review(store,sid,include=True,*,expected=None):
    """An explicit action for this exact view, never inherited from the round."""
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        v=_lookup(store,sid,expected=expected)
        v.validate(catalog(store,store.current(v.issue)['project']))
        if v.png:v.picture()
        db.execute('UPDATE supports19 SET consent=?,reviewed_at=?,chosen=?,revision=revision+1 WHERE sid=?',
                   (v.digest(),now(),int(bool(include)),sid))

def include(store,sid,value,*,expected=None):
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        v=_lookup(store,sid,expected=expected)
        if value:
            if not v.approved():
                raise ValueError(tr('Review this item before including it.','请先单独复核这份材料。'))
            v.validate(catalog(store,store.current(v.issue)['project']))
        db.execute('UPDATE supports19 SET chosen=?,revision=revision+1 WHERE sid=?',(int(bool(value)),sid))

def move(store,sid,step,*,expected=None):
    if step not in (-1,1):raise _changed()
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        v=_lookup(store,sid,expected=expected)
        seq=items(store,v.issue)
        j=seq.index(v)
        if not 0<=j+step<len(seq):return
        seq.insert(j+step,seq.pop(j))
        db.executemany('UPDATE supports19 SET position=?,revision=revision+1 WHERE sid=?',
                       [(n,a.sid) for n,a in enumerate(seq,1)])

def retire(store,sid,value=True,*,expected=None):
    """Removal and undo both preserve the source but revoke prior consent."""
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        _lookup(store,sid,removed=not value,expected=expected)
        db.execute("""UPDATE supports19 SET removed=?,chosen=0,consent='',reviewed_at='',
                      revision=revision+1 WHERE sid=?""",(int(bool(value)),sid))

def _selected(db,i,d,names):
    rows=_current(db,d,_rows(db,i,selected=True))
    for item in rows:
        if not item.approved():
            raise ValueError(f'FL-{i:04} / E{item.anchor:02} · '+tr(
                'Supporting material changed. Review it again.','补充材料已变化，请重新复核。'))
        item.validate(names)
    return rows

def count(store,i,names):
    if not exists(store.db,'supports19'):return 0,0
    rows=_selected(store.db,i,store.current(i),names)
    return len(rows),sum(bool(v.png) for v in rows)

def collect(db,rows,names):
    """Called inside the same read transaction used for formal evidence."""
    if not exists(db,'supports19'):return {},()
    groups={}
    stamp=[]
    for i,d,_ in rows:
        selected=_selected(db,i,d,names)
        if selected:
            groups[i]=tuple(selected)
            stamp.append((i,tuple((v.sid,v.revision,v.consent) for v in selected)))
    return groups,tuple(sorted(stamp))

def verify(store,ids,names,stamp):
    if not stamp and not exists(store.db,'supports19'):return
    rows=((i,store.current(i),None) for i in ids)
    _,live=collect(store.db,rows,names)
    if live!=stamp:raise _changed()


def __getattr__(name):
    if name in ('Manager','Editor'):
        from support_ui19 import Manager,Editor
        return Manager if name=='Manager' else Editor
    raise AttributeError(name)
