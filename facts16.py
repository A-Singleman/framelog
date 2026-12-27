"""Read-only views of signed observations. Never use a display row as proof."""
from dataclasses import replace
import outcomes
from layout11 import layout_of, layout_label, required_layouts
from chronology10 import problem
from i18n import language


def limited(result):
    scope=result.scope or {}
    return bool(scope.get('override_initial') or scope.get('excluded'))


def excluded(d,result):
    outside=set((result.scope or {}).get('excluded',()))
    return tuple(e for e in outcomes.rounds(d) if e.get('uid') in outside)


def ref(e):
    return 'E%02d'%e['number'] if e.get('number') else '—'


def observation(e,lang,*,version=False):
    zh=lang=='zh'
    def t(en,cn):return cn if zh else en
    layout=layout_of(e)
    side=outcomes.orientation(e) if e.get('android') or not layout else ''
    angle={'portrait':t('Portrait','竖屏'),'landscape':t('Landscape','横屏'),'square':t('Square','方屏')}
    label=' / '.join(filter(None,[
                    layout_label(layout,lang) if layout else '',angle.get(side)]))
    if version:label=(e['version']+' '+label).strip()
    verdict={'persists':t('failed','失败'),'fixed':t('passed','通过'),
             'cannot_reproduce':t('not reproduced','未复现')}.get(e.get('conclusion'),t('inconclusive','尚无定论'))
    name=('' if zh else ' ').join(filter(None,(label,verdict)))
    return name+('（'+ref(e)+'）' if zh else ' ('+ref(e)+')')


def boundary(d,result,lang):
    from coverage7 import same_target
    parts=[]
    for e in excluded(d,result):
        note=observation(e,lang,version=not same_target(e,result.target))
        if problem(e) or not outcomes.valid_facts(d,e) or d.get('verification_invalid'):
            note+=' · '+('证据无效' if lang=='zh' else 'invalid evidence')
        if e.get('intent')=='history':
            note+=' · '+('历史记录' if lang=='zh' else 'historical')
        elif not same_target(e,result.target):
            note+=' · '+('其他构建或设备' if lang=='zh' else 'different build or device')
        parts.append(note+('，本次签署已排除' if lang=='zh' else ' — excluded from this sign-off'))
    return ' · '.join(parts)


def before_review(d,item,lang=None):
    """Reconstruct the view immediately before this signature, not today's active set.

    Included + excluded is the validated prefix of signed IDs at this review.
    A change of facts invalidates inference: fall back to literal signed rows.
    """
    from coverage7 import layout_results,gap_text
    lang=lang or language()
    known=set(item['included']+item['excluded'])
    entries=[e for e in outcomes.rounds(d) if e.get('uid') in known]
    changes=d['scope_history']
    pos=next(i for i,x in enumerate(changes) if x is item or x==item)
    prior=dict(d,evidence=[d['evidence'][0],*entries],scope_history=changes[:pos],
               status=item.get('previous_status','Pending'))
    chosen=item.get('previous_target')
    original=outcomes.decision(prior)
    prefix=original.target or {}
    if (item['scenario']!=d.get('scenario_revision',0) or
        ('previous_target' in item and chosen!=prefix.get('uid'))):
        return ' · '.join(observation(e,lang,version=True) for e in entries)
    # Exclude unrelated coverage deficits from the E01 exception explanation.
    original=replace(original,uncovered=())
    matrix=layout_results(prior,original,lang)
    gap=gap_text(prior,original,lang)
    parts=[prefix.get('version','')]
    if matrix:parts.append(matrix)
    if gap and gap!=matrix:parts.append(gap)
    if not matrix and not gap:
        parts.extend(observation(e,lang,version=True) for e in original.active)
    return ' · '.join(filter(None,parts))


def previous_passes(d,result,lang):
    """Only a comparable, unambiguous earlier pass. Never count it on this build."""
    from coverage7 import same_target,_conditions,_compatible
    target=result.target
    if not target or not required_layouts(d):return ''
    history=[]
    for layout in required_layouts(d):
        rows=[e for e in outcomes.rounds(d) if layout_of(e)==layout]
        if any(same_target(e,target) for e in rows):continue
        past=[e for e in rows if outcomes.order(target,e)==1]
        latest=[e for e in past if all(outcomes.order(e,b) in (0,1) for b in past)]
        if not latest or not all(e['conclusion']=='fixed' and not problem(e)
            and outcomes.valid_facts(d,e) and _conditions(d,e) and not _compatible(d,e)
            and not d.get('verification_invalid') for e in latest):continue
        history.append(observation(latest[-1],lang,version=True))
    if not history:return ''
    return ' · '.join(history)+('，仅为历史结果，当前版本尚未验证' if lang=='zh' else
                               ' — historical only, unverified on this build')


def describe(d,result,lang=None):
    from coverage7 import layout_results
    lang=lang or language()
    return ' · '.join(filter(None,(layout_results(d,result,lang),previous_passes(d,result,lang))))
