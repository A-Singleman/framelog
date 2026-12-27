"""Offline phrase palette. Everything is inserted as editable plain text."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog,QLineEdit,QListWidget,QListWidgetItem,QLabel,QHBoxLayout
from i18n import tr

BANK={
 'title':(('Issue title','问题标题'),[
    ('Button','点击无响应','The button does not respond when clicked.'),
    ('Calculation','金额不符','The displayed total does not match the expected amount.'),
    ('Navigation','返回丢失筛选','Filters reset when returning to the list.'),
    ('Layout','窄屏截断','The last column is cut off on narrow screens.')]),
 'steps':(('Steps','复现步骤'),[
    ('Search','搜索','Enter the search term and press Enter.'),
    ('Select','选择','Select a row and open its details.'),
    ('Restore','返回','Return to the previous page.'),
    ('Rotate','旋转','Rotate the device to landscape mode.'),
    ('Refresh','刷新','Refresh the page and check the result.')]),
 'expected':(('Expected','预期'),[
    ('Selection','仅已选','Only the selected rows should be included.'),
    ('State','保留筛选','The selected filters should remain active.'),
    ('Validation','校验','The form should highlight the required field.')]),
 'actual':(('Observed','实际'),[
    ('State','选择丢失','The selection is cleared without warning.'),
    ('Export','多余行','The export includes unchecked rows.'),
    ('Retry','刷新后仍存在','The issue persists after refreshing the page.')]),
 'note':(('Clarification','沟通'),[
    ('Question','确认规则','Could you confirm the expected behavior for this case?'),
    ('Scope','确认范围','Should this check also cover the mobile layout?')]),
 'result':(('Retest','复测'),[
    ('Still failing','仍有问题','The issue persists after refreshing the page.'),
    ('Passed','通过','The fix has been verified under the specified conditions.'),
    ('Not reproduced','未复现','The issue could not be reproduced during retesting.')]),
 'editor':(('Message','客户消息'),[
    ('Retest','请求复测','Please let me know when a new build is ready for retesting.'),
    ('Clarify','澄清','Could you confirm which behavior you expect?'),
    ('Close','结束语','Thank you for reviewing the findings.')])
}

BANK['title'][1].extend([
    ('Load','无法加载 页面空白','The page stays blank after loading.'),
    ('Mobile layout','移动端 手机显示 布局错位','The actions overlap on a narrow screen.'),
    ('Sign-in','登录失败','Sign-in fails with valid test credentials.'),
    ('Search','搜索结果错误','Search returns results that do not match the query.'),
    ('Data loss','输入内容丢失 数据丢失','Unsaved changes disappear when returning to the form.'),
    ('Price','价格计算错误','The order total includes an extra charge.'),
    ('Discount','折扣计算错误','The discount is applied to ineligible items.'),
    ('CSV export','文件导出错误 前导零','The CSV export drops leading zeros.'),
    ('Upload','上传失败','The upload stops before the file is saved.'),
    ('Download','下载异常','The download finishes with an empty file.'),
    ('Orientation','横竖屏切换 旋转','The form loses its values when the device rotates.'),
    ('Refresh','刷新后状态丢失','Refreshing the page clears the selected filters.'),
    ('Compatibility','浏览器兼容问题','The same page behaves differently across browsers.'),
    ('Validation','输入验证异常','The form accepts an invalid value.'),
    ('Access','权限显示问题','The page shows actions that are unavailable to this role.')])
BANK['steps'][1].extend([
    ('Selection','多选 导出文件','Select two records, export the selection and compare the row IDs.'),
    ('Keyboard','键盘 收起','Dismiss the keyboard without submitting the form.'),
    ('Portrait','转回竖屏','Rotate the device back to portrait mode.')])
BANK['result'][1].extend([
    ('Partial fix','修复不完整 部分修复','The original case passes, but a related condition still fails.'),
    ('Regression','新版本出现回归','The issue has returned after a successful retest.'),
    ('Blocked','测试条件不足','I could not complete this check in the available environment.')])
BANK['editor'][1].extend([
    ('Clarification','需要客户确认','Could you confirm which behavior you expect here?'),
    ('Request','请求客户补充资料','Could you share a sample file with any sensitive data removed?'),
    ('Build','需要提供新版本','Please send the updated build when it is ready for another check.'),
    ('Inconclusive','问题无法复现','I could not reproduce the issue under the tested conditions.'),
    ('Confirmed','修复已经验证','I verified the fix under the conditions listed in the report.')])

class Palette(QDialog):
    def __init__(self,parent,keys):
        from panels import shell,action,options
        super().__init__(parent)
        shell(self,'English phrases','英文表达',630,470)
        self.ui_language.hide()
        self.context.setText(tr('Offline','离线'))
        self.keys=[k for k in keys if k in BANK]
        self.target=options([BANK[k][0] for k in self.keys])
        self.body.addWidget(self.target)
        self.search=QLineEdit()
        self.search.setPlaceholderText(tr('Find a phrase or action','搜索动作、中文提示或英文句式'))
        self.body.addWidget(self.search)
        self.results=QListWidget()
        self.results.setWordWrap(True)
        self.body.addWidget(self.results,1)
        self.search.textChanged.connect(self.reload)
        self.target.currentIndexChanged.connect(self.reload)
        self.results.itemDoubleClicked.connect(self.accept)
        info=QLabel(tr('Choose only wording that matches your test. It appends editable text and never signs a decision.',
                    '仅选择与实际测试相符的表达。插入后可以编辑，不会自动签署。'))
        info.setWordWrap(True)
        self.body.addWidget(info)
        actions=QHBoxLayout()
        self.body.addLayout(actions)
        actions.addStretch()
        actions.addWidget(action('Cancel','取消',self.reject))
        self.insert=action('Append phrase','追加到字段',self.accept,True)
        actions.addWidget(self.insert)
        self.reload()
        self.search.setFocus()
    def reload(self,*_):
        self.results.clear()
        self.key=self.keys[self.target.currentIndex()]
        for en,zh,text in BANK[self.key][1]:
            if self.search.text().strip().casefold() in (en+zh+text).casefold():
                item=QListWidgetItem(tr(en,zh)+'   /   '+text)
                item.setData(Qt.UserRole,text)
                self.results.addItem(item)
        self.results.setCurrentRow(0)
        self.insert.setEnabled(bool(self.results.count()))

def choose(parent,editors):
    dlg=Palette(parent,editors)
    if dlg.exec() and dlg.results.currentItem():
        field=editors[dlg.key]
        if field.isEnabled() and not field.isReadOnly():
            if dlg.key=='note' and hasattr(parent,'notes_toggle'):
                parent.notes_toggle.setChecked(True)
            cursor=field.textCursor()
            cursor.movePosition(cursor.MoveOperation.End)
            text=dlg.results.currentItem().data(Qt.UserRole)
            field.setTextCursor(cursor)
            sep=' ' if dlg.key=='title' else '\n'
            field.insertPlainText((sep if field.toPlainText() else '')+text)
            field.setFocus()
            if hasattr(parent,'scroll') and dlg.key!='title':
                parent.scroll.ensureWidgetVisible(field)
    dlg.deleteLater()
