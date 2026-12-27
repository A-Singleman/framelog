"""Coverage of the signed initial defect, distinct from the last retest result.

Do not infer desktop orientation from a crop. For Android the attachment
contains the screen dimensions and a protected app/device identifier. A pass
on one device/build cannot fill in a missing direction on another build.
"""
import re
import unicodedata
from i18n import language
from chronology10 import problem,warning
from layout11 import fits, outstanding, missing_layouts, layout_label, layout_of, required_layouts


def initial_build(d):
    return (d.get('version') or '').strip()


def _directions(text):
    text=text.casefold()
    found=set()
    if re.search(r'\bportrait\b|竖[屏向版]|纵[向屏]|直屏',text):found.add('portrait')
    if re.search(r'\blandscape\b|横[屏向版]',text):found.add('landscape')
    if re.search(r'横竖|竖横|both (?:screen )?orientations|两种方向|两个方向',text):
        found.update(('portrait','landscape'))
    return found


def initial_directions(d):
    from outcomes import orientation
    if not d.get('evidence'):return ()
    original=d['evidence'][0]
    known=orientation(original)
    result={known} if known else set()
    # The photographed failure and each explicit direction in the signed
    # facts are cumulative. A single label cannot cancel a dual requirement.
    for field in ('conditions','steps','expected','basis'):
        result.update(_directions(d.get(field,'')))
    return tuple(k for k in ('portrait','landscape','square') if k in result)


def relation(d,e):
    """Relative to E01. An absent Android build code is not a release number."""
    from outcomes import order,release
    if not d.get('evidence'):return None
    base=initial_build(d)
    original=d['evidence'][0]
    aa,bb=e.get('android'),original.get('android')
    if bb:
        if not aa:return None
        return order(e,dict(original,version=base))
    if aa:
        # A real ADB capture and a manually labelled desktop baseline do
        # not share a build sequence. The structured, non-ADB API may also
        # supply a numeric revision as a suffix on a versioned QA record.
        if e.get('source')=='Android ADB' or aa.get('primary'):return None
    def number(v):
        v=v.strip()
        if e.get('declared_order') or ('revision' not in d and not e.get('intent')):
            v=re.sub(r'(?<=\d)[A-Za-z]$','',v)
        if aa:v=re.sub(r' \((\d{1,16})\)$',r'.\1',v)
        return release(v)
    left,right=number(e.get('version','')),number(base)
    if left is None or right is None:return None
    # Never infer a branch from a partial label or a version suffix.
    if not aa and len(left)!=len(right):return None
    return (left>right)-(left<right)


_MODE_PATTERNS=(
    ('airplane-on',r'(?:airplane|flight) mode\s*[:=：]?\s*(?:is\s*)?(?:on|enabled)|飞行模式[：: ]*(?:开|已开)|(?:开启|打开)飞行模式'),
    ('airplane-off',r'(?:airplane|flight) mode\s*[:=：]?\s*(?:is\s*)?(?:off|disabled)|飞行模式[：: ]*(?:关|已关)|关闭飞行模式'),
    ('offline',r'\boffline\b|no (?:network|internet)|离线|无网络|断网'),
    ('online',r'\bonline\b|联网状态|在线模式'),
    ('wifi',r'\bwi[ -]?fi\b|无线局域网'),
    ('wifi-off',r'\bwi[ -]?fi\s*[:=：]?\s*(?:off|disabled)\b|关闭无线局域网'),
    ('wifi-on',r'\bwi[ -]?fi\s*[:=：]?\s*(?:on|enabled)\b|开启无线局域网'),
    ('cellular',r'\b(?:cellular|mobile data|[345]g)\b|移动数据'),
    ('signed-in',r'\b(?:signed|logged) in\b|已登录'),
    ('signed-out',r'\b(?:signed|logged) out\b|\bguest (?:mode|user)\b|未登录|访客模式'),
    ('keyboard',r'\bkeyboard\b|键盘'),
    ('mouse',r'\bmouse\b|鼠标'),
    ('touch',r'\btouch(?:screen)?\b|触屏|触摸'),
    ('dark',r'\bdark (?:theme|mode)\b|暗色模式|深色模式'),
    ('light',r'\blight (?:theme|mode)\b|浅色模式'),
)
def _modes(text):
    text=unicodedata.normalize('NFKC',text.casefold())
    text=re.sub(r'\bnot (?:signed|logged) in\b','signed out',text)
    text=re.sub(r'(?:\bno\b|\bwithout\b|\bdisconnected from\b|未连接|无|禁用|关闭)\s*wi[ -]?fi\b|wi[ -]?fi\s*(?:is\s+)?(?:disconnected|unavailable|关闭|断开)', ' wifi off ',text)
    text=re.sub(r'\bnot offline\b|非离线|不是离线',' online ',text)
    text=re.sub(r'\bnot online\b|非在线|未联网',' offline ',text)
    text=re.sub(r'(?:\bno\b|\bnot\b|\bdisable[d]?\b|关闭|禁用)\s*(?:dark (?:mode|theme)|深色模式|暗色模式)|(?:dark (?:mode|theme)|深色模式|暗色模式)\s*(?:is\s*)?(?:off|disabled|关闭)', ' light mode ',text)
    text=re.sub(r'(?:light (?:mode|theme)|浅色模式)\s*(?:is\s*)?(?:off|disabled|关闭)', ' dark mode ',text)
    return {key for key,pattern in _MODE_PATTERNS if re.search(pattern,text,re.I)}


_ASSIGNMENT=re.compile(
    r"""(?<![\w.-])([\w-]+(?:\.[\w-]+)*)\s*=(?!=)\s*(?:"([^"\n]*)"|'([^'\n]*)'|([^\s,;、。'"]*))"""
)


def _conditions(d,e):
    from outcomes import orientation
    if not fits(d,e):return False
    original=d['evidence'][0].get('android')
    actual=e.get('android') or {}
    if original and any(original.get(k)!=actual.get(k) for k in ('android','model','kind')):
        return False
    stated=_directions(e.get('conditions',''))
    if stated and orientation(e) not in stated:return False
    need=_modes(d.get('conditions','')) | _modes(d.get('steps','')) | _modes(d.get('basis',''))
    observed=_modes(e.get('conditions','')) | _modes(e.get('steps','')) | _modes(e.get('basis',''))
    if not need.issubset(observed):return False
    # Copied requirements are not evidence for two contradictory modes.
    for a,b in [('wifi-on','wifi-off'),('airplane-on','airplane-off'),('online','offline'),
                ('signed-in','signed-out'),('dark','light')]:
        if {a,b}<=observed:return False
    for group in (('airplane-on','airplane-off'),('online','offline'),('signed-in','signed-out'),
                  ('keyboard','mouse','touch'),('dark','light'),('wifi','cellular','wifi-off','wifi-on')):
        if need.intersection(group) and observed.intersection(group)!=need.intersection(group):
            if group[0]=='wifi' and need.intersection(group)=={'wifi'} and observed.intersection(group)=={'wifi','wifi-on'}:
                continue
            return False
    # Explicit key/value constraints are structured even inside a free text
    # note. Preserve them without requiring identical wording or punctuation.
    def pairs(record):
        values={}
        for field in ('conditions','steps','basis'):
            text=unicodedata.normalize('NFKC',record.get(field,'')).casefold()
            for m in _ASSIGNMENT.finditer(text):
                key=m[1]
                value=next((v for v in m.groups()[1:] if v is not None),'')
                if m[4] is not None:value=value.rstrip('.。')
                if key in ('layout','布局') and value.strip() in ('compact','wide','narrow','宽屏','窄屏','紧凑','宽版'):
                    continue  # normalized by the layout selector and legacy reader
                values.setdefault(key,set()).add(value.strip())
        return values
    expected,actuals=pairs(d),pairs(e)
    if any(len(v)!=1 or '' in v for mapping in (expected,actuals) for v in mapping.values()):return False
    if any(actuals.get(k)!=v for k,v in expected.items()):return False
    return True


def _compatible(d,e):
    from outcomes import stamp
    base=d['evidence'][0]
    if e.get('intent')=='history':return 'history'
    if base.get('android') and not e.get('android'):return 'source'
    rel=relation(d,e)
    if rel is None:return 'unknown'
    if rel<=0:return 'older' if rel<0 else 'same'
    if base.get('android'):
        first=stamp(base)
        last=stamp(e)
        if not first or not last or not e.get('captured_at') or last<=first:return 'time'
    if e.get('conclusion')=='fixed' and problem(e):return 'clock'
    return ''


def same_target(e,target):
    """Use the same build identity for E01 and every later failure."""
    from outcomes import order
    if not target or e.get('intent')=='history':return False
    if e is target:return True
    if order(e,target)!=0:return False
    actual,chosen=e.get('android') or {},target.get('android') or {}
    return all(actual.get(k)==chosen.get(k) for k in ('android','model','kind'))


def coverage(d,target,active):
    from outcomes import orientation,order
    required=initial_directions(d)
    if not active or (d.get('decision') not in ('defect','rule_mismatch') and not required_layouts(d)):
        return '',required,()
    current=[e for e in active if e.get('intent')!='history']
    if not current:return 'history',required,required
    if not target:
        return ('older' if all(relation(d,e)==-1 for e in current) else 'unknown'),required,required
    error=_compatible(d,target)
    if error:return error,required,required
    matches=[e for e in current if e.get('conclusion')=='fixed' and
             same_target(e,target) and not _compatible(d,e)]
    if not matches and target.get('conclusion')!='fixed':return '',required,()
    good=[e for e in matches if _conditions(d,e)]
    missing=tuple(o for o in required if not any(orientation(e)==o for e in good))
    if outstanding(d,good,required):return 'conditions',required,missing
    if missing and any(orientation(e) in missing for e in matches):return 'conditions',required,missing
    if missing:return 'direction',required,missing
    if matches and not good:return 'conditions',required,missing
    return '',required,()


def layout_results(d,result=None,lang=None):
    """One build only. Describe observations; never grant or revoke closure."""
    from outcomes import resolve,orientation,valid_facts,stamp
    result=result or resolve(d)
    target=result.proof_target or result.target
    required=required_layouts(d)
    from facts16 import boundary,excluded,observation
    from outcomes import rounds
    lang=lang or language()
    outside=boundary(d,result,lang)
    if not required:
        from angles17 import directions
        if text:=directions(d,result,lang):return text
    if not target:return outside
    if not required and not outside:return ''
    zh=(lang or language())=='zh'
    def t(en,cn):return cn if zh else en
    def ref(e):return 'E%02d'%e['number'] if e.get('number') else t('draft','草稿')
    def why(e):
        issue=problem(e)
        if issue=='future':return t('evidence after signing','取证晚于签署')
        if issue:return t('time not verifiable','时间无法核验')
        if d.get('verification_invalid') or (not e.get('_draft14') and not valid_facts(d,e)):
            return t('facts changed','事实已更改')
        if _compatible(d,e):return t('check build or device','请核对版本或设备')
        if layout_of(e) in ('','unknown'):return t('layout unconfirmed','布局未确认')
        if layout_of(e) in required and not _conditions(d,e):return t('conditions differ','条件不符')
        return ''
    active=[e for e in result.active if same_target(e,target)]
    removed=[e for e in excluded(d,result) if same_target(e,target)]
    # Signed passes invalidated by editing are absent from active. A preview
    # may add a draft but must never infer that an old observation vanished.
    inactive=[e for e in rounds(d) if same_target(e,target) and e not in active and e not in removed]
    active.extend(inactive)
    if not required:
        return ' · '.join(filter(None,(*(observation(e,lang) for e in active),outside)))
    if not active:return outside
    issues={id(e):why(e) for e in active}
    # Lead with failing evidence, even when another layout was signed last.
    # A closed observation may remain visible in the history but is not an
    # open failure. A failed observation with a bad clock remains a risk.
    pending={id(e) for e in result.open}
    rows=[]
    def add(priority,label,text,refs=()):
        both=('' if zh else ' ').join((label,text))
        if refs:
            ids=', '.join(ref(e) for e in refs)
            both+=('（'+ids+'）') if zh else ' ('+ids+')'
        rows.append((priority,both))
    dirs=initial_directions(d)
    names={'portrait':t('Portrait','竖屏'),'landscape':t('Landscape','横屏'),'square':t('Square','方屏')}
    def cell(e):return layout_of(e) or 'unknown'
    for key in dict.fromkeys((*required,*(cell(e) for e in active))):
        seen=[e for e in active if (layout_of(e) or 'unknown')==key]
        extra=[orientation(e) for e in seen if dirs and orientation(e) not in dirs]
        for side in dict.fromkeys((*(dirs or ('',)),*extra)):
            group=[e for e in seen if not dirs or orientation(e)==side]
            label=layout_label(key,lang)
            if side:label+=' / '+names[side]
            if not group and any(cell(e)==key and (not dirs or orientation(e)==side) for e in removed):
                continue
            unresolved=[e for e in group if id(e) in pending]
            failures=[e for e in unresolved if e.get('conclusion')=='persists']
            passed=[e for e in group if e.get('conclusion')=='fixed' and not issues[id(e)]]
            if failures:
                add(0,label,t('failed','失败'),failures)
                if passed:add(1,label,t('conflicting pass','另有冲突通过记录'),passed)
            elif unresolved:
                not_seen=[e for e in unresolved if e.get('conclusion')=='cannot_reproduce']
                uncertain=[e for e in unresolved if e not in not_seen]
                if not_seen:add(1,label,t('not reproduced — fix unconfirmed','未复现，暂不能确认修复'),not_seen)
                if uncertain:add(1,label,t('inconclusive','尚无定论'),uncertain)
            elif passed:
                chosen=max(passed,key=lambda e:(stamp(e) is not None,stamp(e),e.get('number',0)))
                add(3,label,t('passed','通过'),[chosen])
            elif not group and key in required and key!='unknown':
                others=[e for e in rounds(d) if cell(e)==key and (not dirs or orientation(e)==side)
                        and e.get('version')==target.get('version') and not same_target(e,target)]
                if others:
                    add(2,label,t('unverified here · other device or historical record',
                                  '本条件未验证 · 仅有其他设备或历史记录'),others)
                else:add(2,label,t('not tested','未测'))
            elif not group and key=='unknown':
                add(1,label,t('check requirement','请核对初测要求'))
            for e in group:
                reason=issues[id(e)]
                if reason:add(1,label,t('invalid evidence','证据无效')+' · '+reason,[e])
    if outside:rows.append((4,outside))
    return ' · '.join(row for _,row in sorted(rows,key=lambda r:r[0]))


def gap_text(d,result=None,lang=None):
    from outcomes import resolve
    if result is None:result=resolve(d)
    if not result.gap:return ''
    if result.gap=='clock':return warning(result.target,lang)
    zh=(lang or language())=='zh'
    directions={'portrait':'竖屏','landscape':'横屏','square':'方屏'} if zh else {
                'portrait':'portrait','landscape':'landscape','square':'square'}
    missing=('、' if zh else ' / ').join(directions[i] for i in result.missing)
    version=initial_build(d) or '—'
    texts={
        'history':('Historical results only. Retest the current release.', '只有历史记录，请复测当前发布线。'),
        'older':(f'Earlier than {version}. Retest a later build.',f'早于初测 {version}，请复测更新构建。'),
        'same':(f'Same build as {version}. Check the release.',f'与初测 {version} 构建相同，请核对版本。'),
        'unknown':(f'Cannot establish a newer build than {version}. Check the release line.',
                   f'无法确认是否晚于初测 {version}，请核对发布线。'),
        'source':('Retest the original app on the same device.', '请在初测设备上复测原应用。'),
        'time':('Capture must follow the initial test. Check the evidence time.', '须在初测后取证，请核对证据时间。'),
        'conditions':('Check the original test conditions'+(' ('+missing+')' if missing else '')+'.',
                      '请核对初测条件'+('（'+missing+'）' if missing else '')+'。'),
        'direction':(f'Still needed on the target build: {missing}.',f'目标版本尚缺{missing}复测。'),
    }
    parts=[] if result.gap=='target' else [texts[result.gap][int(zh)]]
    if result.gap=='history' and result.scope and result.target and result.target.get('intent')=='history':
        parts=['固定目标为历史补录，请选择当前复测。' if zh else 'Pinned target is a historical entry. Select a current retest.']
    if result.gap in ('conditions','direction'):
        matrix=layout_results(d,result,lang)
        if matrix:
            parts=[matrix]
    from outcomes import orientation
    for old,passed in result.uncovered:
        side=directions.get(orientation(old),'')
        note=' '.join(old.get('conditions','').split())
        if side:
            for token in (side,orientation(old)):
                note=re.sub(r'^'+re.escape(token)+r'(?:$|\s*[/,，·、:：-]\s*)','',note,flags=re.I)
        ref='E%02d'%old['number'] if old.get('number') else ('条件' if zh else 'condition')
        layout=layout_of(old)
        label=' · '.join(filter(None,(ref,side,layout_label(layout,lang) if layout else '',note)))
        version=result.target['version']
        prev=passed['version']
        parts.append((f'{version} 尚缺复测（{label}）。上次通过为 {prev}。' if zh else
                      f'{version} needs a retest ({label}). Last passed on {prev}.'))
    return ' '.join(parts)


def preview_gap(d,entry):
    """No side effects. A preview may include earlier passes on this build."""
    from outcomes import resolve,Outcome
    if not d.get('evidence') or not entry.get('version','').strip():return ''
    item=dict(entry,conclusion=(entry.get('conclusion') or 'uncertain') if required_layouts(d) or entry.get('android') else 'fixed',_draft14=True)
    prev=resolve(d)
    if item.get('intent')=='history':
        return ('仅补录历史，不自动变更目标。' if language()=='zh' else 'Historical only. The target will not change.')
    if prev.target and (prev.scope or prev.target.get('intent')!='history'):
        from outcomes import order
        rel=order(item,prev.target)
        if (prev.scope and rel!=0) or rel==-1:
            return ('不会替换当前目标，请核对时间线。' if language()=='zh' else 'This will not replace the current target. Check the timeline.')
    from outcomes import target_review,valid_facts
    current=tuple(e for e in prev.active if e.get('intent')!='history' and
                  (e.get('conclusion')!='fixed' or valid_facts(d,e)))+(item,)
    gap,required,missing=coverage(d,item,current)
    if ((prev.scope or {}).get('override_initial') and (not required_layouts(d) or
            prev.scope.get('initial_layouts')==list(required_layouts(d)))):gap,missing='',()
    failed,uncovered=target_review(d,item,current,{id(e) for e in current if e is item or valid_facts(d,e)})
    if uncovered and not gap:gap='target'
    projected=Outcome('Pending','',item,failed,False,prev.scope,current,gap,required,missing,uncovered=uncovered)
    tip=gap_text(d,projected)
    if required_layouts(d) or item.get('android'):
        facts=layout_results(d,projected)
        if facts and facts not in tip:tip=' '.join(filter(None,(facts,tip)))
        if tip:tip=('签署后 · ' if language()=='zh' else 'If signed · ')+tip
    return tip
