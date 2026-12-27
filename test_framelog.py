import os,unittest,tempfile,zipfile
os.environ['QT_QPA_PLATFORM']='offscreen'
from framelog import *
class QTest:
    @staticmethod
    def qWait(ms):
        loop=QEventLoop()
        QTimer.singleShot(ms,loop.quit)
        if hasattr(loop,'exec'):loop.exec()
        else:loop.exec_()
    @staticmethod
    def mousePress(w,btn,mods,pos):
        QApplication.sendEvent(w,QMouseEvent(QEvent.MouseButtonPress,QPointF(pos),btn,btn,mods))
    @staticmethod
    def mouseRelease(w,btn,mods,pos):
        QApplication.sendEvent(w,QMouseEvent(QEvent.MouseButtonRelease,QPointF(pos),btn,Qt.NoButton,mods))

APP=QApplication.instance() or QApplication([])
APP.setStyle('Fusion')
APP.setFont(font(13))

def flat(w=100,h=75,value='white'):
    im=QImage(w,h,QImage.Format_RGB32);im.fill(QColor(value))
    return im

def wait(): 
    for _ in range(5):APP.processEvents()

class PixelTests(unittest.TestCase):
    def test_same(self):
        _,n,total=compare(flat(),flat(),[],0)
        self.assertEqual((n,total),(0,7500))
    def test_last_pixel(self):
        a=flat(77,257);b=a.copy();b.setPixelColor(76,256,QColor('#00ffee'))
        z=[]
        self.assertEqual(compare(a,b,[],24,z)[1],1)
        self.assertTrue(z[0][1].contains(76,256))
    def test_threshold_boundary(self):
        a=flat();b=a.copy();b.setPixelColor(30,17,QColor(255,255,231))
        self.assertEqual(compare(a,b,[],24)[1],0)
        self.assertEqual(compare(a,b,[],23)[1],1)
    def test_overlapping_masks(self):
        a=flat(80,80);b=flat(80,80,'black')
        masks=[['mask',0,0,.5,1],['mask',0,0,1,.5]]
        out,n,total=compare(a,b,masks,1)
        self.assertEqual((n,total),(1600,1600))
        self.assertEqual(out.pixelColor(12,12).name(),'#101922')
    def test_entire_screen_masked(self):
        self.assertEqual(compare(flat(),flat(),[['mask',0,0,1,1]],0)[1:],(0,0))
    def test_wrong_size(self):
        with self.assertRaises(ValueError):compare(flat(),flat(80),[],25)
    def test_real_screens(self):
        d,ims=sample();groups=[]
        c,n,total=compare(*ims,d['marks'],24,groups)
        # libjpeg builds can round RGB channels differently across platforms.
        self.assertEqual(total,1086800)
        self.assertTrue(1400<n<2300)
        self.assertTrue(any(r.contains(740,578) for _,r in groups))
        self.assertEqual(sum(k for k,r in groups),n)
    def test_alpha_and_metadata(self):
        a=QImage(20,20,QImage.Format_ARGB32);a.fill(Qt.transparent);a.setText('file','original')
        out=normalize(a)
        self.assertEqual(out.pixelColor(0,0).name(),'#ffffff')
        self.assertFalse(out.textKeys())
    def test_limit(self):
        with self.assertRaises(ValueError):normalize(flat(16001,1))
    def test_many_zones(self):
        a=np.zeros((31,31),np.int32);a[::2,::2]=1;a[12,12]=19
        zones=clusters(a)
        self.assertEqual(len(zones),100);self.assertEqual(zones[0][0],19)
    def test_solid_mask_covers_mark(self):
        out=flattened(flat(),[['mask',0,0,1,1],['box',.1,.2,.9,.9]])
        self.assertEqual(out.pixelColor(10,15).name(),'#101922')
    def test_bad_file(self):
        with self.assertRaises(ValueError):read_image(BASE/'style.qss')

class ExportTests(unittest.TestCase):
    def test_bundle_flattened(self):
        d,_=sample();d['marks']=[['mask',.2,.2,.8,.8]]
        a=flat(80,80,'orange');b=flat(80,80,'blue')
        package=deliver(9,d,[a,b],True)
        with zipfile.ZipFile(BytesIO(package)) as z:
            self.assertEqual(set(z.namelist()),{'FL-0009.pdf','evidence-1.png','evidence-2.png','issue.md','diff.png','comparison.txt'})
            self.assertTrue(z.read('FL-0009.pdf').startswith(b'%PDF-'))
            for f in ('evidence-1.png','evidence-2.png','diff.png'):
                self.assertEqual(QImage.fromData(z.read(f)).pixelColor(32,32).name(),'#101922')
        self.assertEqual(a.pixelColor(32,32).name(),'#ffa500')
    def test_single(self):
        d,ims=sample()
        z=zipfile.ZipFile(BytesIO(deliver(1,d,[ims[0],QImage()],True)))
        self.assertEqual(len(z.namelist()),3)
        self.assertNotIn(b'evidence-2',z.read('issue.md'))
    def test_cjk_multipage(self):
        d,ims=sample()
        d.update(title='导出长文本',steps=('核对文档内容和数字。'*8+'\n')*35,note='a'*900)
        data=deliver(8,d,ims,False)
        self.assertGreater(data.count(b'/Type /Page'),3)
        if os.getenv('QA_OUT'):write_file(Path(os.environ['QA_OUT'])/'long.pdf',data)
    def test_different_dimensions_no_diff(self):
        d,_=sample()
        package=deliver(7,d,[flat(),flat(75,100)],True)
        z=zipfile.ZipFile(BytesIO(package))
        self.assertNotIn('diff.png',z.namelist());self.assertIn('evidence-2.png',z.namelist())
    def test_no_image(self):
        with self.assertRaises(ValueError):deliver(1,sample()[0],[QImage(),QImage()],False)
    def test_required_text(self):
        d,ims=sample();d['expected']='  '
        with self.assertRaises(ValueError):deliver(1,d,ims,True)
    def test_atomic_file(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/'有空间 ABC.pdf';write_file(f,b'test');self.assertEqual(f.read_bytes(),b'test')

class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'测试.sqlite3'
        self.w=Studio(self.path);self.w.resize(1190,762);self.w.show();wait()
        self.b=self.w.board
    def tearDown(self):
        self.w.close();wait();self.tmp.cleanup()
    def test_restore(self):
        w=self.w;w.new();w.fields['project'].setText('客户项目')
        w.replace(flat());w.switch(1);w.replace(flat(value='pink'))
        w.fields['steps'].setPlainText('步骤一\n步骤二')
        w.switch(0);self.assertTrue(w.save())
        other=Store(self.path);d,ims=other.load(w.current)
        self.assertEqual(d['project'],'客户项目')
        self.assertEqual(items(d),['步骤一','步骤二'])
        self.assertEqual(ims[1].pixelColor(20,20).name(),'#ffc0cb')
        other.db.close()
    def test_autosave(self):
        w=self.w;w.fields['title'].setPlainText('Saved automatically');QTest.qWait(650)
        self.assertEqual(w.store.load(w.current)[0]['title'],'Saved automatically')
    def test_mouse(self):
        self.w.tool('mask')
        r=self.b.target()
        QTest.mousePress(self.b,Qt.LeftButton,Qt.NoModifier,r.center().toPoint())
        QTest.mouseRelease(self.b,Qt.LeftButton,Qt.NoModifier,r.center().toPoint()+QPoint(50,40))
        self.assertEqual(self.b.marks[-1][0],'mask')
        self.w.undo.click();self.assertEqual(len(self.b.marks),1)
        self.w.redo.click();self.assertEqual(len(self.b.marks),2)
    def test_modes(self):
        self.w.tabs[3].click();wait()
        self.assertEqual(self.b.mode,3);self.w.nextzone.click()
        self.assertGreater(self.b.zoom,1)
        self.w.limit.setValue(255);wait()
        self.assertFalse(self.w.nextzone.isEnabled())
        self.w.tabs[2].click();wait();self.assertEqual(self.b.mode,2)
    def test_clipboard(self):
        self.w.new()
        APP.clipboard().setImage(flat());self.w.pastebtn.click()
        self.assertEqual(self.b.ims[0].width(),100)
        APP.clipboard().clear()
    def test_switch_with_filter(self):
        self.w.new();self.w.fields['title'].setPlainText('Other')
        self.w.save();self.w.search.setText('OCR')
        self.assertEqual(self.w.history.count(),1)
        self.w.history.setCurrentRow(0);wait();self.assertEqual(self.w.current,1)
    def test_cancel_remove(self):
        self.w.confirm=lambda m:False
        self.w.remove();self.assertEqual(self.w.current,1)
    def test_drag_cancel(self):
        self.w.tool('box')
        QTest.mousePress(self.b,Qt.LeftButton,Qt.NoModifier,self.b.target().center().toPoint())
        QApplication.sendEvent(self.b,QKeyEvent(QEvent.KeyPress,Qt.Key_Escape,Qt.NoModifier))
        self.assertIsNone(self.b.drag);self.assertEqual(len(self.b.marks),1)
    def test_mismatched(self):
        self.w.new();self.w.replace(flat());self.w.switch(1);self.w.replace(flat(123))
        self.assertFalse(self.w.tabs[3].isEnabled())
    def test_narrow(self):
        self.w.resize(1024,650);wait()
        self.assertLessEqual(self.w.width(),1024)
        for t in self.w.tabs:
            self.assertTrue(t.isVisible());self.assertGreater(t.width(),36)

if __name__=='__main__':unittest.main(verbosity=2)
