"""Versioned local workspace. Attachments are immutable and never exported by file path."""
import copy
import hashlib
import json
import sqlite3
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from outcomes import resolve, check_scope, decision
from provenance import code, init_sources, transition, validate_ids, upgrade_rc2
from engine import QImage, image_bytes, new_case, sample, MAX_PIXELS, STATUS


def now():
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def evidence(kind='initial', **values):
    result = dict(uid=uuid4().hex, kind=kind, time=now(), source='Import', version='',
                  environment='', note='', marks=[], reviewed=False, baseline=0,
                  result='', conclusion='', reviewer='', steps='', basis='', expected='', conditions='')
    result.update(values)
    return result


def quantity_check(before, after, requested, observed_metric, rule):
    def unknown(why):
        return dict(conclusion='needs_context', expected_after=None, reason=why)
    if observed_metric != 'sku_pieces':
        return unknown('请核对同一商品的件数，购物车总角标不能作为单品数量。')
    if not isinstance(rule, dict) or not isinstance(rule.get('ref'), str) or not rule['ref'].strip():
        return unknown('缺少规则来源，请核对件数和销售单位。')
    if rule.get('applicable') is not True:
        return unknown('请确认版本适用，排除活动、起订或其他规则冲突。')
    factor = rule.get('pieces_per_unit')
    for v, minimum, name in ((before, 0, '初值'), (after, 0, '实际件数'), (requested, 1, '操作量'),
                             (factor, 1, '每单位件数')):
        if type(v) is not int or v < minimum:
            return unknown('请核对' + name + '及计量单位。')
    expected = before + requested * factor
    return dict(expected_after=expected, conclusion='matches' if expected == after else 'rule_mismatch',
                reason=f'{before} + {requested} × {factor} = {expected}，实际 {after}。')


FACTS = ('project','version','environment','steps','basis_type','basis','conditions',
         'expected','actual','quantity','decision','layout')
ROUND = ('uid','kind','time','captured_at','source','version','environment','result',
         'conclusion','reviewer','steps','basis','expected','conditions','baseline','layout')


def subset(d, keys):
    return {k:d.get(k) for k in keys}


def fact_digest(d,entry):
    # Bind this round to the facts it tested. Marks and review stamps are independent.
    data=[subset(d,FACTS),subset(d['evidence'][0],('uid','time','source','version','environment')),
          subset(entry,ROUND)]
    # New layout declarations belong to one signed scenario revision. A
    # later edit back to identical wording cannot revive revoked coverage.
    if d.get('layout') or entry.get('layout'):
        data[0]['layout_revision']=d.get('scenario_revision',0)
    for obj in (data[0],data[2]):
        if not obj['layout']:obj.pop('layout')
    # Preserve the exact RC2–5 digest for earlier signed entries.
    extra={k:entry[k] for k in ('intent','orientation','imported_at','declared_order','batch_uid') if k in entry}
    if 'intent' in entry and 'capture_step' in entry:extra['capture_step']=entry['capture_step']
    if extra:data.append(extra)
    return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def rounds_of(d):
    return [e for e in d['evidence'] if e['kind']=='retest']


def invalidate(d):
    if rounds_of(d):
        d['verification_invalid']=True
        if d['status']=='Verified':d['status']='Pending'


def has_content(d):
    return any(d.get(k) for k in ('evidence','archived','history','version','environment','title','steps','basis',
                                  'actual','expected','note','conditions','reason','quantity','reviewer',
                                  'impact','action','workaround'))


def check_owner(d):
    if d.get('owner_project') and d['project']!=d['owner_project']:
        raise ValueError('项目归属已锁定。请通过“迁移”明确确认目标项目。')


def confirmed(d):
    """A project name, including an old read-only name, is not a routing decision."""
    receipt=d.get('receipt')
    return (not d.get('project_draft') and not d.get('legacy_hold')
            and bool(d.get('project','').strip())
            and d.get('owner_project')==d['project']
            and isinstance(receipt,dict) and receipt.get('project')==d['project']
            and receipt.get('method') in ('explicit','same_project','transfer','import')
            and bool(receipt.get('time')))


def approve_owner(d, method):
    check_owner(d)
    if not d['project'].strip():raise ValueError('请先确认项目归属，再生成报告')
    d.update(owner_project=d['project'],receipt=dict(project=d['project'],method=method,time=now()))
    d.pop('project_draft',None)
    d.pop('legacy_hold',None)


def hold_legacy(d):
    # Do not backfill consent from a name. Keep existing ownership locks.
    d.pop('receipt',None)
    if d['project'].strip():
        d['project_draft']=True
        d['legacy_hold']=True


def require_owner(d):
    check_owner(d)
    # Standalone records authored by the report library have no persistent
    # identity. Every row coming from a workspace must have a valid receipt.
    if d.get('project_draft') or d.get('legacy_hold') or ('revision' in d and not confirmed(d)):
        raise ValueError('请先确认项目归属，再生成报告')


def hydrate(d):
    # Never infer that an older unbound fixed round tested today's steps.
    if 'revision' not in d:
        check_owner(d)
        if rounds_of(d):
            d['legacy_status_v2']=d['status']
            invalidate(d)
            d['internal_hint']='旧版复测未绑定初测事实，需重新确认。'
    return d


def can_verify(d):
    return bool(rounds_of(d)) and decision(d).status=='Verified'


def delivery_view(d, images):
    require_owner(d)
    validate_state(d)
    if len(d['evidence'])!=len(images):raise ValueError('证据与图片数量不匹配')
    pairs=[(e,im) for e,im in zip(d['evidence'],images) if not e.get('pending')]
    return dict(d,evidence=[e for e,_ in pairs]),[im for _,im in pairs]


def validate_state(d):
    from android_meta import validate_mobile
    from outcomes import validate_scope
    validate_mobile(d)
    if (d.get('layout','') not in ('','compact','wide','both','unknown') or
            any(e.get('layout','') not in ('','compact','wide','unknown') for e in rounds_of(d))):
        from i18n import tr
        raise ValueError(tr('Invalid layout.','布局无效。'))
    validate_scope(d)
    validate_ids(d)
    check_owner(d)
    if d['decision'] not in ('needs_context','matches','rule_mismatch','defect','not_defect'):
        raise ValueError('未知判断')
    q=d.get('quantity')
    if q and d['decision']!='needs_context':
        result=quantity_check(q.get('before'),q.get('after'),q.get('requested'),q.get('observed_metric'),
                              dict(ref=d['basis'],applicable=q.get('applicable'),pieces_per_unit=q.get('pieces_per_unit')))
        if result['conclusion']=='needs_context' or (d['decision'] in ('matches','rule_mismatch')
                and d['decision']!=result['conclusion']):
            raise ValueError('判断与数量输入不一致，请核对规则')
    for j,e in enumerate(d['evidence']):
        if e.get('pending') and e['kind']!='capture':
            raise ValueError('只有补充取证可标为候选')
        if e.get('baseline')!=0 or (j==0 and e['kind']!='initial') or (j and e['kind'] not in ('retest','capture','control')):
            raise ValueError('证据类型或初测引用错误')
    if d['status'] not in STATUS:
        raise ValueError('处理状态无效')
    if d['decision'] in ('defect', 'not_defect') and not all(d.get(k, '').strip() for k in ('reviewer','decided_at')):
        raise ValueError('请由测试者署名确认判断')
    if d['decision'] != 'needs_context' and (d['basis_type'] not in ('requirement','interface','customer')
            or not all(d.get(k,'').strip() for k in ('basis','expected','actual'))):
        raise ValueError('请先补充适用的预期依据、预期和实际结果')
    rounds = [e for e in d['evidence'] if e['kind']=='retest']
    for e in rounds:
        if not all(e.get(k,'').strip() for k in ('version','time','reviewer','environment','result','steps')):
            raise ValueError('请填写复测版本、环境、步骤、实际结果及判定人')
        if e['version'].strip().casefold() == d['version'].strip().casefold() or not d['version'].strip():
            raise ValueError('复测需要区别于初测的新版本')
        if e['conclusion'] not in ('fixed','persists','cannot_reproduce','uncertain'):
            raise ValueError('请明确复测结论')
        if e['conclusion']=='fixed' and not (e['basis'].strip() and e['expected'].strip()):
            raise ValueError('确认修复需要复测依据及预期')
    if d['status']=='Verified' and not can_verify(d):
        from i18n import tr
        raise ValueError(tr('Review unresolved tests and the target before verifying.',
                            '请核对未解决的复测与目标版本后再标为已验证。'))


def review_required(d):
    # Keep the obligation after undo, clearing the final mask or retiring
    # another image. Local candidates cannot change an unrelated export.
    return bool(d.get('review_required') or d.get('transfers') or any(
        e.get('had_mask') or e.get('review_key') or any(m[0]=='mask' for m in e['marks'])
        for e in d['evidence'] if not e.get('pending')))


def review_key(entry):
    # The original image is immutable for each UID. Bind consent to this
    # image's exact overlay, even when a caller edits a detached record.
    payload=json.dumps([entry['uid'],entry['marks']],separators=(',',':'))
    return hashlib.sha256(payload.encode()).hexdigest()


def pending_reviews(d):
    if not review_required(d):
        return []
    return [(e.get('uid'),code(e,i)) for i,e in enumerate(d['evidence'])
            if not e.get('pending') and (e.get('reviewed') is not True or
               ('review_key' in e and e['review_key']!=review_key(e)))]


def invalidate_reviews(d, *, require=False):
    if require and d['evidence']:
        d['review_required']=True
    for e in d['evidence']:
        e['reviewed']=False
        e.pop('reviewed_at',None)
        e.pop('review_key',None)


def validate_delivery(d, images):
    d,images=delivery_view(d,images)
    missing = [v for k,v in [('project','项目'), ('title','标题'), ('environment','环境'),
                            ('steps','复现步骤'), ('actual','实际结果')] if not d[k].strip()]
    records = d['evidence']
    if not images or not records or records[0]['kind']!='initial':
        missing.append('初测截图')
    if missing:
        raise ValueError('请补充' + '、'.join(missing))
    if len(images)!=len(records) or any(im.isNull() for im in images):
        raise ValueError('证据与图片数量不匹配')
    pending = [name for _,name in pending_reviews(d)]
    if pending:
        raise ValueError('请逐图预览并确认遮挡。待复核图 ' + '、'.join(pending))


def legacy(d, ims, stamp):
    if not isinstance(d,dict) or not {'project','title','environment','steps','expected','actual','note','status','severity','marks','threshold'}<=d.keys():
        raise ValueError('旧版记录缺少字段，未升级')
    info = {**new_case(), **d, 'status':'Recorded', 'legacy_status':d.get('status','Open')}
    info.update(evidence=[], decision='needs_context', reason='旧版记录，请补充预期依据并复核截图。')
    marks = info.pop('marks', [])
    for j,im in enumerate(ims):
        if im.isNull():
            continue
        if j and not info['evidence']:
            raise ValueError('旧库存在无初测的对照图，已停止升级')
        info['evidence'].append(evidence('control' if j else 'initial', time=stamp,
            environment=d['environment'], source='Legacy import', marks=copy.deepcopy(
                [m for m in marks if not j or m[0]=='mask'])))
    info['review_required']=any(mark[0]=='mask' for mark in marks)
    return info, [im for im in ims if not im.isNull()]


def checksum(path):
    h = hashlib.sha256()
    with path.open('rb') as reader:
        for block in iter(lambda: reader.read(1048576), b''):
            h.update(block)
    return h.hexdigest()


def decode(blob):
    im = QImage.fromData(blob)
    if im.isNull() or im.width()*im.height()>MAX_PIXELS or max(im.width(),im.height())>16000:
        raise ValueError('图片损坏或超限，未覆盖工作区')
    return im


class Store:
    def __init__(self, path, demo=False):
        self.path = Path(path)
        self.backup = None
        existed = self.path.exists()
        self.db = sqlite3.connect(str(path), timeout=.35)
        try:
            self.db.execute('PRAGMA foreign_keys=ON')
            self.db.execute('PRAGMA secure_delete=ON')
            version, = self.db.execute('PRAGMA user_version').fetchone()
            if version in (1,2) and not self.db.execute('SELECT 1 FROM issues LIMIT 1').fetchone():
                raise ValueError('旧库没有记录，未执行升级，请检查备份')
            if version == 1:
                self.migrate()
            elif version == 0 and not existed:
                with self.db:
                    self.db.execute('BEGIN IMMEDIATE')
                    self.db.execute('CREATE TABLE issues(id INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL, a BLOB, b BLOB, updated TEXT NOT NULL)')
                    self.schema()
                    self._insert(*legacy(*sample(), now()) if demo else (new_case(), []))
                    self.activate()
            elif version in (2,3,4):
                if version==4 and self.db.execute('PRAGMA application_id').fetchone()!=(1179403059,):
                    raise ValueError('未知、空白或不兼容的工作区，原文件已保留。请另选目录。')
                with self.db:
                    self.db.execute('BEGIN IMMEDIATE')
                    self.snapshot(version)
                    if self.db.execute('PRAGMA foreign_key_check').fetchone():
                        raise ValueError('旧库存在未关联的图片，未执行升级')
                    for png, in self.db.execute('SELECT png FROM pictures'):
                        decode(png)
                    for i,body in self.db.execute('SELECT id,body FROM issues').fetchall():
                        d=hydrate(json.loads(body))
                        self._check_refs(i,d)
                        if version==3:upgrade_rc2(d)
                        d.setdefault('revision',1)
                        hold_legacy(d)
                        validate_state(d)
                        self.db.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(d,ensure_ascii=False),i))
                    self.activate()
            elif version!=5 or self.db.execute('PRAGMA application_id').fetchone()!=(1179403059,):
                raise ValueError('未知、空白或不兼容的工作区，原文件已保留。请另选目录。')
            else:
                self.reconcile_legacy()
            if not self.db.execute('SELECT 1 FROM issues LIMIT 1').fetchone():
                raise ValueError('工作区没有记录，请检查备份')
        except Exception:
            self.db.close()
            raise

    def reconcile_legacy(self):
        # Update only incorrect cached conclusions, never the signed rounds.
        # An unchanged v5 database remains byte-compatible and read-only here.
        from chronology10 import problem
        from closure9 import lost_hold,project
        from layout11 import layout_of
        def layout_issue(d):return layout_of(d) or any(layout_of(e) for e in rounds_of(d))
        def time_issue(d):return any(problem(e) for e in rounds_of(d))
        def corrections():
            for i,body in self.db.execute("SELECT id,body FROM issues WHERE body LIKE '%retest%'"):
                d=json.loads(body)
                if not rounds_of(d):continue
                correction=lost_hold(d) if time_issue(d) or layout_issue(d) else None
                result=resolve(d)
                if correction:
                    d['closure_history'].append(dict(correction,time=now()))
                    result=project(decision(d),correction)
                changed=(result.status!=d.get('status') and (result.conflict or d.get('status')=='Verified'
                         or (result.gap=='history' and result.target is None)))
                stale='target_uid' in d and d['target_uid']!=(result.target or {}).get('uid')
                if changed or stale or correction:
                    yield i,d,result
        if next(corrections(),None) is None:return
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            fixes=list(corrections())
            if not fixes:return
            new=any(('target_uid' in d or result.status=='Pending') for i,d,result in fixes)
            targets=any(result.uncovered for _,_,result in fixes)
            self.snapshot(5,rc7=new,rc8=targets,rc10=any(time_issue(d) for _,d,_ in fixes),
                          rc11=any(layout_issue(d) for _,d,_ in fixes))
            for i,d,result in fixes:
                self._check_refs(i,d)
                if layout_issue(d):
                    d['legacy_status_rc10']=d['status']
                    d['legacy_target_rc10']=d.get('target_uid')
                elif time_issue(d):
                    d['legacy_status_rc9']=d['status']
                    d['legacy_target_rc9']=d.get('target_uid')
                elif result.uncovered:
                    d['legacy_status_rc7']=d['status']
                    d['legacy_target_rc7']=d.get('target_uid')
                elif new:
                    d['legacy_status_rc6']=d['status']
                    d['legacy_target_rc6']=d.get('target_uid')
                else:d['legacy_status_rc5']=d['status']
                d.update(status=result.status,
                         revision=d.get('revision',0)+1,
                         target_uid=result.target.get('uid') if result.target else None)
                self.db.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(d,ensure_ascii=False),i))

    def schema(self):
        self.db.execute('CREATE TABLE pictures(owner INTEGER REFERENCES issues(id) ON DELETE CASCADE, uid TEXT, png BLOB NOT NULL, PRIMARY KEY(owner,uid))')

    def activate(self):
        if self.db.execute('PRAGMA user_version').fetchone()==(5,):return
        self.db.execute('PRAGMA application_id=1179403059')
        self.db.execute('PRAGMA user_version=5')

    def snapshot(self, version, *, rc7=False,rc8=False,rc10=False,rc11=False):
        prefix='before-v02-' if version==1 else 'before-bindings-' if version==2 else 'before-rc3-' if version==3 else 'before-rc4-' if version==4 else 'before-rc8-' if rc8 else 'before-rc7-' if rc7 else 'before-rc6-'
        if rc10:prefix='before-rc10-'
        if rc11:prefix='before-rc11-'
        path=self.path.with_name(prefix+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
        source = sqlite3.connect(str(self.path))
        dest = sqlite3.connect(str(path))
        try:
            source.backup(dest)
            if dest.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or dest.execute('PRAGMA user_version').fetchone()!=(version,):
                raise OSError('升级前备份无法验证')
        finally:
            dest.close()
            source.close()
        digest = checksum(path)
        path.with_suffix('.sha256').write_text(digest+'  '+path.name, encoding='utf8')
        if checksum(path)!=digest:
            raise OSError('备份校验不一致')
        self.backup = path

    def migrate(self):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.snapshot(1)
            self.schema()
            for i,body,a,b,stamp in self.db.execute('SELECT id,body,a,b,updated FROM issues'):
                d, ims = legacy(json.loads(body), [decode(x) if x is not None else QImage() for x in (a,b)], stamp)
                hold_legacy(d)
                d['revision']=1
                self._pictures(i,d,ims)
                self.db.execute('UPDATE issues SET body=?,a=NULL,b=NULL WHERE id=?',(json.dumps(d,ensure_ascii=False),i))

            self.activate()

    def _pictures(self, i, d, ims):
        if len(ims)!=len(d['evidence']):
            raise ValueError('证据索引不匹配')
        known = {u for u, in self.db.execute('SELECT uid FROM pictures WHERE owner=?',(i,))}
        for entry, im in zip(d['evidence'], ims):
            if entry.get('orientation'):
                shape='portrait' if im.width()<im.height() else 'landscape' if im.width()>im.height() else 'square'
                if entry['orientation']!=shape:
                    from i18n import tr
                    raise ValueError(tr('The image orientation changed.','截图方向不符。'))
            if entry.get('android'):
                from android_meta import validate_attachment
                validate_attachment(i,entry,im)
            if im.isNull():
                raise ValueError('无法保存空白截图')
            if entry['uid'] not in known:
                self.db.execute('INSERT INTO pictures VALUES(?,?,?)',(i,entry['uid'],image_bytes(im)))
            elif self.photo(i,entry)!=im:
                raise ValueError('原图不可覆盖，请归档后使用新证据编号')

    def _check_refs(self,i,d):
        ids=[e['uid'] for e in d['evidence']+d.get('archived',[])]
        known={u for u, in self.db.execute('SELECT uid FROM pictures WHERE owner=?',(i,))}
        if len(ids)!=len(set(ids)) or set(ids)!=known:
            raise ValueError('证据关联不完整，修改未保存')

    def _insert(self, d, ims):
        check_owner(d)
        if 'revision' in d and d.get('project_draft') and not confirmed(d):
            # This recovery snapshot can predate a mask saved by another
            # editor. The recipient and every image must be checked anew.
            invalidate_reviews(d,require=True)
        if 'revision' not in d and d.get('project','').strip() and not d.get('project_draft') and not d.get('legacy_hold'):
            if not confirmed(d):approve_owner(d,'import')
        elif not confirmed(d) and d.get('project','').strip():
            d['project_draft']=True
        if has_content(d) or d.get('project'):
            self.activate()
            if 'revision' not in d:init_sources(d)
            else:
                from provenance import assign
                assign(d)
        for entry in rounds_of(d):
            if 'facts' not in entry and 'revision' not in d:
                if (d.get('status')=='Verified' and not entry.get('android') and not entry.get('intent')
                        and not entry.get('captured_at') and not entry.get('imported_at')):
                    entry['declared_order']=True
                entry['facts']=fact_digest(d,entry)
        d['revision']=1
        if review_required(d):
            d['review_required']=True
            for entry in d['evidence']:
                if entry.get('reviewed') and not entry.get('pending'):
                    key=review_key(entry)
                    if not confirmed(d) or entry.get('review_key',key)!=key:
                        # A recovered, unassigned copy has no confirmed recipient.
                        entry['reviewed']=False
                        entry.pop('reviewed_at',None)
                        entry.pop('review_key',None)
                    else:
                        entry['review_key']=key
        validate_state(d)
        i = self.db.execute('INSERT INTO issues(body,updated) VALUES(?,?)',
                            (json.dumps(d,ensure_ascii=False),now())).lastrowid
        if not confirmed(d) and d.get('project_draft') and any(e.get('android') for e in d['evidence']):
            # Save-as after a write conflict. Keep the source owner locked until a new explicit review.
            for e in d['evidence']:
                if e.get('android'):
                    src=self.current(e['android']['issue'])
                    if not confirmed(src) or src['project']!=d['project'] or not any(
                        orig['uid']==e['uid'] and orig.get('android')==e['android']
                        for orig in src['evidence']+src.get('archived',[])):
                        raise ValueError('项目归属已锁定')
                    e['android']['issue']=i
            d['owner_project']=d['project']
            d['legacy_hold']=True
            self.db.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(d,ensure_ascii=False),i))
        self._pictures(i,d,ims)
        self._check_refs(i,d)
        return i

    def insert(self, d, ims):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.activate()
            return self._insert(d,ims)

    def list(self):
        return [(i,hydrate(json.loads(body))) for i,body in self.db.execute('SELECT id,body FROM issues ORDER BY id DESC')]

    def photo(self,i,entry):
        row = self.db.execute('SELECT png FROM pictures WHERE owner=? AND uid=?',(i,entry['uid'])).fetchone()
        if not row:
            raise ValueError('找不到原始证据，未覆盖记录')
        im=decode(row[0])
        if entry.get('android'):
            from android_meta import validate_attachment
            validate_attachment(i,entry,im)
        return im

    def load(self,i):
        row = self.db.execute('SELECT body FROM issues WHERE id=?',(i,)).fetchone()
        if row is None:
            raise KeyError('记录不存在')
        d=hydrate(json.loads(row[0]))
        return d,[self.photo(i,e) for e in d['evidence']]

    def current(self,i):
        row=self.db.execute('SELECT body FROM issues WHERE id=?',(i,)).fetchone()
        if not row:raise ValueError('记录已不存在，请另存草稿')
        return hydrate(json.loads(row[0]))

    def start_review(self,project,rows):
        """Persist the obligation for every queued image before showing the first.
        No approvals are created. Reject stale rows as a unit on lock or change.
        """
        staged={}
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            self.activate()
            for i,snapshot in rows.items():
                d=self.current(i)
                if not confirmed(d) or d.get('sample') or d['project']!=project or d!=snapshot:
                    raise ValueError(f'FL-{i:04} 归属或内容已更新，请重新选择并核对')
                if not any(not e.get('pending') for e in d['evidence']):continue
                changed=not d.get('review_required')
                for e in d['evidence']:
                    if e.get('pending'):continue
                    if e.get('reviewed') and e.get('review_key')!=review_key(e):
                        changed=True
                        e['reviewed']=False
                        e.pop('reviewed_at',None)
                        e.pop('review_key',None)
                if not changed:continue
                d.update(review_required=True,revision=d['revision']+1)
                self.db.execute('UPDATE issues SET body=? WHERE id=?',(json.dumps(d,ensure_ascii=False),i))
                staged[i]=d
        return staged

    def save(self,i,model,ims=None,*,approve=False):
        # Staged provenance, review flags and owner locks must roll back with SQL.
        # Preserve the live mark lists referenced by the canvas undo stack.
        d=copy.deepcopy(model)
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            old=self.current(i)
            if old.get('revision',0)!=d.get('revision',0) and (has_content(old) or d.get('revision')):
                raise ValueError('记录已更新。请重新打开，或将编辑另存副本')
            if old.get('owner_project') and d['project']!=old['project']:
                raise ValueError('已有证据或内容，请通过“迁移”更改项目')
            if confirmed(old):
                if not confirmed(d) or d.get('receipt')!=old.get('receipt'):
                    raise ValueError('项目归属已锁定')
            elif approve and d['project'].strip():
                approve_owner(d,'explicit')
            elif 'revision' not in model and not has_content(old) and not old.get('project') and d['project'].strip() and not d.get('project_draft'):
                # First import by a caller with a new, non-workspace record.
                approve_owner(d,'import')
            else:
                if d.get('owner_project')!=old.get('owner_project') or d.get('receipt')!=old.get('receipt'):
                    raise ValueError('项目归属已锁定')
                d.pop('receipt',None)
                if old.get('legacy_hold'):d['legacy_hold']=True
                d['project_draft']=bool(d['project'].strip())
            self.activate()
            if old.get('owner_project') and d.get('owner_project')!=old['owner_project']:
                raise ValueError('项目归属已锁定')
            if old.get('reviewer') and (subset(old,FACTS+('reason',))!=subset(d,FACTS+('reason',))
                                         or d.get('reviewer')!=old['reviewer']):
                signed=subset(old,FACTS+('reason','reviewer','decided_at'))
                if signed not in d['history'] or (d['reviewer'] and d['decided_at']==old['decided_at']):
                    raise ValueError('初测判断已改变，请保留历史并重新署名确认。')
            if d['history'][:len(old['history'])]!=old['history']:
                raise ValueError('不可改写已有判断历史')
            from android_meta import check_changes
            check_changes(i,old,d)
            transition(old,d)
            if review_required(old) or review_required(d):
                d['review_required']=True
            old_marks={e['uid']:e['marks'] for e in old['evidence'] if not e.get('pending')}
            new_marks={e['uid']:e['marks'] for e in d['evidence'] if not e.get('pending')}
            changed=old_marks!=new_marks and bool(old_marks)
            for e in d['evidence']:
                if e.get('pending'):continue
                if changed or not e.get('reviewed') or ('review_key' in e and e['review_key']!=review_key(e)):
                    e['reviewed']=False
                    e.pop('reviewed_at',None)
                    e.pop('review_key',None)
                elif d.get('review_required'):
                    e['review_key']=review_key(e)
            check_scope(old,d)
            before,after=rounds_of(old),rounds_of(d)
            if len(after)<len(before) or any(subset(a,ROUND+('facts','orientation','imported_at','intent','declared_order','batch_uid','capture_step'))!=subset(b,ROUND+('facts','orientation','imported_at','intent','declared_order','batch_uid','capture_step'))
                                           for a,b in zip(before,after)):
                raise ValueError('不可删除或改写已有复测，请追加一轮')
            if before:
                if d['evidence'][0]['uid']!=old['evidence'][0]['uid']:
                    raise ValueError('已有复测，不可替换初测原图')
                if len(before)==len(after) and (old.get('verification_invalid') or
                        subset(old,FACTS)!=subset(d,FACTS)):
                    if d['status']=='Verified':raise ValueError('事实已变化，请重新复测')
                    invalidate(d)
            for entry in after[len(before):]:
                if 'declared_order' in entry or entry.get('facts')!=fact_digest(d,entry):
                    raise ValueError('新增复测未确认当前事实')
            if after:
                result=decision(d)
                d['target_uid']=result.target.get('uid') if result.target else None
                if len(after)>len(before) or result.conflict:
                    if d['status']=='Verified' and result.status!='Verified':validate_state(d)
                from closure9 import commit
                commit(old,d,after[len(before):],result)
            validate_state(d)
            revision=old.get('revision',0)+1
            self.db.execute('UPDATE issues SET body=?,updated=? WHERE id=?',
                            (json.dumps(dict(d,revision=revision),ensure_ascii=False),now(),i))
            if ims is not None:self._pictures(i,d,ims)
            self._check_refs(i,d)
        d['revision']=revision
        for live,saved in zip(model['evidence'],d['evidence']):
            saved['marks']=live['marks']
            for key in ('reviewed_at','review_key'):
                if key not in saved:live.pop(key,None)
            live.update(saved)
        d['evidence']=model['evidence']
        model.clear()
        model.update(d)

    def transfer(self,i,source,target,revision=None):
        target=target.strip()
        if not target or not source.strip() or target==source:
            raise ValueError('请填写不同的目标项目')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            d=self.current(i)
            if d['project']!=source or (revision is not None and d.get('revision',0)!=revision):
                raise ValueError('记录已变化，迁移已取消，请重新核对')
            self._check_refs(i,d)
            if d['reviewer'] or d['decision']!='needs_context':
                d['history'].append(subset(d,FACTS+('reviewer','decided_at','reason')))
                d.update(reviewer='',decided_at='',decision='needs_context',reason='',reason_user=False,
                         internal_hint='项目已迁移，旧判断已存入历史。请核对当前项目适用的依据。')
            d.setdefault('transfers',[]).append(dict(source=source,target=target,time=now()))
            self.activate()
            d['scenario_revision']=d.get('scenario_revision',0)+1
            d.update(project=target,owner_project=target,revision=d.get('revision',0)+1)
            approve_owner(d,'transfer')
            invalidate(d)
            # A new audience requires fresh review, including unmarked desktop images.
            invalidate_reviews(d,require=True)
            validate_state(d)
            self.db.execute('UPDATE issues SET body=?,updated=? WHERE id=?',
                            (json.dumps(d,ensure_ascii=False),now(),i))

    def remove(self,i,revision=None):
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            if revision is not None and self.current(i).get('revision',0)!=revision:
                raise ValueError('记录已变化，已取消移除')
            self.activate()
            self.db.execute('DELETE FROM issues WHERE id=?',(i,))
            if not self.db.execute('SELECT 1 FROM issues LIMIT 1').fetchone():
                self._insert(new_case(),[])
