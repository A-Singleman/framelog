"""Provenance for Android screenshots. Raw device serials never enter the workspace."""
import hashlib
from copy import deepcopy
from i18n import tr
from engine import QImage, normalize
from workspace import confirmed, evidence, subset, FACTS

SOURCE = 'Android ADB'

def error():
    return ValueError(tr('The Android source changed. Reopen the original issue or create a new one.',
                         'Android 来源已变化。请重新打开原记录或另建问题。'))


def device_key(target, uid):
    # Opaque per-issue binding. Avoid stable cross-client device identifiers.
    instance = (target._avd or target.device.transport_id) if target.kind=='emulator' else ''
    parts = (uid, target.kind, target.model, target.device.serial, target._profile, target.device._endpoint, instance)
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def build_name(t):
    if t.version_code:
        return f'{t.version} ({t.version_code})' if t.version else f'#{t.version_code}'
    return t.version


def environment(a):
    suffix='AVD' if a['kind']=='emulator' else 'ADB'
    return ' · '.join((a['model'] or 'Android', 'Android '+(a['android'] or '—'),
                      suffix, f"{a['width']}×{a['height']}", a['package']))


def snapshot(row, doc):
    return row, doc.get('project'), doc.get('revision'), deepcopy(doc.get('receipt')), tuple(e['uid'] for e in doc['evidence'])


def first_mobile(d):
    return next((e['android'] for e in d['evidence'] if 'android' in e),None)


def validate_target(d,target):
    existing=first_mobile(d)
    if existing:
        if target.package!=existing['package'] or device_key(target,d['evidence'][0]['uid'])!=existing['device']:
            raise ValueError(tr('Different app or device. Start a separate issue for this test.',
                                '应用或设备和原取证不符。请为这次测试新建问题。'))


def validate_mobile(d):
    first=None
    for e in d['evidence']:
        a=e.get('android')
        if a is None and e.get('source')!=SOURCE:continue
        if (not isinstance(a,dict) or e.get('source')!=SOURCE or
            not all(a.get(k) for k in ('package','device','width','height','digest','issue','primary','taken')) or
            a['primary']!=d['evidence'][0]['uid'] or
            a['taken']!=e.get('captured_at',e['time']) or
            (a['version'] and a['version']!=e['version']) or e['environment']!=environment(a)):
            raise error()
        if first and (a['device'],a['package'],a['issue'])!=(first['device'],first['package'],first['issue']):
            raise error()
        first=a
        if e['kind']=='initial' and (d['environment']!=e['environment'] or d['version']!=e['version']):
            raise error()


def validate_attachment(i, entry, im):
    a=entry.get('android')
    if a and (i!=a['issue'] or (im.width(),im.height())!=(a['width'],a['height']) or
              pixel_hash(im)!=a['digest']):
        raise error()


def pixel_hash(im):
    canonical=im.convertToFormat(QImage.Format_RGB32)
    return hashlib.sha256(canonical.constBits()).hexdigest()


def check_changes(i,old,d):
    sources={e['uid']:e.get('android') for e in old['evidence']+old.get('archived',[])}
    for e in d['evidence']+d.get('archived',[]):
        a=e.get('android')
        if e['uid'] in sources and a!=sources[e['uid']]:raise error()
        if a and a['issue']!=i:raise error()


def append_capture(studio, expected, shot, stamp):
    # Commit the staged copy, not the live board. No implicit project confirmation.
    row=studio.current
    if studio.dirty or expected!=snapshot(row,studio.data) or not confirmed(studio.data):
        raise error()
    if snapshot(row,studio.store.current(row))!=expected:raise error()
    d=deepcopy(studio.data)
    t=shot.target
    validate_target(d,t)
    im=normalize(QImage.fromData(shot.png,'PNG'))
    if (im.width(),im.height())!=(shot.width,shot.height):raise error()
    supplement=bool(d['evidence'])
    e=evidence('capture' if supplement else 'initial',pending=supplement,source=SOURCE,
               version=build_name(t),time=stamp,captured_at=stamp)
    uid=d['evidence'][0]['uid'] if supplement else e['uid']
    a=dict(issue=row,primary=uid,device=device_key(t,uid),package=t.package,
           model=t.model,android=t.android,kind=t.kind,version=build_name(t),version_name=t.version,
           build=t.version_code,width=shot.width,height=shot.height,
           system_bars=len(shot.redactions),digest=pixel_hash(im),taken=stamp)
    e.update(android=a,environment=environment(a))
    if not supplement:
        if d['reviewer'] or d['decision']!='needs_context':
            d['history'].append(subset(d,FACTS+('reviewer','decided_at','reason')))
            d.update(decision='needs_context',reviewer='',decided_at='',quantity={},reason='',reason_user=False)
        d.update(version=e['version'],environment=e['environment'])
    d['evidence'].append(e)
    studio.store.save(row,d,[*studio.images,im])
    studio.show_case(row)
    studio.bind(len(d['evidence'])-1)
    if not supplement:
        if not build_name(t):studio.fields['version'].setFocus()
        elif not d['title'].strip():studio.fields['title'].setFocus()
    studio.feedback(tr('Local candidate only. Use as a comparison or start a retest.',
                       '仅存为本机候选。可采用为对照或发起复测。') if supplement else
                    tr('Android screenshot saved. Check the app details and any private content.',
                       'Android 初测已保存。请核对应用信息与隐私内容。'))
