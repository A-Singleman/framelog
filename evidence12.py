"""Navigation only. The signed outcome and active scope always come from resolve()."""
from datetime import datetime, timezone
from chronology10 import problem
from coverage7 import _conditions, _compatible, same_target
from layout11 import required_layouts, layout_of
from outcomes import _replaces, orientation, stamp, valid_facts


def closing_images(d, outcome):
    """One effective witness per obligation, preferring a valid selected target.

    Exclude stale signatures, historical supplements, superseded passes and
    anomalous timestamps even if they are the last entries in the filmstrip.
    """
    target=outcome.proof_target
    if outcome.status!='Verified' or not target or not d.get('evidence'):return ()
    active=[e for e in outcome.active if not e.get('pending') and e.get('intent')!='history']
    passes=[e for e in active if e.get('conclusion')=='fixed' and not problem(e)
            and same_target(e,target) and valid_facts(d,e)]
    if not passes:return ()
    # Match the outcome engine's preferred reference first, then the newest
    # valid observation on the same build for each remaining requirement.
    passes.reverse()
    passes.sort(key=lambda e:(e is target,stamp(e) or datetime.min.replace(tzinfo=timezone.utc)),reverse=True)
    selected=set()
    def include(match):
        found=next((e for e in passes if match(e)),None)
        if found is not None:selected.add(found['uid'])
    if (outcome.scope or {}).get('override_initial'):
        include(lambda e:e is target)
    else:
        for layout in required_layouts(d) or ('',):
            for side in outcome.required or ('',):
                include(lambda e:not _compatible(d,e) and _conditions(d,e)
                        and (not layout or layout==layout_of(e)) and (not side or side==orientation(e)))
    base=d['evidence'][0]
    for old in active:
        if old.get('conclusion')!='fixed':
            include(lambda e:_replaces(d,e,old) and (not base.get('android')
                    or bool(e.get('captured_at') and stamp(e) and stamp(base) and stamp(e)>stamp(base))))
    if not selected:
        # A signed scope may have no structured initial conditions.
        include(lambda e:e is target)
    pos={e['uid']:i for i,e in enumerate(d['evidence'])}
    return tuple(pos[e['uid']] for e in passes if e['uid'] in selected)
