"""Per-observation eligibility. No wall-clock, scope or next signature is consulted."""
from datetime import datetime, timedelta, timezone
from i18n import language


def instant(value):
    """Only offset-aware instants can participate in the live evidence clock."""
    try:
        t=datetime.fromisoformat(value)
        if t.tzinfo is not None:
            return t.astimezone(timezone.utc)
    except (ValueError,TypeError,OverflowError,OSError):
        pass
    return None


def local_frame_order(e,signed):
    """Legacy local recording frames can carry an unzoned wall time.

    UTC offsets must be strictly between -24h and +24h. If *every*
    possible offset places the frame before signing the ordering is
    proven, but no exact instant can be inferred for other comparisons.
    Never transfer this bound to imports, Android or missing signatures.
    """
    if (not e.get('batch_uid') or e.get('android') or 'imported_at' in e
            or e.get('source') in ('Import','Clipboard') or signed is None):return 'invalid'
    try:
        value=e['captured_at']
        local=datetime.fromisoformat(value)
        if local.tzinfo is not None or len(value)<16 or value[10] not in ('T',' '):return 'invalid'
        distance=signed.replace(tzinfo=None)-local
        if distance>=timedelta(days=1):return ''
        if distance<=-timedelta(days=1):return 'future'
    except (KeyError,TypeError,ValueError,OverflowError):pass
    return 'invalid'


def problem(e):
    """Validate both provenance fields when present, never invent a capture time."""
    if not e or e.get('pending') or e.get('kind') not in (None,'retest'):return ''
    signed=instant(e.get('time'))
    keys=[k for k in ('captured_at','imported_at') if k in e]
    if e.get('android') and 'captured_at' not in keys:return 'invalid'
    # Legacy standalone report documents have no workspace identity.
    # Their explicit local timestamps can be compared on the same naive
    # clock only. Do not apply the PC's current offset to either value.
    legacy=not (e.get('uid') or e.get('intent') or e.get('android') or e.get('facts'))
    if legacy and signed is None:
        try:
            end=datetime.fromisoformat(e.get('time'))
            bounds=[datetime.fromisoformat(e[k]) for k in keys]
            if end.tzinfo is None and all(t.tzinfo is None for t in bounds):
                return 'future' if any(t>end for t in bounds) else ''
        except (ValueError,TypeError,OverflowError):pass
    if signed is None:return 'invalid'
    for key in keys:
        observed=instant(e[key])
        if observed is None:
            return local_frame_order(e,signed) if key=='captured_at' else 'invalid'
        if observed>signed:return 'future'
    return ''


def warning(e,lang=None):
    issue=problem(e)
    if not issue:return ''
    zh=(lang or language())=='zh'
    tag=f"E{e['number']:02d}" if e.get('number') else ('本轮' if zh else 'This round')
    fields=[('captured_at','Captured','采集'),('imported_at','Imported','导入'),('time','Signed','签署')]
    old_import=e.get('source') in ('Import','Clipboard') and e.get('adopted_from') and not e.get('android')
    if old_import:fields[0]=('captured_at','Imported','导入')
    times=' · '.join((cn if zh else en)+' '+str(e.get(k) or '—') for k,en,cn in fields
                      if k in e or k=='time' or (k=='captured_at' and e.get('android')))
    if issue=='future':
        imported=old_import or ('imported_at' in e and
                    ('captured_at' not in e or (instant(e.get('imported_at')) is not None and
                     instant(e.get('time')) is not None and instant(e['imported_at'])>instant(e['time']))))
        reason=(('导入晚于签署' if imported else '采集晚于签署') if zh else
                ('Imported after signing' if imported else 'Captured after signing'))
    else:reason='时间缺失或无法比较' if zh else 'Missing or incomparable timestamps'
    if e.get('conclusion')=='fixed':
        effect='不作结案依据。' if zh else 'Not valid for closure.'
    else:
        effect='保留实测结果。' if zh else 'Observation retained.'
    return f'{tag} · {reason}. {effect} {times}' if not zh else f'{tag} · {reason}，{effect} {times}'


def warnings(d,lang=None):
    return '\n'.join(filter(None,(warning(e,lang) for e in d['evidence'] if e.get('kind')=='retest')))
