"""Workspace-local UI preferences. Report language and user text are independent."""
from pathlib import Path
import re

from PySide6.QtCore import (QCoreApplication, QIODevice, QLibraryInfo, QObject,
                            QSaveFile, QTranslator, Signal, Slot)


class _Languages(QObject):
    changed = Signal()


class _Binding(QObject):
    """A Qt child so even a lambda stops receiving updates on widget deletion."""
    def __init__(self, owner, callback):
        super().__init__(owner)
        self.callback = callback

    @Slot()
    def refresh(self):
        self.callback()


_languages = None
_preference = None
_language = 'en'


def language():
    return _language


def zh():
    return _language == 'zh'


def tr(en, cn):
    return cn if zh() else en


def bind_language(widget, callback):
    global _languages
    if _languages is None:
        _languages = _Languages()
    # A bound slot is disconnected by Qt with its receiver. Wrapping it in
    # a child holding the parent alive would form an unnecessary owner cycle.
    if getattr(callback, '__self__', None) is widget:
        _languages.changed.connect(callback)
        return
    binding = _Binding(widget, callback)
    _languages.changed.connect(binding.refresh)


def _qt_controls():
    """Use the Qt catalog shipped with PySide for edit menus and standard buttons."""
    app = QCoreApplication.instance()
    if app is None:
        return
    translator = getattr(app, '_framelog_translator', None)
    if zh() and translator is None:
        translator = QTranslator(app)
        directory = QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        if translator.load('qtbase_zh_CN', directory) and app.installTranslator(translator):
            app._framelog_translator = translator
        else:
            translator.deleteLater()
    elif not zh() and translator is not None:
        app.removeTranslator(translator)
        app._framelog_translator = None
        translator.deleteLater()


def _select(code):
    global _language
    changed = _language != code
    _language = code
    _qt_controls()
    if changed and _languages is not None:
        _languages.changed.emit()


def init_language(workspace_path):
    """Read exactly one private preference file, never the registry or OS locale."""
    global _preference
    _preference = Path(workspace_path).resolve() / '.framelog-language'
    code = 'en'
    try:
        if not _preference.is_symlink() and _preference.is_file():
            with _preference.open('rb') as stream:
                if stream.read(8).strip() == b'zh':
                    code = 'zh'
    except OSError:
        pass
    _select(code)
    return code


def set_language(code):
    """Apply immediately. False means the preference could not be persisted."""
    if code not in ('en', 'zh'):
        raise ValueError('Expected en or zh')
    _select(code)
    if _preference is None:
        return True
    try:
        _preference.parent.mkdir(parents=True, exist_ok=True)
        if _preference.is_symlink():
            return False
        file = QSaveFile(str(_preference))
        data = code.encode('ascii')
        return (file.open(QIODevice.WriteOnly) and file.write(data) == len(data)
                and file.commit())
    except OSError:
        return False


# Stable validation messages come from the workspace and report layer. Exact
# matches avoid rewriting arbitrary paths, customer names and quoted notes.
_MESSAGES = {
    '请核对同一商品的件数，购物车总角标不能作为单品数量。': 'Check the piece count for this item. The cart badge may count other items.',
    '缺少规则来源，请核对件数和销售单位。': 'Add a rule reference and check the piece count and sales unit.',
    '请确认版本适用，排除活动、起订或其他规则冲突。': 'Check that the rule applies to this build, including promotions and minimum orders.',
    '请核对初值及计量单位。': 'Check the starting quantity and unit.',
    '请核对实际件数及计量单位。': 'Check the observed quantity and unit.',
    '请核对操作量及计量单位。': 'Check the requested quantity and unit.',
    '请核对每单位件数及计量单位。': 'Check the sales unit and how many pieces it contains.',
    '项目归属已锁定。请通过“迁移”明确确认目标项目。': 'This issue is assigned to a project. Use Move to confirm a different project.',
    '旧版复测未绑定初测事实，需重新确认。': 'This older retest is not linked to the initial test. Review it again.',
    '请先确认项目全名，再进行交付。': 'Confirm the full project name before export.',
    '证据与图片数量不匹配': 'The evidence count differs from the image count.',
    '未知判断': 'Unknown assessment.',
    '判断与数量输入不一致，请核对规则': 'The assessment conflicts with the quantities. Check the rule.',
    '只有补充取证可标为候选': 'Only additional captures can be candidates.',
    '证据类型或初测引用错误': 'Invalid evidence type or initial test reference.',
    '处理状态无效': 'Invalid issue status.',
    '请由测试者署名确认判断': 'Enter the reviewer’s name to confirm the assessment.',
    '请先补充适用的预期依据、预期和实际结果': 'Enter the applicable rule, expected result and observed result.',
    '请填写复测版本、环境、步骤、实际结果及判定人': 'Enter the retest build, environment, steps, observed result and reviewer.',
    '复测需要区别于初测的新版本': 'Use a different build for the retest and specify the initial build.',
    '请明确复测结论': 'Choose a retest outcome.',
    '确认修复需要复测依据及预期': 'Enter the retest reference and expected result to confirm a fix.',
    '只有最新一轮人工确认修复后才能标记已验证': 'A reviewer must confirm the fix in the latest retest before marking this issue as verified.',
    '旧版记录缺少字段，未升级': 'The upgrade stopped because an older record is missing fields.',
    '旧版记录，请补充预期依据并复核截图。': 'Legacy issue. Add a reference for the expected result and review the screenshots.',
    '旧库存在无初测的对照图，已停止升级': 'Upgrade stopped. A comparison image has no initial test.',
    '图片损坏或超限，未覆盖工作区': 'An image is damaged or too large. The original workspace is unchanged.',
    '旧库没有记录，未执行升级，请检查备份': 'No records found in the old workspace. Upgrade skipped. Check your backup.',
    '旧库存在未关联的图片，未执行升级': 'The old workspace contains unlinked images. Upgrade skipped.',
    '未知、空白或不兼容的工作区，原文件已保留。请另选目录。': 'This workspace is empty or incompatible. The original file is intact. Choose another folder.',
    '工作区没有记录，请检查备份': 'No records found in this workspace. Check your backup.',
    '升级前备份无法验证': 'Could not verify the backup made before upgrading.',
    '备份校验不一致': 'The backup checksum does not match.',
    '证据索引不匹配': 'The evidence index does not match.',
    '无法保存空白截图': 'Cannot save an empty screenshot.',
    '原图不可覆盖，请归档后使用新证据编号': 'Archive the original and use a new evidence ID to keep the original intact.',
    '证据关联不完整，修改未保存': 'Incomplete evidence links. Your changes were not saved.',
    '找不到原始证据，未覆盖记录': 'Original evidence missing. The record is unchanged.',
    '记录不存在': 'Issue not found.',
    '记录已不存在，请另存草稿': 'This issue no longer exists. Save your draft as a copy.',
    '记录已更新。请重新打开，或将编辑另存副本': 'This issue has changed. Reopen it or save your edits as a copy.',
    '已有证据或内容，请通过“迁移”更改项目': 'This issue already contains data. Use Move to change projects.',
    '项目归属已锁定': 'The project assignment is locked.',
    '初测判断已改变，请保留历史并重新署名确认。': 'The initial assessment changed. Keep the history and sign again.',
    '不可改写已有判断历史': 'Assessment history cannot be edited.',
    '不可删除或改写已有复测，请追加一轮': 'Saved retests cannot be deleted or edited. Add a new retest.',
    '已有复测，不可替换初测原图': 'The initial image cannot be replaced after a retest.',
    '事实已变化，请重新复测': 'Test details have changed. Run a new retest.',
    '新增复测未确认当前事实': 'The new retest does not confirm the current test details.',
    '请填写不同的目标项目': 'Enter a different destination project.',
    '记录已变化，迁移已取消，请重新核对': 'Move canceled because the issue changed. Review it again.',
    '项目已迁移，旧判断已存入历史。请核对当前项目适用的依据。': 'Issue moved. The previous assessment is in history. Check the reference for this project.',
    '记录已变化，已取消移除': 'Removal canceled because the issue changed.',
    '证据编号冲突，请重新载入核对。': 'Evidence IDs conflict. Reload the issue and check again.',
    '初测条件已变化，请重新打开记录。': 'The initial test conditions changed. Reopen this issue.',
    '归档图片不可直接恢复为当前证据': 'Archived images cannot be restored directly as current evidence.',
    '候选图更换后仍须单独采用': 'Approve the replacement candidate separately.',
    '图片属于早先的初测条件，请重新取证。': 'This image belongs to an earlier test. Capture new evidence.',
    '不能更改证据来源': 'Evidence sources cannot be changed.',
    '不能重编号已有证据': 'Existing evidence cannot be renumbered.',
    '请核对初测条件并明确采用当前候选。': 'Check the initial test conditions and explicitly accept this candidate.',
    '旧库中有无法确认来源的对照图，已保留为本机候选。请核对后重新取证。': 'An older comparison has an unknown source and is now a local candidate. Check it and capture new evidence.',
    '旧版有变更后沿用的署名，已保留本机历史。请重新核对判断并署名。': 'A previous signature was reused after changes. It remains in local history. Review and sign again.',
    '旧版复测图片无法确认对应当前初测，已保留本机归档。请重新复测。': 'An older retest could not be linked to this initial test. It is archived locally. Retest again.',
    '图片无效或超过 1600 万像素 / 单边 16000 像素': 'Invalid image. Use up to 16 million pixels and 16,000 pixels per side.',
    '请选择可读取的 PNG、JPEG 或 BMP 图片': 'Choose a readable PNG, JPEG or BMP image.',
    '图片过大，请先裁剪到 1600 万像素以内': 'Crop the image to 16 million pixels or fewer.',
    '需要两张尺寸相同的截图': 'Choose two screenshots of the same size.',
    '模板语言应为 en 或 zh': 'Select English or Simplified Chinese for the report.',
    '正式证据编号无效或重复，请检查原记录': 'Invalid or duplicate evidence ID. Check the original issue.',
    '请先确认项目归属，再复制摘要': 'Confirm the project before copying the summary.',
    '最新复测未确认当前事实，不能复制已验证结论': 'The latest retest does not confirm the current test details. The verified result cannot be copied.',
    '缺少可用的报告字体，请在 Windows 桌面打开 FrameLog': 'Report fonts are missing. Open FrameLog on Windows.',
    'PDF 画布初始化失败': 'Could not start the PDF renderer.',
    'PDF 新增页面失败': 'Could not add a PDF page.',
    '无法创建 PDF 缓冲区': 'Could not create the PDF buffer.',
    '无法完成 PDF': 'Could not finish the PDF.',
    '请至少选择一条记录': 'Select at least one issue.',
    '交付编号无效或重复': 'Invalid or duplicate export ID.',
    '请先确认项目归属，再生成报告': 'Confirm the project before generating a report.',
    '仅可合并同一个项目的记录': 'Only issues in the same project can be combined.',
    'PDF 初始化失败': 'Could not initialize the PDF.',
    '无法新增 PDF 页面': 'Could not add a PDF page.',
    'PDF 生成失败': 'Could not generate the PDF.',
    '请先添加初测截图': 'Add the initial screenshot first.',
    '记录已删除，请重新核对': 'This issue was deleted. Review the selection again.',
    '归属或内容已更新，请重新选择并核对': 'The project or issue changed. Select it again and review it.',
    '缺少原始证据': 'Original evidence missing.',
    '无效的候选证据': 'Invalid candidate evidence.',
    '选择已变化，请重新预览': 'The selection changed. Preview it again.',
    '内容、遮挡或项目已变化。请关闭本窗口并重新核对交付。': 'The issue, redactions or project changed. Close this window and review the export again.',
    '测试条件或结果已修改，请重新核对。': 'The test conditions or results changed. Review them again.',
    '初测已变更，请核对判断。': 'The initial test changed. Review the assessment.',
    '已补充证据，请复核。': 'Evidence added. Review it again.',
    '已取消': 'Canceled',
    '单帧超出缓存限制，请缩小目标窗口': 'A frame exceeds the memory limit. Reduce the window size.',
    '目标已关闭或无法识别，请重新选择': 'Window closed or unavailable. Select it again.',
    '不允许选择桌面、任务栏或菜单': 'Choose an app window. The desktop, taskbar and menus are excluded.',
    '目标身份已变化，请重新选择': 'Window identity changed. Select it again.',
    '目标已隐藏或最小化，请先恢复窗口': 'Restore the hidden or minimized window first.',
    '无法确认捕获权限，请改用手动导入': 'Cannot verify capture permission. Import an image manually.',
    '无法确定窗口边界': 'Cannot determine window bounds.',
    '目标尺寸无效，请调整到 1600 万像素以内': 'Resize the window to 16 million pixels or fewer.',
    '无法确认目标可见，请重试': 'Cannot verify window visibility. Try again.',
    '目标被遮挡，请将两窗口并排放置后继续': 'The target is covered. Place the windows side by side.',
    '无法确认窗口顺序，已停止取图': 'Cannot verify the order of the windows. Capture stopped.',
    '无法创建图像缓冲': 'Cannot allocate the image buffer.',
    '无法创建捕获位图': 'Cannot create a capture bitmap.',
    '目标不支持窗口取图，请手动导入': 'This window does not support capture. Import an image manually.',
    '目标尺寸发生变化，请重新取图': 'The window changed size. Capture it again.',
    '窗口仅返回单色画面，请手动导入': 'The window returned a solid color. Import an image manually.',
    '上一次取图未结束，请稍后重试': 'The last capture is still running. Try again shortly.',
    '无法确定目标位置，请重试': 'Cannot locate the window. Try again.',
    '请拖到其他程序，或使用演练窗口': 'Drag to a different app or use the demo store.',
    '请先指定目标': 'Choose a window first.',
    '目标已关闭或最小化，请恢复或停止': 'The target is closed or minimized. Restore it or stop capture.',
    '当前平台仅支持演练，请手动导入': 'Only the demo is available here. Import an image manually.',
    '窗口响应超时，请改用手动导入': 'The window timed out. Import an image manually.',
    '取图失败，请手动导入': 'Capture failed. Import an image manually.',
    '取证窗口已隐藏': 'Capture controls hidden.',
    '勾选内容已保留': 'Your selection has been kept.',
    '拒绝访问': 'Access denied',
    '指定窗口': 'Selected window',
    '演练商店 · 合成样本': 'Demo store · Synthetic data',
}

_FIELDS = {
    '项目': 'project', '标题': 'title', '环境': 'environment', '复现步骤': 'steps to reproduce',
    '预期结果': 'expected result', '实际结果': 'observed result', '初测截图': 'initial screenshot',
}
_NAVIGATION = {
    '格式': 'format', '文件结尾': 'file ending', '交叉引用表': 'cross-reference table',
    '尾部字典': 'trailer dictionary', '对象索引': 'object index', '对象偏移量': 'object offset',
    '对象编号': 'object ID', '对象结尾': 'object ending', '目录结构': 'catalog structure',
    '页面总数': 'page count', '页面顺序': 'page order', '页面尺寸与引用': 'page size or reference',
    '批注区': 'annotation area', '书签数': 'bookmark count', '跳转目标': 'link destination',
    '点击范围': 'link bounds', '缺少目录链接': 'missing index links', '文件大小': 'file size',
}

_FILE_ERRORS = {
    'PNG encoding failed': 'PNG 编码失败',
    'Filename refers to a directory': '请选择文件名，当前路径是文件夹。',
    'Cannot open for writing': '无法打开文件进行写入',
    'The parameter is incorrect.': '参数错误。',
    'The filename, directory name, or volume label syntax is incorrect.': '文件名、目录名或卷标语法不正确。',
    'Cannot create a file when that file already exists.': '当文件已存在时，无法创建该文件。',
    'The specified path does not exist.': '指定的路径不存在。',
    'The device is not ready.': '设备未就绪。',
    'The filename or extension is too long.': '文件名或扩展名太长。',
    'The media is write protected.': '介质受写入保护。',
    'Permission denied': '权限不足',
    'Access is denied.': '拒绝访问。',
    'No such file or directory': '找不到文件或目录',
    'The system cannot find the file specified.': '系统找不到指定的文件。',
    'The system cannot find the path specified.': '系统找不到指定的路径。',
    'The process cannot access the file because it is being used by another process.': '另一个程序正在使用此文件，进程无法访问。',
    'There is not enough space on the disk.': '磁盘空间不足。',
    'No space left on device': '设备空间不足',
    'Read-only file system': '文件系统只读',
    'Unknown error': '未知错误',
    'database is locked': '工作区正在使用中，请稍后重试。',
    'database or disk is full': '数据库或磁盘空间不足。',
    'database disk image is malformed': '数据库已损坏，请检查工作区备份。',
    'unable to open database file': '无法打开工作区数据库。',
    'disk I/O error': '磁盘读写失败。',
    'attempt to write a readonly database': '当前数据库只读，无法保存。',
    'file is not a database': '文件不是有效的数据库。',
}
_FILE_ERRORS.update({
    'Different app or device. Start a separate issue for this test.': '应用或设备和原取证不符。请为这次测试新建问题。',
    'The Android source changed. Reopen the original issue or create a new one.': 'Android 来源已变化。请重新打开原记录或另建问题。',
})
_MESSAGES.update({v:k for k,v in _FILE_ERRORS.items()})


def localize(text):
    """Translate FrameLog diagnostics only. Never pass an editable user field."""
    message = str(text)
    native = re.fullmatch(r'(\[(?:Errno|WinError) \d+\] )(.+?)(: [\'"].*)?', message)
    catalog = _FILE_ERRORS if zh() else _MESSAGES
    if native:
        reason = catalog.get(native[2], native[2])
        return native[1] + reason + (native[3] or '')
    issue = re.fullmatch(r'((?:FL-\d+\s+)+)(.+)', message)
    if issue:
        return issue[1] + localize(issue[2])
    if zh() or message in catalog:
        return catalog.get(message, message)
    if message == "'记录不存在'":
        return catalog['记录不存在']
    if message.startswith('请补充'):
        names = message[3:].split('、')
        if all(key in _FIELDS for key in names):
            return 'Missing fields · ' + ', '.join(_FIELDS[key] for key in names)
    review = re.fullmatch(r'有多图遮挡，请逐图预览并确认。待复核图 (E\d+(?:、E\d+)*)', message)
    if not review:
        review = re.fullmatch(r'请逐图预览并确认遮挡。待复核图 (E\d+(?:、E\d+)*)', message)
    if review:
        return 'Check the redactions and confirm each remaining image · ' + review[1].replace('、', ', ')
    nav = re.fullmatch(r'PDF 导航生成失败（(.+)），请检查报告与 Qt 版本', message)
    if nav and nav[1] in _NAVIGATION:
        return f'PDF navigation failed ({_NAVIGATION[nav[1]]}). Check the report and Qt version.'
    quantity = re.fullmatch(r'(\d+ \+ \d+ × \d+ = \d+)，实际 (\d+)。', message)
    if quantity:
        return f'{quantity[1]}. Observed {quantity[2]}.'
    for prefix, translated in (('无法绘制图片 ', 'Cannot draw image '), ('无法生成图片 ', 'Cannot create image ')):
        if message.startswith(prefix):
            return translated + message[len(prefix):]
    return message
