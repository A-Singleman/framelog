"""Workflow authority is independent of the computed technical result.

No signature, pin, import timestamp or scope change is a substitute for a
new, relevant observation. Store.save records the authoritative transition
in the same transaction as the evidence. A preview never writes to the row.
"""
from dataclasses import replace
from chronology10 import instant as _instant, problem
from i18n import tr
from outcomes import decision, rounds, condition, order, orientation, valid_facts
from coverage7 import initial_directions, same_target, _conditions

HELD=('Reopened','Pending')


def _event(d, status, target):
    return dict(status=status,target=(target or {}).get('uid'),count=len(rounds(d)),
                seen=[e.get('uid') for e in d['evidence']],
                batches=sorted({e['batch_uid'] for e in d['evidence'] if e.get('batch_uid')}))


def active(d, proof=None):
    if d.get('status')=='Verified':return None
    for item in reversed(d.get('closure_history',())):
        if item['kind'] in ('release','confirm'):break
        if item['kind'] in ('hold','legacy','restore'):return item
    if not rounds(d) or d.get('status') not in HELD:return None
    # Pre-RC9: a lower stored state alongside technically complete evidence
    # is positive evidence of a hold. Never infer one from a passing row.
    proof=proof or decision(d)
    if proof.status=='Verified':return _event(d,d['status'],proof.target)
    prev=(d.get('scope_history') or [{}])[-1]
    if prev.get('held_status') in HELD and not d.get('closure_history'):
        return _event(d,prev['held_status'],proof.target)
    return None


def lost_hold(d):
    """Check the evidence available at the original release, not today's status.

    A later failure can conceal a bad release. Conversely a subsequent
    legitimate retest or explicit confirmation must remain effective.
    """
    history=d.get('closure_history',[])
    actions=[a for a in history if a['kind']!='kept']
    if len(actions)<2 or actions[-1]['kind']!='release':return None
    prior,move=actions[-2:]
    if prior['kind'] not in ('hold','legacy'):return None
    entries=rounds(d)
    index=next((j for j,x in enumerate(entries) if x['uid']==move['evidence']),None)
    if index is None:return None
    bad=[x['uid'] for x in entries[:index+1] if x['conclusion']=='fixed' and problem(x)]
    from layout11 import fits,required_layouts
    if required_layouts(d):
        bad.extend(x['uid'] for x in entries[:index+1] if x['conclusion']=='fixed'
                   and not fits(d,x) and x['uid'] not in bad)
    if not bad:return None
    for j in range(index,len(entries)):
        e=entries[j]
        if e.get('conclusion')!='fixed' or e.get('intent')!='current' or problem(e):continue
        later={x['uid'] for x in entries[j+1:]}
        # Scope changes made after this signature must not authorize it.
        scope=[item for item in d.get('scope_history',())
               if len(item['included'])+len(item['excluded'])<=j]
        trial=dict(d,evidence=[x for x in d['evidence'] if x.get('uid') not in later],
                   scope_history=scope,status=prior['status'])
        result=decision(trial)
        if qualifies(trial,result,e,prior):return None
    return dict(prior,kind='restore',previous=d['status'],evidence=move['evidence'],
                anomalies=bad,release_time=move['time'])


def qualifies(d,r,e,h):
    """Recheck this round itself, not just the existing passing target."""
    if (r.status!='Verified' or not r.target or e.get('intent')!='current'
            or e.get('conclusion')!='fixed' or e not in r.active
            or not same_target(e,r.target) or not valid_facts(d,e)):return False
    if (e.get('uid') in h['seen'] or e.get('adopted_from') in h['seen']
            or e.get('batch_uid') in h['batches']):return False
    taken=_instant(e.get('captured_at'))
    if not taken or problem(e):return False
    original=d['evidence'][0]
    start=_instant(original.get('captured_at') or original.get('time'))
    if not start or taken<=start:return False
    previous=rounds(d)[:h['count']]
    anchor=next((p for p in previous if p.get('uid')==h['target']),None)
    if not anchor or order(e,anchor) not in (0,1):return False
    if problem(anchor):
        # The pin may refer to an unusable observation from an older
        # workspace. Use the last valid same-build capture as the boundary.
        from outcomes import _target
        anchor=_target([x for x in previous if not problem(x) and same_target(x,anchor)])
        if not anchor:return False
    # The evidence clock may differ from the operator's clock. Reject any
    # pre-existing material and require forward progress on the evidence
    # clock. Importing an old file today cannot prove a new capture.
    cutoff=_instant(anchor.get('captured_at') or anchor.get('imported_at'))
    if not cutoff or taken<=cutoff:return False
    required=initial_directions(d)
    same=[x for x in r.active if x is not e and x.get('intent')!='history' and not problem(x) and condition(x)==condition(e)]
    if any(taken<=t for x in same if (t:=_instant(x.get('captured_at')))):return False
    failure=any(x['conclusion']!='fixed' for x in same)
    if not failure:
        if required and orientation(e) not in required:return False
        if not _conditions(d,e):return False
        # Preserve the operative conditions of the verified configuration,
        # including controls that are more specific than the initial test.
        if not any(x in previous and x['conclusion']=='fixed' for x in same):return False
    return True


def project(r,h):
    if not h or r.status=='Reopened':return r
    return replace(r,status=h['status'],held=h['status'],conclusion='uncertain')


def signed_result(old,d,entries,r):
    h=active(old)
    if h:
        if any(qualifies(d,r,e,h) for e in entries):return r
        return project(r,h)
    if (entries and all(e.get('intent')=='history' for e in entries)
            and r.status=='Verified' and old['status']!='Verified'):
        return replace(r,status=old['status'],conclusion='uncertain')
    return r


def commit(old,d,new,r):
    """Append only trusted transitions. Caller supplies the persisted row."""
    from workspace import now
    if old.get('closure_history',[])!=d.get('closure_history',[]):
        raise ValueError(tr('The status history cannot be rewritten.','不能改写处理状态记录。'))
    h=active(old)
    # Remember which old signature prompted a review. Only infer legacy
    # ambiguity on pre-RC9 rows, never on a new, audited workflow.
    warning=old.get('closure_review_uid')
    if warning is None:
        warning=rounds(old)[-1]['uid'] if needs_review(old) else ''
    if warning and new:
        previous=decision(old)
        ref=_event(old,'Pending',previous.target)
        if any(qualifies(d,r,e,ref) for e in new):warning=''
    d['closure_review_uid']=warning
    scoped=old.get('scope_history',[])!=d.get('scope_history',[])
    if not h and not new and not scoped and d['status']==old['status']:return
    def log(kind,details):
        if kind in ('hold','release','confirm'):
            if d.get('closure_review_uid'):details=dict(details,reviewed_uid=d['closure_review_uid'])
            d['closure_review_uid']=''
        d.setdefault('closure_history',[]).append(dict(details,kind=kind,time=now()))
    if h and 'kind' not in h:
        log('legacy',h)
    if new:
        final=signed_result(old,d,new,r)
        if h:
            cause=next((e for e in new if qualifies(d,r,e,h)),None)
            e=cause or new[-1]
            log('release' if cause else 'kept',dict(status=final.status,evidence=e['uid'],
                target=(r.target or {}).get('uid'),previous=h['status']))
        d['status']=final.status
    elif scoped or r.conflict:
        d['status']=project(r,h).status
    elif d['status']!=old['status'] and not d.get('verification_invalid'):
        if d['status'] in HELD and (r.status=='Verified' or h):
            log('hold',dict(_event(d,d['status'],r.target),previous=old['status']))
        elif d['status']=='Verified' and r.status=='Verified':
            log('confirm',dict(status='Verified',previous=old['status'],target=r.target['uid']))
        elif h:
            d['status']=project(r,h).status


def needs_review(d):
    if 'closure_review_uid' in d:return bool(d['closure_review_uid'])
    if d.get('closure_history') or d.get('status')!='Verified':return False
    signed=rounds(d)
    if len(signed)<2 or signed[-1].get('intent')!='current':return False
    prev=dict(d,evidence=[x for x in d['evidence'] if x is not signed[-1]])
    try:before=decision(prev)
    except ValueError:return False
    if before.status!='Verified':return False
    return not qualifies(d,decision(d),signed[-1],_event(prev,'Pending',before.target))


def label(status):
    return {'Pending':tr('Pending retest','待复测'),'Reopened':tr('Reopened','重开'),
            'Verified':tr('Verified','已验证')}.get(status,status or '')


def preview(d,current):
    from workspace import fact_digest
    if not active(d) or not current or not current.get('version','').strip():return ''
    e=dict(current,kind='retest',pending=False)
    e['facts']=fact_digest(d,e)
    trial=dict(d,evidence=[x for x in d['evidence'] if x.get('uid')!=e.get('uid')]+[e],verification_invalid=False)
    r=signed_result(d,trial,[e],decision(trial))
    build=(r.target or {}).get('version','')
    if r.status=='Verified':return tr(f'Signing will verify {build}.',f'签署后 {build} 将变为已验证。')
    if r.status=='Reopened' and not r.held:return tr('A failure remains open.','仍有失败，整体重开。')
    return tr(f'This round only. {build} remains {label(r.status)}.',
              f'只记录本轮，{build} 仍为{label(r.status)}。')


def review_note():
    return tr('Earlier closure lacks a status history. Check the earlier retest.',
              '旧记录缺少结案操作历史，请核对原复测。')


def audit_text(d):
    names={e.get('uid'):f"E{e.get('number',0):02d} · {e.get('version','')}" for e in rounds(d)}
    if needs_review(d):
        uid=d.get('closure_review_uid') or rounds(d)[-1]['uid']
        return review_note()+'  '+names.get(uid,'')
    actions={'restore':tr('Prior hold restored after evidence review','证据复核，恢复原人工进度'),
             'legacy':tr('Prior status retained','保留原进度'),'hold':tr('Status set manually','人工调整'),
             'kept':tr('Round recorded · hold kept','仅记录本轮，保留原进度'),
             'release':tr('New qualifying retest','相关复测通过'),'confirm':tr('Closure confirmed manually','人工确认结案')}
    out=[]
    for a in reversed(d.get('closure_history',())):
        change=label(a['status'])
        if a.get('previous') and a['previous']!=a['status']:
            change=label(a['previous'])+' → '+change
        out.append('  /  '.join(filter(None,(a['time'],actions[a['kind']],
                   change,names.get(a.get('evidence')),
                   tr('Target ','目标 ')+names[a['target']] if a.get('target') in names else ''))))
    if not out and active(d):return tr('Prior status retained','保留原进度')+' · '+label(d['status'])
    return '\n'.join(out)
