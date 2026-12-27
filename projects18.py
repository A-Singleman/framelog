"""Optional per-owner local project notes, receipt history and review filters."""
from datetime import datetime
from html import escape
from PySide6.QtCore import Qt,QMargins
from PySide6.QtWidgets import (QDialog,QListWidget,QListWidgetItem,QWidget,QVBoxLayout,
    QHBoxLayout,QLineEdit,QPlainTextEdit,QFormLayout,QLabel,QStackedWidget,QScrollArea)
from workspace import confirmed,pending_reviews,review_key
from i18n import tr

KEYS=('client','order_ref','platform','version','environment','scope','notes','language')
def exists(db,table):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone())

def profile(db,owner):
    if owner and exists(db,'projects18'):
        row=db.execute('SELECT '+','.join(KEYS)+' FROM projects18 WHERE project=?',(owner,)).fetchone()
        if row:return dict(zip(KEYS,row))
    return {}

def put(store,owner,values,**kwargs):
    from clients19 import put as register
    return register(store,owner,values,**kwargs)

def receipt(db,record):
    # An export log is not authority to reuse an approval or copy a stale letter.
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS exports18(project TEXT,time TEXT,kind INTEGER,language TEXT,issues TEXT,digest TEXT)')
        db.execute('INSERT INTO exports18 VALUES(?,?,?,?,?,?)',(record.project,datetime.now().astimezone().isoformat(timespec='seconds'),
            record.kind,record.language,', '.join(f'FL-{i:04}' for i,_ in record.rows),record.digest.hex()))

def history(db,owner):
    if not exists(db,'exports18'):return []
    return db.execute('SELECT time,kind,language,issues,digest FROM exports18 WHERE project=? ORDER BY rowid DESC',(owner,)).fetchall()

def remember(w):
    if not getattr(w,'remember_position18',False):return
    db=w.store.db
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS position18(slot INTEGER PRIMARY KEY, issue INTEGER, owner TEXT)')
        db.execute('INSERT OR REPLACE INTO position18 VALUES(1,?,?)',(w.current,w.data['project'] if confirmed(w.data) else ''))

def resume(w):
    w.remember_position18=True
    if not exists(w.store.db,'position18'):return
    row=w.store.db.execute('SELECT issue,owner FROM position18 WHERE slot=1').fetchone()
    if row and row[0]!=w.current:
        w.show_case(row[0],expected_project=row[1])

def unchecked(d):
    return sum(not e.get('reviewed') or e.get('review_key',review_key(e))!=review_key(e)
               for e in d['evidence'] if not e.get('pending'))

def groups(records,owner):
    from publication import _client_view,_numbered
    from letter16 import category
    results=[[] for _ in range(8)]
    total=0
    for i,raw in records:
        if not owner or raw['project']!=owner or not confirmed(raw):continue
        d=_client_view(_numbered(raw))
        kind=category(d)
        keys=[0]
        if kind=='draft':keys.append(1)
        else:
            if d['decision'] in ('defect','rule_mismatch'):keys.append(2)
            if kind in ('initial','pending','insufficient','held'):keys.append(3)
            if kind=='verified':keys.append(4)
            if kind in ('regressed','failing'):keys.append(5)
            if kind=='question':keys.append(6)
        n=unchecked(d)
        if n:keys.append(7)
        total+=n
        for k in keys:results[k].append((i,d))
    return results,total

class Project(QDialog):
    def __init__(self,w):
        from panels import shell,action,options
        super().__init__(w)
        shell(self,'Project overview','项目概览',830,555)
        self.ui_language.hide()
        self.owner=w.data['project']
        self.context.setText(self.owner)
        self.full19=QLabel(self.owner)
        self.full19.setTextFormat(Qt.PlainText)
        self.full19.setWordWrap(True)
        self.full19.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.full19.setVisible(len(self.owner)>26)
        self.body.addWidget(self.full19)
        self.owner_id=w.current
        self.target=None
        self.pages=QStackedWidget()
        self.tabs=options([('Issues & checks','问题与复核'),('Project details','项目资料'),('Export history','交付记录')])
        switch=QHBoxLayout()
        switch.addWidget(self.tabs,1)
        self.clients_button=action('Clients and orders','客户与订单',lambda:self.tabs.setCurrentIndex(1))
        switch.addWidget(self.clients_button)
        self.body.addLayout(switch)
        self.body.addWidget(self.pages,1)
        self.tabs.currentIndexChanged.connect(self.pages.setCurrentIndex)
        root=QWidget()
        self.pages.addWidget(root)
        lay=QHBoxLayout(root)
        lay.setContentsMargins(0,0,0,0)
        self.stats=QListWidget()
        self.stats.setFixedWidth(226)
        self.items=QListWidget()
        self.items.setWordWrap(True)
        self.items.setSpacing(5)
        lay.addWidget(self.stats)
        lay.addWidget(self.items,1)
        self.rows,total=groups(w.store.list(),self.owner)
        for j,pair in enumerate([('All issues','全部问题'),('Drafts','草稿'),('Confirmed defects','初测确认缺陷'),
                ('Awaiting verification','待验证'),('Verified fixes','已验证修复'),('Still failing','仍然失败'),
                ('Needs clarification','待客户确认'),('Unchecked images','尚未复核图片')]):
            item=QListWidgetItem(tr(*pair)+'   '+str(total if j==7 else len(self.rows[j])))
            item.setSizeHint(item.sizeHint().expandedTo(self.stats.fontMetrics().size(0,item.text())).grownBy(QMargins(0,9,0,9)))
            self.stats.addItem(item)
        self.stats.currentRowChanged.connect(self.listing)
        self.items.itemDoubleClicked.connect(self.open_item)
        scroll=QScrollArea()
        scroll.setWidgetResizable(True)
        self.pages.addWidget(scroll)
        form=QWidget()
        scroll.setWidget(form)
        values=profile(w.store.db,self.owner)
        fields=QFormLayout(form)
        self.inputs={}
        for key,pair in zip(KEYS,[('Client','客户名称'),('Order ID','订单编号'),('Platform','平台'),('Build','版本'),
                       ('Environment','环境'),('Test scope','测试范围'),('Private notes','本地备注')]):
            if key=='notes':
                line=QPlainTextEdit()
                line.setPlainText(values.get(key,''))
            else:line=QLineEdit(values.get(key,''))
            fields.addRow(tr(*pair),line)
            self.inputs[key]=line
        self.lang=options([('English','英文'),('Simplified Chinese','简体中文')])
        self.lang.setCurrentIndex(int(values.get('language')=='zh'))
        fields.addRow(tr('Report language','交付语言'),self.lang)
        from customer_ui19 import install
        install(self,fields)
        self.journal=QListWidget()
        self.pages.addWidget(self.journal)
        records=history(w.store.db,self.owner)
        labels=('ZIP','PDF',tr('Brief','简报'),tr('Package','完整包'),'CSV')
        for stamp,k,lang,issues,digest in records:
            self.journal.addItem(stamp+'   ·   '+labels[k]+'   ·   '+lang.upper()+'\n'+issues+'\nSHA-256   '+digest)
        self.journal.setWordWrap(True)
        self.latest=tr('Last export   ','最近导出   ')+records[0][0] if records else tr('No exports logged yet','暂无交付记录')
        self.tip=QLabel()
        self.tip.setWordWrap(True)
        self.body.addWidget(self.tip)
        buttons=QHBoxLayout()
        self.body.addLayout(buttons)
        buttons.addStretch()
        buttons.addWidget(action('Close','关闭',self.reject))
        self.go=action('Open issue','打开问题',self.open_item,True)
        self.keep=action('Save details','保存资料',self.save,True)
        buttons.addWidget(self.go)
        buttons.addWidget(self.keep)
        self.tabs.currentIndexChanged.connect(self.change)
        self.original=self.values()
        self.change(0)
        self.stats.setCurrentRow(0)

    def change(self,index):
        self.go.setVisible(index==0)
        self.keep.setVisible(index==1)
        self.tip.setText(tr('Only scope and language are suggested on export. Other fields stay local. Save edits before closing.',
                        '仅范围和语言带入交付设置，其他资料保存在本机。请保存后再关闭。') if index==1 else self.latest)

    def listing(self,index):
        self.items.clear()
        for i,d in self.rows[index]:
            from panels import translated
            latest=d['_outcome'].target
            build=d['version']+('  →  '+latest['version'] if latest else '')
            item=QListWidgetItem(f'FL-{i:04}    ·    '+build+'    ·    '+translated(d['status'])+'\n'+d['title'])
            item.setToolTip(escape(item.text()))
            item.setData(Qt.UserRole,i)
            self.items.addItem(item)
            if i==self.owner_id:self.items.setCurrentItem(item)
        if self.items.currentRow()<0:self.items.setCurrentRow(0)
        self.go.setEnabled(bool(self.items.count()))

    def open_item(self,*_):
        if self.items.currentItem() and self.may_leave():
            self.target=self.items.currentItem().data(Qt.UserRole)
            self.accept()

    def values(self):
        values={k:v.toPlainText() if k=='notes' else v.text() for k,v in self.inputs.items()}
        values['language']='zh' if self.lang.currentIndex() else 'en'
        values['_id']=self.picker.currentData()
        return values

    def may_leave(self):
        return self.original==self.values() or self.parent().confirm(tr('Discard unsaved project details?','放弃未保存的项目资料？'))

    def reject(self):
        if self.may_leave():super().reject()

    def save(self):
        values=self.values()
        try:
            from customer_ui19 import populate
            uid=values['_id']
            put(self.parent().store,self.owner,values,client_id='' if uid=='-' else uid,expected=self.token19)
            populate(self)
            values=self.values()
            if any(self.original[k]!=values[k] for k in ('_id','client','order_ref')):
                from flow19 import forget
                forget(self.parent(),self.owner)
        except Exception as err:
            from panels import warning
            return warning(self,err)
        self.original=values
        self.tip.setText(tr('Project details saved locally.','项目资料已在本机保存。'))

def overview(w):
    from panels import warning
    if w.assessment or not w.persist() or not w.owner_ready():return
    try:
        dlg=Project(w)
        if dlg.exec() and dlg.target:
            w.show_case(dlg.target,expected_project=dlg.owner)
            w.clear_filters()
        dlg.deleteLater()
    except Exception as err:warning(w,err)
