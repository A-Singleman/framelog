"""Evidence references persist across sorting, filtering, archiving and adoption."""
import hashlib
import json

SCENARIO = ('project','version','environment','steps','basis_type','basis',
            'conditions','expected','actual','quantity')


def scenario(d):
    primary = d['evidence'][0]['uid'] if d['evidence'] else None
    facts = [primary, d.get('scenario_revision', 0), *(d.get(k) for k in SCENARIO)]
    if d.get('layout'):facts.append({'layout':d['layout']})
    return hashlib.sha256(json.dumps(facts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def usable(d, entry):
    return bool(d['evidence'] and (entry.get('pending') or entry['kind']=='control')
                and entry.get('anchor') == scenario(d))


def code(e, index):
    if e.get('pending'):
        return 'C%02d' % e.get('candidate_number', index+1)
    return 'E%02d' % e.get('number', index+1)


def assign(d, legacy=False):
    """Honor positional references from RC2. Never fill gaps created by retiring a frame."""
    all_entries = d['evidence'] + d.get('archived', [])
    for field in ('number', 'candidate_number'):
        counter = 'last_'+field
        last = max([d.get(counter,0)] + [e.get(field,0) for e in all_entries])
        for j, entry in enumerate(d['evidence']):
            private = bool(entry.get('pending'))
            if (field=='candidate_number') != private or field in entry:
                continue
            if legacy and not private:
                entry[field]=j+1
            elif not j:
                entry[field]=1
            else:
                entry[field]=last+1
            last=max(last,entry[field])
        d[counter]=last
    validate_ids(d)


def validate_ids(d):
    used=set()
    for j,e in enumerate(d['evidence']):
        private=bool(e.get('pending'))
        n=e.get('candidate_number' if private else 'number',j+1)
        if (type(n) is not int or n<=0 or (not j and n!=1) or
                (private and 'number' in e) or (private,n) in used):
            raise ValueError('证据编号冲突，请重新载入核对。')
        used.add((private,n))


def transition(old,d):
    """Check provenance on the write boundary, including non-UI saves."""
    if d.get('scenario_revision',0)!=old.get('scenario_revision',0):
        raise ValueError('初测条件已变化，请重新打开记录。')
    # v1/v2 upgrades keep the original entry arrays byte-compatible until
    # their first edit. Materialize the old order before moving any frame.
    assign(old,legacy=True)
    slots={e['uid']:e for e in old['evidence']}
    for e in d['evidence']+d['archived']:
        source=slots.get(e['uid'])
        if source is None:continue
        for key in ('number','candidate_number'):
            if key in source:e.setdefault(key,source[key])
        if source.get('pending') and (source.get('had_mask') or any(m[0]=='mask' for m in source['marks'])):
            e['had_mask']=True
        if e.get('had_mask') and not e.get('pending') and source.get('pending'):
            d['review_required']=True
    same=scenario(old)==scenario(d)
    previous={e['uid']:e for e in old['evidence']}
    retired={e['uid'] for e in old.get('archived',[])}
    active={e['uid'] for e in d['evidence']}
    if retired & active:
        raise ValueError('归档图片不可直接恢复为当前证据')
    removing_private=any(e.get('pending') and uid not in active for uid,e in previous.items())
    if not same:
        d['scenario_revision']=old.get('scenario_revision',0)+1
    current=scenario(d)
    for e in d['evidence']:
        prior=previous.get(e['uid'])
        if not prior:
            if removing_private and not e.get('pending') and e['kind']!='initial':
                raise ValueError('候选图更换后仍须单独采用')
            if e.get('pending') or e['kind']=='control':
                if e.get('anchor',current)!=current:
                    raise ValueError('图片属于早先的初测条件，请重新取证。')
                e['anchor']=current
            continue
        if prior.get('anchor')!=e.get('anchor'):
            raise ValueError('不能更改证据来源')
        if any(k in prior and prior[k]!=e.get(k) for k in ('number','candidate_number')):
            raise ValueError('不能重编号已有证据')
        if prior['kind']!=e['kind'] or bool(prior.get('pending'))!=bool(e.get('pending')):
            if not (same and usable(old,prior) and not e.get('pending')
                    and e.get('adopted_from')==prior['uid']
                    and (e['kind']=='retest' or (prior.get('pending') and e['kind']=='control'))):
                raise ValueError('请核对初测条件并明确采用当前候选。')
    for field in ('last_number','last_candidate_number'):
        d[field]=old.get(field,0)
    assign(d)


def init_sources(d):
    assign(d)
    for e in d['evidence']:
        if e.get('pending') or e['kind']=='control':
            e.setdefault('anchor',scenario(d))


def upgrade_rc2(d):
    # A pending frame has no reliable scenario provenance in v3. Keep it local.
    # A control after an archived candidate might be an accidental RC2 promotion.
    suspect=any(e.get('pending') for e in d.get('archived',[]))
    assign(d, legacy=True)
    for e in d['evidence']:
        if e.get('pending') or e['kind']=='control':
            e.pop('anchor',None)
        if suspect and e['kind']=='control':
            e.update(kind='capture',pending=True,former_code='E%02d'%e.pop('number'))
            d['internal_hint']='旧库中有无法确认来源的对照图，已保留为本机候选。请核对后重新取证。'
    assign(d)

    # Preserve potentially inherited RC2 names only in the local decision trail.
    # Use the same complete signed fields as ordinary edits. In pre-layout
    # rows the explicit null records that no layout was attested.
    from workspace import FACTS
    changed=FACTS+('reason',)
    reset=False
    for previous in reversed(d.get('history',[])):
        if not d.get('reviewer') or d['reviewer'].strip()!=previous.get('reviewer','').strip():break
        if any(previous.get(k)!=d.get(k) for k in changed):
            reset=True
            break
    if reset:
        d['history'].append({k:d.get(k) for k in changed+('reviewer','decided_at')})
        d.update(decision='needs_context',reviewer='',decided_at='',reason='',reason_user=False,
                 internal_hint='旧版有变更后沿用的署名，已保留本机历史。请重新核对判断并署名。')
    baseline_changed=any(x['kind']=='initial' for x in d.get('archived',[]))
    uncertain=[]
    for e in d['evidence']:
        if e['kind']=='retest' and e.get('captured_at') and (
                baseline_changed or suspect or not e['steps'].startswith(d['steps'].rstrip())):
            uncertain.append(e)
    if uncertain:
        d['archived'].extend(uncertain)
        d['evidence']=[e for e in d['evidence'] if e not in uncertain]
        d['internal_hint']='旧版复测图片无法确认对应当前初测，已保留本机归档。请重新复测。'
    if uncertain or (reset and any(e['kind']=='retest' for e in d['evidence'])):
        d['legacy_status_rc2']=d['status']
        d['verification_invalid']=True
        d['status']='Pending'
