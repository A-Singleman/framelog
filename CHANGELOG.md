# FrameLog 0.2.0-rc19

The first public source snapshot corresponds to RC19 build 05.

- Link multiple orders to one client. Keep clients with matching names separate.
- Attach supporting images and text to a specific round, with separate privacy review and export selection.
- Check the file list before sharing. Inspect totals that might reveal redacted amounts.
- Review retests by build and layout and choose a short or detailed message for the client.

首个开源版本对应 RC19 第 05 次构建。支持同一客户关联多个订单、补充证据独立复核、交付文件清单和双语报告。

# FrameLog V0.2 RC18

- Keep every open issue ID in the delivery message, including confirmed first-test defects. Recheck recipient, scope and missing fields before export. Save an issue CSV from the complete preview.
- Start in a draft, continue in batches, check the project overview and use optional offline English phrases. Retest imports offer explicit build choices. Reports include clearer priorities and optional issuer details.
- 修复混合交付漏列初测编号。优化工作台、快速记录、连续复测、交付前检查和报告阅读，增加项目概览、交付历史、离线英文表达及关闭后定位。保留原始结案规则。

# FrameLog V0.2 RC17

- Show open orientation failures first across signed reviews and delivery. Distinguish missing, historical, invalid and excluded results.
- 逐方向列出目标复测结果和证据编号，修复把失败写成未测、仅展示最后一次通过的问题。保留原结案规则。多问题交付消息逐项列出持续失败与回归。
- Reduced the minimum workspace height for scaled laptop displays. 缩短小屏最小窗口高度。

# FrameLog 0.2.0 RC16

- Separate signed scope from observed results, including excluded failures and the pre-review record. Closure criteria are unchanged.
- Explain limited passes, gaps and open questions in local delivery drafts.
- Improve the visibility of batch input, per-image privacy checks and side-by-side evidence. Add an isolated example and remember the workspace window.
- Speed up repeated history searches. Reads used for sign-off and export remain live.

## 中文

- 被签署排除的失败记录保留实测结果。展示调整前事实，结案标准保持不变。
- 消息区分完整与限定通过、缺测、待确认和证据不足。消息需人工复制，不会自动发送。
- 改进鼠标操作、逐图复核、证据排版、窗口记忆和历史搜索。F1 打开独立只读示例。

# FrameLog 0.2.0 RC15 · 2026-12-26

Compact client reports and suggested next steps written by you. Distinct recurrence histories. Editable local delivery note after export. New work modes, sequential review and paired previews. Migrated pictures and interrupted reviews require per-image approval. Check client-facing signatures before saving.

本版优化简报、完整报告与回归描述，增加可编辑的交付消息、四种工作方式、逐张复核及双页预览。迁移图片和中断复核均须逐张核对，签署前检查客户身份。历史结案规则不变。

# FrameLog 0.2.0 RC14 · Evidence workspace / 取证工作台

**Start**  Unzip the entire Windows package to a new local folder. Keep FrameLog.exe with _internal. Back up the closed workspace before opening an older database. No account is required. The local data is unencrypted.

**Work**  Enter the project and press Enter. Import the first image with Ctrl+O. Use Ctrl+Alt+O for each NEW issue in that project. With Mark selected, Shift+drag redacts once. Alt+drag only excludes a difference from comparison and hides nothing. Ctrl+Alt+F focuses the canvas. Change appearance and language in Settings. For a new draft choose a recent category for this project with Alt+1 to Alt+5. Ctrl+Alt+1 to Ctrl+Alt+4 sets severity from Low to Critical.

**Sign**  Use a fresh observation and a client-approved signer ID. Alt+B selects the last eligible build for this project and environment. Alt+1 / Alt+2 indicate the actual compact / wide layout. Alt+F / Alt+P choose fixed / still failing. Verify the result, then sign. Masks in a comparison do not automatically hide the new image. Ctrl+Shift+M copies marks to an unmarked, same-sized retest. Verify alignment on that image. A missing check differs from a failed check.

**Deliver**  Ctrl+Shift+C copies a short English ticket. The adjacent copy icon retains the full summary. Export report → Complete package opens a combined preview. Set language, scope and optional branding there. Check both PDFs, the image redactions, any logo and all text before sharing. The app does not send files, inspect faces or read text inside screenshots.

**使用**  解压整个目录，关闭旧版并先备份工作区。设置中可选系统、浅色、深色或切换语言。输入项目全名后按回车，首张用 Ctrl+O。本项目的下一条才用 Ctrl+Alt+O 新建并导入。标注工具下 Shift 拖动遮挡，Alt 拖动只忽略差异，不保护隐私。Ctrl+Alt+F 专注看图。

**复测与交付**  Alt+B 明确复用同项目同环境最近构建，Alt+1 / 2 选择本轮实测窄屏或宽屏。Alt+F / P 选择已修复或仍有问题，核对后本人签署。草稿可按 Alt+1 至 5 选择本项目最近分类。对比图的黑块不代表复测图已遮挡，可按 Ctrl+Shift+M 向同尺寸且无标记的复测图套用标记，务必逐图检查位置。Ctrl+Shift+C 复制英文精简工单，旁边的复制图标保留完整摘要。导出时可选完整交付包，自定报告语言及署名。人工检查遮挡、Logo、文字和两份 PDF 后再保存。工作区未加密，图片无自动文字识别。

---

# FrameLog 0.2.0 RC13 · Customer tickets / 客户工单

**First issue**  Drop a screenshot on the canvas or enter the issue first. Type the full project name and press Enter. Add the initial build, steps, expected and actual results. Mark the issue and redact private details. Use Record & assess. Sign using a name or ID approved for the client. Use New retest for each build and condition.

**Share**  Copy summary places an English, text-only summary on the clipboard after checking the current issue and workspace. Paste it into a client ticket only after verifying the destination. If blocked, the previous clipboard is unchanged. Read the field name in the warning. Correct editable text at the source. Preserve signed originals. If a past signature contains an email, prepare a separate client record using a permitted name and sign it again. Never replace a historical signer without authorization.

**首次记录**  可以先拖入截图，也可以先填问题。输入完整项目名后按回车，填写初测版本、复现步骤、预期和实际结果。标注问题并遮挡隐私，点「记录并判断」。使用客户允许展示的姓名或代号签署。不同构建和条件需要分别复测。

**交付**  「复制摘要」先核对当前工作区和记录，再复制英文纯文字。发送前另行确认工单归属。被拒时剪贴板保留原内容，请勿误粘贴。按提示修正未签署内容。若历史签署含邮箱，请保留原件，在独立客户记录中按授权重新核验并签署。图片必须逐张人工检查。

## Earlier workflow notes / 以往版本操作说明

# FrameLog 0.2.0 RC12 · Project delivery / 多项目交付

**Alt+P** selects a project. Check the project and issue ID after switching. **Alt+Home** shows the initial image. **Alt+End** cycles through the signed evidence supporting the current verified result. An open issue has no final proof.

**Delivery** checks the selected project's records, scope, filenames and text supplements. Register distinctive short names under **Protect client aliases…** for each project that owns them. One per line. They stay in this workspace. A shared word by itself can be ambiguous. Inspect both the text and the redacted images before sending. The checker cannot read text inside images. In a ZIP preview choose **Save PDF copy…** first, then save the ZIP. Changing projects or aliases triggers a fresh check before writing.

**Alt+P** 切换项目。切换后核对项目和问题编号。**Alt+Home** 回到初测，**Alt+End** 在支持当前已验证结论的签署证据间轮看。未结案的问题没有最终依据。

交付前，在各自项目的「保护客户别名…」中逐行登记该客户的专用简称，仅保存在当前工作区。普通词可能有多种含义，仍需人工核对正文、附件和遮挡后的画面。程序不识别图片内文字。ZIP 预览中可先「另存 PDF 副本」再保存 ZIP。保存前会再次核对项目和别名。

## 0.2.0-rc11 · 2026-12-24

- Bind initial and observed layouts to signed facts. Recheck missing layouts on restart and scope changes. Preserve legacy timestamps and original evidence.
- Compact management guidance and evidence pages with traceable crops and comparisons. Optional text supplements are checked and available for preview.
- 初测要求与复测实测布局分开签署，缺少通过证据时保留未完成状态。范围调整留痕。优化客户报告，交付前检查补充资料。

# FrameLog 0.2.0-rc10 · Windows x64

- RC10 verifies each retest against its own signature, keeps invalid observations visible and corrects affected cached decisions after a verified snapshot.
- RC10 独立核验每张复测证据与本轮签署时间。异常观察保留并明确标注。旧库纠错先校验快照。自动化窗口串行验收并记录快捷键焦点。

- RC9 keeps manual holds through unrelated signatures. Check the projected status before signing and the recorded reason in the timeline.
- RC9 修复补签无关截图错误结案、旧候选图引起的表单与存储不一致，补充签署预判、人工进度历史和旧库复核提示。

- Verify all failed conditions on the selected build. Automatic, pinned and restored targets use the same rules. Preserve manual holds, evidence and earlier successful checks. Explain missing tests in both languages.
- 在每个目标构建核对初测和复测失败条件，修正跨版本误结案。保护人工降级，核对每张 Android 图的采集时间。方向变化时在复用步骤旁提示。改进时间线和双语报告。旧工作区纠错前生成校验快照。

# FrameLog 0.2.0-rc7 · Windows x64

- Initial defects constrain closure on every retest. Historical rounds never become the current target automatically. Review a scope exception explicitly and restore automatic scope with another signed decision.
- 首次及后续复测均核对初测条件。旧版通过和方向未覆盖不再自动结案。历史记录不自动成为目标。旧库纠错前创建校验快照。双语报告区分单轮结果、整体状态及限定范围。改进多项证据索引分页。

# FrameLog 0.2.0-rc6 · Windows x64

- 复测时间线按证据时间列出构建、方向、适用条件、结果和签署记录。保留失败，防止旧版本补录或不同方向通过直接结案。
- 范围调整先预览结论及排除的证据号，再填写理由、署名并确认。工作台、历史、摘要和双语客户报告共用判断。旧库冲突自动备份原件并重算状态。
- 主工作台和复测窗口分行显示设备和应用信息。Ctrl+Shift+T 进入时间线。在搜索框输入 conflict 或 冲突 可定位待核对问题。
- Retests now distinguish captured, imported and signed times. Check the scope and outstanding failures before release. Historical rounds and reviewer names remain available.

# FrameLog 0.2.0-rc5 · Windows x64

- 统一单图、多图和批量交付的隐私检查。旧预览、撤销、清除、另存冲突和迁移后重新核对。允许从待核对清单直接跳到对应问题与证据。
- Android 专用设备取证。需本机 ADB 及测试设备授权。检查设备连接、包名、前台焦点与版本，保留原始尺寸，支持横竖屏、候选与复测。报告排除本机序列号。
- 增加适应窗口、适宽、真实像素、框选放大、滚轮阅读、右栏折叠和空画布键盘操作。统一双语开关。优化长图和局部图的报告排版。

# 0.2.0-rc4 · Windows x64

- Project confirmation now requires an explicit action. Earlier workspaces are backed up and held for per-issue checks. Preview, export, summary and reuse recheck ownership.
- Redesigned desktop workspace, assessment sidebar, capture, evidence review, retest, delivery and preferences. English by default with workspace-local Simplified Chinese support.
- Added record and assess, next issue after confirmation, keyboard assessment choices and optional reuse of initial marks on same-size retest images.

明确项目归属与暂存分离，旧库逐条核对，预览和最终交付再次校验。重做工作台、判断侧栏、取证、复测、复核、预览与设置，英文默认，按工作区记忆中英文选项。新增记录并判断、确认并下一条、判断快捷键及复测标记套用。

# FrameLog 0.2.0-rc3 · 2026-12-22

- 修复候选替换、旧初测归属、署名沿用、输入停顿锁定、证据重排及复测来源串值。新增工作区格式 4，升级前备份后校验。
- 主窗加同项目截图新建、精确项目和严重程度筛选、按键切图。复测增加来源预览，逐图核对增加缩略导航。
- 交付增加问题定位、按页预览、PDF 内链和书签。双语简报与完整报告保留一致的正式编号及判断。跨页续读标出问题编号。
- 离线运行。原图和备份未加密，Windows 包未签名。旧版缺失信息需要核对原件。

# FrameLog 0.2.0-rc2 · Windows 本地复核版

- 补图分为候选帧。按来源保存步骤与时间，转复测时保留初测的原文、署名与判断。
- 复测绑定当轮事实，改动关键条件后需再次署名复测。保护旧轮次，识别迟到保存与交付时的项目变更。
- 引入单条迁移确认与同项目连续新建，提供明确带步骤和仅带公共字段两种方式。
- 重排首屏与缩放布局，固定判断入口，优化大量历史记录的绘制、搜索和快捷键。
- 交付默认跳过草稿，提示欠缺的客户问题，合并重复提问。按风险排列，列出严重程度、最新版本、正文及证据页码。英文模板本地化默认值，保留用户文字。
- 完整证据与无图管理简报共用审核和目录生成，差异图标明底图来自初测。
- RC1 库升级前生成可核验备份。旧版已有的错误历史不能自动还原。见 QUICKSTART.md。

# 0.2.0-rc1 · Windows x64

- 全新工作区默认空草稿。支持按项目、标题、编号搜索和处理进度筛选；环境仅在同项目手动复用。
- 分开记录观察事实、适用依据、人工判断与处理状态。增加可选的数量变化规则。无法确认时可导出待确认观察。
- 增加指定窗口单帧取证、可选的有界关键帧回看、可编辑步骤与演练窗口。
- 证据独立标注、逐图复核，原图本地归档。支持重复复测、失败轮次、差异定位、动态区忽略和不同尺寸并排。
- 双语模板，同项目选择性批量导出 PDF 或 ZIP。包含合成证据、细节图、适用的差异图和离线 Markdown。导出前可检查同一批输出。
- 升级前自动备份，失败回滚；修复快速切换期间错配、丢失更新、撤销误改遮挡和保存失败提示。
- 本地试用候选。无云同步、自动提交、账户、OCR 或后台常驻录制。未经过签名或无 Python 的独立干净系统认证。