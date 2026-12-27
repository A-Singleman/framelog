"""Local export policy. A short project prefix is a clue, not a global deny rule."""
from functools import lru_cache
import html, re, unicodedata
from urllib.parse import unquote
from i18n import tr

def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFKC',html.unescape(unquote(text))).casefold()
                   if unicodedata.category(c)!='Cf')

def key(text):
    return re.sub(r'[\s_\-‐‑‒–—.]+',' ',norm(text)).strip()

@lru_cache(maxsize=2048)
def matcher(name):
    # Latin words may touch Chinese text. Do not lose the boundary in 'LabsX'.
    left=r'(?<![a-z0-9])' if name[0].isascii() and name[0].isalnum() else ''
    right=r'(?![a-z0-9])' if name[-1].isascii() and name[-1].isalnum() else ''
    return re.compile(left+re.escape(name)+right)

_CONTEXT=re.compile(r'(?:(?:\b(?:client|customer|tenant|project|account|company|organization|workspace|recipient|brand|confidential)\b(?:\s+(?:name|id))?|客户|项目|租户|账号|公司|收件人)\s*(?:[:：=|,，]|\bis\b|为|是)\s*)["\'“‘]*$')
_TRANSFER=re.compile(r'(?:\b(?:send|deliver|assigned|belongs)\s+to|\breferences?|发给|属于)\s*["\'“‘]*$')
_NAMED=re.compile(r'(?:\b(?:client|customer|tenant|company|organization|recipient)\s+|(?:客户|项目|租户|公司|收件人)\s*)["\'“‘]*$')
_SWITCH=re.compile(r'(?:\bswitch(?:ed|ing)?\b.{0,60}\b(?:to|from)|切换到|转到)\s*["\'“‘]*$')
_COLUMN=re.compile(r'^(?:(?:client|project|customer|tenant|account|company|recipient)(?: (?:name|id))?|客户|项目|租户|公司|收件人)(?:名称)?$')
def customer_column(value):
    return bool(_COLUMN.fullmatch(key(value)))
_ORG=re.compile(r'\b(?:llc|ltd|inc|corp|gmbh|logistics|freight|enterprises|holdings|industries|group)\b|有限责任公司|有限公司')
class Audience(tuple):
    def identity(self,text,source,labels=()):
        for token in getattr(self,'private',()):
            if matcher(token).search(key(text)):return 'private'
        if not self and not self.distinct:return ''
        for unique in self.distinct:
            if matcher(unique).search(norm(text)):return 'name'
        value=key(text)
        # Protect only true current-name spans. An overlapping longer name
        # from a different customer must still be checked in its entirety.
        owned=[m.span() for m in matcher(self.audience).finditer(value)] if self.audience else []
        for word in self:
            if word not in value:continue
            for match in matcher(word).finditer(value):
                a,b=match.span()
                if any(l<=a and b<=r and (l<a or r>b) for l,r in owned):continue
                # Only exact headings emitted by this particular rendering can
                # overlap. All fields and attachments are checked separately.
                if source=='generated' and word in labels:continue
                if word in self.strong:return 'alias' if word in self.aliases else 'name'
                # One-word titles may also be system/environment vocabulary.
                # Require an identity marker, a dedicated value, or an
                # independently recorded alias. Never infer from token length.
                before=value[max(0,a-140):a]
                # An incidental project prefix inside an explicitly registered
                # compound recipient is not a standalone client reference.
                # Keep aliases, complete names, order IDs and client hints protected.
                if (source=='identity' and value==getattr(self,'permitted_label','')
                        and a>0 and b==len(value) and re.fullmatch(r'[^\W\d_]+(?: [^\W\d_]+)+',norm(text))
                        and word not in self.surnames and word not in self.singles
                        and word not in self.client_words and not _CONTEXT.search(before)
                        and not _TRANSFER.search(before) and not _NAMED.search(before)):continue
                if _CONTEXT.search(before) or source=='identity':
                    return 'reference'
                if word in self.surnames or word in self.singles:
                    if (_NAMED.search(before) or _TRANSFER.search(before)) and (
                            word in self.surnames or re.match(r"\s*(?:$|[,;，；。!?])",value[b:])):
                        return 'reference'
                    # Match standalone values even in externally supplied PDF
                    # text. A word inside a sentence is a weaker signal.
                    if value==word or (source=='filename' and value.rsplit(' ',1)[0]==word):
                        return 'name'
                    if source=='generated' and re.search(r'(?:^|\n)\s*'+re.escape(word)+r'\s*(?:$|\n)',norm(text)):
                        return 'reference'
                    if re.search(r'[/|,;，；]\s*$',before) and re.match(r'\s*(?:[/|,;，；]|$)',value[b:]):
                        return 'name'
                    if _SWITCH.search(before) and re.match(r'\s*(?:and back|$|[,;，；])',value[b:]):
                        return 'reference'
        return ''

def terms(project,others,aliases=None):
    audience=key(project)
    strong,manual,singles,hints,surnames=set(),set(),set(),set(),set()
    distinct=set()
    for label in others:
        name=key(label)
        if not name or label==project:continue
        if name==audience:
            if norm(label)!=norm(project):distinct.add(norm(label))
            continue
        pieces=name.split()
        if len(pieces)>1 or not name.isascii() or any(c.isdigit() for c in name):
            strong.add(name)
        else:singles.add(name)
        if len(pieces)>1 and pieces[0]!=audience:
            hints.add(pieces[0])
            if _ORG.search(' '.join(pieces[1:])):surnames.add(pieces[0])
    for owner,names in (aliases or {}).items():
        if owner==project:continue
        for label in names:
            value=key(label)
            if value:manual.add(value)
    strong.update(manual)
    obj=Audience(sorted(strong|hints|singles,key=lambda x:(-len(x),x)))
    obj.audience=audience
    obj.strong=frozenset(strong)
    obj.aliases=frozenset(manual)
    obj.singles=frozenset(singles)
    obj.surnames=frozenset(surnames)
    obj.distinct=frozenset(distinct)
    obj.policy=(audience,obj.distinct,obj.strong,obj.aliases,obj.singles,obj.surnames,frozenset(hints))
    return obj

def load_aliases(store):
    db=store.db
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='client_alias12'").fetchone():return {}
    result={}
    for project,alias in db.execute('SELECT project, alias FROM client_alias12 ORDER BY project,alias'):
        result.setdefault(project,[]).append(alias)
    return result

def save_aliases(store,project,aliases):
    """Local workspace policy only. Never changes issue signatures or ownership."""
    values={}
    for label in aliases:
        clean=label.strip()
        if not clean:continue
        if not key(clean) or len(clean)>80 or any(ord(c)<32 for c in clean):
            raise ValueError(tr('Use one short name per line, up to 80 characters.', '每行一个简称，最多 80 个字符。'))
        values[key(clean)]=clean
    if len(values)>32:
        raise ValueError(tr('Use at most 32 aliases per project.', '每个项目最多 32 个别名。'))
    db=store.db
    with db:
        db.execute('BEGIN IMMEDIATE')
        from workspace import confirmed
        if not project or not any(confirmed(d) and d.get('project')==project for _,d in store.list()):
            raise ValueError(tr('Project changed. Reopen export.', '项目已变化，请重新打开交付窗口。'))
        db.execute('CREATE TABLE IF NOT EXISTS client_alias12(project TEXT NOT NULL,alias TEXT NOT NULL,PRIMARY KEY(project,alias))')
        db.execute('DELETE FROM client_alias12 WHERE project=?',(project,))
        db.executemany('INSERT INTO client_alias12(project,alias) VALUES (?,?)',[(project,v) for v in values.values()])

def catalog(store,project,records=None):
    if records is None:records=(d for _,d in store.list())
    from clients19 import audience
    return audience(store,project,records)
