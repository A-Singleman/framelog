"""Explicit batch actions. Keep the active issue, evidence and signatures independent."""
from copy import deepcopy
from PySide6.QtCore import QEvent, QEventLoop, QObject, Qt
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtWidgets import QDialog, QPushButton
from i18n import tr, bind_language
from workspace import confirmed
import flow19


def setup(w):
    w.prior_regions = None
    w.inline_round = None
    w.batch_anchor = None
    w.build_options = {}
    flow19.setup(w)
    for key, callback in [('Ctrl+Alt+Return', lambda: next_draft(w)),
                          ('Ctrl+Alt+M', lambda: flow19.copy_rule(w)),
                          ('Ctrl+Alt+Enter', lambda: next_draft(w)),
                          ('Ctrl+Shift+D', lambda: compare_marks(w))]:
        hot = QShortcut(QKeySequence(key), w)
        hot.setAutoRepeat(False)
        hot.activated.connect(callback)
        w.hot.append(hot)


def save_button(w, row):
    from theme14 import skin
    w.quick_draft = w.action(lambda: next_draft(w), '', 'Save + next', '草稿续记', 'soft')
    w.quick_draft.setFocusPolicy(Qt.ClickFocus)
    skin(w.quick_draft,'padding:4px 5px')
    w.ui(w.quick_draft,'setToolTip',
         'Save as a draft and continue with the next image or an empty issue in this project.    Ctrl+Alt+Enter',
         '保存为草稿，继续下一张或同项目空白记录。    Ctrl+Alt+Enter')
    row.addWidget(w.quick_draft)


def fit_footer(w):
    short=not w.quick_draft.isHidden() and w.form.width()<330
    w.record_button.setText(tr('Record' if short else 'Record && assess', '记录并判断'))


def next_draft(w):
    if w.assessment or w.inline_round or w.fields['status'].currentData()!='Draft':return
    if w.capture_dialog and w.capture_dialog.isVisible():
        return w.feedback(tr('Finish capturing before saving the next draft.', '请先完成取证，再继续下一条草稿。'))
    if not w.persist() or not w.owner_ready():return
    if w.data['status']!='Draft' or w.data.get('sample'):return
    if not w.images:
        return w.feedback(tr('Add a screenshot first. This draft is saved.', '请先添加截图。当前草稿已保存。'))
    if not w.data['title'].strip():
        w.fields['title'].setFocus()
        return w.feedback(tr('Name the issue to continue. Your image is saved.', '填写问题标题即可继续。截图已保存。'))
    current=w.current
    if w.import_queue:
        from workflow15 import queue_images
        queue_images(w,advance=True)
    else:w.new_related()
    if w.current!=current:
        w.feedback(tr(f'FL-{current:04} saved as a draft. Add details later from Drafts.',
                      f'FL-{current:04} 已存为草稿，可稍后筛选「草稿」继续完善。'))


def anchor(w):
    if not w.images or not confirmed(w.data):return
    e=w.data['evidence'][0]
    if e.get('android') or e.get('pending') or e['kind']!='initial':return
    return (w.current,e['uid'],w.reusable_context())


def previous(w, queue):
    """Only the immediate predecessor in the same import, never a stored template."""
    if not w.batch_anchor or anchor(w)!=w.batch_anchor or queue.get('anchor')!=w.batch_anchor:return
    e=w.data['evidence'][0]
    if not e['marks']:return
    return dict(src=w.current,uid=e['uid'],rev=w.data.get('revision'),context=w.reusable_context(),
                size=w.images[0].size(),marks=deepcopy(e['marks']),owner=queue.get('owner'))


def advance(w, queue, prior):
    queue['anchor']=w.batch_anchor=anchor(w)
    w.prior_regions=prior if w.batch_anchor else None
    flow19.advance(w,queue)
    w.update_status()
    w.info()


def available(w):
    p=w.prior_regions
    if (not p or w.assessment or w.board.mode!=0 or w.has_retest() or w.board.marks or
            anchor(w)!=w.batch_anchor or len(w.images)!=1 or w.data['status']!='Draft' or
            w.images[0].size()!=p['size']):return False
    return all(w.fields[k].text()==v for k,v in p['context'].items()) and w.reusable_context()==p['context']


def refresh_marks(w):
    use_batch=available(w)
    flow19.refresh(w,use_batch)
    button=w.reapply
    button.setVisible(use_batch or w.can_reuse_marks())
    w.compare_areas.setVisible(w.can_reuse_marks() and w.board.width()>=650)
    if use_batch:
        source=f"FL-{w.prior_regions['src']:04}"
        title=tr('Copy areas','套用前图区域')
        tip=tr(f'Copy marks, masks and ignored areas from {source}. Verify the placement and review this image.',
               f'套用 {source} 的标注、遮挡和忽略区域。请核对位置并重新复核本图。')
    else:
        title=tr('Apply marks','套用标记') if w.board.mode>=2 else tr('Reuse initial marks','套用初测标记')
        tip=tr('Copy the initial marks. To copy and compare, press Ctrl+Shift+D.',
               '套用初测标记。套用并查看差异可按 Ctrl+Shift+D。')
    button.setText(title)
    button.setToolTip(tip+'    Ctrl+Shift+M')
    button.setAccessibleName(tip)


def copy_regions(w):
    from panels import warning
    if not available(w) or not w.persist() or not available(w):return
    p=w.prior_regions
    try:
        src=w.store.current(p['src'])
        dst=w.store.current(w.current)
        if (not confirmed(src) or not confirmed(dst) or src.get('revision')!=p['rev']
                or not flow19.batch_current(w,p)
                or dst.get('revision')!=w.data.get('revision') or not src['evidence']
                or src['evidence'][0].get('uid')!=p['uid']
                or src['evidence'][0].get('android') or src['evidence'][0]['marks']!=p['marks']
                or any(d.get(k)!=v for k,v in p['context'].items() for d in (src,dst))):
            raise ValueError(tr('The batch changed. Mark this image manually.', '批次记录已变化。请单独标注本图。'))
        source=w.store.photo(p['src'],src['evidence'][0])
    except Exception as exc:
        w.prior_regions=None
        refresh_marks(w)
        return warning(w,exc)
    w.board.remember()
    w.board.marks.extend(deepcopy(p['marks']))
    w.data['review_required']=True
    w.board.change()
    flow19.copied(w,source)
    return True


def compare_marks(w):
    if w.assessment or not w.can_reuse_marks():return
    w.apply_initial_marks()
    if w.board.mode==1 and w.board.marks:
        w.switch(3)
        w.feedback(tr('Compared with initial marks. Inspect masks on the selected image.',
                      '已套用初测标注并比较。请查看所选图并核对遮挡。'))


def remember_build(w,e):
    key=(w.data['project'],e['environment'])
    previous=w.build_options.get(key,())
    w.build_options[key]=[e['version'],*[s for s in previous if s!=e['version']][:1]]


def install_import(d, row):
    """The visible build is an explicit file-picker action, never an inferred target."""
    studio=d.parentWidget()
    flow19.observed(d)
    key=d.d['project'],d.env.text()
    d.import_builds={}
    if (not getattr(studio,"build_options",None) or not approved_context(d,studio,key) or not key[1].strip()
            or not d.d['evidence'] or d.d['evidence'][0].get('android')):return
    for name in getattr(studio,'build_options',{}).get(key,()):
        if not name or not name.isprintable() or d.open.fontMetrics().horizontalAdvance(name)>74:continue
        b=QPushButton()
        b.setAutoDefault(False)
        b.setObjectName('soft')
        d.import_builds[name]=b
        row.addWidget(b)
        b.clicked.connect(lambda checked=False,v=name: import_build(d,studio,key,v))
    if not d.import_builds:return
    flow19.layouts(d,row,studio,key)
    def refresh(*_):
        on=d.im.isNull() and d.material.currentIndex()==0 and not d.version.text() and d.env.text()==key[1]
        for value,b in d.import_builds.items():
            b.setText(tr('Import ','导入 ')+value.replace('&','&&')+'…')
            b.setToolTip(tr('Choose an image tested on build ','选择本次实测版本的截图 ')+value)
            b.setVisible(on)
    d.refresh_imports=refresh
    d.version.textChanged.connect(refresh)
    d.env.textChanged.connect(refresh)
    d.material.currentIndexChanged.connect(refresh)
    bind_language(d,refresh)
    refresh()


def approved_context(d,w,key):
    return bool(hasattr(w,'data') and 'project' in getattr(w,'fields',{}) and confirmed(d.d) and confirmed(w.data)
                and w.data['project']==w.fields['project'].text()==key[0]
                and w.data['evidence'] and d.d['evidence']
                and w.data['evidence'][0]['uid']==d.d['evidence'][0]['uid'])


def import_build(d,w,key,name):
    def valid():
        return (approved_context(d,w,key) and name in w.build_options.get(key,())
                and d.env.text()==key[1] and not d.version.text() and d.index is None
                and not d.version.isReadOnly())
    if not d.im.isNull() or not valid():return
    d.browse()
    if d.im.isNull() or not valid():return
    d.version.setText(name)
    # Never edit the steps by substitution. Offer selection when they mention
    # the old version so the tester can explicitly replace the original text.
    if d.d['version'] and d.d['version'] in d.steps.toPlainText():
        d.select_step_text()
        d.area.ensureWidgetVisible(d.steps,0,12)
    else:
        d.result.setFocus()
        d.area.ensureWidgetVisible(d.result,0,12)
    return True


class InlineGuard(QObject):
    def eventFilter(self,w,event):
        if event.type()==QEvent.Close:
            event.ignore()
            w.inline_round.title.setText(tr('Save or cancel this retest before closing.',
                                           '请保存或取消本轮复测后再关闭。'))
            w.inline_round.cancel.setFocus()
            return True
        if event.type()==QEvent.Resize:
            w.inline_round.setGeometry(w.rect())
        return False


def run_retest(w,d):
    """Batch workspace uses the same dialog as a child page. Keep parent input locked."""
    if (not w.import_queue or not w.batch_anchor or anchor(w)!=w.batch_anchor
            or w.width()<1080 or w.height()<700 or w.capture_dialog and w.capture_dialog.isVisible()):
        return d.exec()
    guard=InlineGuard()
    loop=QEventLoop()
    active=[hot for hot in w.findChildren(QShortcut) if hot.parent() is w and hot.isEnabled()]
    for hot in active:hot.setEnabled(False)
    w.inline_round=d
    w.installEventFilter(guard)
    w.base.setEnabled(False)
    w.base.hide()
    try:
        d.inline_owner=(w,w.current,w.data.get("revision"))
        d.setParent(w,Qt.Widget)
        d.setGeometry(w.rect())
        d.finished.connect(loop.exit)
        d.show()
        d.raise_()
        d.version.setFocus()
        return loop.exec()
    finally:
        w.removeEventFilter(guard)
        w.inline_round=None
        d.hide()
        w.base.show()
        w.base.setEnabled(True)
        for hot in active:hot.setEnabled(True)
        w.retest_button.setFocus()
