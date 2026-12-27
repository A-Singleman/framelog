from unittest import TestCase
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget
from english18 import BANK,Palette
from test_publication11 import APP
from i18n import _select,language
import test_supplement19 as fixtures

class Experience19(TestCase):
    def test_chinese_search_all_intents(self):
        w=QWidget()
        d=Palette(w,list(BANK))
        try:
            for k,words in [('title','无法加载 点击无响应 布局错位 手机显示 登录失败 搜索结果错误 数据丢失 价格计算 折扣计算 文件导出 上传 下载 横竖屏 刷新 浏览器兼容 输入验证 权限显示'),('editor','无法复现 客户确认 修复已经验证 新版本 补充资料'),('result','修复不完整 回归 条件不足')]:
                d.target.setCurrentIndex(d.keys.index(k))
                for word in words.split():
                    d.search.setText(word)
                    self.assertTrue(d.insert.isEnabled(),word)
                    self.assertTrue(d.results.currentItem().data(Qt.UserRole).isascii())
        finally:
            d.close()
            w.deleteLater()

    def test_hidden_manager_cannot_reopen_closed_workspace_on_language_switch(self):
        from supplement19 import Manager
        case=fixtures.Supporting()
        case.setUp()
        self.addCleanup(case.doCleanups)
        w=QWidget()
        self.addCleanup(w.deleteLater)
        w.current=case.i
        w.store=case.s
        d=Manager(w)
        d.show()
        d.close()
        saved=language()
        with patch.object(w.store,'current',side_effect=AssertionError('database already closed')) as call,patch('support_ui19.warning') as alert:
            _select('en' if saved=='zh' else 'zh')
            _select(saved)
            call.assert_not_called()
            alert.assert_not_called()
