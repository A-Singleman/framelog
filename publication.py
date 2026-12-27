"""Client-ready, local-only PDFs and Markdown from a validated case snapshot.

Only flattened pixels and a fixed list of client-facing fields leave the project.
All archive names come from numeric IDs, never from customer text. The paired
writers share the same flow, so the preview and the archive carry the same facts.
"""
from collections import Counter
from dataclasses import replace
from datetime import date
from hashlib import sha256
from io import BytesIO
from math import ceil
import os
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QMarginsF, QRect, QThread, Qt
from PySide6.QtGui import (QColor, QFontDatabase, QFontMetricsF, QImage, QPageLayout,
                           QPageSize, QPainter, QPdfWriter)

from engine import LEVEL, VERSION, compare, flattened, font, image_bytes, region
from pdf_navigation import navigate
import outcomes
import chronology10
from layout11 import layout_of, layout_label, missing_layouts
from outcomes import orientation, resolve


NAMES = {
    'needs_context': ('Observation / Needs clarification', '观察 / 待确认'),
    'matches': ('Matches rule', '与规则相符'),
    'rule_mismatch': ('Rule mismatch', '与规则不符'),
    'defect': ('Confirmed defect', '已确认缺陷'),
    'not_defect': ('Not a defect', '非缺陷'),
    'Draft': ('Draft', '草稿'), 'Recorded': ('Recorded', '已记录'),
    'Pending': ('Pending retest', '待复测'), 'Verified': ('Verified', '已验证'),
    'Reopened': ('Reopened', '重开'),
    'Low': ('Low', '低'), 'Medium': ('Medium', '中'),
    'High': ('High', '高'), 'Critical': ('Critical', '严重'),
    'unspecified': ('Requirement unspecified', '需求未说明'),
    'requirement': ('Requirement', '需求'),
    'interface': ('Interface commitment', '产品界面明确承诺'),
    'customer': ('Customer confirmation', '客户确认'),
    'inference': ('Inference / unverified history', '推断 / 待核实历史'),
    'initial': ('Initial test', '初测'), 'control': ('Control', '普通对照'),
    'capture': ('Capture', '补充取证'), 'retest': ('Retest', '复测'),
    'fixed': ('Fixed', '已修复'), 'persists': ('Still failing', '仍有问题'),
    'cannot_reproduce': ('Cannot reproduce', '无法复现'),
    'uncertain': ('Inconclusive', '无法判断'),
    'sku_pieces': ('Pieces of the selected SKU', '同一商品的件数'),
    'cart_badge_unknown': ('Cart-wide badge / unit unknown', '购物车总角标 / 单位不明'),
}


# RC1 stored these four notices in the same field as customer questions.
# New records keep an explicit authorship flag and a separate internal_hint.
_INTERNAL = {
    '已补充证据，请复核。', '初测已变更，请核对判断。',
    '测试条件或结果已修改，请重新核对。', '旧版记录，请补充预期依据并复核截图。',
}
_QUANTITY = {
    '请核对同一商品的件数，购物车总角标不能作为单品数量。':
        'What does the cart badge count, and how many pieces of this item were in the cart?',
    '缺少规则来源，请核对件数和销售单位。':
        'Which sales unit and piece count apply? Please share the relevant rule.',
    '请确认版本适用，排除活动、起订或其他规则冲突。':
        'Does this rule apply to the tested version, including promotions and minimum orders?',
    '请核对初值及计量单位。': 'What were the starting quantity and unit?',
    '请核对实际件数及计量单位。': 'What were the final quantity and unit?',
    '请核对操作量及计量单位。': 'What quantity and unit were selected?',
    '请核对每单位件数及计量单位。': 'How many pieces make up one sales unit?',
}
_SOURCES = {
    'Import': ('Import', '导入'), 'Clipboard': ('Clipboard', '粘贴'),
    'Legacy import': ('Legacy import', '旧版导入'),
    '指定窗口': ('Window capture', '指定窗口'),
    '演练商店 · 合成样本': ('Demo store (synthetic)', '演练商店 · 合成样本'),
    'Synthetic': ('Synthetic', '合成样本'),
}


class Labels:
    def __init__(self, language):
        if language not in ('en', 'zh'):
            raise ValueError('模板语言应为 en 或 zh')
        self.zh = language == 'zh'
        self.labels = set()

    def __call__(self, en, zh):
        value = zh if self.zh else en
        self.labels.add(value)
        return value

    def name(self, key):
        return self(*NAMES[key]) if key in NAMES else str(key or '')

    def value(self, v):
        if v is None or not str(v).strip():
            return self('Not specified', '未说明')
        return str(v).strip()

    def category(self, d):
        value = d.get('category')
        if value == '功能' and not d.get('category_user'):
            return self('Functional', '功能')
        return self.value(value)

    def steps(self, value):
        # Recognize only complete capture-event lines, including the legacy
        # marker. A timestamp with user commentary is always left intact.
        return re.sub(r'(?m)^(\+\d{2,}:[0-5]\d\.\d)  (?:◉|已留图)(?=\r?$)',
                      r'\1  ' + self('Screenshot captured', '已留图'), value)

    def reason(self, d):
        reason = d.get('reason', '').strip()
        if d.get('reason_user'):
            return reason
        if reason in _INTERNAL:
            return ''
        match = re.fullmatch(r'(\d+ \+ \d+ × \d+ = \d+)，实际 (\d+)。', reason)
        if match and d['decision'] == 'needs_context':
            # A calculation alone is not a question to the customer.
            return ''
        if self.zh:
            return reason
        if reason in _QUANTITY:
            return _QUANTITY[reason]
        if match:
            return f'{match[1]}. Observed {match[2]}.'
        return reason

    def question(self, d):
        return self.reason(d) or self(
            'Please confirm the applicable rule, expected result and conditions.',
            '请确认当前版本适用的业务规则、预期结果与前提条件。')

    def historical(self):
        return self('A new retest is required. Prior conclusions apply only to the tests recorded below.',
                    '当前记录需要重新复测。历史结论仅适用于当时的测试。')


def client_question(d, language='en'):
    """The explicit question for preflight, without a generic fallback."""
    return Labels(language).reason(d) if d['decision'] == 'needs_context' else ''


def _open(d):
    return d['status'] != 'Verified' and (d['status'] in ('Pending', 'Reopened') or
                                          d['decision'] not in ('matches', 'not_defect'))


def _priority(record):
    i, _, _, d = record
    level = d['severity']
    return not _open(d), -LEVEL.index(level) if level in LEVEL else 1, i


def _client_view(d):
    # Resolve only the numbered, formal evidence. Don't let unselected local
    # candidates, appendix order or stale stored status drive an overview.
    clean = dict(d, evidence=[e for e in d['evidence'] if not e.get('pending')])
    result = resolve(clean)
    # A valid resolution may coexist with a problematic round. Preserve
    # every signed observation, including historical and excluded rounds.
    timing = {e['number']: e for e in clean['evidence']
              if e['kind'] == 'retest' and chronology10.problem(e)}
    layout = layout_of(clean)
    layouts = {e['number']: layout_of(e) for e in clean['evidence'] if e['kind']=='retest'}
    return dict(clean, status=result.status, _outcome=result, _timing=timing,
                _layout=layout, _layouts=layouts, _uses_layout=bool(layout or any(layouts.values())))


def _has_retests(d):
    return any(e['kind'] == 'retest' for e in d['evidence'])


from trends15 import signal as regression, field as trend_field

def regression_text(d,t):
    entry=trend_field(d,t)
    return entry[1] if entry else ''


def _mixed_label(d, t):
    """The resolver's conflict flag includes passes on unrelated builds."""
    from coverage7 import same_target
    result = d['_outcome']
    if not result.conflict or (not result.open and result.gap):
        return ''
    if (any(same_target(e, result.target) for e in result.open)
            and any(e['conclusion'] == 'fixed' and same_target(e, result.target)
                    and e['number'] not in d['_timing'] for e in result.active)):
        return t('Mixed results on target', '目标版本结论冲突')
    # A comparable earlier pass is already identified by its build and ID.
    # Keep a separate warning for historical or incomparable observations.
    if regression(d):
        return ''
    return t('Mixed results in history', '历史记录结论冲突')


def _target_build(d, t):
    target = d['_outcome'].target
    if target:
        return t.value(target['version'])
    # With no assigned target, neither a historical round nor the initial
    # defect build is a release that has been selected for verification.
    return t('Not set', '尚未指定')


def _limited(result):
    from facts16 import limited
    return limited(result)


def _target_gap(result):
    # A required condition may first have failed during a later retest.
    # Mixed gaps use the broader heading and list all missing checks below.
    return result.gap == 'target' or bool(result.uncovered)


def _gap_label(target, t):
    if target:
        return t('Target coverage gap', '目标覆盖不足')
    return t('Target build results', '目标版本验证情况')


def _hold_label(result, t):
    # Only the effective decision is public. The local audit trail, internal
    # reasoning, timestamps and identifiers are not part of the signed rounds.
    if result.held == 'Reopened':
        return t('Manually reopened', '人工重开')
    if result.held == 'Pending':
        return t('Retest requested', '人工待复测')
    return ''


def _time_label(t):
    return t('Evidence timing', '证据时间异常')


def _coverage_note(d, t):
    result = d['_outcome']
    notes = []
    if d['_timing']:
        notes.append(_time_label(t) + '  ' + ', '.join(f'E{n:02}' for n in d['_timing']))
    if result.held:
        notes.append(_hold_label(result, t))
    if result.gap and result.gap != 'clock':
        notes.append(_gap_label(_target_gap(result), t))
    if _limited(result):
        notes.append(t('Limited scope', '限定范围'))
    return ' · '.join(notes)


def _retest_total(d, t):
    # A passing round can be historical or cover just one condition. Only
    # an issue actually closed in the agreed scope counts as a confirmed fix.
    result = d['_outcome']
    if d.get('verification_invalid'):
        return t('New test required', '需重新复测')
    if result.status == 'Verified' and result.conclusion == 'fixed':
        if _limited(result):
            if result.scope.get('override_initial'):
                return t('Verified in limited scope', '仅限定范围内通过')
            return t('Limited scope only — Fix confirmed','仅签署范围内确认修复')
        return t('Fix confirmed', '已确认修复')
    if result.conclusion == 'persists':
        return t('Defect persists', '仍有问题')
    if result.held:
        return t('Closure pending', '尚未结案')
    if result.gap == 'clock':
        return t('Time check required', '需核对时间')
    if result.status == 'Pending' and _target_gap(result) and not result.open:
        return t('Coverage incomplete', '覆盖不全')
    if result.conclusion == 'cannot_reproduce':
        return t('Not reproduced', '未复现')
    if result.conclusion == 'uncertain':
        return t('Inconclusive', '无法判断')
    return t('Pending review', '待复核')


def code(i):
    return f'FL-{i:04d}'


def _numbered(d):
    """Preserve identities before filtering local candidates, including legacy snapshots."""
    used = set()
    entries = []
    for j, e in enumerate(d['evidence'], 1):
        if not e.get('pending'):
            number = e.get('number', j)
            if type(number) is not int or not 1 <= number <= 2**63-1 or number in used:
                raise ValueError('正式证据编号无效或重复，请检查原记录')
            used.add(number)
            e = dict(e, number=number)
        entries.append(e)
    return dict(d, evidence=entries)


def _retest(e, t):
    # A result may equal a version or a tester name. Keep each field in order.
    return '   /   '.join((e['version'], t.name(e['conclusion']), e['result'],
                           e['reviewer'], e['time']))


def mobile_angle(e, t):
    return {'landscape':t('Landscape', '横屏'), 'portrait':t('Portrait', '竖屏'),
            'square':t('Square', '方形')}.get(orientation(e), '')


def _source_time(e, t):
    if e.get('captured_at'):
        # Earlier releases copied comparison import times into captured_at.
        # Preserve the signed record, label only the event we can attest to.
        if (e.get('kind') == 'retest' and e.get('adopted_from') and not e.get('android')
                and e.get('source') in ('Import', 'Clipboard')):
            return t('Imported', '导入'), e['captured_at']
        return t('Captured', '取证'), e['captured_at']
    if e.get('imported_at'):
        return t('Imported', '导入'), e['imported_at']
    return '', ''


def _round_context(e, d, t):
    if e['kind'] == 'retest':
        result = d['_outcome']
        notes = []
        if result.scope and e.get('uid') in result.scope['excluded']:
            notes.append(t('Outside scope', '已排除'))
        elif e.get('intent') == 'history':
            if result.scope and e.get('uid') == result.scope.get('target'):
                notes.append(t('Historical entry selected as target', '历史补录，经确认指定为目标'))
            else:
                notes.append(t('Historical entry', '历史补录'))
        if e['number'] in d['_timing']:
            notes.append(t('Not valid for closure', '不作结案依据') if e['conclusion'] == 'fixed'
                         else t('Check timestamps', '时间待核对'))
        elif not notes and (result.gap or result.held) and e.get('conclusion') == 'fixed':
            notes.append(t('This round only', '仅本轮通过'))
            # A target matrix may point at a later image. Never attach it
            # to a signed round, even when the two layouts happen to match.
            if result.gap and d.get('_uses_layout'):
                notes.append(t('Issue remains open','问题仍未关闭'))
        return ' · '.join(notes)
    return ''


def _declared_layout(record, effective, t):
    # Preserve a signed selection even when the environment contradicts it.
    lang = t('en','zh')
    label = layout_label(effective, lang)
    choice = record.get('layout')
    if effective=='unknown' and choice in ('compact','wide','both'):
        selected = layout_label(choice,lang)
        return t(f'{label} (selected {selected})', f'{label}（选择了{selected}）')
    return label


def _actual_layout(e, d, t):
    if e['kind'] != 'retest' or not d['_uses_layout']:
        return ''
    value = d['_layouts'].get(e['number']) or 'unknown'
    return _declared_layout(e, value, t)


def _evidence_line(e, d, t, *, details=False):
    label = f"{t.name(e['kind'])}   E{e['number']:02}"
    if e['kind'] != 'retest':
        return label, joined([mobile_angle(e, t), t.value(e.get('version')), t.value(e.get('time'))])
    if not details and not e.get('android') and not e.get('orientation') and not d['_uses_layout']:
        return label, _retest(e, t)
    actual = _actual_layout(e, d, t)
    # An aspect ratio is not a layout. Keep both in the signed evidence and
    # name the actual layout in the brief even when there are no free notes.
    notes = (e.get('conditions') or '').strip()
    if actual and notes.casefold() in {actual.casefold(), actual.casefold()+' layout', actual+'布局'}:
        actual, notes = notes, ''
    fields = [mobile_angle(e, t), t.value(e['version']), actual,
              t.name(e['conclusion']), e['result'], _round_context(e, d, t)]
    if notes and notes != fields[0]:
        fields.append(t('Conditions  ', '条件  ') + notes)
    if details and not e.get('android'):
        fields.append(e['environment'])
    lines = ['   /   '.join(filter(None, fields))]
    if details:
        source, stamp = _source_time(e, t)
        if stamp:
            lines.append(source + '  ' + stamp)
    lines.append(t('Signed by  ', '判定人  ') + e['reviewer'] + '   /   ' + e['time'])
    return label, '\n'.join(lines)


def _needs_context(d):
    result = d['_outcome']
    # An earlier capture can be signed last even with matching conclusions.
    # Show the reference explicitly whenever append order could mislead.
    return bool(d['_timing'] or result.held or result.gap or result.scope or result.conflict or (_has_retests(d) and not result.target)
                or any(e.get('intent') == 'history' for e in result.active) or (
        result.target and result.active and result.target != result.active[-1]))


def _outcome_fields(d, t):
    """Client-visible resolution shared by PDF, brief, Markdown and clipboard."""
    result = d['_outcome']
    lang = t('en','zh')
    retested = _has_retests(d)
    for key,en,zh in (('impact','Business impact','业务影响'),('action','Recommended action','建议措施'),
                      ('workaround','Workaround','临时解决方案')):
        if d.get(key):yield t(en,zh),d[key],INK
    if retested:
        if trend := trend_field(d,t):
            yield trend[0],trend[1],AMBER
        yield t('Target build', '目标版本'), _target_build(d,t), INK
    if d['_layout']:
        yield t('Required layout', '初测要求布局'), _declared_layout(d,d['_layout'],t), INK
        # A failure is not an untested layout. A signed exception still
        # shows the tests that were (and were not) performed.
        if retested and result.gap not in ('conditions','direction'):
            from coverage7 import layout_results
            matrix=layout_results(d,result,lang)
            if matrix:yield t('Target build results','目标版本验证情况'),matrix,AMBER if result.gap or result.open else INK
    if retested:
        from facts16 import previous_passes,boundary
        if not d['_layout']:
            from angles17 import directions
            results=directions(d,result,lang)
            if results:
                if result.gap not in ('conditions','direction'):
                    yield t('Target build results','目标版本验证情况'),results,AMBER if result.gap or result.open else INK
            elif outside:=boundary(d,result,lang):
                yield t('Excluded results','排除项实测'),outside,AMBER
        if past:=previous_passes(d,result,lang):
            yield t('Earlier build','历史版本'),past,MUTED
    if not retested or not _needs_context(d):
        return
    # A pinned build can have a different, valid supporting round. Name
    # the actual reference so the warning cannot be read as a contradiction.
    if d['_timing'] and result.status == 'Verified' and result.proof_target:
        ref = result.proof_target
        yield t('Valid retest', '有效复测'), joined([
            f"E{ref['number']:02}", ref['version'], mobile_angle(ref,t)]), TEAL
    # The clock gap describes the selected round only. Include all time
    # conflicts exactly once, even after a later, valid retest closes the issue.
    for entry in d['_timing'].values():
        yield _time_label(t), chronology10.warning(entry,lang), AMBER
    if result.held:
        yield _hold_label(result,t), t(
            'The issue remains open. A pass applies only to that test.',
            '问题尚未结案。每次通过仅适用于该轮测试。'), AMBER
    if result.gap and result.gap != 'clock':
        yield _gap_label(_target_gap(result),t), outcomes.gap_text(d,result,lang), AMBER
    if mixed := _mixed_label(d, t):
        message = t(
            'The issue remains open. A passing result covers only the conditions tested.',
            '问题尚未关闭。单轮通过仅适用于该轮测试条件。')
        if d['_timing']:
            message = t('The issue remains open. See the unresolved observations below.',
                        '问题尚未关闭。未解决的观察记录列在下方。')
        yield mixed, message, AMBER
    for e in result.open:
        eid = f"E{e['number']:02}"
        values = [eid, e['version'], mobile_angle(e, t), t.name(e['conclusion']), _actual_layout(e,d,t)]
        if e.get('conditions') and e['conditions'] != values[2]:
            values.append(e['conditions'])
        if not e.get('android'):
            values.append(e['environment'])
        yield t('Unresolved', '未解决证据'), '   /   '.join(filter(None, values)), AMBER
    scope = result.scope
    if scope:
        refs = {e.get('uid'):f"E{e['number']:02}" for e in d['evidence'] if e['kind']=='retest'}
        # Export stable evidence numbers, not database identifiers or internal
        # scope history. Historical rounds remain in the evidence section.
        def codes(uids):
            return ', '.join(refs[uid] for uid in uids)
        if _limited(result):
            from facts16 import before_review
            yield t('Before review', '调整前'), before_review(d,scope,lang), AMBER
            rule = t('This decision applies only to the approved conditions. Retest the original conditions before extending the conclusion.',
                     '本结论仅适用于确认的范围。若需扩大适用范围，请按初测条件补测。')
            yield t('Limited scope', '限定范围'), rule, AMBER
        if len(scope['included']) > 1:
            yield t('Scope at review', '复核时范围'), codes(scope['included']), INK
        target = result.target
        yield t('Target at review', '复核时目标'), joined([refs[scope['target']], target['version'],
            mobile_angle(target,t), _actual_layout(target,d,t), target.get('conditions')]), INK
        if scope['excluded']:
            yield t('Outside scope', '排除的证据'), codes(scope['excluded']), AMBER
        yield t('Scope rationale', '调整依据'), scope['reason'], INK
        yield t('Scope signed by', '范围确认人'), scope['reviewer'] + '   /   ' + scope['time'], INK


def _next_step(cases, t):
    """Action for the selected findings. Never infer release approval from a test result."""
    if any(_open(d) and d['decision'] in ('defect', 'rule_mismatch')
           and d['severity'] in ('High', 'Critical') and d['status']!='Pending' for d in cases):
        return t('Address the open high-priority findings before relying on the affected features.',
                 '依赖受影响的功能前，先解决未关闭的高优先级问题。'), AMBER
    if any(d['_outcome'].open for d in cases):
        return t('Check the unresolved observations and repeat those tests on the target build.',
                 '请核对未解决的观察记录，并在目标版本上复测相应条件。'), AMBER
    if len(cases)==1 and cases[0]['_outcome'].gap=='conditions':
        d = cases[0]
        missing = missing_layouts(d,d['_outcome'])
        if missing and 'unknown' not in missing:
            names = t(' and ','和').join(layout_label(k,t('en','zh')) for k in missing)
            return t(f'Retest the {names} layout on the target build before closing this issue.'
                     if len(missing)==1 else f'Retest both layouts on the target build before closing this issue.',
                     f'请在目标版本上补测{names}布局，再判断是否结案。'), AMBER
    if any(d['_outcome'].gap or d['_outcome'].held or d['status']=='Pending' for d in cases):
        return t('Complete the outstanding checks before closing the affected findings.',
                 '请补齐尚未完成的验证，再对相关问题结案。'), AMBER
    if any(d['decision']=='needs_context' for d in cases):
        return t('Confirm the open questions before deciding whether changes are needed.',
                 '请先确认待答问题，再判断是否需要修改。'), AMBER
    if any(_open(d) for d in cases):
        return t('Review the open findings and schedule follow-up tests.',
                 '请核对未关闭的问题并安排复测。'), AMBER
    if any(_limited(d['_outcome']) or (d['_outcome'].scope or {}).get('excluded') for d in cases):
        return t('Apply the findings only within the signed scope. Check the exclusions below.',
                 '结论仅适用于签署范围，请核对下文排除项。'), AMBER
    if any(d['_timing'] for d in cases):
        return t('Check the flagged timestamps. Only valid evidence supports the outcome.',
                 '请核对标记的时间，结论仅依据有效证据。'), AMBER
    if all(d['status']=='Verified' and d['_outcome'].target and
           d['_outcome'].conclusion=='fixed' for d in cases):
        targets = {d['_outcome'].target['version'] for d in cases}
        if len(targets)==1:
            build = next(iter(targets))
            if 0 < len(build) <= 24 and '\n' not in build:
                return t(f'Use these results only for {build} under the tested conditions.',
                         f'结论仅适用于 {build} 及本次实测条件。'), TEAL
    return t('Apply the results only to the builds and conditions tested.',
             '请仅在本次实测的版本和条件内使用结论。'), TEAL


def issue_pages(pages):
    """Map numeric issue IDs to one-based body pages in the published index order."""
    return {i: n for n, page in enumerate(pages, 1) for i in page.issues}


def _ticket_lines(i,d,t):
    """Plain customer ticket, keeping each unresolved test and its own build."""
    from coverage7 import layout_results
    from outcomes import stamp
    lang=t('en','zh')
    result=d['_outcome']
    flat=lambda value:' '.join(str(value or '—').split())
    lines=[code(i)+'  '+flat(d['title']),
           ' · '.join((flat(d['project']),t.name(result.status),t.name(d['severity'])))]
    if _has_retests(d):
        target=t('Target','目标')+' '+_target_build(d,t)
        from facts16 import describe
        facts=describe(d,result,lang)
        if _limited(result):target+=' · '+t('Limited scope','限定范围')
        if result.held:target+=' · '+_hold_label(result,t)
        trend=trend_field(d,t,short=True)
        if trend:
            target+=' · '+': '.join(trend)
        lines.append('  /  '.join(filter(None,(target,facts))))
        if result.gap:
            gap=outcomes.gap_text(d,result,lang)
            if facts and gap.startswith(facts):gap=gap[len(facts):].strip()
            if gap:lines.append(gap)
        # The selected build and unresolved risks can be different. Do not
        # collapse failures to whichever report row was signed most recently.
        selected=list(result.open)
        if result.proof_target or result.target:
            from coverage7 import same_target
            current=[e for e in result.active if same_target(e,result.proof_target or result.target)]
            # Keep one representative per condition. Include the explicit
            # target when no valid observation could support it.
            if result.target not in current:current.append(result.target)
            latest={}
            for e in current:
                key=layout_of(e),outcomes.orientation(e)
                at=stamp(e)
                if key not in latest or (at and (not stamp(latest[key]) or at>=stamp(latest[key]))):
                    latest[key]=e
            for e in latest.values():
                if e not in selected:selected.append(e)
        for e in selected:
            label=' · '.join(filter(None,('E%02d'%e['number'],e['version'],
                       _actual_layout(e,d,t),mobile_angle(e,t),t.name(e['conclusion']),_round_context(e,d,t))))
            detail=[label,flat(e.get('result'))]
            for field,title in [('conditions',t('Conditions','条件')),('environment',t('Environment','环境')),
                                ('steps',t('Steps','步骤')),('expected',t('Expected','预期'))]:
                if e.get(field) and flat(e[field])!=flat(d.get(field)):
                    detail.append(title+' · '+flat(e[field]))
            lines.append('  /  '.join(detail))
        for e in d['_timing'].values():
            note=chronology10.warning(e,lang)
            if note not in lines:lines.append(note)
    if d.get('verification_invalid'):lines.append(t.historical())
    steps=' → '.join(s.strip() for s in d['steps'].splitlines() if s.strip())
    if d.get('conditions'):steps+='  /  '+t('Initial conditions','初测条件')+' · '+flat(d['conditions'])
    lines.extend(((t('Steps (initial)','初测步骤') if _has_retests(d) else t('Steps','步骤'))+'  /  '+flat(steps),
                  t('Expected','预期')+'  /  '+flat(d['expected']),
                  t('Initial observation','初测实际')+' · '+flat(d.get('version'))+'  /  '+flat(d['actual'])))
    if d['decision']=='needs_context':lines.append(t('Please clarify','请确认')+'  /  '+flat(t.question(d)))
    return lines


def summary(i, d, language='en', *, forbidden=(), compact=False):
    """Plain text for the clipboard, with no automatic links to local files."""
    from workspace import require_owner, can_verify, validate_state
    require_owner(d)
    if d.get('project_draft'):
        raise ValueError('请先确认项目归属，再复制摘要')
    evidence = [e for e in _numbered(d)['evidence'] if not e.get('pending')]
    d = dict(d, evidence=evidence)
    if d['status'] == 'Verified' and not can_verify(d):
        raise ValueError('最新复测未确认当前事实，不能复制已验证结论')
    validate_state(d)
    from privacy11 import check_fields, check_rendered
    from i18n import tr
    label = tr('Summary','摘要')
    check_fields([(i, d)], '', forbidden, label)
    d = _client_view(d)
    t = Labels(language)
    if compact:
        text='\n'.join(_ticket_lines(i,d,t))
        check_rendered(text,forbidden,label+' / '+code(i)+' / '+tr('Final text','最终正文'),t.labels)
        return text
    lines = [
        f"{code(i)}  {d['title']}",
        f"{d['project']}  /  {d['environment']}",
        t('Initial version', '初测版本') + '  /  ' + t.value(d.get('version')),
        t('Initial assessment', '初测判断') + '  /  ' + t.name(d['decision']),
        t('Status', '处理进度') + '  /  ' + t.name(d['status']) + '  ·  ' + t.name(d['severity']),
    ]
    for title, value, _ in _outcome_fields(d, t):
        lines.append(title + '  /  ' + value)
    lines += [
        t('Steps', '步骤') + '\n' + t.steps(d['steps']),
        t('Basis', '预期依据') + '  /  ' + t.name(d['basis_type']) + '  ' + d['basis'],
    ]
    if d.get('conditions'):
        lines.append(t('Conditions', '适用条件') + '  /  ' + d['conditions'])
    lines += [t('Expected', '预期') + '  /  ' + t.value(d['expected']),
              t('Initial observation', '初测实际') + '  /  ' + t.value(d['actual'])]
    if d['decision'] == 'needs_context':
        lines.append(t('Please clarify', '请确认') + '  /  ' + t.question(d))
    elif t.reason(d):
        lines.append(t('Rationale', '判断说明') + '  /  ' + t.reason(d))
    if d.get('reviewer') or d.get('decided_at'):
        lines.append(t('Reviewed by', '判定人') + '  /  ' + d['reviewer'] + '  ' + d['decided_at'])
    if d.get('note'):
        lines.append(t('Notes', '备注') + '  /  ' + d['note'])
    if d.get('verification_invalid'):
        lines.append(t.historical())
    for ev in evidence:
        lines.append('  /  '.join(_evidence_line(ev, d, t, details=True)))
    text = '\n'.join(lines)
    check_rendered(text, forbidden, label+' / '+code(i)+' / '+tr('Final text','最终正文'), t.labels)
    return text


def literal(text):
    """Escape Markdown control characters, including those on subsequent lines."""
    v = str(text).strip().replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    v = re.sub(r'([\\*_\x60{}\[\]()#+!|~])', r'\\\1', v)
    v = re.sub(r'(?m)^(\s*)([-=])', r'\1\\\2', v)
    v = re.sub(r'(?m)^(\s*\d+)\.(?=\s)', r'\1\\.', v)
    return '  \n'.join(v.splitlines())


def joined(values):
    return '   /   '.join(dict.fromkeys(str(v).strip() for v in values if str(v or '').strip()))


def _load_fonts():
    # Qt's Windows offscreen platform omits the system font database. Add only
    # existing fonts to this process. An unrenderable document must fail closed.
    if not QFontDatabase.families() and os.name == 'nt':
        folder = Path(os.environ['WINDIR']) / 'Fonts'
        for filename in ('msyh.ttc', 'msyhbd.ttc', 'simsun.ttc', 'segoeui.ttf', 'segoeuib.ttf'):
            if (folder/filename).is_file():
                QFontDatabase.addApplicationFont(str(folder/filename))
    if not QFontDatabase.families():
        raise OSError('缺少可用的报告字体，请在 Windows 桌面打开 FrameLog')


INK = '#182D46'
TEAL = '#05665D'
MUTED = '#495c70'
PALE = '#ecf4f6'
RULE = '#d5dee5'
AMBER = '#A13E1B'


def draw(painter, command, image=None):
    """Same pixel coordinates for PDF output and the optional layout preview."""
    kind, x, y, *attrs = command
    if kind == 'box':
        w, h, color = attrs
        painter.fillRect(x, y, w, h, QColor(color))
    elif kind == 'label':
        value, size, color, bold = attrs
        painter.setPen(QColor(color))
        painter.setFont(font(size, bold))
        painter.drawText(x, y, value)
    elif kind == 'logo':
        w,h,raw=attrs
        pixels=QImage.fromData(raw,'PNG')
        if pixels.isNull():raise ValueError('Invalid logo')
        painter.drawImage(QRect(x,y,w,h),pixels)
    elif kind == 'image':
        w, h, path = attrs
        if image is None or image.isNull():
            raise ValueError('无法绘制图片 ' + path)
        painter.drawImage(QRect(x, y, w, h), image)


def _draw_page(painter, page, archive):
    for cmd in page[1:]:
        if cmd[0] == 'image':
            draw(painter, cmd, QImage.fromData(archive.read(cmd[-1])))
        else:
            draw(painter, cmd)


def render_preview(page, archive):
    """Rasterize only the requested page, using only the flattened ZIP assets."""
    width, height = page[0]
    canvas = QImage(width, height, QImage.Format_RGB32)
    canvas.fill(QColor('white'))
    p = QPainter(canvas)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        _draw_page(p, page, archive)
    finally:
        p.end()
    return canvas


class _Page(list):
    def __init__(self, size):
        super().__init__([size])
        self.issues = []


class Report:
    """A4 at 144 dpi. Only draw where both the text and its heading fit."""
    margin = 78

    def __init__(self, stream, archive, labels, pages, brief=False):
        self.brief=brief
        self.t = labels
        self.appearance=getattr(labels,'presentation',None)
        self.issued=(self.appearance and self.appearance.issued) or date.today().isoformat()
        self.credit=not self.appearance or self.appearance.credit
        # Record layout once. Fill fixed-width page references only after
        # pagination, then paint the very same commands for PDF and preview.
        self.pages = pages if pages is not None else []
        self.assets = {}
        self.targets = {}
        self.anchors = {}
        self.bookmarks = []
        self.links = []
        self.markdown_refs = {}
        self.questions = {}
        self.md = []
        self.archive = archive
        self.page = 0
        self.key = labels('OVERVIEW', '交付概览')
        writer = self.writer = QPdfWriter(stream)
        writer.setResolution(144)
        writer.setPageLayout(QPageLayout(QPageSize(QPageSize.A4), QPageLayout.Portrait,
                                         QMarginsF(0, 0, 0, 0), QPageLayout.Millimeter))
        writer.setTitle((self.appearance and self.appearance.title) or
                        (labels('Test brief','管理简报') if brief else labels('Test report', '测试报告')))
        writer.setCreator('FrameLog ' + VERSION if self.credit else '')
        self.w = writer.width() - 2 * self.margin
        self.bottom = writer.height() - 122
        self.p = QPainter(writer)
        if not self.p.isActive():
            raise OSError('PDF 画布初始化失败')
        self.p.setRenderHint(QPainter.Antialiasing)
        self.p.setRenderHint(QPainter.SmoothPixmapTransform)
        # Keep redacted screenshots and small text sharp, with no JPEG bleed.
        self.p.setRenderHint(QPainter.LosslessImageRendering)

    def paint(self, command):
        self.pages[-1].append(command)

    def anchor(self, key, y=0, title=None):
        self.targets[key] = self.page
        self.anchors[key] = self.page, max(0, y-18)
        if title:
            self.bookmarks.append((title, key))

    def issue_anchor(self, i, title, y=0):
        self.pages[-1].issues.append(i)
        short = ' '.join(title.split())
        if len(short) > 90:
            short = short[:89] + '…'
        self.anchor(code(i), y, f'{code(i)}   {short}')

    def link(self, key, x, y, w, h):
        left = self.margin + x
        self.links.append((self.page, (left, y, left+w, y+h), key))

    def write_pages(self):
        for n, page in enumerate(self.pages):
            if QThread.currentThread().isInterruptionRequested():
                raise InterruptedError('已取消')
            if n and not self.writer.newPage():
                raise OSError('PDF 新增页面失败')
            for j, cmd in enumerate(page[1:], 1):
                if cmd[0] == 'ref':
                    _, x, y, prefix, target = cmd
                    page[j] = ('label', x, y, prefix + str(self.targets[target]), 18, TEAL, True)
            _draw_page(self.p, page, self.archive)
        for index, (key, suffix) in self.markdown_refs.items():
            self.md[index] += str(self.targets[key]) + suffix

    def box(self, x, y, w, h, color=RULE):
        self.paint(('box', self.margin+x, y, w, h, color))

    def label(self, x, baseline, value, size=19, color=INK, bold=False):
        self.paint(('label', self.margin+x, baseline, value, size, color, bold))

    def start(self, key=None):
        self.page += 1
        self.pages.append(_Page((self.writer.width(), self.writer.height())))
        if key:
            self.key = key
        self.box(-self.margin,0,self.writer.width(),11,INK)
        self.box(-self.margin,0,270,11,TEAL)
        left=0
        if self.appearance and self.appearance.logo:
            pixels=QImage.fromData(self.appearance.logo)
            size=pixels.size().scaled(182,54,Qt.KeepAspectRatio)
            self.paint(('logo',self.margin,66-size.height()//2,max(1,size.width()),max(1,size.height()),self.appearance.logo))
            left=size.width()+26
        if self.credit:
            self.label(left, 75, 'FrameLog', 22, INK, True)
            left+=130
        self.label(left, 75, self.t('TEST BRIEF', '管理简报') if self.brief else self.t('TEST REPORT', '测试报告'), 18, TEAL, True)
        key_width = ceil(QFontMetricsF(font(19, True), self.writer).horizontalAdvance(self.key))
        self.label(self.w - key_width, 75, self.key, 19, TEAL, True)
        self.box(0, 103, self.w, 2)
        self.box(0, 101, 94, 5, TEAL)
        if self.appearance and self.appearance.footer:
            self.label(0,self.bottom+23,self.appearance.footer,16,MUTED)
        self.box(0, self.bottom + 35, self.w, 2)
        self.label(0, self.bottom + 76, self.issued, 17, MUTED)
        self.paint(('ref', self.margin+411, self.bottom+76,
                    self.t('Issue index   /   ', '问题目录   /   '), 'index'))
        self.link('index', 404, self.bottom+50, 220, 42)
        if self.brief and self.page>1:
            self.label(self.w-320,self.bottom+76,self.t('Overview','返回概览'),17,TEAL,True)
            self.link('overview',self.w-325,self.bottom+50,144,42)
        self.label(self.w - 150, self.bottom + 76,
                   self.t('PAGE  ', '页码  ') + f'{self.page:02}', 18, TEAL, True)
        self.y = 133

    def ensure(self, height):
        if self.y + height > self.bottom:
            self.start()

    def wrapped(self, text, fm, indent, width=None):
        """Wrap code points by actual PDF font metrics. Split long paths if needed."""
        available = self.w - indent - 14 if width is None else width
        for line in str(text).expandtabs(4).splitlines():
            if not line.strip():
                yield ''
                continue
            pos = 0
            while pos < len(line):
                lo, hi = 1, min(512, len(line)-pos)
                while lo < hi:
                    mid = (lo+hi+1)//2
                    if fm.horizontalAdvance(line[pos:pos+mid]) <= available:
                        lo = mid
                    else:
                        hi = mid-1
                end = pos + lo
                if end < len(line) and not line[end].isspace():
                    space = line.rfind(' ', pos, end)
                    if space > pos+lo*.54:
                        end = space
                yield line[pos:end]
                pos = end
                while pos < len(line) and line[pos].isspace():
                    pos += 1

    def lines(self, text, size=22, bold=False, color=INK, indent=0, prefix=None, width=None,
              next_height=0, *, issue_links=False, anchor=None, target=None, compact=False):
        fm = QFontMetricsF(font(size, bold), self.writer)
        gap = (max(ceil(fm.height())+2, ceil(size*1.34)) if self.brief
               else max(ceil(fm.height())+4, ceil(size*1.5)))
        if compact:gap=max(26,ceil(fm.height())+2)
        lines = self.wrapped(text, fm, indent, width)
        if prefix:
            # Keep a field and its label on one page when they fit. Otherwise
            # allow paragraphs longer than a page, avoiding a single orphan.
            lines = list(lines)
            height = sum(gap if s else gap//2 for s in lines)
            self.ensure(min(height + next_height, self.bottom - 133) if height <= self.bottom - 133
                        else 2*gap)
        first_page = self.page
        link_top = self.y
        repeat = prefix if indent >= 205 else None
        if anchor:
            self.anchor(anchor, self.y)
        for line in lines:
            if not line:
                self.y += gap//2
                continue
            if target and self.y + gap > self.bottom:
                if link_top < self.bottom:
                    self.link(target, 0, link_top, self.w, min(self.y, self.bottom)-link_top)
                link_top = 133
            if self.y + gap > self.bottom:
                self.start()
                if repeat:
                    prefix = repeat
            baseline = self.y + ceil(fm.ascent())
            if prefix:
                self.label(0, baseline, prefix, 18, TEAL, True)
                prefix = None
            self.label(indent, baseline, line, size, color, bold)
            if issue_links:
                # These are generated ID lists only, never free-form customer text.
                for match in re.finditer(r'FL-\d+', line):
                    x = indent + round(fm.horizontalAdvance(line[:match.start()]))
                    self.link(match[0], x, self.y, ceil(fm.horizontalAdvance(match[0])), gap)
            self.y += gap
        if target:
            self.link(target, 0, link_top, self.w, self.y-link_top)
        return first_page

    def title(self, title):
        self.md.extend(['# ' + literal(title), ''])
        self.lines(title, 38, True)
        self.y += 12

    def section(self, value):
        self.md.extend(['## ' + literal(value), ''])
        self.y += 21
        self.ensure(124)
        self.box(0, self.y, self.w, 2)
        self.box(0,self.y,58,4,TEAL)
        self.label(0, self.y+38, value, 23, TEAL, True)
        self.y += 56

    def text(self, value, muted=False):
        self.md.extend([literal(value), ''])
        self.lines(value, 19 if muted else 22, color=MUTED if muted else INK)
        self.y += 7

    def field(self, name, value, color=INK, target=None, *, issue_links=False, compact=False, indent=252):
        if value is None or not str(value).strip():
            return
        description = f'**{literal(name)}**  {literal(value)}'
        if target:
            description += self.t('   /   PDF p. ', '   /   PDF 页码 ')
            self.markdown_refs[len(self.md)] = (target, '')
        self.md.extend([description, ''])
        self.lines(str(value).strip(), 19 if compact else 21, color=color,
                   indent=indent, prefix=name,
                   width=self.w-indent-113 if target else None, issue_links=issue_links, target=target)
        if target:
            self.paint(('ref', self.margin+self.w-95, self.y-11, self.t('p. ', '页码 '), target))
        self.y += 3 if self.brief else 6 if compact else 9

    def steps(self, value):
        steps=[s.strip() for s in value.splitlines() if s.strip()]
        # Only an unbroken, already-numbered list has presentation prefixes.
        # Single numbers, decimals, nonsequential labels and facts stay intact.
        numbered=len(steps)>1 and all(re.match(rf'^{j}[.)、]\s+\S',s) for j,s in enumerate(steps,1))
        for j, step in enumerate(steps, 1):
            if numbered:step=re.sub(r'^\d+[.)、]\s+','',step)
            self.md.append(f'{j}. {literal(step)}')
            self.lines(step, indent=76, prefix=f'{j:02d}')
            self.y += 6
        self.md.append('')

    def image(self, path, title, img, caption='', *, left=0, available=None, max_height=1040):
        if img.isNull():
            raise ValueError('无法生成图片 ' + path)
        encoded=image_bytes(img)
        self.assets[path]=sha256(encoded).digest()
        self.archive.writestr(path, encoded)
        del encoded
        self.md.extend(['### ' + literal(title), ''])
        if caption:
            self.md.extend([literal(caption), ''])
        self.md.extend([f'![{literal(title)}]({path})', ''])
        available = self.w if available is None else available
        scale = min(available / img.width(), max_height / img.height(), 3.0)
        w, h = max(1, round(scale*img.width())), max(1, round(scale*img.height()))
        # The caller supplies a short, generated caption, never free-form text.
        self.y += 13
        lines=sum(1 for _ in self.wrapped(caption,QFontMetricsF(font(18),self.writer),0)) if caption else 0
        self.ensure(h + 77 + lines*30)
        self.anchor(path, self.y)
        self.label(left, self.y+24, title, 20, TEAL, True)
        self.y += 37
        if caption:
            self.lines(caption, 18, color=MUTED)
            self.y += 5
        x = left + (available - w)//2
        top = self.y
        self.box(x-2, self.y-2, w+4, h+4)
        self.paint(('image', self.margin+x, self.y, w, h, path))
        self.y += h + 18
        return top

    def portrait_columns(self, display, crops):
        """Keep a tall screen and its enlarged annotations on the same page when they fit.

        Both columns use the ordinary image writer, so attachments, pixel data,
        links, Markdown and page preview retain their original identities.
        """
        if not crops or display.height()<display.width()*1.65:
            return None
        left = round(.39*self.w)
        right = self.w-left-38
        scale = min(left/display.width(),1040/display.height(),3.)
        budget = round(scale*display.height())
        for crop in crops:
            detail_scale = min(right/crop.width(),1040/crop.height(),3.)
            if detail_scale < 1.35*scale:
                return None
            # Include the same heading, padding and page-break allowance as image().
            budget -= round(detail_scale*crop.height())+90
            if budget<0:
                return None
        return left, right

    def compact_block(self, rows, *, top=4, after=5, rule=False, pad=0, block_key=None, orphan=True):
        """Keep small related rows together. Fall back to split, labelled fields on overflow."""
        rows=[(name,str(value).strip(),color,ref) for name,value,color,ref in rows
              if value and str(value).strip()]
        if not rows:return
        fm=QFontMetricsF(font(19),self.writer)
        head=QFontMetricsF(font(18,True),self.writer)
        indent=max(132,ceil(max(head.horizontalAdvance(r[0]) for r in rows))+22)
        pitch=max(26,ceil(fm.height())+2)
        tall=sum(sum(pitch if line else pitch//2 for line in self.wrapped(val,fm,indent,
                      self.w-indent-(92 if ref else 8)))+2 for _,val,_,ref in rows)
        if orphan:self.ensure(min(self.bottom-133,tall+top+after+pad))
        self.y+=top
        if rule:self.box(0,self.y-5,self.w,1)
        if block_key:self.anchor(block_key,self.y)
        for name,value,color,ref in rows:
            description=f'**{literal(name)}**  {literal(value)}'
            if ref:
                description+=self.t('   /   PDF p. ','   /   PDF 页码 ')
                self.markdown_refs[len(self.md)]=(ref,'')
            self.md.extend([description,''])
            self.lines(value,19,color=color,indent=indent,prefix=name,target=ref,
                       width=self.w-indent-(92 if ref else 8),compact=True)
            if ref:self.paint(('ref',self.margin+self.w-79,self.y-7,self.t('p. ','页码 '),ref))
            self.y+=2
        self.y+=after

    def risk_table(self, records):
        """Prioritise open risks, keeping the author's words separate from test results."""
        from coverage7 import layout_results
        t=self.t
        pending=[(i,d) for i,d,_ in records if _open(d)]
        if not pending:return
        title=t('Priority review','优先关注')
        self.md.extend(['## '+title,''])
        # Include as many as possible without pushing the rest of the overview away.
        # Additional items are not dropped. Each appears in the findings list.
        self.risks=set()
        for i,d in pending:
            key=code(i)
            name=' '.join(d['title'].split())
            if len(name)>90:name=name[:89]+'…'
            result=d['_outcome']
            matrix=layout_results(d,result,t('en','zh')) if _has_retests(d) else ''
            refs=[e for e in result.open if e['conclusion']=='persists']
            # The link and its label must follow the selected target even if
            # earlier failures are still open. Preserve every remaining round.
            if result.target:
                refs.sort(key=lambda e:(e['number']!=result.target.get('number'),
                                        e.get('version')!=result.target.get('version')))
            target=(key if self.brief or not refs else f"{key}/evidence-{refs[0]['number']:02}.png")
            summary=joined([t.name(d['severity']),t.name(d['status']),
                            _target_build(d,t) if _has_retests(d) else '',_hold_label(result,t),matrix])
            if not matrix and refs:
                summary+='   /   '+', '.join(f"E{e['number']:02}" for e in refs)
            if target!=key:
                name+=t(' · See evidence ',' · 查看证据 ')+f"E{refs[0]['number']:02}"
            rows=[(key,name,INK,target),(t('Result','结果'),summary,AMBER,None)]
            if d.get('impact'):rows.append((t('Impact','影响'),d['impact'],INK,None))
            if d.get('action'):rows.append((t('Action','建议措施'),d['action'],TEAL,None))
            if d.get('workaround'):rows.append((t('Workaround','临时方案'),d['workaround'],MUTED,None))
            # Long stakeholder notes are shown in full under the related issue.
            short=[]
            for field,body,color,dest in rows:
                if field not in (key,t('Result','结果')):
                    body=' '.join(body.split())
                    if len(body)>120:
                        # Never end a decision or action halfway through a word.
                        import re
                        ends=[m.end() for m in re.finditer(r'[。！？]|[.!?](?=\s)',body[:120])]
                        if ends and ends[-1]>=24:body=body[:ends[-1]]
                        else:
                            head=body[:119]
                            if head.rfind(' ')>=75:head=head.rsplit(' ',1)[0]
                            body=head.rstrip()+'…'
                short.append((field,body,color,dest))
            if self.risks and (len(self.risks)>=4 or self.y+len(short)*32>self.bottom-114):break
            if not self.risks:
                self.ensure(120)
                self.box(0,self.y+5,5,26,AMBER)
                self.label(16,self.y+27,title,22,INK,True)
                self.y+=41
            self.compact_block(short,rule=True,top=9,after=7)
            self.risks.add(i)
        remaining=len(pending)-len(self.risks)
        if remaining:
            self.field(t('Other open items','其他未关闭项'),
                       t(f'{remaining} more in the issue index.',f'其余 {remaining} 项见问题目录。'),AMBER,'index',compact=True)
        self.y+=4

    def overview(self, records, scope):
        t = self.t
        self.start()
        self.anchor('overview', title=t('Overview', '交付概览'))
        cases = [d for _, d, _ in records]
        self.case_count=len(cases)
        brand=self.appearance
        project=(brand and brand.client) or cases[0]['project']
        self.title((brand and brand.title) or project)
        targets=joined(_target_build(d,t) for d in cases if _has_retests(d))
        tested=joined([d['version'] for d in cases]+[e['version'] for d in cases for e in d['evidence']])
        info=[]
        if brand:
            if brand.title:info.append((t('Client project','客户项目'),project,INK,None))
            info.append((t('Prepared by','报告编制'),joined([brand.author,brand.team]),MUTED,None))
            info.append((t('Report ID','报告编号'),brand.report_id,INK,None))
            info.append((t('Contact','联系渠道'),brand.contact,MUTED,None))
            self.md.extend([f"**{t('Report date','报告日期')}**  {literal(self.issued)}",''])
        if targets:
            info.append((t('Target build','目标版本'),targets,TEAL,None))
        info.extend([(t('Versions','测试版本'),t.value(tested),INK,None),
                     (t('Test scope','测试范围'),t.value(scope),INK,None)])
        self.compact_block(info,top=0,after=14,pad=116)
        counts=Counter(_retest_total(d,t) for d in cases if _has_retests(d))
        action, tone = _next_step(cases, t)
        regressions=[code(i) for i,d,_ in records if regression(d)]
        high=[code(i) for i,d,_ in records if _open(d) and d['severity'] in ('Critical','High')]
        priority=t('Open high / critical','未解决（高、严重）')
        open_count=sum(_open(d) for d in cases)
        closed=sum(d['status']=='Verified' and d['_outcome'].conclusion=='fixed' and not _limited(d['_outcome']) for d in cases)
        restricted=sum(_limited(d['_outcome']) and d['status']=='Verified' for d in cases)
        stats=[(len(cases),t('Findings','问题记录')),(closed,t('Confirmed fixes','已修复项')),
               (open_count,t('Open items','未关闭项')),
               (restricted,t('Limited passes','限定通过')) if restricted else (len(regressions),t('Regressions','回归项'))]
        self.ensure(146)
        self.box(0,self.y,self.w,92,'#EFF3F8')
        for n,(amount,label) in enumerate(stats):
            left=n*self.w//4
            width=(n+1)*self.w//4-left
            tone_stat=AMBER if n>1 and amount else TEAL if n==1 else INK
            if n==1 or n==2 and amount:
                self.box(left,self.y,width,92,'#E6F4F0' if n==1 else '#FFF1E6')
            self.box(left,self.y,width,4,tone_stat if n in (1,2) else '#AAB8C7')
            self.label(left+18,self.y+46,str(amount),35,tone_stat,True)
            self.label(left+18,self.y+75,label,19,INK,True)
        self.y+=102
        self.md.extend(['   /   '.join(f'{k}  {v}' for v,k in stats),''])
        if counts:
            if len(cases)>sum(counts.values()):counts[t('Not retested','未复测')]=len(cases)-sum(counts.values())
            self.field(t('Overall retest outcome','复测总评'),
                       '  ·  '.join(f'{k} {n}' for k,n in counts.items()),tone,compact=True)
        limits=[code(i) for i,d,_ in records if _limited(d['_outcome']) and d['status']=='Verified']
        if limits and any(d['_outcome'].gap for d in cases):
            self.field(t('Limited scope','限定范围'),
                       t(f'{len(limits)} verified only within the signed scope. Not included in confirmed fixes.',
                         f'{len(limits)} 项仅在签署范围内通过，未计入已修复项。')+'  '+', '.join(limits),AMBER,compact=True)
        if regressions:
            self.field(t('Regression signals','疑似回归'),t('Within open items  ','未关闭项中  ')+', '.join(regressions),AMBER,issue_links=True,compact=True)
        self.risks=set()
        # Small briefs place authored guidance directly under each priority
        # issue. Repeating those blocks in a separate table can double length.
        self.inline_risks=(self.brief and len(records)<=5 and any(_open(d) and
                          (d.get('impact') or d.get('action') or d.get('workaround')) for d in cases))
        actionable=[d for d in cases if _open(d)]
        if actionable and all((d.get('action') or '').strip() for d in actionable):
            action=t('Follow the actions for each open item, then retest the affected conditions.',
                     '按未关闭问题逐项落实建议，并复测受影响的条件。')
        # Show failing conditions before prescribing action, in PDF and Markdown.
        if not self.inline_risks:self.risk_table(records)
        self.field(t('Next step','使用建议'),action,TEAL,compact=True)
        self.y+=6
        rounds=sum(e['kind']=='retest' for d in cases for e in d['evidence'])
        shots=sum(len(d['evidence']) for d in cases)
        self.md.extend([f"{t('Retests','复测轮次')}  {rounds}   /   {t('Images','证据图片')}  {shots}",''])
        if high:
            self.field(priority,', '.join(high),AMBER,issue_links=True,compact=True)
        details=[]
        for key,name in [('decision',t('Assessment','判断')),('status',t('Status','进度')),
                         ('severity',t('Severity','严重程度')),('category',t('Category','分类'))]:
            group=Counter(t.name(d[key]) if key!='category' else t.category(d) for d in cases)
            details.append((name,'   ·   '.join(f'{k}  {n}' for k,n in group.items())))
        # Status counts belong up front. Other dimensions are already broken out
        # per issue in the PDF. Preserve the searchable breakdown in Markdown.
        combined=details[1][1]+'   /   '+details[0][0]+'   '+details[0][1]
        if self.inline_risks and QFontMetricsF(font(19),self.writer).horizontalAdvance(combined)<self.w-315:
            self.field(details[1][0],combined,compact=True)
        else:
            self.field(*details[1],compact=True)
            self.field(*details[0],compact=True)
        for name,value in details[2:]:
            self.md.extend([f'**{literal(name)}**  {literal(value)}',''])
        envs = [d['environment'] for d in cases]
        envs += [e.get('environment') for d in cases for e in d['evidence']]
        self.field(t('Environments','测试环境'),joined(envs),MUTED,compact=True)
        flagged = [code(i) for i,d,_ in records if d['_timing']]
        if flagged:
            self.field(_time_label(t), ', '.join(flagged), AMBER, issue_links=True)
        mixed = {}
        for i,d,_ in records:
            if label := _mixed_label(d, t):
                mixed.setdefault(label, []).append(code(i))
        for label, ids in mixed.items():
            self.field(label, ', '.join(ids), AMBER, issue_links=True)
        for label, predicate in [
                (_gap_label(False,t), lambda r: r.gap and r.gap != 'clock' and not _target_gap(r)),
                (_gap_label(True,t), lambda r: r.gap and r.gap != 'clock' and _target_gap(r)),
                (t('Scope reviewed', '已调整复测范围'), lambda r: r.scope and not _limited(r)),
                (t('Limited scope', '限定范围'), _limited)]:
            selected = [(i,d) for i,d,_ in records if predicate(d['_outcome'])]
            ids = [code(i) for i,d in selected]
            if ids:
                if len(selected)==1 and label in (_gap_label(False,t),_gap_label(True,t)):
                    from coverage7 import layout_results
                    i,d=selected[0]
                    matrix=layout_results(d,d['_outcome'],t('en','zh')) if d.get('_uses_layout') else ''
                    if matrix:ids[0]+='   /   '+matrix
                self.field(label, ', '.join(ids), AMBER, issue_links=True)
        if any(_limited(d['_outcome']) for d in cases):
            self.text(t('For issues marked “Limited scope”, the decision applies only to the approved conditions. See the signed review under each issue.',
                        '标有“限定范围”的问题仅按确认的条件判断。适用范围、依据及署名见各问题详情。'), True)
        elif any(d['_outcome'].scope and d['_outcome'].scope['excluded'] for d in cases):
            self.text(t('Verification covers only the agreed scope. Excluded tests and the reason for exclusion appear under each affected issue.',
                        '验证仅覆盖约定范围。排除的测试及依据列在相应问题下。'), True)
        if any(e.get('conclusion')=='cannot_reproduce' for d in cases for e in d['evidence']):
            self.text(t('An issue not reproduced in one run remains open until a tester confirms the fix.',
                        '单次未复现不足以结案，仍需测试者明确确认修复。'),True)
        groups = {}
        for i, d, _ in records:
            if d['decision'] == 'needs_context':
                groups.setdefault(t.question(d), []).append(i)
        if groups:
            self.section(t('Questions for the client', '待客户确认'))
            self.anchor('questions', self.y-56, t('Questions for the client', '待客户确认'))
            for n, (question, ids) in enumerate(groups.items(), 1):
                key = f'Q{n:02}'
                self.questions.update(dict.fromkeys(ids, key))
                refs = ', '.join(f'[{code(i)}](#{code(i).lower()})' for i in ids)
                self.md.extend([f'**{key}**   {refs}', '', literal(question), ''])
                self.lines(', '.join(map(code, ids)), 18, True, TEAL, 85, key,
                           next_height=65, issue_links=True, anchor=key)
                self.lines(question, 21, color=AMBER, indent=85)
                self.y += 14
        if self.brief:
            self.index(records)
            return
        self.field(t('Reading the evidence', '如何阅读证据'),
                   t('Select an ID to navigate. Red marks changes on the baseline. Comparisons omit masks, annotations and visible ignored areas. A change alone does not prove a fix.',
                     '点击编号跳转。差异图在基线上用红色标出变化，比较时排除遮挡、标注及忽略区域。忽略区域仍可见。像素变化不能单独证明修复。'),
                   MUTED,compact=True)
        self.index(records)

    def index(self, records):
        t = self.t
        title = t('Issue index', '问题目录')
        id_metrics = QFontMetricsF(font(18, True), self.writer)
        id_width = max(ceil(id_metrics.horizontalAdvance(code(i))) for i, _, _ in records)
        cols = (10, max(126, id_width+20), 578, 680, 833, 968)
        target = self.has_targets = any(_has_retests(d) for _, d, _ in records)
        version_label = t('Target build', '目标版本') if target else t('Latest version', '最新版本')
        headings = (t('ID', '编号'), t('Issue / assessment', '问题与判断'), t('Severity', '严重度'),
                    t('Status', '处理进度'), version_label, t('Page', '页码'))
        self.md.extend(['## ' + title, '', '| ' + ' | '.join(headings) + ' |',
                        '|---|---|---|---|---|---:|'])

        def header():
            self.label(0, self.y+30, title, 28, INK, True)
            self.y += 53
            self.box(0, self.y, self.w, 43, INK)
            for x, name in zip(cols, headings):
                self.label(x, self.y+29, name, 17, '#ffffff', True)
            self.y += 43

        for i, d, _ in records:
            key = code(i)
            severity, status, assessment = (t.name(d[name]) for name in ('severity', 'status', 'decision'))
            retested = _has_retests(d)
            version = _target_build(d,t) if retested else t.value(d['version'])
            # In a mixed batch a record with no retests still shows its
            # initial version. Label that value without claiming a target.
            initial_only = t('Initial build','初测版本') if target and not retested else ''
            note = _coverage_note(d,t)
            values = (key, d['title'], severity, status, version)
            row = [f'[{key}](#{key.lower()})']
            row += [literal(v).replace('  \n', '<br>') for v in values[1:]]
            row[1] += '<br>' + literal(assessment)
            if note:
                row[1] += '<br>' + literal(note)
            if initial_only:
                row[1] += ' · ' + initial_only
            self.markdown_refs[len(self.md)] = (key, ' |')
            self.md.append('| ' + ' | '.join(row) + ' | ')
            if self.brief:continue
            cells = []
            for k, value in enumerate(values):
                bold = k in (0, 2, 3)
                fm = QFontMetricsF(font(18, bold), self.writer)
                color = TEAL if not k else INK
                if k==3:color=AMBER if _open(d) else TEAL
                if k == 2 and _open(d) and d['severity'] in ('High', 'Critical'):
                    color = AMBER
                lines = [(line, 18, color, bold) for line in
                         self.wrapped(value, fm, 0, cols[k+1]-cols[k]-10)]
                if k == 1:
                    lines.append((assessment, 16, MUTED, False))
                    if note:
                        warning = QFontMetricsF(font(16,True), self.writer)
                        lines.extend((s, 16, AMBER, True) for s in
                                     self.wrapped(note, warning, 0, cols[k+1]-cols[k]-10))
                if k == 4 and initial_only:
                    lines.append((initial_only, 16, MUTED, False))
                cells.append(lines)
            # Keep rows intact unless a free-form title itself spans pages.
            count = max(map(len, cells))
            height = 16 + count*24
            if 'index' not in self.targets:
                if self.y>460 and self.y + 116 + height + (len(records)-1)*64 > self.bottom:
                    self.start(t('INDEX', '目录'))
                else:
                    self.y += 20
                self.anchor('index', self.y, title)
                header()
            elif self.y + height > self.bottom:
                self.start(t('INDEX', '目录'))
                header()
            row_start = self.y
            if self.y+height <= self.bottom:
                self.box(0,self.y,self.w,height-1,'#F6F8FB' if len(self.markdown_refs)%2 else '#FFFFFF')
                self.box(0,self.y+5,4,height-10,AMBER if _open(d) else TEAL)
            for line in range(count):
                if self.y + 40 > self.bottom:
                    self.link(key, 0, row_start, self.w, self.y+8-row_start)
                    self.start(t('INDEX', '目录'))
                    header()
                    row_start = self.y
                    self.label(cols[0], self.y+25, key, 18, TEAL, True)
                if self.y == row_start:
                    self.paint(('ref', self.margin+cols[-1], self.y+25, '', key))
                for x, cell in zip(cols, cells):
                    if line < len(cell):
                        self.label(x, self.y+25, *cell[line])
                self.y += 24
            self.y += 16
            self.box(0, self.y-1, self.w, 1)
            self.link(key, 0, row_start, self.w, self.y-row_start-1)
        self.md.append('')

    def brief_issue(self, i, d):
        """A decision ledger with one addressable row per finding.

        For a single issue or pair there is space to include signed observations.
        Longer briefs keep an evidence key and use the separate detailed record
        for the full audit trail. Time, approval and scope exceptions are never folded.
        """
        t=self.t
        key=code(i)
        result=d['_outcome']
        single=self.case_count==1 or (self.case_count==2 and not self.inline_risks)
        expanded=single or result.held or result.scope or d['_timing'] or d.get('verification_invalid')
        rows=[]
        def add(name,value,color=INK,ref=None):
            if value and value.strip():rows.append((name,value,color,ref))
        verdict=joined([t.name(d['severity']),t.name(d['status']),
                        _target_build(d,t) if _has_retests(d) else d['version']])
        if not expanded:
            if self.has_targets and not _has_retests(d):
                add(t('Initial build','初测版本'),verdict)
            else:
                add(t('Result','结果'),verdict,AMBER if _open(d) else TEAL)
            # Link back to the stable IDs rather than a page in a different PDF.
            matrix=''
            numbers='  '.join(f"E{e['number']:02}" for e in d['evidence'])
            if d['_uses_layout'] and _has_retests(d):
                from coverage7 import layout_results
                matrix=layout_results(d,result,t('en','zh'))
                if matrix and not result.gap:
                    numbers+='   /   '+matrix
            combined=verdict+'   /   '+numbers
            if ((self.case_count>5 or self.inline_risks) and '\n' not in combined and
                QFontMetricsF(font(19),self.writer).horizontalAdvance(combined)<=self.w-250):
                rows[-1]=(rows[-1][0],combined,rows[-1][2],None)
            else:
                add(t('Evidence','证据'),numbers,MUTED)
            for name,value,color in _outcome_fields(d,t):
                if name in (t('Target build','目标版本'),t('Required layout','初测要求布局')):
                    continue
                if matrix and name in (t('Mixed results on target','目标版本结论冲突'),t('Unresolved','未解决证据')):
                    continue
                if name==_gap_label(False,t) and not result.gap and matrix:continue
                if i in self.risks and name in (t('Business impact','业务影响'),t('Recommended action','建议措施'),
                                               t('Workaround','临时解决方案')) and len(value)<=120:
                    continue
                add(name,value,color)
            if d['decision']=='needs_context':
                add(t('Client question','待确认项'),self.questions[i],AMBER,self.questions[i])
        else:
            initial=f"E{d['evidence'][0]['number']:02}"
            add(t('Status','处理进度'),verdict,AMBER if _open(d) else TEAL)
            for row in _outcome_fields(d,t):add(*row)
            if d.get('verification_invalid'):
                add(t('Retest required','需重新复测'),t.historical(),AMBER)
            add(t('Initial test','初测')+'   '+initial,
                joined([mobile_angle(d['evidence'][0],t),t.value(d['version']),d['environment'],t.name(d['decision'])]))
            if result.gap or _limited(result):add(t('Initial conditions','初测条件'),d['conditions'])
            add(t('Reference','判断依据'),d['basis'])
            add(t('Expected','预期'),t.value(d['expected']))
            add(t('Observed initially','初测实际'),d['actual'])
            if d.get('reviewer') or d.get('decided_at'):
                add(t('Reviewed by','初测判定人'),'   /   '.join((d['reviewer'],d['decided_at'])))
            if d['decision']=='needs_context':
                add(t('Client question','待确认项'),self.questions[i],AMBER,self.questions[i])
            else:
                add(t('Rationale','判断说明'),t.reason(d))
            add(t('Notes','备注'),d['note'])
            for e in d['evidence'][1:]:
                color=AMBER if e in result.open or e['number'] in d['_timing'] else MUTED
                add(*_evidence_line(e,d,t,details=_needs_context(d)),color)

        heading=d['title']
        if i in self.detail_pages:
            ref=t('report.pdf p. ','report.pdf 第 ')+str(self.detail_pages[i])+t('',' 页')
            heading+='     /     '+ref
        fm=QFontMetricsF(font(21,True),self.writer)
        ht=sum(29 for _ in self.wrapped(heading,fm,131,self.w-145))
        regular=QFontMetricsF(font(19),self.writer)
        emphasis=QFontMetricsF(font(18,True),self.writer)
        width=max(132,ceil(max(emphasis.horizontalAdvance(r[0]) for r in rows))+22)
        ht+=sum(2+sum(max(26,ceil(regular.height())+2) for _ in self.wrapped(val,regular,width,
                       self.w-width-(92 if ref else 8))) for _,val,_,ref in rows)+(20 if self.inline_risks else 36)
        if 'index' not in self.targets:
            if self.case_count>8 and self.bottom-self.y<430:
                self.start(t('FINDINGS','问题摘要'))
            self.ensure(94+min(ht,190))
            self.y+=14
            self.anchor('index',self.y,t('Issue index','问题目录'))
            self.label(0,self.y+26,t('Issue index','问题目录'),24,INK,True)
            self.y+=44
        if self.y+ht>self.bottom and (ht<=self.bottom-133 or self.y>self.bottom-180):
            self.start(t('FINDINGS','问题摘要'))
        self.key=key+t('   /   Continued','   /   续')
        self.issue_anchor(i,d['title'],self.y)
        self.md.extend([f'<a id="{key.lower()}"></a>','',f"## {key}   /   {literal(heading)}",''])
        self.box(0,self.y,self.w,1)
        self.box(-16,self.y+8,5,23,AMBER if _open(d) else TEAL)
        self.y+=7
        self.lines(heading,21,True,INK,131,key,width=self.w-145,compact=True)
        # An issue number in the brief is not a link to the summary page.
        self.compact_block(rows,top=3,after=6 if self.inline_risks else 10,orphan=False)

    def case_sheet(self,i,d,images):
        """Compact, linked evidence sheets for repeated desktop runs.

        Variants with changed procedures, device metadata or exceptional
        geometries keep the full-width renderer. Never trim the signed facts
        or resample the flattened attachment to meet a page count.
        """
        t=self.t
        key=code(i)
        self.start(key)
        self.issue_anchor(i,d['title'],self.y)
        heading=f"{key}   /   {d['title']}"
        self.md.extend([f'<a id="{key.lower()}"></a>','','# '+literal(heading),''])
        self.box(-18,self.y+3,6,30,AMBER if _open(d) else TEAL)
        self.lines(heading,29,True,INK,compact=True)
        self.y+=9
        hue=AMBER if _open(d) or _limited(d['_outcome']) else TEAL
        rows=[]
        def add(label,value,tone=INK,target=None):
            if value:rows.append((label,value,tone,target))
        add(t('Status','处理进度'),joined([t.name(d['status']),t.name(d['severity']),t.category(d)]),hue)
        for entry in _outcome_fields(d,t):add(*entry)
        for failure in d['_outcome'].open:
            if failure['conclusion']=='persists':
                n=failure['number']
                add(t('Failing check','失败实测')+f'   E{n:02}',failure['result'],AMBER,f'{key}/evidence-{n:02}.png')
        if d.get('verification_invalid'):
            add(t('Retest required','需重新复测'),t.historical(),AMBER)
        self.compact_block(rows,top=7,after=8,rule=True)
        rows=[]
        add(t('Initial assessment','初测判断'),joined([t.name(d['decision']),t.value(d['version']),d['environment']]))
        add(t('Steps to reproduce','复现步骤'),t.steps(d['steps']))
        add(t('Source','来源类型'),t.name(d['basis_type']))
        add(t('Reference','判断依据'),d['basis'])
        add(t('Conditions','适用条件'),d['conditions'])
        add(t('Expected','预期'),t.value(d['expected']))
        add(t('Observed initially','初测实际'),d['actual'])
        if d['decision']=='needs_context':
            question=self.questions[i]
            add(t('Client question','待确认项'),question,AMBER,question)
        else:
            add(t('Rationale','判断说明'),t.reason(d))
        add(t('Reviewed by','初测判定人'),'   /   '.join(filter(None,[d.get('reviewer'),d.get('decided_at')])),MUTED)
        add(t('Notes','备注'),d['note'])
        self.compact_block(rows,top=7,after=6,rule=True)
        rows=[]
        for ev in d['evidence']:
            n=ev['number']
            verdict=t.name(ev.get('conclusion')) if ev['kind']=='retest' else ''
            link=f'{key}/evidence-{n:02}.png'
            value=joined([t.name(ev['kind']),ev['version'],mobile_angle(ev,t),
                          _actual_layout(ev,d,t),verdict,_round_context(ev,d,t)])
            add(f'E{n:02}',value,AMBER if ev in d['_outcome'].open or n in d['_timing'] or ev.get('uid') in (d['_outcome'].scope or {}).get('excluded',()) else TEAL,link)
        for tag,value,target in self.supports.index(i):add(tag,value,TEAL,target)
        self.md.extend(['## '+t('Evidence index','证据索引'),''])
        self.compact_block(rows,top=8,after=8,rule=True)
        for idx,ev in enumerate(d['evidence']):
            self.desktop_sheet(key,idx,d,images)

    def desktop_sheet(self,key,idx,d,images):
        """One or two evidence panels per sheet, measured at the writer's 144 dpi.

        Measure text and image geometry before moving to a new page. Side-by-side
        comparisons share an exact scale. The callout is always larger.
        """
        from math import floor
        t=self.t
        ev=d['evidence'][idx]
        num=ev['number']
        eid=f'E{num:02}'
        path=f'{key}/evidence-{num:02}.png'
        display=flattened(images[idx], ev['marks'])
        width,height=display.width(),display.height()
        if not width or not height:raise ValueError('无法生成图片 '+path)
        diff=self.comparison(key,idx,d,images) if ev['kind'] in ('control','retest') else None
        paired=isinstance(diff,tuple)
        padding=max(12,int(max(width,height)*.014))
        crops=[region(m,width,height).adjusted(-padding,-padding,padding,padding).intersected(display.rect())
               for m in ev['marks'] if m[0]=='box']
        crop=crops[0] if crops else None
        counts=Counter(m[0] for m in ev['marks'])
        stamp_type,stamp=_source_time(ev,t)
        origin=t(*_SOURCES.get(ev.get('source'),('Local image','本地图片')))
        title=joined([eid,t.name(ev['kind']),t.value(ev.get('version')),
                      _actual_layout(ev,d,t),mobile_angle(ev,t),_round_context(ev,d,t)])
        sheet_md_start=len(self.md)
        rows=[]
        def line(value,color=MUTED,bold=False,size=18,back=False):
            if not value:return
            fm=QFontMetricsF(font(size,bold),self.writer)
            step=max(size+5,ceil(fm.height())+1)
            self.md.extend([literal(value),''])
            for line in self.wrapped(value,fm,0):
                rows.append((line,size,color,bold,step,ceil(fm.ascent()),back))
        line(title,TEAL,True,21,True)
        self.md[-2]='## '+literal(title)
        if ev['kind']=='retest':
            changed=not all(ev.get(k)==d.get(k) and d.get(k) for k in ('steps','basis','expected'))
            conclusion=t.name(ev['conclusion'])
            base=d['evidence'][ev['baseline']]['number']
            line(t('Conclusion   ','人工结论   ')+conclusion+'   /   '+t('Retest result   ','复测实际   ')+ev['result'],
                 AMBER if ev in d['_outcome'].open or num in d['_timing'] else INK,True,19)
            if changed:
                fields={'steps':t('steps','步骤'),'basis':t('reference','依据'),'expected':t('expected result','预期结果')}
                same={k:name for k,name in fields.items() if ev.get(k) and ev[k]==d.get(k)}
                details=[t('Version  ','版本  ')+ev['version'],t(f'Baseline E{base:02}',f'基线 E{base:02}')]
                if same:details.append(t('Same ','')+t(' and ','、').join(same.values())+t(' as initially','与初测相同'))
                line('   /   '.join(details),TEAL,back=True)
                if 'steps' not in same:line(t('Retest steps   ','复测步骤   ')+t.steps(ev['steps']),INK,False,19)
                if 'basis' not in same:line(t('Reference   ','判断依据   ')+t.value(ev['basis']),INK,False,19)
                if 'expected' not in same:line(t('Expected   ','预期   ')+t.value(ev['expected']),INK,False,19)
            else:
                line(joined([t(f'Baseline E{base:02}',f'基线 E{base:02}'),
                    t('Steps, reference and expected result as in the initial test.',
                      '步骤、依据与预期同初测。')]),TEAL,back=True)
            if ev['conditions']:
                line(t('Conditions   ','适用条件   ')+ev['conditions'])
            line(t('Reviewed by   ','判定人   ')+ev['reviewer']+'   /   '+t('Retest signed   ','复测签署   ')+ev['time'])
        event=stamp_type+'  '+stamp if stamp else ''
        if not event and ev['kind']!='retest':
            event=t('Time  ','时间  ')+t.value(ev.get('time'))
        source=joined([event,origin,ev['environment'] if ev['environment']!=d['environment'] else ''])
        line(source)
        if ev.get('note'):line(t('Notes   ','说明   ')+t.steps(ev['note']))
        caption=(f"{width} x {height} px   /   {t('Masks','遮挡')}  {counts['mask']}   /   "
                 f"{t('Ignored','忽略比较')}  {counts['ignore']}   /   {t('Annotations','标注')}  {counts['box']}")
        line(caption)
        for m in ev['marks']:
            if m[0]=='ignore':
                r=region(m,width,height)
                line(t('Ignored region (px)','忽略区域（像素）')+f'   x={r.x()}   y={r.y()}   /   {r.width()} x {r.height()}')
        if diff:
            line(diff[3].splitlines()[0] if paired else diff)
        top=sum(row[4] for row in rows)+19
        panel_width=(self.w-28)//2 if paired else self.w
        # Reserve 29 dots for each short picture heading, 12 underneath.
        chrome=41*(2 if crop else 1)
        preferred=self.w if not paired else panel_width
        def sizing(budget):
            room=budget-top-chrome
            if room<1:return
            if crop:
                required=min(3.,self.w/crop.width())
                # Preserve the comparison scale before spending all free space
                # on an already enlarged crop. Reserve a real enlargement.
                detail=min(ceil(required*crop.height()),ceil(room*.40))
                if paired:
                    minimum=ceil(min(3.,preferred/width)*1.65*crop.height())
                    detail=min(detail,max(minimum,room-ceil(preferred*height/width)))
                scale=min(3.,preferred/width,(room-detail)/height)
                enlarged=min(required,(room-ceil(scale*height))/crop.height())
                scale=min(scale,enlarged/1.18)
                if scale<=0:return
            else:
                scale=min(3.,preferred/width,room/height)
                enlarged=0
            # Keep each frame readable even if this means fewer panels.
            # Under 230 PDF points paired screenshots obscure even medium text.
            # Give HD captures without a detail crop a dedicated full-width view.
            if paired and not crop and width>=1600:return
            minimum=460 if paired else (720 if width>=1600 else 510)
            if scale*width<min(minimum,width,preferred):return
            return scale,enlarged
        half=(self.bottom-133)//2
        left=self.bottom-self.y
        # A pair of results should be easy to compare on the same spread.
        compact=idx and (idx<len(d['evidence'])-1 or self.y>133)
        sizing_result=sizing(min(left,half)) if compact else sizing(left)
        if not sizing_result and left>half and self.y>133:
            sizing_result=sizing(left)
        if not sizing_result:
            sizing_result=sizing(half) if compact and idx<len(d['evidence'])-1 else None
            if not sizing_result:sizing_result=sizing(self.bottom-133)
            if sizing_result and self.y>133:self.start()
        if not sizing_result:
            # Exceptionally long captions, huge crops or uncommon aspect ratios
            # use the unbounded, flowing evidence layout.
            del self.md[sheet_md_start:]
            self.evidence(key,idx,d,images)
            return
        scale,enlarged=sizing_result
        self.box(0,self.y,self.w,2)
        self.y+=11
        for text,size,color,bold,step,ascent,back in rows:
            self.label(0,self.y+ascent,text,size,color,bold)
            if back:self.link(key,0,self.y,self.w,step)
            self.y+=step
        self.y+=8
        def place(filename,label,pixels,left,available,factor):
            raw=image_bytes(pixels)
            self.assets[filename]=sha256(raw).digest()
            self.archive.writestr(filename,raw)
            self.md.extend([f'![{literal(label)}]({filename})',''])
            w=max(1,floor(factor*pixels.width()))
            h=max(1,floor(factor*pixels.height()))
            x=left+(available-w)//2
            self.anchor(filename,self.y)
            self.label(left,self.y+19,label,18,TEAL,True)
            self.box(x-1,self.y+28,w+2,h+2)
            self.paint(('image',self.margin+x,self.y+29,w,h,filename))
            return h+41
        used=place(path,eid+'   /   '+t('Screenshot','截图'),display,0,panel_width,scale)
        if paired:
            place(diff[0],diff[1],diff[2],self.w-panel_width,panel_width,scale)
        self.y+=used
        if crop:
            self.y+=place(f'{key}/detail-{num:02}-01.png',eid+'   /   '+t('Detail','放大细节')+'  01',
                          display.copy(crop),0,self.w,enlarged)

    def issue(self, i, d, images):
        if (not d.get('quantity') and d['evidence'] and all(
                not ev.get('android') and 1<=img.width()/max(1,img.height())<=3
                and sum(m[0]=='box' for m in ev['marks'])<=1
                and (ev['kind']!='retest' or all(ev.get(x)==d.get(x) and d.get(x)
                     for x in ('steps','basis','expected')))
                for ev,img in zip(d['evidence'],images))):
            return self.case_sheet(i,d,images)
        t = self.t
        self.start(code(i))
        self.issue_anchor(i, d['title'], self.y)
        self.md.extend([f'<a id="{code(i).lower()}"></a>', ''])
        self.title(f"{code(i)}   /   {d['title']}")
        def detail(name,value,color=INK):
            self.field(name,value,color,compact=True)
        detail(t('Status', '处理进度'), t.name(d['status']), AMBER if _open(d) else TEAL)
        for row in _outcome_fields(d, t):
            detail(*row)
        for failure in d['_outcome'].open:
            if failure['conclusion']=='persists':
                n=failure['number']
                self.field(t('Failing check','失败实测')+f'   E{n:02}',
                           failure['result'],AMBER,f'{code(i)}/evidence-{n:02}.png',compact=True)
        if d.get('verification_invalid'):
            self.text(t.historical())
        detail(t('Severity', '严重程度'), t.name(d['severity']))
        detail(t('Initial version', '初测版本'), t.value(d['version']))
        detail(t('Environment', '环境'), d['environment'])
        detail(t('Category', '分类'), t.category(d))
        detail(t('Initial assessment', '初测判断'), t.name(d['decision']), TEAL)
        if d.get('reviewer') or d.get('decided_at'):
            detail(t('Reviewed by', '判定人及时间'), '   /   '.join((d['reviewer'], d['decided_at'])))
        self.section(t('Steps to reproduce', '复现步骤'))
        self.steps(t.steps(d['steps']))
        self.section(t('Business rule and observations', '预期依据与观察'))
        self.field(t('Source', '来源类型'), t.name(d['basis_type']))
        self.field(t('Reference', '来源文本或引用'), d['basis'])
        self.field(t('Conditions', '适用条件'), d['conditions'])
        qty = d.get('quantity')
        if qty:
            self.field(t('Observed unit', '观察口径'), t.value(t.name(qty.get('observed_metric'))))
            applicable = qty.get('applicable')
            mode = t('Yes', '是') if applicable is True else t('No', '否') if applicable is False else None
            self.field(t('Rule applies', '规则适用'), t.value(mode))
            fields = [('before', t('Initial', '初值')), ('requested', t('Requested', '操作量')),
                      ('pieces_per_unit', t('Pieces per unit', '单位系数')), ('after', t('Final', '终值'))]
            self.field(t('Quantity', '数量'), '   ·   '.join(
                name+'  '+t.value(qty.get(key)) for key, name in fields))
        self.field(t('Expected', '预期'), t.value(d['expected']))
        self.field(t('Observed initially', '初测实际'), d['actual'])
        if d['decision'] == 'needs_context':
            question = self.questions[i]
            self.field(t('Client question', '待确认项'), question, AMBER, target=question)
        else:
            self.field(t('Rationale', '判断说明'), t.reason(d))
        self.field(t('Notes', '备注'), d['note'])
        index=[]
        for ev in d['evidence']:
            number=ev['number']
            verdict=t.name(ev.get('conclusion')) if ev['kind']=='retest' else ''
            # Signature times belong to the signed detail and the brief. In this
            # navigation list prioritize location, build and result.
            index.append((f'E{number:02}',joined([t.name(ev['kind']),mobile_angle(ev,t),ev['version'],
                                                _actual_layout(ev,d,t),verdict,_round_context(ev,d,t)]),
                          f'{code(i)}/evidence-{number:02}.png'))
        index.extend(self.supports.index(i))
        if index:
            # Use the actual prefix width on a crowded page. Do not strand a
            # final evidence link on an otherwise empty page. Match field()
            # and lines() exactly, including the space reserved for page links.
            labels=QFontMetricsF(font(18,True),self.writer)
            narrow=max(96,ceil(max(labels.horizontalAdvance(row[0]) for row in index))+23)
            def index_height(compact,indent):
                size=19 if compact else 21
                fm=QFontMetricsF(font(size),self.writer)
                step=max(ceil(fm.height())+4,ceil(size*1.5))
                return 77+sum((6 if compact else 9)+sum(step if line else step//2
                    for line in self.wrapped(value,fm,indent,self.w-indent-113))
                    for _,value,_ in index)
            compact=self.y+index_height(False,252)>self.bottom
            indent=narrow if compact else 252
            if compact:
                height=index_height(True,indent)
                if height<=self.bottom-133:self.ensure(height)
            self.section(t('Evidence index', '证据索引'))
            for eid,value,target in index:
                self.field(eid,value,target=target,compact=compact,indent=indent)
        for j,ev in enumerate(d['evidence']):
            img=images[j]
            if (not ev.get('android') and ev['kind']=='retest' and
                1<=img.width()/max(img.height(),1)<=3 and sum(m[0]=='box' for m in ev['marks'])==1):
                self.desktop_sheet(code(i),j,d,images)
            else:
                self.evidence(code(i),j,d,images)

    def evidence(self, key, idx, d, images):
        t = self.t
        ev = d['evidence'][idx]
        baseline = d['evidence'][ev['baseline']]['number']
        original = images[idx]
        context = _round_context(ev, d, t)
        pair = ev.get('android') and self.supports.before(key,ev['number'])
        packet = bool(pair or d['_uses_layout'] and not ev.get('android'))
        def field(name, value, color=INK):
            self.field(name, value, color, compact=packet, indent=205 if packet else 252)
        number = ev['number']
        eid = f'E{number:02}'
        title = joined([eid, t.name(ev['kind']), context])
        # Start the evidence on a fresh page if its usual metadata and image
        # would be separated. Free-form notes may still span additional pages.
        height = min(1040, ceil(original.height()*min(3, self.w/original.width())))
        rows = 5 + (8 if ev['kind']=='retest' else 0)
        self.ensure(min(self.bottom-133, height+225+rows*41))
        self.section(title)
        field(t('Version', '版本'), t.value(ev['version']))
        source, stamp = _source_time(ev, t)
        if stamp:
            field(source, stamp)
        elif ev['kind'] != 'retest':
            field(t('Time', '时间'), t.value(ev['time']))
        if ev['kind'] == 'retest':
            field(t('Retest signed', '复测签署时间'), t.value(ev['time']))
        if not ev.get('android'):
            field(t('Environment', '测试环境'), ev.get('environment'))
        origin = t(*_SOURCES.get(ev.get('source'), ('Local image', '本地图片')))
        if ev.get('android'):
            a=ev['android']
            origin={'emulator':t('Android emulator','Android 模拟器'),
                    'physical':t('Android device','Android 真机')}.get(a['kind'],t('Android via ADB','Android 设备（ADB）'))
            origin+='   /   '+mobile_angle(ev,t)
            if a['system_bars']:origin+='   /   '+t('System bars masked','系统栏已遮挡')
            field(t('Device','设备'),(a['model'] or t('Unknown','未知'))+'   /   Android '+(a['android'] or t('Unknown','未知')))
            field(t('App package','应用包名'),a['package'])
        else:
            origin = joined([origin, mobile_angle(ev, t)])
        field(t('Image source', '图片来源'), origin)
        if ev['kind'] == 'retest':
            field(t('Baseline', '基线证据'), f"E{baseline:02}")
            if d['_uses_layout']:
                field(t('Actual layout','本轮布局'), _actual_layout(ev,d,t))
            # Only coalesce unchanged fields, never a modified procedure or rule.
            # The hyperlink points to the full initial text for this finding.
            if (packet and all(ev.get(k) == d.get(k) and d.get(k)
                               for k in ('steps','basis','expected'))):
                self.field(t('Procedure','复测方法'),
                           t('Same steps, reference and expected result as the initial test.',
                             '步骤、依据与预期均同初测。'),target=key,compact=True,indent=205)
            else:
                field(t('Retest steps', '复测步骤'), t.steps(ev['steps']))
                field(t('Reference', '来源文本或引用'), ev.get('basis'))
                field(t('Expected', '预期'), t.value(ev.get('expected')))
            field(t('Conditions', '适用条件'), ev.get('conditions'))
            field(t('Retest result', '复测实际'), ev.get('result'))
            field(t('Conclusion', '人工结论'), t.value(t.name(ev.get('conclusion'))),
                       TEAL if ev.get('conclusion') == 'fixed' and not chronology10.problem(ev) else AMBER)
            field(t('Reviewed by', '判定人'), ev.get('reviewer'))
        field(t('Notes', '说明'), t.steps(ev.get('note') or ''))
        marks = ev['marks']
        display = flattened(original, marks)
        counts = Counter(m[0] for m in marks)
        for m in marks:
            if m[0] == 'ignore':
                r = region(m, display.width(), display.height())
                field(t('Ignored region (px)', '忽略区域（像素）'),
                           f'x={r.x()}   y={r.y()}   /   {r.width()} x {r.height()}')
        caption = (f"{display.width()} x {display.height()} px   /   "
                   f"{t('Masks', '遮挡')}  {counts['mask']}   /   "
                   f"{t('Ignored', '忽略比较')}  {counts['ignore']}   /   "
                   f"{t('Annotations', '标注')}  {counts['box']}")
        padding = max(12, int(max(display.width(), display.height())*.014))
        crops = [region(m,display.width(),display.height()).adjusted(
            -padding,-padding,padding,padding).intersected(display.rect()) for m in marks if m[0]=='box']
        difference = ev['kind'] in ('control','retest')
        diff = None
        if pair:
            diff=self.comparison(key,idx,d,images) if difference else None
            if self.supports.pair(key,number,display,caption,crops,diff):return
        if (packet and len(crops)==1 and display.width() >= .83 * display.height()
                and self.bottom-self.y >= 860):
            diff = self.comparison(key, idx, d, images) if difference else None
            # For a desktop layout check, keep the screenshot together with its
            # annotated detail. When comparable, pair the two full frames at the
            # exact same scale. All PNG files retain their original pixel size.
            if self.evidence_panel(key, eid, number, display, caption, crops[0], diff):
                return
        columns = self.portrait_columns(display, crops)
        # A wide phone retest often leaves an enlarged detail stranded on the
        # following page. Pair it only if it remains materially larger than its source.
        if ev.get('android') and display.width()>display.height() and len(crops)==1:
            crop=crops[0]
            vertical=(self.w*display.height()/display.width() +
                      min(3.,self.w/crop.width())*crop.height()+210)
            left=round(.61*self.w)
            right=self.w-left-38
            scale=min(3.,left/display.width())
            detail_scale=min(3.,right/crop.width())
            if (self.y+vertical>self.bottom and detail_scale>=1.4*scale and
                    detail_scale*crop.height()+92<scale*display.height()<=1040):
                columns=(left,right)
        # Keep an unannotated phone capture beside its metadata if it would
        # otherwise waste a whole page and still renders at a readable scale.
        max_height = 1040
        if ev.get('android') and not crops and display.height() > display.width():
            room = self.bottom - self.y - 124
            if room >= min(860, display.height()):
                max_height = min(room, max_height)
        top = self.image(f'{key}/evidence-{number:02}.png',
                         eid+'   /   '+t('Screenshot', '截图'), display, caption,
                         available=columns[0] if columns else self.w, max_height=max_height)
        bottom = self.y
        if columns:
            self.y = top
            if len(crops)==1:
                # Align the enlarged area with its source on the screen, clamped
                # so labels and the lower edge still fit within the same page.
                crop=crops[0]
                height=round(min(columns[1]/crop.width(),1040/crop.height(),3.)*crop.height())
                source_y=top+round((bottom-top-18)*crop.center().y()/display.height())
                self.y=max(top,min(source_y-height//2-50,bottom-height-108))
        for n, crop in enumerate(crops, 1):
            label = f"{eid}   /   {t('Detail', '放大细节')}  {n:02}"
            width = columns[1] if columns else self.w
            self.image(f'{key}/detail-{number:02}-{n:02}.png', label, display.copy(crop),
                       left=self.w-width, available=width)
        if columns:
            self.y = bottom
        if difference:
            if diff is None:
                diff = self.comparison(key, idx, d, images)
            if isinstance(diff, str):
                self.text(diff, True)
            else:
                self.image(*diff)

    def evidence_panel(self, key, eid, number, display, caption, crop, comparison):
        t = self.t
        paired = isinstance(comparison, tuple)
        width = (self.w - 32)//2 if paired else self.w
        notes = [caption]
        if paired:
            notes.append(comparison[3].splitlines()[0])
        elif comparison:
            notes.append(comparison)
        fm = QFontMetricsF(font(18), self.writer)
        step = max(ceil(fm.height())+4, 27)
        lines = sum(sum(1 for _ in self.wrapped(line, fm, 0)) for line in notes)
        budget = self.bottom - self.y - lines*step - 166
        if budget < 620:
            return False
        detail_height = min(round(crop.height()*min(3., self.w/crop.width())), round(budget*.47))
        limit = min(budget-detail_height, 1040)
        scale = min(width/display.width(), limit/display.height(), 3.)
        if scale < min(.48, width/display.width()) or round(display.width()*scale) < 330:
            return False
        detail_limit = min(budget - round(display.height()*scale),1040)
        if min(3., self.w/crop.width(), detail_limit/crop.height()) < scale*1.18:
            return False
        for line in notes:
            self.md.extend([literal(line),''])
            self.lines(line,18,color=MUTED)
        origin = self.y
        self.image(f'{key}/evidence-{number:02}.png', eid+'   /   '+t('Screenshot','截图'),
                   display, available=width, max_height=limit)
        if paired:
            self.y = origin
            path,label,diff,_ = comparison
            self.image(path,label,diff,left=self.w-width,available=width,max_height=limit)
        self.image(f'{key}/detail-{number:02}-01.png',eid+'   /   '+t('Detail','放大细节')+'  01',
                   display.copy(crop), max_height=detail_limit)
        return True

    def comparison(self, key, idx, d, images):
        t = self.t
        ev = d['evidence'][idx]
        base = ev.get('baseline', 0)
        before, after = d['evidence'][base]['number'], ev['number']
        label = t('Visual difference', '像素差异') + f'   /   E{before:02} - E{after:02}'
        if images[base].size() != images[idx].size():
            prefix=f'E{before:02} / E{after:02}   ·   ' if ev.get('android') else ''
            return prefix+t('Different image sizes. Pixel comparison unavailable.',
                            '图片尺寸不同，无法逐像素比较。')
        marks = d['evidence'][base]['marks'] + ev['marks']
        img, n, total = compare(images[base], images[idx], marks, d['threshold'])
        excluded = img.width() * img.height() - total
        stats = (t(f'{n:,} of {total:,} comparable pixels changed',
                   f'{total:,} 个可比像素中变化 {n:,} 个') + f' ({100*n/total:.3f}%)'
                 if total else t('No comparable area', '无可比区域'))
        guidance=t('Red on the initial image marks changes. Read the new screenshot for current values.',
                   '红色标在初测图上，当前结果请看本轮截图。')
        caption = (stats + f"   /   RGB > {d['threshold']}   /   "
                   + t(f'{excluded:,} excluded', f'排除 {excluded:,} 个像素'))
        caption+='\n'+guidance
        return f'{key}/diff-{before:02}-{after:02}.png', label, img, caption


def _document(archive, records, t, scope, progress, pages, brief, detail_pages, supplements):
    data = QByteArray()
    stream = QBuffer(data)
    if not stream.open(QIODevice.WriteOnly):
        raise OSError('无法创建 PDF 缓冲区')
    report = Report(stream, archive, t, pages, brief)
    report.detail_pages=detail_pages or {}
    try:
        from support_report19 import SupportPages
        report.supports=SupportPages(report, {} if brief else supplements or {})
        selected = [(i, view, None) for i, _, _, view in records]
        report.overview(selected, scope)
        for n, (i, d, images, view) in enumerate(records, 1):
            if callable(images):
                from workspace import delivery_view, validate_delivery, require_owner
                try:
                    d,images=delivery_view(d,images())
                    for e,im in zip(d['evidence'],images):
                        if e.get('android'):
                            from android_meta import validate_attachment
                            validate_attachment(i,e,im)
                    validate_delivery(d,images)
                except ValueError as exc:
                    raise ValueError(f'{code(i)}   {exc}') from exc
            if brief:report.brief_issue(i,view)
            else:
                report.issue(i, view, images)
                report.supports.appendix(i)
            del images
            if progress:
                progress(n, len(records))
        report.write_pages()
    finally:
        if not report.p.end():
            raise OSError('无法完成 PDF')
    markdown='\n'.join(report.md).encode('utf-8')
    archive.writestr('report.md', markdown, compress_type=ZIP_DEFLATED)
    assets=report.assets
    assets['report.md']=sha256(markdown).digest()
    navigation = report.page, report.anchors, report.bookmarks, report.links
    del report
    stream.close()
    raw = bytes(data)
    del stream, data
    pdf = navigate(raw, *navigation)
    archive.writestr('report.pdf', pdf)
    assets['report.pdf']=sha256(pdf).digest()
    if pages:pages[0].assets=assets


def build(records, language='en', scope='', progress=None, preview=None, *, brief=False, presentation=None, detail_pages=None, supplements=None):
    """Build once in a worker. Pass an empty list to retain the layout, no pixels."""
    from workspace import delivery_view, validate_delivery, require_owner
    t = Labels(language)
    records = list(records)
    if not records:
        raise ValueError('请至少选择一条记录')
    ids = set()
    project = records[0][1]['project']
    if presentation:
        presentation.validate(project,())
        t.presentation=presentation
    for row, (i, d, images) in enumerate(records):
        if type(i) is not int or i < 1 or i in ids:
            raise ValueError('交付编号无效或重复')
        ids.add(i)
        require_owner(d)
        if d['project'] != project:
            raise ValueError('仅可合并同一个项目的记录')
        d = _numbered(d)
        if not callable(images):
            for e,im in zip(d['evidence'],images):
                if e.get('android'):
                    from android_meta import validate_attachment
                    validate_attachment(i,e,im)
        # The UI worker supplies loaders bound to one consistent read transaction.
        # Decode one issue at a time, and never decode unselected local candidates.
        if callable(images):
            from workspace import validate_state
            validate_state(d)
            records[row] = i, d, images, _client_view(d)
            continue
        try:
            d, images = delivery_view(d, images)
            validate_delivery(d, images)
            records[row] = i, d, images, _client_view(d)
        except ValueError as exc:
            raise ValueError(f'{code(i)}   {exc}') from exc
    if supplements:
        from support_report19 import validate
        validate(supplements,records)
    records.sort(key=_priority)
    _load_fonts()
    output = BytesIO()
    pages = [] if preview is not None else None
    with ZipFile(output, 'w') as archive:
        _document(archive, records, t, scope, progress, pages, brief, detail_pages, supplements)
    if preview is not None:
        if pages:
            pages[0].labels = frozenset(t.labels)
        preview[:] = pages
    return output.getvalue()
