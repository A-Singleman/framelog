"""Opt-in executable replay of the six independent RC2 findings on synthetic data."""
from zipfile import ZipFile
from PySide6.QtTest import QTest
from engine import *
from panels import Decision,Retest,Delivery,Review
from acceptance import synthetic,click,select
from workspace import now
from publication import summary,issue_pages


def regression(Studio,out,wait,record):
    path=out/'RC3-独立回放.sqlite3'
    w=Studio(path,False)
    w.resize(1280,720)
    w.show()
    wait(110)
    def shot(widget,name):
        wait()
        assert widget.grab().save(str(out/(name+'.png')))
    def submit(typ,trigger,handler):
        errors=[]
        def enter():
            d=QApplication.activeModalWidget()
            try:
                assert isinstance(d,typ)
                handler(d)
                click(d.ok)
                assert d.result()==QDialog.Accepted if typ!=Retest else hasattr(d,'entry')
            except Exception as exc:
                errors.append(exc)
                if d:d.reject()
        QTimer.singleShot(70,enter)
        trigger()
        if errors:raise errors[0]
        wait(60)
    def capture():
        w.capture()
        cap=w.capture_dialog
        assert cap.on_accept([(synthetic(True),[],'PRIVATE-C1',now(),'Fixture'),
                              (synthetic(fixed=True),[],'Check SKU 0042.',now(),'Fixture')])
        cap.accept()
    w.replace(synthetic())
    project=w.fields['project']
    project.setFocus()
    QTest.keyClicks(project,'NORTH')
    wait(850)
    assert not project.isReadOnly() and w.store.current(1)['project_draft']
    QTest.keyClicks(project,' Labs')
    w.fields['version'].setFocus()
    assert not project.isReadOnly() and not w.data.get('owner_project')
    w.fields['version'].setText('1.0')
    w.fields['environment'].setText('Win / Sample')
    for k,v in [('title','Preview omits leading zeros'),('steps','Open the CSV preview.'),('actual','42')]:
        w.fields[k].setPlainText(v)
    select(w.fields['status'],'Recorded')
    assert w.save() and w.data['owner_project']=='NORTH Labs'
    record('RC3 #4 screenshot first, NORTH + 850 ms + Labs, confirmed owner NORTH Labs')
    def judge(d):
        select(d.source,'requirement')
        d.basis.setPlainText('CSV-10, keep four digits.')
        d.expected.setPlainText('0042')
        select(d.verdict,'defect')
        d.reviewer.setText('Simulated QA')
    submit(Decision,w.decide,judge)
    original=w.data['decided_at']
    submit(Decision,w.decide,lambda d:None)
    assert not w.data['history'] and original==w.data['decided_at']
    def change(d):
        d.basis.setPlainText('CSV-11, ID width is four.')
        select(d.verdict,'defect')
        assert not d.reviewer.text()
        d.reviewer.setText('Second QA')
    submit(Decision,w.decide,change)
    assert w.data['history'][0]['decided_at']==original
    assert 'Second QA' in summary(1,w.data) and 'Simulated QA' not in summary(1,w.data)
    record('RC3 #3 idempotent judgment, fresh signature and retained history')
    capture()
    w.jump(1)
    private=QImage(800,426,QImage.Format_RGB32)
    private.fill(QColor('#22adce'))
    decide=w.confirm
    w.confirm=lambda msg:True
    w.replace(private)
    w.confirm=decide
    assert w.data['evidence'][1]['pending'] and w.close()
    w=Studio(path,False)
    w.resize(1280,720)
    w.show()
    wait(110)
    w.jump(1)
    assert w.data['evidence'][1]['pending'] and w.timeline.currentText().startswith('C')
    shot(w,'private-replacement')
    def check_sources(d):
        select(d.material,1)
        d.version.setText('9.9')
        d.conditions.setText('PRIVATE-CONDITION')
        d.rule.setPlainText('PRIVATE-POLICY')
        d.result.setPlainText('PRIVATE-RESULT')
        d.reviewer.setText('Candidate QA')
        select(d.conclusion,'fixed')
        select(d.material,2)
        assert d.conditions.text()!='PRIVATE-CONDITION' and not d.reviewer.text() and not d.version.text()
        assert d.conclusion.currentData()=='uncertain' and not d.result.toPlainText()
        select(d.material,1)
        assert d.version.text()=='9.9' and not d.reviewer.text()
        select(d.material,2)
        d.version.setText('1.2')
        d.result.setPlainText('0042')
        d.reviewer.setText('Release QA')
        select(d.conclusion,'fixed')
        shot(d,'source-preview')
    submit(Retest,w.retest,check_sources)
    assert w.data['status']=='Verified' and w.timeline.currentText().startswith('E02')
    w.fields['note'].setPlainText('See E02 for the fixed build.')
    assert w.save()
    r=Review(w,w.data['evidence'],w.images,2)
    r.show()
    shot(r,'evidence-strip')
    r.reject()
    record('RC3 #6 source change, restore draft, require new signature, version 1.2')
    d=Delivery(w,True)
    d.show()
    wait()
    click(d.make)
    for _ in range(600):
        wait(20)
        if d.stack.currentIndex()==1 or d.make.isEnabled():break
    assert d.stack.currentIndex()==1,d.status.text()
    first=issue_pages(d.thread.pages)[1]
    d.go_issue(1)
    assert d.page_number.value()==first
    click(d.next_page)
    assert d.page_number.value()==first+1
    click(d.previous_page)
    assert d.page_number.value()==first
    shot(d,'issue-preview')
    d.choose_destination=lambda *_:str(out/'rc3-evidence.zip')
    click(d.save)
    with ZipFile(out/'rc3-evidence.zip') as pkg:
        md=pkg.read('report.md').decode()
        assert 'See E02 for the fixed build.' in md and 'PRIVATE' not in md
        assert 'Simulated QA' not in md and 'Second QA' in md and 'Release QA' in md
        assert 'FL-0001/evidence-02.png' in pkg.namelist() and not any('03.png' in n for n in pkg.namelist())
        for n in pkg.namelist():
            if n.endswith('.png'):assert QImage.fromData(pkg.read(n)).pixelColor(0,0).name()!='#22adce'
    record('RC3 #1 + #5 reopened private replacement excluded, E02 preserved across UI, index, export and attachment')
    w.fields['steps'].setPlainText('Different export route')
    assert w.save() and w.data['status']=='Pending'
    d=Retest(w,w.data)
    assert d.material.findData(1)<0
    d.reject()
    w.jump(1)
    assert not w.adoptbtn.isVisible()
    assert w.close()
    record('RC3 #2 condition change excludes stale candidate and revokes Verified. PASS six frozen scenarios')
