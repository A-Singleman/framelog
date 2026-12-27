"""Regression checks around IO boundaries, picture identity and delayed results."""
from pathlib import Path
import os
import stat
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM']='offscreen'
from framelog import QApplication, QImage, QColor, QEventLoop, QTimer, Studio, QMessageBox, Qt
from panels import write_file
from workspace import validate_delivery, Store
from PySide6.QtTest import QTest

APP=QApplication.instance() or QApplication([])


def chart(w=800,h=600,c='#518677'):
    im=QImage(w,h,QImage.Format_RGB32)
    im.fill(QColor(c))
    return im


class Safety(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(prefix='工作台 temp ')
        self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/'cases.sqlite3'
        self.w=Studio(self.path,False)
        self.w.show()
        self.addCleanup(self.shutdown)

    def shutdown(self):
        self.w.dirty=False
        self.w.close()
        APP.processEvents()

    def test_disk_failure_keeps_edit_and_saved_copy(self):
        w=self.w
        w.fields['title'].setPlainText('New draft')
        with patch('workspace.image_bytes',side_effect=OSError('disk full')),patch.object(QMessageBox,'warning') as error:
            w.replace(chart())
            self.assertTrue(w.image_dirty and w.dirty and error.called)
            self.assertFalse(w.store.load(w.current)[1])
            self.assertEqual(w.images[0].pixelColor(0,0).name(),'#518677')
        self.assertTrue(w.save())
        self.assertEqual(w.store.load(w.current)[1][0].pixelColor(0,0).name(),'#518677')

    def test_read_only_file_kept(self):
        file=self.path.with_name('中文 protected.zip')
        write_file(file,b'old')
        file.chmod(stat.S_IREAD)
        try:
            with self.assertRaises(OSError):write_file(file,b'new')
            self.assertEqual(file.read_bytes(),b'old')
        finally:file.chmod(stat.S_IWRITE|stat.S_IREAD)

    def test_partial_write_rollback(self):
        file=self.path.with_name('中文 partial.pdf')
        write_file(file,b'old')
        with patch('panels.QSaveFile.write',return_value=2):
            with self.assertRaises(OSError):write_file(file,b'new')
        self.assertEqual(file.read_bytes(),b'old')

    def test_incompatible_workspace_is_not_silently_replaced(self):
        bad=self.path.with_name('future.sqlite3')
        bad.write_bytes(b'invalid contents')
        with self.assertRaises(Exception):Store(bad)
        self.assertEqual(bad.read_bytes(),b'invalid contents')

    def test_restore_last_mask_does_not_waive_review(self):
        w=self.w
        for k in ('title','actual','steps'):w.fields[k].setPlainText(k)
        for k in ('project','environment'):w.fields[k].setText(k)
        w.replace(chart())
        w.switch(1)
        w.replace(chart())
        w.tools['mask'].click()
        from acceptance import draw
        draw(w.board,(.2,.2,.8,.8))
        w.undo.click()
        self.assertEqual(w.data['evidence'][1]['marks'],[])
        self.assertTrue(w.save())
        with self.assertRaisesRegex(ValueError,'复核'):validate_delivery(w.data,w.images)
        w.redo.click()
        self.assertEqual(len(w.data['evidence'][1]['marks']),1)
        self.assertFalse(w.data['evidence'][0]['marks'])

    def test_async_compare_ignores_stale_completion(self):
        w=self.w
        a=chart(1920,1080)
        b=a.copy()
        b.setPixelColor(1919,1079,QColor('white'))
        w.replace(a)
        w.switch(1)
        w.replace(b)
        w.switch(3)
        self.assertTrue(w.board.pending)
        w.limit.setValue(255)
        stop=time.monotonic()+4
        while w.board.pending and time.monotonic()<stop:
            APP.processEvents()
            time.sleep(.005)
        self.assertEqual(w.board.ratio,(0,2073600))
        w.limit.setValue(0)
        w.new()
        loop=QEventLoop()
        QTimer.singleShot(300,loop.quit)
        loop.exec()
        self.assertIsNone(w.board.ratio)
        self.assertTrue(w.board.ims[0].isNull())

if __name__=='__main__':unittest.main(verbosity=2)
