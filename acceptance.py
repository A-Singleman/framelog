"""Opt-in, isolated desktop acceptance. Creates a new folder, never opens user data."""
import json
import sys
import time
import traceback
from zipfile import ZipFile

from PySide6.QtTest import QTest
from engine import *
from panels import Delivery, Retest, Decision, Review
from capture import Demo
from workspace import validate_delivery


def select(widget,key):
    index=widget.findData(key)
    assert index>=0,key
    widget.setCurrentIndex(index)


def click(w):
    assert w.isEnabled(),w
    QTest.mouseClick(w,Qt.LeftButton)


def draw(w,coords):
    r=w.target()
    a,b,c,d=coords
    pt=lambda x,y:QPointF(r.left()+r.width()*x,r.top()+r.height()*y).toPoint()
    QTest.mousePress(w,Qt.LeftButton,Qt.NoModifier,pt(a,b))
    QTest.mouseMove(w,pt(c,d))
    QTest.mouseRelease(w,Qt.LeftButton,Qt.NoModifier,pt(c,d))


def synthetic(badge=False, fixed=False):
    im=QImage(800,426,QImage.Format_RGB32)
    im.fill(QColor('#eef4f6'))
    p=QPainter(im)
    try:
        p.fillRect(0,0,800,84,QColor('#173845'))
        p.setFont(font(26,True))
        p.setPen(QColor('white'))
        p.drawText(32,53,'NORTH   /   QA Store     ·     Local fixture')
        p.setPen(QColor('#122c38'))
        p.setFont(font(26,True))
        p.drawText(34,145,'Order 0042' if not badge else 'Shopping cart')
        p.fillRect(32,176,736,160,QColor('white'))
        p.setFont(font(21))
        p.drawText(60,221,'Selected SKU   /   0042' if badge else 'CSV preview   /   ID,Amount,Reference')
        p.setFont(font(27,True))
        p.setPen(QColor('#116b59'))
        p.drawText(60,289,'Cart badge     3' if badge else ('0042' if fixed else '42')+'    |    1,280.50    |    0/O')
        p.setFont(font(18))
        p.drawText(34,387,'Synthetic checkout     /     Offline test')
    finally:p.end()
    return im


def run(app,Studio,out,slow=False,extended=False):
    if out.exists():return 2
    out.mkdir(parents=True)
    path=out/'cases.sqlite3'
    app.setQuitOnLastWindowClosed(False)
    frames=[]
    failures=[]
    start=time.perf_counter()
    log=(out/'acceptance.log').open('x',encoding='utf8')

    def record(text):
        print(round(time.perf_counter()-start,3),text,file=log,flush=True)

    def exception(t,v,tb):
        failures.append(''.join(traceback.format_exception(t,v,tb)))
        record(failures[-1])
        m=app.activeModalWidget()
        if m:m.reject()
    prior=sys.excepthook
    sys.excepthook=exception

    def wait(ms=90):
        deadline=time.perf_counter()+ms/1000
        while time.perf_counter()<deadline:
            app.processEvents()
            time.sleep(.008)
        if failures:raise RuntimeError(failures[-1])

    def snap(w,text):
        wait()
        name=f'{len(frames)+1:02}.png'
        assert w.grab().save(str(out/name))
        frames.append(dict(file=name,seconds=round(time.perf_counter()-start,2),title=text))
        record(name+' '+text)
        if slow:wait(2670)

    def dialog(trigger,kind,operate):
        errors=[]
        def callback():
            obj=app.activeModalWidget()
            try:
                assert isinstance(obj,kind),str(type(obj))
                operate(obj)
            except Exception:
                errors.append(traceback.format_exc())
                if obj:obj.reject()
        QTimer.singleShot(85,callback)
        trigger()
        assert not errors,errors
        wait()

    def handle_errors():
        m=app.activeModalWidget()
        if isinstance(m,QMessageBox):
            failures.append(m.text())
            record('unexpected dialog '+m.text())
            m.reject()
    guard=QTimer()
    guard.timeout.connect(handle_errors)
    guard.start(60)

    def base(title,category='Functional'):
        for name,value in dict(project='NORTH · QA Store',version='1.0',environment='Windows x64 / Local demo / 100%',
                               title=title,category=category).items():
            field=w.fields[name]
            if isinstance(field,QLineEdit):field.setText(value)
            else:field.setPlainText(value)
        select(w.fields['severity'],'High')
        select(w.fields['status'],'Recorded')
        assert w.confirm_project.isEnabled()
        click(w.confirm_project)
        assert w.data['owner_project']=='NORTH · QA Store'

    def verify_all(x):
        for i in range(len(x.entries)):
            if i==0:snap(x,'逐张复核最终合成图，检查遮挡位置')
            click(x.confirm)

    def judge(x):
        select(x.source,'interface')
        x.basis.setPlainText('SKU 0042 label: one notebook per unit, one selected. No promotions.')
        x.conditions.setText('v1.x, empty cart. Count pieces of SKU 0042 only.')
        x.quantity.setChecked(True)
        select(x.measure,'sku_pieces')
        for key,value in dict(before=0,requested=1,pieces_per_unit=1,after=3).items():
            x.inputs[key].setText(str(value))
        x.applicable.setChecked(True)
        click(x.calc)
        wait()
        assert x.verdict.currentData()=='rule_mismatch' and x.expected.toPlainText()=='1'
        snap(w,'核对同一商品的单位与数量，系统建议与规则不符')
        select(x.verdict,'defect')
        x.reason.setPlainText('One selected unit should add 1 piece. The item count changed from 0 to 3.')
        x.reviewer.setText('QA Tester (simulation)')
        x.area.ensureWidgetVisible(x.verdict,0,36)
        snap(w,'由测试者署名确认缺陷')
        click(x.ok)

    def export(d):
        assert d.rows.count()==4 and d.selected()==[3]
        for j in (0,1):d.rows.item(j).setCheckState(Qt.Checked)
        assert d.selected()==[1,2,3]
        d.scope.setText('Offline simulation. Cart quantity, badge semantics and CSV export. Builds 1.0 through 1.2.')
        snap(d,'勾选同项目的三条记录，排除未选草稿')
        click(d.make)
        for _ in range(400):
            if d.stack.currentIndex()==1 or d.make.isEnabled():break
            wait(40)
        assert d.stack.currentIndex()==1,d.status.text()
        assert len(d.thread.pages)>3
        snap(d,'交付前核对英文 PDF 目录、统计和待确认项')
        d.files.setCurrentIndex(0)
        snap(d,'核对随包 Markdown 正文')
        d.files.setCurrentIndex(1)
        snap(d,'查看同一交付包里的合成附件')
        d.choose_destination=lambda *_:str(out/'FrameLog-QA.zip')
        click(d.save)

    try:
        record(f'{VERSION}  frozen={getattr(sys,"frozen",False)}  Qt={qVersion()}  NumPy={np.__version__}  {app.platformName()}')
        w=Studio(path,False)
        w.show()
        w.resize(1240,785)
        wait(210)
        assert w.isVisible() and not w.images and not w.data['project']
        snap(w,'全新工作区自动创建空白草稿')
        base('One add action increases SKU 0042 by three pieces')
        assert w.save()
        click(w.capture_button)
        cap=w.capture_dialog
        cap.hotkey_check.setChecked(False)
        click(cap.demo_button)
        wait(220)
        click(cap.start_button)
        assert cap.state=='live',cap.status.text()
        snap(cap,'只选择演练窗口，开始单帧取证')
        shop=cap.demo
        shop_size=shop.size()
        click(shop.add_button)
        assert shop.quantity==3
        snap(shop,'合成商店只加一次，商品数量从零变成三')
        rect=shop.customer.geometry()
        # Enclose the full visible strip with an 8 px safety margin. Keep the
        # original 59% point check as well as verifying every actual private pixel.
        private_rects=[QRect(rect)]
        def cover(r,size):
            return ((r.left()-8)/size.width(),(r.top()-8)/size.height(),
                    (r.right()+9)/size.width(),(r.bottom()+9)/size.height())
        coords=cover(rect,shop.size())
        click(cap.mark_button)
        assert cap.state=='review',cap.status.text()
        draw(cap.preview,coords)
        cap.step.setText('Open the demo store with an empty cart. Leave Simulate fixed build unchecked. Select one unit of SKU 0042.')
        snap(cap,'留图后在当前帧遮挡模拟客户资料')
        click(cap.save_button)
        wait()
        assert len(w.images)==1,cap.status.text()
        w.fields['steps'].appendPlainText('Press Add to cart once.\nRead the item quantity, not the cart badge.')
        click(w.tools['box'])
        draw(w.board,(.035,.68,.67,.818))
        assert w.save()
        assert len(w.data['evidence'][0]['marks'])==2
        snap(w,'标注实际件数并查看放大细节')
        click(w.decide_button)
        wait()
        judge(w.assessment)
        wait()
        assert w.data['decision']=='defect'
        snap(w,'判断为已确认缺陷，处理进度仍为已记录')
        for n in (1,2):
            shop=Demo(w)
            shop.resize(shop_size)
            shop.show()
            wait()
            shop.fixed.setChecked(n==2)
            click(shop.add_button)
            assert shop.quantity==(3 if n==1 else 1)
            snap(shop,'模拟复测版本 1.'+str(n)+'，用相同步骤再次加购')
            private_rects.append(QRect(shop.customer.geometry()))
            coords=cover(private_rects[-1],shop.size())
            photo=shop.grab().toImage()
            photo=normalize(photo)
            shop.close()
            def retest(x):
                x.version.setText('1.'+str(n))
                if n==2:
                    x.steps.setPlainText(x.steps.toPlainText().replace('Leave Simulate fixed build unchecked.',
                                                                      'Check Simulate fixed build before adding.'))
                x.conditions.setText('Empty cart. Simulate fixed build '+('off' if n==1 else 'on')+'. Count pieces of SKU 0042 only.')
                x.result.setPlainText('Count after one click: '+('3 pieces.' if n==1 else '1 piece.'))
                x.reviewer.setText('QA Tester (simulation)')
                select(x.conclusion,'persists' if n==1 else 'fixed')
                x.attach(photo)
                x.area.ensureWidgetVisible(x.conclusion)
                snap(x,'沿用初测依据，人工记录'+('仍有问题' if n==1 else '已修复'))
                click(x.ok)
            dialog(lambda:click(w.retest_button),Retest,retest)
            if n==2:
                # The known demo deliberately changed its test condition.
                # Retain both original assertions and explicitly sign the scope.
                from timeline6 import Timeline
                assert w.data['status']=='Reopened'
                def scope(dlg):
                    assert dlg.result_now.conflict
                    click(dlg.edit)
                    select(dlg.target,w.data['evidence'][-1]['uid'])
                    for row,(_,entry) in enumerate(dlg.rows):
                        if entry['version']=='1.1':dlg.table.item(row,0).setCheckState(Qt.Unchecked)
                    dlg.reason.setText('Only the corrected 1.2 configuration is in the release. The 1.1 failure is retained.')
                    dlg.reviewer.setText('QA Tester (simulation)')
                    dlg.confirm.setChecked(True)
                    assert dlg.save.isEnabled()
                    assert dlg.grab().save(str(out/'scope-impact.png'))
                    click(dlg.save)
                dialog(w.round_details,Timeline,scope)
                assert w.data['scope_history'][-1]['excluded']==[w.data['evidence'][1]['uid']]
                record('RC6 differing configurations remained open until signed target scope')
            assert w.data['status']==('Reopened' if n==1 else 'Verified')
            click(w.tabs[1])
            click(w.tools['mask'])
            draw(w.board,coords)
            assert w.save()
            if n==1:
                try:validate_delivery(w.data,w.images)
                except ValueError as e:assert '复核' in str(e)
                else:raise AssertionError('missing review gate')
            snap(w,'复测图单独遮挡，保留本轮证据与结论')
        click(w.tabs[2])
        snap(w,'滑动核对初测与修复版')
        click(w.tabs[3])
        assert w.board.ratio and w.board.ratio[0]>0
        click(w.nextzone)
        assert w.board.focusIndex==0
        snap(w,'定位像素变化，排除两张图的遮挡并集')
        dialog(lambda:click(w.inspect),Review,verify_all)
        assert all(e['reviewed'] for e in w.data['evidence'])
        validate_delivery(w.data,w.images)
        assert w.save()
        w.close()
        wait()
        w=Studio(path,False)
        w.resize(1240,785)
        w.show()
        wait(150)
        assert w.data['status']=='Verified'
        assert [e['conclusion'] for e in w.data['evidence']]==['','persists','fixed']
        w.timeline.setCurrentIndex(1)
        snap(w,'重开数据库，第一轮失败记录仍可回看')
        w.new()
        base('Cart badge shows 3 after adding one unit','Observation')
        select(w.fields['severity'],'Low')
        w.fields['steps'].setPlainText('Open the cart page with an unknown initial cart.\nSelect one unit of SKU 0042.\nAdd once and read the cart badge.')
        w.fields['actual'].setPlainText('The cart-wide badge reads 3. No individual item count is visible.')
        w.data['reason']='Confirm the starting cart contents, sales unit and whether the badge counts items or SKUs.'
        w.replace(synthetic(badge=True))
        assert w.data['decision']=='needs_context' and not w.data['expected']
        snap(w,'只有角标，保留观察并列明待确认信息')
        w.new()
        base('CSV preview drops leading zeros from the order ID','Data export')
        w.fields['steps'].setPlainText('Open Orders and select order 0042 with reference 0/O.\nChoose Export CSV, then inspect the raw ID column in Preview.')
        w.fields['actual'].setPlainText('The first field is 42. Amount 1,280.50 and reference 0/O remain unchanged.')
        w.replace(synthetic())
        def csv_decision(d):
            select(d.source,'requirement')
            d.basis.setPlainText('EXPORT-2: preserve the four-character order identifier verbatim.')
            d.expected.setPlainText('The ID column contains 0042, including the two leading zeros.')
            d.conditions.setText('Desktop CSV preview, build 1.0, UTF-8.')
            select(d.verdict,'defect')
            d.reviewer.setText('QA Tester (simulation)')
            click(d.ok)
        dialog(w.decide,Decision,csv_decision)
        assert w.data['decision']=='defect'
        def uncertain(d):
            d.version.setText('1.1')
            d.conditions.setText('Desktop CSV preview, build 1.1, UTF-8. Same EXPORT-2 requirement.')
            d.result.setPlainText('The ID reads 0042 on this run. Only one run was possible.')
            d.reviewer.setText('QA Tester (simulation)')
            select(d.conclusion,'cannot_reproduce')
            d.attach(synthetic(fixed=True))
            click(d.ok)
        dialog(w.retest,Retest,uncertain)
        assert w.data['status']=='Pending'
        snap(w,'无法复现的记录保持待复测')
        w.new()
        w.fields['project'].setText('NORTH · QA Store')
        w.fields['title'].setPlainText('EXCLUDED-DRAFT-948')
        assert w.save()
        w.open_case(3)
        dialog(lambda:w.export(True),Delivery,export)
        with ZipFile(out/'FrameLog-QA.zip') as z:
            assert z.testzip() is None
            assert z.read('report.pdf').startswith(b'%PDF-')
            (out/'FrameLog-QA.pdf').write_bytes(z.read('report.pdf'))
            md=z.read('report.md').decode()
            for text in ['Confirmed defect','Verified','Still failing','Needs clarification','Cannot reproduce','1,280.50','0/O']:
                assert text in md,text
            assert 'EXCLUDED-DRAFT-948' not in md and 'FL-0004' not in md
            for j in (1,2,3):
                img=QImage.fromData(z.read(f'FL-0001/evidence-{j:02}.png'))
                assert img.pixelColor(img.width()//2,int(img.height()*.59)).name()=='#101922'
                r=private_rects[j-1]
                for y in range(r.top(),r.bottom()+1):
                    assert all(img.pixelColor(x,y).name()=='#101922' for x in range(r.left(),r.right()+1)),(j,y)
            (out/'privacy.json').write_text(json.dumps([r.getRect() for r in private_rects]),encoding='ascii')
            record('ZIP verified '+str(z.namelist()))
        snap(w,'保存交付包并重新核验附件')
        assert w.close()
        wait(150)
        w=Studio(path,False)
        w.show()
        wait(150)
        assert len(w.store.list())==4 and w.store.load(1)[0]['status']=='Verified'
        w.close()
        wait(100)
        from acceptance_rc4 import verify
        verify(Studio,out,wait,record)
        from privacy5 import verify_redactions
        verify_redactions(Studio,out,wait,record)
        if extended:
            from acceptance_extra import exercise
            exercise(Studio,out,wait,record)
            from acceptance_rc3 import regression
            regression(Studio,out,wait,record)
        record('PASS fresh, save, restart, retest, review, batch, offline read, second restart')
        return 0
    except Exception:
        record(traceback.format_exc())
        return 1
    finally:
        guard.stop()
        sys.excepthook=prior
        (out/'frames.json').write_text(json.dumps(frames,ensure_ascii=False,indent=2),encoding='utf8')
        log.close()
