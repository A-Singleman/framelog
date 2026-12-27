"""Signed layout constraints. Never infer a UI breakpoint from the aspect ratio.

The selector is the primary source. Earlier builds have no selector, so accept
unambiguous layout labels in the conditions and environment, not a mention in
steps, a copied requirement, a file name or an observed result.
"""
import re
import unicodedata
from i18n import language

LAYOUTS=('compact','wide')
_LABELS={
 'compact':('Compact','窄屏'), 'wide':('Wide','宽屏'), 'both':('Compact + Wide','窄屏和宽屏'),
 'unknown':('Unconfirmed','未确认'), '':('No layout specified','未指定布局')
}
def layout_label(value,lang=None):
    return _LABELS.get(value,_LABELS['unknown'])[(lang or language())=='zh']

def _key(s):
    return 'wide' if s.casefold() in ('wide','宽屏','宽版','宽屏布局') else 'compact'

# Keep compatibility deliberately small. Generic mentions like "wide range"
# or a word in a product name must not declare an observation.
_EXPLICIT=re.compile(r'(?<![\w.-])(?:layout|布局)\s*[:=：]\s*["\']?([a-z0-9_-]+|窄屏|紧凑|宽屏|宽版)["\']?',re.I)
_LABEL=re.compile(r'\b(compact|narrow|wide)[ -]+(?:layout|viewport|screen)\b|窄屏(?:布局)?|紧凑(?:布局|模式)|宽屏(?:布局)?|宽版布局',re.I)
_TOKEN=re.compile(r'(?:^|[|/·,，;；])\s*(wide|compact|narrow)\s*(?=$|[|/·,，;；])',re.I)
_BOTH=re.compile(r'(?:\blayout\s*[:=]\s*)?\b(?:(?:compact|narrow)\s*(?:and|[+&/,])\s*wide|wide\s*(?:and|[+&/,])\s*(?:compact|narrow))(?: layouts?)?\b|\bboth layouts\b|两种布局|宽窄屏|窄宽屏',re.I)

def _read(text):
    text=unicodedata.normalize('NFKC',text or '').casefold()
    found=set()
    for item in _EXPLICIT.finditer(text):
        tag=item[1]
        found.add(_key(tag) if tag in ('wide','compact','narrow','窄屏','紧凑','宽屏','宽版') else 'unknown')
    for item in _LABEL.finditer(text):
        found.add(_key(item[1] or item[0]))
    found.update(_key(item[1]) for item in _TOKEN.finditer(text))
    if _BOTH.search(text):
        found.update(LAYOUTS)
    if found and re.search(r'\b(?:not|except|without|excluding)\s+(?:a\s+|the\s+)?(?:wide|compact|narrow)\b|(?:非|不含|除外|不是)(?:窄屏|宽屏|紧凑)',text):
        return {'unknown'}
    return found

def _observation(text):
    # A sentence that mentions a layout may be a warning or an exclusion.
    # Only a complete field/segment is a positive legacy declaration. A
    # structured choice remains independent of unrelated free notes.
    text=unicodedata.normalize('NFKC',text or '').casefold()
    found=_read(text)
    if not found:return set()
    if len(found)!=1 or 'unknown' in found:return {'unknown'}
    parts=[x.strip() for x in re.split(r'[|/·,，;；\n]',text)]
    confirmed=False
    for part in parts:
        if not _read(part):continue
        if not (_TOKEN.fullmatch(part) or _LABEL.fullmatch(part) or _EXPLICIT.fullmatch(part)):
            return {'unknown'}
        confirmed=True
    return found if confirmed else {'unknown'}

def strip_layout(text):
    """Remove a previously declared layout from copied fields, preserve notes."""
    if _read(text):text=unicodedata.normalize('NFKC',text)
    text=_BOTH.sub('',text or '')
    text=_EXPLICIT.sub('',text)
    text=_LABEL.sub('',text)
    text=_TOKEN.sub('',text)
    text=re.sub(r'\bboth layouts\b','',text,flags=re.I)
    return text.strip(' |/·,，;；\t\n')

def layout_of(record):
    """An explicit unknown and contradictory evidence cannot satisfy a requirement."""
    if not record:return ''
    selected=record.get('layout') or ''
    if selected and selected not in (*LAYOUTS,'both'):return 'unknown'
    observed=record.get('kind')=='retest'
    read=_observation if observed else _read
    facts=read(record.get('conditions',''))
    # Contract text may impose an initial requirement. Never use a copied
    # procedure or rule to supply this round's declaration.
    if not observed:
        for key in ('steps','basis'):
            text=unicodedata.normalize('NFKC',record.get(key,''))
            if _EXPLICIT.search(text) or _BOTH.search(text) or _LABEL.search(text):facts.update(_read(text))
    env=read(record.get('environment',''))
    values=facts|env
    if 'unknown' in values:return 'unknown'
    if selected=='both':
        return 'unknown' if observed else 'both'
    if selected:values.add(selected)
    if len(values)>1:
        if not observed and not selected and facts==set(LAYOUTS):return 'both'
        return 'unknown'
    return next(iter(values),'')

def required_layouts(d):
    k=layout_of(d)
    return LAYOUTS if k=='both' else (k,) if k else ()

def fits(d,e):
    need=required_layouts(d)
    if not need:return True
    actual=layout_of(e)
    return actual in LAYOUTS and actual in need

def outstanding(d,good,directions):
    """Require a witness for every layout x direction, on one build."""
    from outcomes import orientation
    return tuple(k for k in required_layouts(d) if k=='unknown' or
                 any(not any(layout_of(e)==k and (not side or orientation(e)==side)
                             for e in good) for side in (directions or ('',))))

def missing_layouts(d,result=None):
    if not required_layouts(d):return ()
    from coverage7 import initial_directions,same_target,_conditions,_compatible
    from outcomes import resolve
    result=result or resolve(d)
    target=result.proof_target or result.target
    good=[e for e in result.active if e.get('conclusion')=='fixed' and
          same_target(e,target) and not _compatible(d,e) and _conditions(d,e)]
    return outstanding(d,good,initial_directions(d))
