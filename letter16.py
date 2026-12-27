"""Local delivery drafts, derived only from the exact saved selection."""
from collections import Counter
import chronology10
import outcomes
from coverage7 import same_target, gap_text
from facts16 import describe, limited, excluded, observation
from trends15 import signal


def category(d):
    r=d['_outcome']
    if d['status']=='Draft':return 'draft'
    if r.status=='Verified' and r.conclusion=='fixed':
        return 'limited' if limited(r) else 'verified'
    if d.get('decision')=='needs_context':return 'question'
    if d.get('decision') in ('matches','not_defect') and r.status not in ('Pending','Reopened'):
        return 'expected'
    from angles17 import pinned_failure
    if pinned_failure(d,r) and not any(e is not r.target and e['conclusion']=='persists' for e in r.open):
        return 'held'
    if signal(d):return 'regressed'
    if any(e['conclusion']=='persists' and not chronology10.problem(e) and
           outcomes.valid_facts(d,e) and same_target(e,r.target) for e in r.open):
        return 'failing'
    if r.held:return 'held'
    if (d.get('verification_invalid') or r.gap in ('clock','time','unknown','source') or
        (r.active and not r.target) or any(chronology10.problem(e) and same_target(e,r.target)
        for e in outcomes.rounds(d)) or any(not outcomes.valid_facts(d,e) for e in r.active)
        or r.open):return 'insufficient'
    if not r.active and r.status not in ('Pending','Reopened') and d['decision'] in ('defect','rule_mismatch'):
        return 'initial'
    if not r.active and r.status not in ('Pending','Reopened'):return 'insufficient'
    return 'pending'


def residual_failure(d):
    r=d['_outcome']
    # Don't request a fix for an earlier build, an invalid observation, or a
    # condition that subsequently passed on this exact target.
    for e in excluded(d,r):
        if (e['conclusion']!='persists' or not same_target(e,r.target)
                or chronology10.problem(e) or not outcomes.valid_facts(d,e)):continue
        if not any(p['conclusion']=='fixed' and same_target(p,r.target)
                   and not chronology10.problem(p) and outcomes.valid_facts(d,p)
                   and outcomes.condition(p)==outcomes.condition(e)
                   and outcomes.stamp(p) and outcomes.stamp(e) and outcomes.stamp(p)>outcomes.stamp(e)
                   for p in outcomes.rounds(d)):return True
    return False


def compose(record,lang,compact=False):
    from publication import _client_view,_numbered,client_question,code,Labels
    zh=lang=='zh'
    def t(en,cn):return cn if zh else en
    rows=[(i,_client_view(_numbered(raw))) for i,raw in record.rows]
    grouped=[(i,d,category(d)) for i,d in rows]
    counts=Counter(k for _,_,k in grouped)
    total=len(rows)
    verified,regressed=counts['verified'],counts['regressed']
    opened=total-verified-counts['limited']-counts['expected']
    titles=[('the detailed QA report and supporting evidence','详细报告和配套证据'),
            ('the detailed QA report','详细测试报告'),
            ('the executive summary','管理简报'),
            ('the executive summary, detailed QA report and supporting evidence','管理简报、详细测试报告和配套证据'),
            ('the issue list','问题清单')]
    targets=[d['_outcome'].target for _,d in rows]
    builds=sorted(set(e['version'] for e in targets if e))
    version=builds[0] if len(builds)==1 and all(targets) else ''
    about=t(' for version '+version,'，目标版本为 '+version) if version else ''
    msg=[t('Hi,','您好，'),t('I’ve attached '+titles[record.kind][0]+about+'.',
                             f'随附{titles[record.kind][1]}，共 {total} 条记录'+about+'。')]
    if not version and builds and len(builds)<=4:
        msg[-1]+=t(' Retest targets include '+', '.join(builds)+'.','复测涉及版本 '+ '、'.join(builds)+'。')
    project=record.project
    scope=' '.join(record.scope.split())
    identity=project
    if record.presentation and record.presentation.report_id:identity+='  /  '+record.presentation.report_id
    msg[-1]+='\n'+t('Project: ','项目　')+identity
    if not builds:
        originals=sorted({d.get('version','') for _,d in rows if d.get('version')})
        if originals:msg[-1]+='  ·  '+', '.join(originals)
    if scope:msg[-1]+='\n'+t('Scope: ','范围　')+scope
    parts=[]
    if verified:
        parts.append(t('I verified the fix under all required conditions.' if total==1 else
                       f'I verified fixes for {verified} of the {total} reported items.',
                       f'已验证修复 {verified} 条。'))
    if counts['limited']:
        n=counts['limited']
        parts.append(t(f'{n} '+('item passed' if n==1 else 'items passed')+' only within the approved scope.',
                       f'限定范围内通过 {n} 条。'))
    if counts['expected']:
        n=counts['expected']
        parts.append(t(f'{n} '+('item was' if n==1 else 'items were')+' classified as non-defects.',
                       f'非缺陷 {n} 条。'))
    if opened:
        line=t(str(opened)+(' item remains open' if opened==1 else ' items remain open'),f'尚未解决 {opened} 条')
        labels={
            'regressed':('that failed again after passing an earlier retest','条出现修复后再次失败'),
            'failing':('still failing','条持续失败'),
            'initial':('confirmed at initial testing','条初测已确认缺陷'),
            'pending':('awaiting completion of retesting','条待完成复测'),
            'held':('held open for review','条人工保留待核对'),
            'insufficient':('with insufficient evidence','条验证证据不足'),
            'question':('awaiting your clarification','条待您确认'),
            'draft':('in draft, with no final decision','条草稿，尚无最终结论')}
        breakdown=[str(counts[k])+' '+t(en,cn) for k,(en,cn) in labels.items() if counts[k]]
        if zh:line+='，其中 '+'、'.join(breakdown)
        else:
            if len(breakdown)>1:breakdown[-2:]=[' and '.join(breakdown[-2:])]
            if opened==1:
                # The following detail supplies the action and evidence ID.
                if counts['failing']:line+=' after retesting'
                elif counts['initial']:line+=' from the initial test'
                else:line+=', including '+', '.join(breakdown)
            else:line+=', including '+', '.join(breakdown)
        parts.append(line+t('.','。'))
    msg.append(t(' ','').join(parts))
    details=[]
    for i,d,kind in grouped:
        r=d['_outcome']
        if kind=='initial':
            info=t('Confirmed during initial testing.','初测已确认缺陷。')
        elif kind=='draft':
            info=t('Draft only. Assessment pending.','草稿，尚未判断。')
        elif kind=='question':
            info=client_question(d,lang) or Labels(lang).question(d)
        # A list of open retests must account for persistent failures too.
        # A failure does not need a conflicting pass to merit a detail line.
        elif (limited(r) or kind in ('pending','held','insufficient','failing','regressed')
              or total==1 or any(e.get('android') for e in r.active)
              or (kind=='verified' and not opened and total<=6 and not compact)):
            info=describe(d,r,lang)
            if r.gap and (gap:=gap_text(d,r,lang)) and gap not in info:
                info=' · '.join(filter(None,(info,gap)))
            if not info and r.open:
                info=' · '.join(observation(e,lang,version=True) for e in r.open)
            if not info and r.target:info=observation(r.target,lang)
            if r.held:
                info=' · '.join(filter(None,(t('Held open for review','人工保留，尚未结案'),info)))
            if limited(r) and not info:info=r.scope['reason']
        else:continue
        # Only closed items may omit a detail. A manual decision or a test
        # without a layout can legitimately have no coverage description.
        if not info:
            info={'held':t('Held open for review.','人工保留，尚未结案。'),
                  'insufficient':t('Further evidence required.','尚需补充有效证据。'),
                  'pending':t('Retest pending.','待复测。'),
                  'regressed':t('Failed again.','复测再次失败。'),
                  'failing':t('The issue persists.','仍然失败。')}.get(kind,'')
        if info:
            build=r.target['version'] if r.target and not version else ''
            title=''
            if kind=='verified' and compact:continue
            if kind!='expected' and (total>1 or kind=='initial' or any(e.get('android') for e in r.active) or
                    getattr(getattr(record,'presentation',None),'report_id','')):
                title=' '.join(d.get('title','').split())
                if len(title)>84:title=title[:83].rstrip()+'…'
                if kind=='verified' and not compact and r.target and r.target.get('conclusion')=='fixed':
                    observed=' '.join(r.target.get('result','').split())
                    if observed and len(observed)<=155 and not (not zh and any('\u4e00'<=c<='\u9fff' for c in observed)):
                        title=observed
            details.append(' · '.join(filter(None,(code(i),build)))+' — '+
                           ' · '.join(filter(None,(title,' '.join(info.split())))))
    if details:msg.append('\n'.join(details))
    actions=[]
    failed=counts['failing'] or counts['regressed'] or counts['initial']
    residual=any(residual_failure(d) for _,d in rows)
    if failed and residual:
        actions.append(t('Please let me know when fixes are ready to retest, including the failure outside the approved scope.',
                         '请在修复版本可用时告知，以便复测仍失败的项目，包括本次签署排除的失败项。'))
    elif failed:
        result=rows[0][1]['_outcome']
        angles={outcomes.orientation(e) for e in result.open
                if e.get('android') and e.get('conclusion')=='persists'
                and same_target(e,result.target) and not chronology10.problem(e)}
        mode=next(iter(angles)) if total==1 and len(angles)==1 and len(result.open)==1 else ''
        if mode in ('portrait','landscape'):
            cn={'portrait':'竖屏','landscape':'横屏'}[mode]
            actions.append(t(f'Please let me know when a corrected build is ready so I can retest in {mode} mode.',
                             f'请在修复版本可用时告知，以便重新验证{cn}。'))
        else:
            actions.append(t('Please let me know when a corrected build is ready for retesting.',
                             '请在修复版本可用时告知，以便安排复测。'))
    elif residual:
        actions.append(t('Please let me know when the issue outside the approved scope is ready for retesting.',
                         '请在排除项中的失败问题修复后告知，以便安排复测。'))
    if counts['question']:actions.append(t('Could you confirm the expected behavior for the open question?' if counts['question']==1 else
                                          'Could you confirm the expected behavior for the open questions?',
                                          '请确认待答问题中的预期行为。'))
    if counts['pending']:actions.append(t('I’ll complete the remaining checks on the current target.',
                                          '我会继续完成当前目标版本的剩余验证。'))
    if counts['insufficient']:actions.append(t('I’ll repeat the affected tests and collect valid evidence before sign-off.',
                                               '我会补测并收集有效证据，再判断是否结案。'))
    if counts['held']:actions.append(t('The items held open need a fresh review before closure.','人工保留项需重新核对后再结案。'))
    if counts['draft']:actions.append(t('Please treat the drafts as provisional.','草稿仅供参考。'))
    if counts['limited'] and not actions:
        actions.append(t('The approval covers only the conditions listed above.','验收结论仅适用于上述签署范围。'))
    if not actions:actions.append(t('Verification is complete for the reported scope.','本次范围内的验证已完成。'))
    msg.append(t(' ','').join(actions))
    if compact:
        intro=identity+(('   ·   '+', '.join(builds)) if builds else (('   ·   '+', '.join(originals)) if originals else ''))
        if scope:intro+='\n'+t('Scope: ','范围　')+scope
        return '\n'.join([intro,*msg[2:]])
    return '\n\n'.join(msg)
