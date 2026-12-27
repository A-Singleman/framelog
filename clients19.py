"""Explicit workspace clients. An equal display name is never an account key."""
from uuid import uuid4
from i18n import tr
from projects18 import exists,profile,KEYS
from identity12 import key,load_aliases,terms

def binding(db,owner):
    if exists(db,'link19'):
        row=db.execute('SELECT client,revision FROM link19 WHERE project=?',(owner,)).fetchone()
        if row:return row
    return '',0

def ident(db,owner):
    return binding(db,owner)[0]

def stamp(db,owner):
    # Independent of receipts. An A -> B -> A sequence also invalidates a preview.
    return binding(db,owner),tuple(profile(db,owner).items())

def directory(db):
    if not exists(db,'clients19'):return {}
    return dict(db.execute('SELECT id,name FROM clients19 ORDER BY name COLLATE NOCASE,id'))

def linked(db,uid):
    if not uid or not exists(db,'link19'):return []
    return [row[0] for row in db.execute('SELECT project FROM link19 WHERE client=? ORDER BY project',(uid,))]

def _schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS clients19(id TEXT PRIMARY KEY,name TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS link19(project TEXT PRIMARY KEY,client TEXT NOT NULL,revision INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS previous19(project TEXT, label TEXT, PRIMARY KEY(project,label))')
    db.execute('CREATE TABLE IF NOT EXISTS projects18(project TEXT PRIMARY KEY,'+
               ','.join(k+' TEXT NOT NULL' for k in KEYS)+')')

def profiles(db):
    if not exists(db,'projects18'):return {}
    return {row[0]:dict(zip(KEYS,row[1:])) for row in db.execute('SELECT project,'+','.join(KEYS)+' FROM projects18')}

def _project_names(records):
    return {p for d in records for p in (d.get('project',''),d.get('owner_project','')) if p}

def _audience(store,project,projects,clients,published,profiles_,aliases):
    # Project/alias/receipt namespaces always take precedence over display names.
    protected=set(projects)|set(profiles_)
    private=set()
    for peer,d in profiles_.items():
        if peer!=project:
            for k in ('order_ref','notes'):
                value=d[k].strip()
                if value and (k=='order_ref' or len(value)>=6):private.add(value)
    other_clients={name for name in clients if name and name not in published}
    names=terms(project,protected|other_clients,aliases)
    from identity12 import matcher,norm
    names.client_words={key(v).split()[0] for v in other_clients if key(v)}
    names.permitted_label=key(next(iter(published),'')) if len(published)==1 else ''
    names.private=tuple(sorted({key(n) for n in private if key(n)}))
    names.policy+=(names.private,tuple(sorted(names.client_words)),names.permitted_label,)
    return names

def audience(store,project,records):
    db=store.db
    pp=profiles(db)
    current=pp.get(project,{}).get('client','')
    published={current} if current else set()
    clients=set(directory(db).values())|{d['client'] for d in pp.values()}
    if exists(db,'previous19'):
        clients.update(x[0] for x in db.execute('SELECT label FROM previous19 WHERE project<>?',(project,)))
    names=_audience(store,project,_project_names(records),clients,published,pp,load_aliases(store))
    names.recipient=current
    names.link_stamp=stamp(db,project)
    return names

def _validate(store,owner,values,projects,pp):
    from privacy11 import _check
    # The only new public label is a deliberately entered client display value.
    # Never remove it from project names, aliases, order references or private text.
    label=values['client']
    if label and (not key(label) or len(label)>120 or any(ord(c)<32 for c in label)):
        raise ValueError(tr('Use a single client name up to 120 characters.','客户名称请使用不超过 120 字的单行文字。'))
    from workspace import confirmed
    if not owner or not any(d['project']==owner and confirmed(d) for _,d in store.list()):
        raise ValueError(tr('Project changed. Reopen the overview.','项目已变化，请重新打开概览。'))
    labels=set(directory(store.db).values())|{d['client'] for d in pp.values()}
    if exists(store.db,'previous19'):
        labels.update(row[0] for row in store.db.execute('SELECT label FROM previous19 WHERE project<>?',(owner,)))
    names=_audience(store,owner,projects,labels,{label},pp,load_aliases(store))
    for k in ('client','scope','order_ref'):
        _check(values[k],names,tr('Project details / ','项目资料 / ')+k,'identity' if k=='client' else 'field')

def put(store,owner,values,*,client_id=None,expected=None):
    """Absent client_id keeps this project's explicit choice, or creates a separate client."""
    db=store.db
    fields={k:values.get(k,'en' if k=='language' else '').strip() for k in KEYS}
    if fields['language'] not in ('en','zh'):raise ValueError('Language')
    with db:
        db.execute('BEGIN IMMEDIATE')
        if expected is not None and expected!=stamp(db,owner):raise ValueError(changed())
        _schema(db)
        clients=directory(db)
        old=profile(db,owner)
        was,rev=binding(db,owner)
        label=fields['client']
        if client_id is None:
            client_id=was if was and label==old.get('client') else ''
        if client_id:
            if client_id not in clients or clients[client_id]!=label:raise ValueError(changed())
        _validate(store,owner,fields,_project_names(d for _,d in store.list()),profiles(db))
        if label and not client_id:
            client_id=uuid4().hex
            db.execute('INSERT INTO clients19 VALUES(?,?)',(client_id,label))
        if old.get('client') and old['client']!=label:
            db.execute('INSERT OR IGNORE INTO previous19 VALUES(?,?)',(owner,old['client']))
        if was!=client_id or old.get('client','')!=label or old.get('order_ref','')!=fields['order_ref']:
            db.execute('INSERT OR REPLACE INTO link19 VALUES (?,?,?)',(owner,client_id,rev+1))
        db.execute('INSERT OR REPLACE INTO projects18 VALUES(?,?,?,?,?,?,?,?,?)',(owner,*(fields[k] for k in KEYS)))
        return client_id

def rename(store,uid,old,new):
    """Rename exactly one local identity, atomically across its linked projects."""
    new=new.strip()
    if not new:raise ValueError(tr('Enter a client name.','请输入客户名称。'))
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        if not uid or directory(db).get(uid)!=old:raise ValueError(changed())
        pp=profiles(db)
        projects=_project_names(d for _,d in store.list())
        owners=linked(db,uid)
        if not owners:raise ValueError(changed())
        for owner in owners:
            _validate(store,owner,dict(pp[owner],client=new),projects,pp)
        db.execute('UPDATE clients19 SET name=? WHERE id=?',(new,uid))
        db.executemany('INSERT OR IGNORE INTO previous19 VALUES(?,?)',[(owner,old) for owner in owners])
        db.execute('UPDATE projects18 SET client=? WHERE project IN (SELECT project FROM link19 WHERE client=?)',(new,uid))
        db.execute('UPDATE link19 SET revision=revision+1 WHERE client=?',(uid,))

def changed():
    return tr('Client, order or project details changed. Reopen the project and generate a new preview.',
              '客户、订单或项目资料有变化。请重新打开项目并生成新预览。')

def remember_recipient(db,owner,display):
    """Preserve only this project's previously issued recipient, never infer a client link."""
    if not display or profile(db,owner).get('client'):return
    db.execute('CREATE TABLE IF NOT EXISTS issued19(project TEXT PRIMARY KEY,name TEXT NOT NULL)')
    db.execute('INSERT OR REPLACE INTO issued19 VALUES(?,?)',(owner,display))

def for_delivery(store,owner,presentation):
    from identity12 import catalog
    names=catalog(store,owner)
    display=presentation.client if presentation else ''
    if not display:return names
    db=store.db
    if not names.recipient and not binding(db,owner)[1] and exists(db,'issued19') and db.execute(
        'SELECT 1 FROM issued19 WHERE project=? AND name=?',(owner,display)).fetchone():
        # Previous explicit recipient on this exact project. Only the recipient
        # field and its rendered repetitions may use that label.
        pp=profiles(db)
        names.rendered19=_audience(store,owner,_project_names(d for _,d in store.list()),
            set(directory(db).values())|{v['client'] for v in pp.values()}|({x[0] for x in db.execute('SELECT label FROM previous19')} if exists(db,'previous19') else set()),{display},pp,load_aliases(store))
        names.previous19=display
        names.policy+=(display,)
    return names
