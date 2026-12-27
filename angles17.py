"""Customer-facing direction facts. Only outcomes can grant verification.

The absence of a qualifying pass is not the absence of a test. Consult the
signed observations (including ineligible evidence), but use the resolver's
open set to decide which failures are still current. Never fold devices,
builds, excluded observations or historical work into the current set.
"""
import outcomes
from chronology10 import problem
from facts16 import boundary, excluded, observation
from coverage7 import same_target, initial_directions, _conditions, _compatible


def pinned_failure(d,result):
    # Keep a reviewer-selected failed round open, but distinguish that
    # decision from a later valid observation under the same conditions.
    target=result.target
    if not (result.scope and target and target.get('android') and
            target.get('conclusion')=='persists' and target in result.open and
            outcomes.valid_facts(d,target)):return False
    return any(e.get('conclusion')=='fixed' and same_target(e,target)
               and not _compatible(d,e) and _conditions(d,e)
               and outcomes.valid_facts(d,e) and outcomes._replaces(d,e,target)
               for e in result.active)


def directions(d, result, lang):
    zh = lang == 'zh'
    def t(en, cn): return cn if zh else en
    def ref(e):
        return 'E%02d' % e['number'] if e.get('number') else t('draft', '草稿')
    def key(e):
        return e.get('uid') or id(e)
    def side(e):
        return outcomes.orientation(e)
    labels = {'portrait': t('Portrait','竖屏'), 'landscape': t('Landscape','横屏'),
              'square': t('Square','方屏')}
    def label(e):
        return labels.get(side(e), t('Test','本轮'))
    def reason(e):
        clock = problem(e)
        if clock == 'future': return t('captured after signing','采集晚于签署')
        if clock: return t('unverifiable time','时间无法核验')
        if d.get('verification_invalid') or not (e.get('_draft14') or outcomes.valid_facts(d,e)):
            return t('facts changed','测试事实已更改')
        if _compatible(d,e) == 'time': return t('check capture time','请核对采集时间')
        return ''
    required = initial_directions(d)
    target = result.proof_target or result.target
    # A landscape desktop crop does not declare an orientation requirement.
    if not required and not any(e.get('android') for e in result.active):
        return ''
    removed = {key(e) for e in excluded(d,result)}
    signed = {key(e):e for e in outcomes.rounds(d)}
    signed.update((key(e),e) for e in result.active)
    included = [e for uid,e in signed.items() if uid not in removed]
    here = [e for e in included if same_target(e,target)]
    current = {key(e) for e in result.open}
    parts = []
    def add(rank,text):
        parts.append((rank,text))
    def line(e,text):
        return label(e) + ('' if zh else ' ') + text + ('（'+ref(e)+'）' if zh else ' ('+ref(e)+')')
    # An open observation outside this target remains a risk but says
    # nothing about the outcome on this build/device.
    for e in result.open:
        if same_target(e,target): continue
        note = observation(e,lang,version=True)
        if reason(e): note += ' · ' + reason(e)
        if e.get('intent') == 'history':
            add(1,note+t(' — historical entry','，历史补录'))
        else:
            add(1,note+t(' — unresolved in a different build or environment','，其他版本或环境仍待核实'))
    for e in included:
        if e in here or key(e) in current or not problem(e):continue
        add(1,e.get('version','')+' '+line(e,t('has insufficient evidence','证据有效性不足'))+' · '+reason(e))
    pinned=pinned_failure(d,result)
    groups = {}
    for e in here:
        groups.setdefault(side(e),[]).append(e)
    for angle,group in groups.items():
        passes = []
        for e in group:
            why = reason(e)
            if why:
                add(1,line(e,t('has insufficient evidence','证据有效性不足'))+' · '+why)
            elif key(e) in current:
                verdict = e.get('conclusion')
                if verdict == 'persists':
                    if pinned and e is result.target:
                        add(0,line(e,t('has a pinned failure','有固定的失败记录'))+t(' — review the later pass','，请核对后续通过记录'))
                    else:
                        add(0,line(e,t('still fails','仍失败')))
                elif verdict == 'cannot_reproduce':
                    add(1,line(e,t('was not reproduced','未复现'))+t(' — fix unconfirmed','，暂不能确认修复'))
                else:
                    add(1,line(e,t('is inconclusive','尚无定论')))
            elif e.get('conclusion') == 'fixed':
                if _compatible(d,e) or not _conditions(d,e):
                    add(2,line(e,t('passed','已通过'))+t(' — different build or conditions','，版本或条件不符'))
                else:
                    passes.append(e)
        if passes:
            newest=max(passes,key=lambda e:(outcomes.stamp(e) is not None,outcomes.stamp(e),e.get('number',0)))
            conflicting=any(key(e) in current and outcomes.condition(e)==outcomes.condition(newest) for e in group)
            text=line(newest,t('also has a conflicting pass','另有冲突通过记录') if conflicting and not pinned else t('passed','已通过'))
            if any(key(e) in current and outcomes.condition(e)!=outcomes.condition(newest) for e in group):
                text+=t(' — different conditions','，测试条件不同')
            add(3,text)
    if target:
        for angle in required:
            if angle in groups: continue
            if any(side(e)==angle and same_target(e,target) for e in excluded(d,result)): continue
            name=labels[angle]
            if (result.scope or {}).get('override_initial'):
                add(2,name+t(' was not tested and is outside the approved scope','未测，本次签署已排除'))
                continue
            if result.gap in ('older','unknown','same','source','history'):continue
            other=[e for e in included if side(e)==angle and e.get('version')==target.get('version')]
            if other:
                add(2,name+t(' is unverified here — different environment or historical record','在本条件下未验证，仅有其他环境或历史记录'))
            else:
                add(2,t('Still needed on the target build: '+angle,'目标版本尚缺'+name+'复测'))
    # A historical observation may explain the missing test. It is never
    # substituted for current evidence. Do not revive a superseded failure.
    for angle in dict.fromkeys(side(e) for e in included):
        if not angle or angle in groups:continue
        old=[e for e in included if side(e)==angle and (not target or
             outcomes.order(target,e)==1 or e.get('intent')=='history')]
        latest=[e for e in old if all(outcomes.order(e,b) in (0,1) for b in old)]
        if latest and all(e.get('conclusion')=='fixed' and not reason(e) for e in latest):
            add(4,observation(latest[-1],lang,version=True)+t(' — historical only, unverified on this build','，仅为历史通过，当前版本尚未验证'))
    outside=boundary(d,result,lang)
    if outside:add(5,outside)
    if not parts:return ''
    return t('. ','，').join(s for _,s in sorted(parts,key=lambda p:p[0]))+t('.','。')
