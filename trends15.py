"""Condition-specific history for client copy. No writes or changes to closure."""
from dataclasses import dataclass
from functools import cmp_to_key

import coverage7
import chronology10
import outcomes
from layout11 import layout_of

@dataclass(frozen=True)
class Sequence:
    kind: str
    current: dict
    passed: dict | None = None
    failed: dict | None = None
    other: dict | None = None

def _key(e):
    a=e.get('android') or {}
    return outcomes.condition(e),tuple(a.get(k) for k in ('android','model','kind'))

def _earlier(d, failure, passed):
    return (outcomes.order(failure,passed)==1 and outcomes._replaces(d,failure,passed)
            and outcomes.stamp(failure)>outcomes.stamp(passed))

def _history(d, entries, current):
    # Build identity comes from the resolver, not a string comparison. Only
    # earlier, comparable builds on this exact test line belong to its history.
    related=[e for e in entries if outcomes.order(current,e)==1]
    if any(outcomes.order(a,b) is None for a in related for b in related):
        return Sequence('insufficient',current)
    related.sort(key=cmp_to_key(outcomes.order))
    groups=[]
    for e in related:
        if not groups or outcomes.order(groups[-1][0],e)!=0:groups.append([])
        groups[-1].append(e)
    groups.append([e for e in entries if outcomes.order(current,e)==0])
    passed=failed=old=None
    mixed=None
    caveat=False
    for group in groups:
        on_target=current in group
        relation=coverage7.relation(d,group[0])
        if relation is None:
            caveat=True
            continue
        fixes=[e for e in group if e['conclusion']=='fixed']
        failures=[e for e in group if e['conclusion']=='persists']
        if relation<=0:
            if relation<0 and fixes and not failures:old=fixes[-1]
            if fixes and relation==0:caveat=True
            continue
        if fixes and failures:
            if on_target:return Sequence('mixed_target',current,fixes[-1],failures[-1])
            mixed=(fixes[-1],failures[-1])
            passed=failed=None
            continue
        if len(fixes)+len(failures)!=len(group):
            passed=failed=mixed=None
            caveat=True
            continue
        if fixes:
            if on_target and failed and passed and all(_earlier(d,current,e) for e in (failed,passed)):
                return Sequence('recovered',current,passed,failed)
            passed=max(fixes,key=outcomes.stamp)
            failed=mixed=None
            continue
        if not failures:continue
        first=min(failures,key=outcomes.stamp)
        if passed and not _earlier(d,first,passed):
            passed=failed=None
            caveat=True
        if passed and not failed:failed=first
        if on_target:
            if mixed:return Sequence('mixed',current,*mixed)
            if passed and failed:
                if failed is not first and not _earlier(d,current,failed):
                    return Sequence('insufficient',current)
                return Sequence('regressed',current,passed,failed)
            if caveat:return Sequence('insufficient',current)
            if old:return Sequence('older',current,old)
            return Sequence('persists',current)
    return None

def history(d):
    out=d['_outcome']
    if not out.target or d.get('verification_invalid'):return ()
    groups={}
    for e in out.active:
        if (e.get('intent')=='history' or not outcomes.valid_facts(d,e)
            or chronology10.problem(e) or not outcomes.stamp(e)
            or layout_of(e)=='unknown'):continue
        groups.setdefault(_key(e),[]).append(e)
    notes=[]
    for line in groups.values():
        current=[e for e in line if coverage7.same_target(e,out.target)]
        if not current:continue
        unresolved=[e for e in current if e in out.open and e['conclusion']=='persists']
        if not unresolved and out.status!='Verified':continue
        now=max(unresolved or current,key=outcomes.stamp)
        if not coverage7._conditions(d,now) or coverage7._compatible(d,now):
            if unresolved:notes.append(Sequence('insufficient',now))
            continue
        note=_history(d,line,now)
        if note and (unresolved or note.kind=='recovered'):notes.append(note)
    return tuple(sorted(notes,key=lambda n:(n.kind!='regressed',n.current['number'])))

def signal(d):
    # Return the first observed failed build after the most recent clean
    # pass. Further target failures do not change the start of that run.
    return next(((n.passed,n.failed) for n in history(d) if n.kind=='regressed'),None)

def describe(n,t,short=False):
    def ref(e):
        return e['version'] if short else f"{e['version']}  E{e['number']:02}"
    cur=ref(n.current)
    label={'wide':t('Wide','宽屏'),'compact':t('Compact','窄屏')}.get(layout_of(n.current),'')
    if n.current.get('android'):
        label+=' '+t(outcomes.orientation(n.current),{'portrait':'竖屏','landscape':'横屏','square':'方形'}.get(outcomes.orientation(n.current),''))
    prefix=label.strip()+' · ' if label.strip() else ''
    if n.kind=='regressed' or n.kind=='recovered':
        first=ref(n.failed)
        line=(ref(n.passed)+' '+t('passed','通过')+' · '+first+' '+t('failed','失败')
              +t(' (first observed recurrence)','（首次观测到复发）'))
        if n.kind=='recovered':
            line+=' · '+cur+' '+t('passed again','再次通过')
        elif outcomes.order(n.current,n.failed)==1:
            line+=' · '+cur+' '+t('still failing','仍失败')
    elif n.kind in ('mixed','mixed_target'):
        line=ref(n.passed)+t(' passed but ',' 通过，但 ')+ref(n.failed)+t(' failed. ',' 失败。')
        if n.kind=='mixed':line+=t('Conflicting earlier results. ','先前版本结果冲突。')+cur+t(' still fails.',' 仍失败。')
        else:line+=t('Conflicting results on this build.','本版本结果冲突。')
    elif n.kind=='older':
        line=(ref(n.passed)+t(' passed before the initial build. No subsequent fix verified. ',' 是初测前的通过版本。初测后尚未验证修复。')
              +cur+t(' still fails.',' 仍失败。'))
    elif n.kind=='insufficient':
        line=cur+t(' failed. Insufficient comparable evidence to establish a trend.',' 失败。可比证据不足，不能判断趋势。')
    else:
        line=cur+t(' still fails.',' 仍失败。')
    return prefix+line

def field(d,t,short=False):
    notes=history(d)
    if not notes:return None
    title=(t('Regression signal','疑似回归') if any(n.kind=='regressed' for n in notes)
           else t('Past regression','历史回归') if any(n.kind=='recovered' for n in notes)
           else t('Test history','测试历史'))
    return title,' / '.join(describe(n,t,short) for n in notes)
