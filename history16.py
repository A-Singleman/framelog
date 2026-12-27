"""Window-local search and display data. Never used to authorize a write or delivery."""
from dataclasses import dataclass
from html import escape

from i18n import language, tr
from outcomes import resolve
from panels import translated
from timeline6 import orientation, layout_name
from workbench15 import BUSINESS
from workspace import confirmed


@dataclass(frozen=True, slots=True)
class HistoryRow:
    issue: int
    title: str
    project: str
    status: str
    severity: str
    version: str
    bound: bool
    conflict: bool
    badge: str
    tooltip: str
    search: str

    @classmethod
    def read(cls, i, d):
        from coverage7 import same_target
        result = resolve(d)
        title, project = d['title'], d['project']
        status, severity = d['status'], d['severity']
        state, level = translated(status), translated(severity)
        badge = ''
        if result.conflict and result.open and not any(
                e['conclusion']=='fixed' and same_target(e,result.target) for e in result.active):
            badge = state
        layout = layout_name(d)
        if result.gap=='conditions' and layout and not result.open:
            badge = tr('Retest needed','待补测')
        has_round = any(e['kind']=='retest' and not e.get('pending') for e in d['evidence'])
        version = (result.target or {}).get('version') or (
            tr('Not set','尚未指定') if has_round else d['version'])
        header = '    ·    '.join(filter(None,(project or tr('Unassigned','待确认'),version,state,level)))
        tooltip = '<qt>'+escape(header)+'<br>'+escape(title or tr('Untitled issue','未命名问题'))+'</qt>'
        fields = [d[k] for k in ('project','title','version','environment','category','steps',
                                  'expected','actual','status','severity','note','reason','reviewer')]
        fields.extend((state,level,'conflict 冲突' if result.conflict else '',
                       d.get('conditions',''),d.get('layout',''),layout))
        fields.extend(d.get(k,'') for k,*_ in BUSINESS)
        fields.extend(e['version'] for e in d['evidence'])
        fields.extend(' '.join((e.get('conditions',''),e.get('reviewer',''),orientation(e),
                                e.get('layout',''),layout_name(e))) for e in result.active)
        return cls(i,title,project,status,severity,version,confirmed(d),result.conflict,badge,
                   tooltip,(f'FL-{i:04} '+' '.join(fields)).casefold())


class HistoryIndex:
    """Retain strings and counts only. An uncommitted snapshot must not outlive a rollback."""
    def __init__(self):
        self._key = None

    def read(self, store):
        from project_review15 import approved
        db = store.db
        # data_version tracks other connections only. total_changes covers our
        # own inserts, updates and deletes, including changes before a rollback.
        def key():
            if db.in_transaction:
                return None
            return db, db.total_changes, db.execute('PRAGMA data_version').fetchone()[0], language()

        current = key()
        if current is not None and self._key == current:
            return self
        self._key = None
        rows, counts, images = [], {}, {}
        unassigned = False
        for i,d in store.list():
            row = HistoryRow.read(i,d)
            rows.append(row)
            if not row.bound:
                unassigned = True
                continue
            name = row.project
            counts[name] = counts.get(name,0)+1
            if d.get('sample'):
                continue
            total, waiting = images.get(name,(0,0))
            for entry in d['evidence']:
                if not entry.get('pending'):
                    total += 1
                    waiting += int(not approved(entry))
            images[name] = total,waiting
        self.rows, self.counts, self.images, self.unassigned = tuple(rows),counts,images,unassigned
        if current is not None and current == key():
            self._key = current
        return self
