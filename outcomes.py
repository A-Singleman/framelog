"""Shared, deterministic issue decision. Image order is for display only.

An unresolved test is discharged only by a confirmed fix on the same
condition, or explicitly excluded via an auditable scope decision.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import datetime, timezone
import re

from i18n import tr
from chronology10 import problem, instant
from layout11 import layout_of,strip_layout,required_layouts
from coverage7 import (initial_build, initial_directions, relation as initial_order,
                       coverage, gap_text, preview_gap)


@dataclass(frozen=True)
class Outcome:
    status: str
    conclusion: str
    target: dict | None
    open: tuple
    conflict: bool
    scope: dict | None
    active: tuple
    gap: str = ''
    required: tuple = ()
    missing: tuple = ()
    held: str = ''
    proof_target: dict | None = None
    uncovered: tuple = ()  # in-scope (failed condition, last pass on a different build)


def rounds(d):
    return [e for e in d['evidence'] if e['kind']=='retest' and not e.get('pending')]


def is_import(e):
    # RC5 used the adoption time field for controls imported from disk too.
    return bool(e.get('imported_at') or (e.get('adopted_from') and
                e.get('source') in ('Import','Clipboard') and not e.get('android')))


def is_frame_tag(note):
    # Timestamped generated annotations and single PascalCase identifiers
    # are frame labels. Natural-language instructions remain test steps.
    return bool(re.fullmatch(r'(?:\+\d{2,}:[0-5]\d\.\d  (?:◉|Screenshot captured|已留图)|[A-Z][a-z]+(?:[A-Z][a-z]+)+)',note))


def procedure(e):
    # Keep operative steps verbatim. Remove only a build selection label,
    # a non-operative result-only footer, and auto-appended frame notes.
    text=e.get('steps','').strip()
    note=e.get('capture_step','').strip()
    if note and not e.get('android'):
        if e.get('batch_uid') and is_frame_tag(note):
            text=text.removesuffix('\n'+note).strip()
        elif not text.endswith(note):
            # A candidate previously adopted as a comparison carries the
            # operator's original step separately from the retest form.
            text+='\n'+note
    lines=text.splitlines()
    if len(lines)>1 and re.fullmatch(
        r'(?:issue|bug|defect|regression|problem)\s+(?:persists|resolved|fixed|reproduced|unresolved)[.!]?',
        lines[-1].strip(),flags=re.I):
        lines.pop()
    text='\n'.join(lines)
    ver=re.escape(e['version'].strip())
    return re.sub(r'^((?:select|choose|open|launch|test)\s+(?:build|version)\s+|(?:打开|选择|切换到|测试)(?:版本|构建)\s*)'+ver+r'(?=$|[\s,，.:。])',
                  r'\1<build>',text,flags=re.I)


def stamp(e):
    """A signing time never replaces a known collection time."""
    value=e.get('captured_at') or e.get('imported_at') or e.get('time')
    if e.get('batch_uid') and e.get('captured_at'):return instant(value)
    try:
        dt=datetime.fromisoformat(value)
        return dt.astimezone(timezone.utc)
    except (ValueError,TypeError,OverflowError,OSError):
        return None


def orientation(e):
    a=e.get('android')
    if a:
        w,h=a['width'],a['height']
        return 'portrait' if w<h else 'landscape' if h<w else 'square'
    return e.get('orientation','')


def condition(e):
    a=e.get('android') or {}
    layout=layout_of(e)
    def field(k):
        value=str(e.get(k,'')).strip()
        return strip_layout(value) if layout and k in ('conditions','environment') else value
    return (a.get('device'),a.get('package'),orientation(e),layout,
            procedure(e),*(field(k) for k in ('environment','conditions','basis','expected')))


def release(s):
    # Only a complete numeric release on an identified line. No natural
    # sorting of arbitrary branch names, hashes or unknown build labels.
    s=s.strip()
    if not re.fullmatch(r'[vV]?[0-9]{1,16}(?:\.[0-9]{1,16}){0,4}',s):return None
    return tuple(int(i) for i in s.lstrip('vV').split('.'))


def order(a,b):
    """1 if a is a follow-up to b, -1 if older, None for incomparable tests."""
    va,vb=a['version'].strip(),b['version'].strip()
    if va.casefold() in ('','unknown','n/a','?','—','未知','待确认','-'):return None
    aa,bb=a.get('android'),b.get('android')
    if bool(aa)!=bool(bb):return None
    if aa:
        if (aa.get('package'),aa.get('device'))!=(bb.get('package'),bb.get('device')):return None
        if not aa.get('build') or not bb.get('build'):return None
        ca,cb=release(aa['build']),release(bb['build'])
        if not ca or not cb:return None
        if aa.get('version_name')!=bb.get('version_name'):
            ra,rb=release(aa.get('version_name') or ''),release(bb.get('version_name') or '')
            if not ra or not rb or (ra>rb)!=(ca>cb) or (ra<rb)!=(ca<cb):return None
        if ca==cb and va!=vb:return None
        return (ca>cb)-(ca<cb)
    if va==vb:return 0
    ra,rb=release(va),release(vb)
    if not ra or not rb or len(ra)!=len(rb) or ra==rb:return None
    return (ra>rb)-(ra<rb)


def _authored(d,e):
    # The standalone structured import API takes pre-authored rounds and a
    # declared workflow state. Older workspace rows have no such declaration.
    return ('revision' not in d and not e.get('android') and
            not e.get('intent') and not e.get('imported_at'))


def _replaces(d,success,old):
    if problem(success) or problem(old) or 'unknown' in (layout_of(success),layout_of(old)):return False
    # An upper bound against a signature does not date a frame exactly
    # enough to clear a separately timed failure.
    if any(e.get('batch_uid') and e.get('captured_at') and not instant(e['captured_at'])
           for e in (success,old)):return False
    if success.get('intent')=='history' or condition(success)!=condition(old):return False
    relation=order(success,old)
    a,b=stamp(success),stamp(old)
    if not a or not b:return False
    if relation==0:
        # Same build needs positive chronology. Import time alone cannot date
        # an external screenshot, so use an explicit scope decision instead.
        return (a>b and not is_import(success) and not is_import(old)
                and bool(success.get('captured_at')) and bool(old.get('captured_at')))
    if success.get('android'):
        return relation==1 and a>b and bool(success.get('captured_at')) and bool(old.get('captured_at'))
    if (is_import(success) and not success.get('imported_at')) or (is_import(old) and not old.get('imported_at')):
        return False
    structured=not success.get('intent') and not success.get('imported_at')
    if structured and (_authored(d,success) or success.get('declared_order') or
                       (not success.get('captured_at') and not old.get('captured_at')
                        and success.get('source')!='Import' and old.get('source')!='Import')):
        # Ordered pre-authored report records may use release suffixes.
        # The regular UI never infers a branch from a label.
        suffix=lambda e:re.fullmatch(r'([0-9]{1,9}(?:\.[0-9]{1,9}){1,3})[a-zA-Z]',e['version'])
        sa,sb=suffix(success),suffix(old)
        higher=relation==1 or (sa and sb and release(sa[1])>release(sb[1]))
        return bool(higher and a>=b and not (success.get('captured_at') and old.get('captured_at') and a==b))
    # A signed current-line declaration accompanies manually entered builds.
    # Preserve failures for rollback, mixed branches and unknown versions.
    if relation!=1 or success.get('intent')!='current':return False
    if success.get('imported_at') and old.get('imported_at'):return a>b
    if success.get('captured_at') and old.get('captured_at'):
        # Frames selected together from one desktop recording have no
        # embedded build. The tester assigns each build on the current line.
        return a>b or bool(success.get('batch_uid') and success['batch_uid']==old.get('batch_uid'))
    return a>b


def _target(active):
    selected=None
    for entry in active:
        if entry.get('intent')=='history':continue
        if selected is None:
            selected=entry
            continue
        relation=order(entry,selected)
        if relation is None:
            # Manual and branch changes never quietly replace a failure.
            if not entry.get('android') and (entry.get('declared_order') or (not entry.get('intent') and not entry.get('uid'))):
                selected=entry
                continue
            if selected['conclusion']=='persists' and entry['conclusion']!='persists':continue
            if entry['conclusion']=='persists' or (entry['conclusion']==selected['conclusion']
                                                  and not entry.get('intent')):
                selected=entry
        elif relation>0 or (relation==0 and (stamp(entry) or datetime.min.replace(tzinfo=timezone.utc)) >
                            (stamp(selected) or datetime.min.replace(tzinfo=timezone.utc))):
            selected=entry
    return selected


def valid_facts(d,e):
    from workspace import fact_digest
    return e.get('facts')==fact_digest(d,e) if 'facts' in e else 'revision' not in d


def validate_scope(d):
    history=d.get('scope_history',[])
    if not isinstance(history,list):raise _bad_scope()
    if not history:return
    ids=[e['uid'] for e in rounds(d)]
    last=0
    try:
        for item in history:
            included=item['included']
            excluded=item['excluded']
            combined=included+excluded
            if (not isinstance(included,list) or not isinstance(excluded,list)
                    or ((item.get('auto') is not True and item['target'] not in included)
                        or (item.get('auto') is True and (item['target'] is not None or excluded)))
                    or type(item.get('override_initial',False))!=bool
                    or (item.get('override_initial') and
                        (item.get('auto') or not item.get('initial_gap') or not item.get('initial_uid')
                         or not item.get('initial_build')))
                    or not item['reviewer'].strip()
                    or not item['reason'].strip() or type(item['scenario'])!=int
                    or len(combined)<last or len(combined)!=len(set(combined))
                    or set(combined)!=set(ids[:len(combined)])):
                raise _bad_scope()
            datetime.fromisoformat(item['time'])
            last=len(combined)
    except (KeyError,TypeError,AttributeError,ValueError):
        raise _bad_scope()


def target_review(d,target,current,eligible):
    """Evaluate every signed obligation against ONE selected build.

    A pass elsewhere can explain why a condition is no longer a known
    failure. It is never proof for this build. Failed rounds are checked
    individually, including repeats after an earlier fix. Scope selection
    and initial-test exceptions intentionally do not enter this function.
    """
    from coverage7 import same_target
    base=d['evidence'][0]
    start=stamp(base)
    def usable(e):
        if e['conclusion']!='fixed' or e.get('intent')=='history' or problem(e):return False
        if base.get('android'):
            # A second image on the target build cannot use another
            # direction's timestamp to pass the initial chronology check.
            taken=stamp(e)
            if not (start and taken and taken>start and e.get('captured_at')):return False
        return True
    passed=[e for e in current if usable(e)]
    verified_here=[e for e in passed if same_target(e,target)]
    unresolved=[]
    missing=[]
    for old in current:
        if old['conclusion']=='fixed':continue
        if old is target or id(old) not in eligible:
            unresolved.append(old)
            continue
        if any(_replaces(d,e,old) for e in verified_here):continue
        elsewhere=[e for e in passed if _replaces(d,e,old)]
        if not elsewhere or (target and order(target,old) in (0,-1)):
            unresolved.append(old)
            continue
        if target:
            last=max(elsewhere,key=lambda e:(stamp(e),e.get('uid','')))
            missing.append((old,last))
    return tuple(unresolved),tuple(missing)


def decision(d):
    validate_scope(d)
    signed=rounds(d)
    if not signed:return Outcome(d.get('status','Draft'),'',None,(),False,None,())
    history=d.get('scope_history') or ()
    scope=history[-1] if history else None
    valid=[e for e in signed if valid_facts(d,e)]
    if d.get('verification_invalid') or not valid:
        return Outcome('Pending','uncertain',_target(signed),(),False,None,tuple(signed))
    if scope and scope.get('auto'):scope=None
    if scope and (scope.get('scenario')!=d.get('scenario_revision',0)
                  or scope['target'] not in {e.get('uid') for e in valid}):
        scope=None
    excluded=set(scope['excluded']) if scope else set()
    # Editing facts must not erase an earlier unresolved failure. An old
    # passing result, however, is never proof of today's changed facts.
    eligible={id(e) for e in valid}
    active=tuple(e for e in signed if e.get('uid') not in excluded and
                 (id(e) in eligible or e['conclusion']!='fixed'))
    if scope:
        target=next(e for e in active if e['uid']==scope['target'])
    else:
        eligible_targets=[e for e in active if not (
                          (d.get('decision') in ('defect','rule_mismatch') or required_layouts(d)) and initial_order(d,e)==-1)]
        # Keep every observation in the timeline. A suspect pass cannot
        # displace a valid target. With no alternative show the attempted
        # build, but require a valid observation before closure.
        supported=[e for e in eligible_targets if e.get('intent')!='history' and
                   (e['conclusion']!='fixed' or not problem(e))]
        target=_target(supported or eligible_targets)
        if active and active[-1] in eligible_targets and _authored(d,active[-1]) and d.get('status')=='Verified' and not active[-1].get('captured_at') and not problem(active[-1]):
            target=active[-1]
    from coverage7 import same_target
    proof_target=target
    invalid_target=target and target['conclusion']=='fixed' and problem(target)
    if invalid_target:
        # A pin selects the build. It is not permission to waive a bad
        # timestamp. A valid replacement on that exact build may still pass.
        proof_target=_target([e for e in active if e['conclusion']=='fixed' and
                              same_target(e,target) and not problem(e)]) or target
    gap,required,missing=coverage(d,proof_target,active)
    if scope and scope.get('override_initial'):
        if (scope.get('initial_uid')!=d['evidence'][0].get('uid') or
                scope.get('initial_build')!=initial_build(d)):raise _bad_scope()
        # A legacy exception approved for an unrelated direction/build did
        # not authorize dropping a layout obligation introduced in RC11.
        if not required_layouts(d) or scope.get('initial_layouts')==list(required_layouts(d)):
            gap,missing='',()
    if invalid_target and proof_target is target and gap!='time':
        gap='clock'
    current=[e for e in active if e.get('intent')!='history' or (scope and e is target)]
    fixed=[e for e in current if e['conclusion']=='fixed']
    unresolved,uncovered=target_review(d,target,current,eligible)
    if uncovered and not gap:gap='target'
    failing=[e for e in unresolved if e['conclusion']=='persists']
    conflict=bool(unresolved and any(e['conclusion']=='fixed' for e in active))
    if failing:
        status,verdict='Reopened','persists'
    elif unresolved:
        status='Pending'
        verdict=unresolved[0]['conclusion'] if len(unresolved)==1 else 'uncertain'
    elif (target is None or target['conclusion']!='fixed' or
          (not scope and target['version'].strip().casefold() in ('unknown','n/a','?','—','未知','待确认','-'))):
        status,verdict='Pending','uncertain'
    else:
        status,verdict='Verified','fixed'
    if gap and status=='Verified':status,verdict='Pending','uncertain'
    conflict=conflict or bool(gap and fixed)
    return Outcome(status,verdict,target,tuple(unresolved),conflict,scope,active,gap,required,missing,uncovered=uncovered,
                   proof_target=proof_target if proof_target and not problem(proof_target) else None)


def resolve(d):
    result=decision(d)
    from closure9 import active,project
    hold=active(d,result)
    if hold:return project(result,hold)
    # Preserve a test lead's deliberate downgrade. A missing fix can never
    # be manually promoted. A conflicting failure always remains visible.
    saved=d.get('status')
    if saved and saved!='Verified' and saved!=result.status and not result.conflict and result.gap!='history':
        return replace(result,status=saved,conclusion='uncertain' if result.conclusion=='fixed' else result.conclusion)
    return result


def apply(d, *, signing=False, previous=None):
    result=decision(d)
    if signing:
        from closure9 import signed_result
        last=rounds(d)[-1]
        old=previous or dict(d,evidence=[e for e in d['evidence'] if e is not last])
        result=signed_result(old,d,[last],result)
    d['status']=result.status
    d['target_uid']=result.target.get('uid') if result.target else None
    return result


def _bad_scope():
    return ValueError(tr('Check the target, included rounds, reason and reviewer.',
                         '请核对目标、纳入的复测、调整原因及署名。'))


def _change(d,target,included,reason,reviewer,*,override_initial=False,auto=False):
    from workspace import now
    entries=rounds(d)
    ids=[e['uid'] for e in entries]
    chosen=set(included)
    if (not reason.strip() or not reviewer.strip() or not entries
            or d.get('verification_invalid') or not chosen.issubset(ids)
            or type(override_initial)!=bool
            or (not auto and (target not in chosen or
                not any(e['uid']==target and valid_facts(d,e) for e in entries)))):
        raise _bad_scope()
    prior=resolve(d)
    from closure9 import active,project
    hold=active(d)
    held=hold['status'] if hold else None
    out=deepcopy(d)
    item=dict(target=target,included=[uid for uid in ids if uid in chosen],
              excluded=[uid for uid in ids if uid not in chosen],reason=reason.strip(),
              reviewer=reviewer.strip(),time=now(),scenario=d.get('scenario_revision',0),
              previous_target=(prior.target or {}).get('uid'),previous_status=prior.status,
              previous_override=bool(prior.scope and prior.scope.get('override_initial')),
              previous_excluded=(prior.scope or {}).get('excluded',[])[:],
              initial_build=initial_build(d),initial_uid=d['evidence'][0].get('uid'),
              override_initial=False,auto=auto)
    out.setdefault('scope_history',[]).append(item)
    trial=decision(out)
    item.update(initial_gap='' if trial.gap=='target' else trial.gap,initial_missing=list(trial.missing))
    if override_initial:
        if auto or trial.gap in ('','target','clock') or not trial.target or problem(trial.target) or trial.target['conclusion']!='fixed':
            raise _bad_scope()
        item['override_initial']=True
        if required_layouts(d):item['initial_layouts']=list(required_layouts(d))
    if held:item['held_status']=held
    result=apply(out)
    out['status']=project(result,hold).status
    item.update(result_status=out['status'],result_target=(result.target or {}).get('uid'))
    return out


def propose(d,target,included,reason,reviewer,*,override_initial=False):
    return _change(d,target,included,reason,reviewer,override_initial=override_initial)


def revert_scope(d,reason,reviewer):
    if not resolve(d).scope:raise _bad_scope()
    return _change(d,None,[e['uid'] for e in rounds(d)],reason,reviewer,auto=True)


def check_scope(old,d):
    prior=old.get('scope_history',[])
    after=d.get('scope_history',[])
    if after==prior:return
    if (len(after)!=len(prior)+1 or after[:-1]!=prior or rounds(old)!=rounds(d)
            or d.get('scenario_revision',0)!=old.get('scenario_revision',0)):
        raise _bad_scope()
    entry=after[-1]
    try:
        if entry.get('auto'):
            expected=revert_scope(old,entry['reason'],entry['reviewer'])
        else:
            expected=propose(old,**{k:entry[k] for k in ('target','included','reason','reviewer')},
                             override_initial=entry.get('override_initial',False))
        datetime.fromisoformat(entry['time'])
        generated=expected['scope_history'][-1]
        generated['time']=entry['time']
        if generated!=entry or expected['status']!=d['status']:raise _bad_scope()
    except (TypeError,KeyError,AttributeError,ValueError):
        raise _bad_scope()
