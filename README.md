# 学迹 StudyTrace 1.0.4

> 本地优先的 Windows 自动化学习检测系统。原生 PySide6 桌面壳，**没有网页版、不启动本地 Web 服务、不内嵌浏览器**。
> 截屏 → 本地去重/压缩 → 按 5 分钟聚合 → 可选 DeepSeek 视觉分析 → 本地会话、时间线、日报/周报、每日 10 题回顾。

> **GitHub 仓库**提交源码、测试和构建脚本；可执行文件放在 [GitHub Releases v1.0.4](https://github.com/ruderal2/automated-learning-detection-system/releases/tag/v1.0.4)，不提交进 Git 历史。也可以运行 `build.ps1` 自行构建。

---

## 1. 交付物

| 路径 | 说明 |
|---|---|
| `GitHub Releases / StudyTrace-1.0.4-win64.zip` | Windows 10/11 x64 完整便携包（推荐下载） |
| `GitHub Releases / StudyTrace-1.0.4-win64.exe` | 单独 exe，必须与同目录 `_internal` 一起使用 |
| `release/StudyTrace-1.0.4-win64/` | 本地构建产物（未提交到 Git） |
| `studytrace/` | 完整 Python 源码 |
| `tests/` | 62 个单元/集成/UI 冒烟测试 |
| `StudyTrace.spec` / `build.ps1` | 可重复的 exe 打包脚本 |
| `PRIVACY.md` | 数据路径、上传边界与删除承诺 |

onedir 版本比单文件 exe 启动更快、后台内存更稳定；`学迹.exe` 必须与同目录的 `_internal` 一起复制/运行。

---

## 2. 功能清单

### 已实现（MVP 闭环）

- **首次启动**：三步引导（屏幕授权、DeepSeek、边界确认），单独的云端传输同意；可跳过进入纯本地。
- **采集**：仅当前活动窗口、30 秒采样、DPI 感知、空闲/锁屏/休眠跳过、黑名单/敏感标题/桌宠窗口跳过、始终置顶桌宠区域本地模糊、窗口内容 dHash 去重、原子写文件。
- **娱乐识别**：DeepSeek 判断短视频、游戏、影视/番剧、综艺、音乐、娱乐直播；本地规则兜底，纯本地模式也能统计娱乐/社交打断。
- **开始记录**：右上角按钮显式开始/停止；不等待“检测到学习”，学习、工作、娱乐前台窗口都会记录（隐私规则与学迹自身窗口除外）。
- **每日总结**：概览页“每日总结”根据当天已分析片段生成 10 道简单回顾题，答案默认隐藏；有 Key 时用 DeepSeek 生成，纯本地/无 Key 时用本地规则生成，不发送原图。
- **本地处理**：1600px 原图 + 320px 缩略图 + 64-bit dHash；30 秒采样但相同画面不重复写大图。
- **5 分钟片段**：有效前台 ≥ 60 秒、关键帧 1–3 张、相同窗口+画面自动继承上一段结果，不重复计费。
- **DeepSeek**：
  - 视觉模式：关键帧 + 窗口元数据；文本模式：仅窗口元数据（无 OCR 依赖）；纯本地模式：零云端。
  - JSON 模式、严格 schema 校验、JSON 围栏剥离、一次降级重试、一次 JSON 修复。
  - 401/402/403/404/429/5xx/超时错误映射、退避重试、15 分钟熔断、每日 token 预算。
  - 上传前预览开关（逐段确认）、Key 只存 Windows DPAPI、日志/DB/导出均不落 Key。
- **会话**：25 分钟学习 / 10 分钟断点规则、学习/专注/打断/工作/未知时长、会话标题与 AI 复盘。
- **页面**：今日概览、实时监测、时间线、会话详情、学习报告、设置、本地数据、隐私与权限、桌面悬浮窗。
- **统计**：本地计算时长；AI 只输出分类、主题、专注度与证据，不决定时长。
- **报告**：日报/周报本地快照、AI 叙事、Markdown/PDF 导出。
- **数据**：保留期清理、磁盘不足保护、数据库备份、按天/全部删除、路径穿越防护。
- **生命周期**：单实例、托盘、开机启动、全局快捷键、休眠/恢复/锁屏事件、崩溃后 `running → queued`、退出时 checkpoint WAL。
- **性能诊断**：RSS/私有内存/线程/队列/延迟 P50/P95、清理图像与 SQLite 缓存、导出脱敏诊断包。

### 明确的边界

- 不读取键盘、剪贴板、摄像头、麦克风；不安装驱动/根证书；不请求管理员权限。
- 不截全屏、不截其他窗口、不记录浏览器历史。
- 不含云端账号、多人协作、手机端。
- **像素级自动脱敏（OCR 后定位邮箱/密码框）没有内置**。当前提供：敏感应用/标题跳过、PII 标题脱敏、上传前裁剪/压缩、用户遮罩区域配置、逐段上传确认。不要把“自动正则脱敏”误解为“图片绝不会包含个人信息”。

---

## 3. 快速使用

1. 解压/复制整个 `release/StudyTrace-1.0.4-win64/` 目录（不要只复制 exe）。
2. 双击 `学迹.exe`。
3. 首次启动：
   - 允许屏幕采集；
   - 可选填 DeepSeek API Key 并测试连接；
   - 勾选“关键帧/窗口元数据会发送给 DeepSeek”；
   - 完成。应用会常驻托盘，关闭主窗口不会停止监测。
4. 托盘菜单 / `Ctrl+Shift+Space`：暂停/恢复；悬浮窗可从托盘或设置打开。
5. 设置 → 诊断：查看内存、队列、延迟，清理缓存。

### DeepSeek 配置

| 项 | 默认 | 说明 |
|---|---|---|
| Base URL | `https://api.deepseek.com` | 强制 HTTPS；自定义地址同样强制 HTTPS |
| 视觉模型 | `deepseek-flash` | 需账号支持图片输入；也可填其他兼容模型 |
| 文本模型 | `deepseek-chat` | 会话总结/日报/周报/JSON 修复 |
| 分析片段 | 300 秒 | 可改 180/300/600 |
| 关键帧 | 1152px / 2 张（均衡） | 快速 896/1，清晰 1280/3 |
| 单次输出 | 520 tokens | 上限 1200 |
| 超时 | 25 秒 | 连接/读取 |
| 重试 | 最多 4 次（含首次） | 429/5xx/超时；401/402 不重试 |
| 每日预算 | 500,000 tokens | 80% 提醒，100% 停云端 AI、不停采集 |

测试连接只发送一条 `max_tokens=8` 的文本请求，不发送屏幕画面。

> 1.0.2 起，所有片段/摘要请求显式传入 `thinking: {"type": "disabled"}`。`deepseek-flash` 默认开启思考模式，会把 `max_tokens` 全部消耗在 `reasoning_content`，导致 `content` 为空；关闭后 JSON 输出稳定，响应也更快。若接入忽略该参数的服务，客户端会用 `reasoning_content` 做一次解析兜底，但仍必须通过 schema 校验。

---

## 4. 为什么是原生桌面，而不是网页版

- 没有 Chromium/WebView/本地 HTTP 服务；启动时直接创建 Qt 窗口。
- 截屏、托盘、全局热键、Windows 睡眠/锁屏通知、DPAPI 都在本机进程内完成。
- 渲染页面是 Qt Widgets；离线可用，不依赖浏览器或 localhost 端口。
- 后台只保留一个 SQLite 连接、一个 QNetworkAccessManager 和最多两个分析槽位。

---

## 5. 性能与调优（代码中的实际措施）

### 内存

| 措施 | 位置 |
|---|---|
| 不嵌入 WebEngine；PyInstaller 排除 QtWebEngine/QtQml/QtCharts 等 | `StudyTrace.spec` |
| 截图 worker 只保留一张压缩图；完成后立即释放 | `services/capture.py` |
| 画面近似不变只写元数据，不重复写图 | `services/images.py` |
| 关键帧落盘，按需读取；请求结束即释放 base64 | `services/analysis.py` |
| QPixmapCache 上限 32MB；缩略图按显示尺寸解码 | `app.py` / `ui/widgets.py` |
| SQLite `cache_size=-8192`（8MB）、WAL、`shrink_memory` | `db.py` |
| 分析并发默认 2；图片预处理串行 1 线程；写库只在主线程 | `services/analysis.py` |
| 启动不预加载历史帧；列表/证据按需查询 | `services/reports.py` / pages |
| 每日 03:00 清理、磁盘 <1GB 暂停采集 | `services/retention.py` |
| 设置 → 诊断可清理 QPixmap/SQLite 缓存并回收对象 | `ui/pages/settings.py` |

### 模型响应时间

| 措施 | 效果 |
|---|---|
| 默认 1–2 张 1152px JPEG（q78） | 比 3 张 1600px 少约 40–60% 上传量 |
| 提示词精简 + `max_tokens=520` | 降低生成时间与跑偏概率 |
| QNetworkAccessManager 连接复用 + 启动预热 `/models` | 省去每次 TLS 握手 |
| 相同窗口+相同 phash 直接 `inherited` | 静态 PPT/PDF 不重复调用 |
| 预算/熔断/指数退避 | 避免 429 风暴和无效重试 |
| 请求不阻塞 UI；只对片段做一次视觉判断 | 5 分钟粒度内并行 2 段 |
| 本地时长计算与统计 | 不等待模型即可看到采集/在屏数据 |

> P95 目标来自设计文档（<25s）。实际值取决于网络、图片复杂度、账号限流与模型；应用内“诊断”会显示本地实测 P50/P95。

### 本机实测（开发机，2026-12-04）

- 源码冷启动到服务就绪：约 1.1–1.4s；PyInstaller onedir 版冷启动（到主界面）约 1.0–1.1s。
- 打包版停在今日页：RSS ≈ 131MB，私有 ≈ 67MB，8 个 OS 线程。
- 源码依次打开全部 8 页 + 带 3 张证据图的会话详情：RSS 峰值 ≈ 173MB，私有 ≈ 104MB。
- 发布目录 88.3MB（只装 Qt Essentials，已裁掉 WebEngine/Qml/Addons/软件 OpenGL/多余翻译），压缩包 37.9MB。
- 以上是开发机单次采样；以设置 → 诊断中的实时值为准。

---

## 6. 生命周期

```text
启动
 ├─ 单实例（QLocalServer，第二实例只唤醒已有窗口）
 ├─ 日志/DPAPI/数据库迁移（迁移前 VACUUM INTO 备份）
 ├─ 恢复 running → queued、清理 tmp、quick_check
 ├─ 首次运行引导（无引导则直接主界面/托盘）
 ├─ 注册 WTS 锁屏通知 + 全局热键 Ctrl+Shift+Space
 └─ 启动采集 / 片段 / 分析 / 维护定时器

运行
 ├─ suspend / resume：暂停采集、重置片段窗口、恢复后重新校准
 ├─ session lock / unlock：锁屏期间不采集
 ├─ 电源/注销：WM_QUERYENDSESSION → 暂停
 ├─ 网络错误：任务排队，不丢样本
 ├─ 单段失败：指数退避；连续 4 次 → 熔断 15 分钟
 └─ 心跳 30s：写 app_state、检测过期的 active 会话

退出
 ├─ 停止采集 worker（≤3s）
 ├─ 结束当前片段（≥60s 才落库）
 ├─ 中止网络请求、等待图片预处理
 ├─ 关闭数据库前 WAL checkpoint
 ├─ 注销热键/会话通知、隐藏托盘
 └─ 清除内存 Key 缓存
```

- 第二实例不会打开第二个数据库。
- 强制结束进程后，下次启动把 `running` job/segment 恢复为 `queued`。
- 设置 → 诊断里可“重试失败任务”、检查 `quick_check`。
- 卸载/删除：关闭应用后删除整个数据目录；或在数据页“删除全部”（需输入“删除”）。

---

## 7. 数据目录

默认 `%LOCALAPPDATA%\StudyTrace\`：

```text
data/studytrace.db      业务、队列、统计、报告（WAL）
frames/YYYY/MM/DD/      原始采样 JPEG（默认 7 天）
keyframes/YYYY/MM/DD/   上传给 AI 的关键帧（默认 30 天）
thumbs/YYYY/MM/DD/      320px WebP 缩略图（默认 30 天）
exports/                用户导出的 Markdown/PDF
backups/                迁移前/手动备份
logs/                   脱敏滚动日志（默认 14 天）
secrets.bin             DPAPI 加密的 API Key
```

便携模式：在 exe 同目录放一个空文件 `portable.flag`，数据会写到 `exe目录/StudyTraceData`。
测试/开发可用环境变量 `STUDYTRACE_HOME` 指定根目录。

### 数据/缓存自由移动

“本地数据 → 迁移数据目录”可以选择任意可写文件夹：

1. 自动暂停采集与分析，结束当前片段并 checkpoint/关闭 SQLite；
2. 复制数据库、截图、关键帧、缩略图、导出、备份、日志、DPAPI Key 到 `目标文件夹\StudyTraceData`；
3. 用只读连接校验目标数据库 `quick_check` 与样本/片段/会话/报告行数，并核对文件数量；
4. 校验通过后把新位置写入 `%APPDATA%\StudyTrace\location.json`，自动重启；
5. 原目录**不删除**，确认新位置正常后可由用户自行清理。

如果目标磁盘空间不足、目录非空、复制/校验失败，应用不会切换位置，会自动重启回旧目录。便携模式下该功能禁用，因为数据位置由 `portable.flag` 决定。

---

## 8. 源码架构

```text
studytrace/
├─ app.py                  QApplication、单实例、启动/退出
├─ context.py             服务编排、心跳、电源/会话事件
├─ db.py                  SQLite schema/migrations/repository
├─ security.py            Windows DPAPI Key
├─ win32.py               活动窗口/截图/锁屏/托盘热键/开机启动
├─ services/
│  ├─ capture.py          QThreadPool 截屏 worker
│  ├─ segments.py         5 分钟片段、关键帧、继承
│  ├─ images.py           dHash、压缩、遮罩、裁剪
│  ├─ privacy.py          黑名单、标题脱敏、上传边界
│  ├─ deepseek.py         QNetworkAccessManager 异步客户端
│  ├─ prompts.py          Prompt v1.5、schema 解析
│  ├─ analysis.py         任务调度、图片预处理、重试/熔断/预算
│  ├─ sessions.py         会话合并与统计
│  ├─ reports.py          日报/周报/AI 叙事/PDF
│  └─ retention.py        保留期/删除/磁盘保护
└─ ui/
   ├─ main_window.py      壳、托盘、原生事件
   ├─ onboarding.py       三步引导
   ├─ floating.py         无焦点悬浮窗
   ├─ pages/              8 个页面
   └─ widgets.py          纸感组件/图表/时间线
```

---

## 9. 从源码运行 / 构建

### 开发运行

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python run.py
```

### 测试

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python -m pytest tests -q
```

当前结果：**62 passed**（解析、DPAPI、数据库、会话、报告 PDF、清理、DeepSeek 协议、分析流水线/隐私同意/上传预览、Onboarding、UI 冒烟）。

### 打包 exe

```powershell
.\build.ps1
```

产物：

```text
dist/学迹/学迹.exe
release/StudyTrace-1.0.4-win64/学迹.exe
release/StudyTrace-1.0.4-win64.zip
```

`build.ps1` 会先跑测试，再 PyInstaller onedir 打包，并检查产物中不含 WebEngine。发布前请自行做代码签名；未签名 exe 可能触发 SmartScreen。

### 验证状态与无 Key 使用

- 本次修复基于本机实际日志诊断：你的账号 `deepseek-flash` 视觉请求曾返回 HTTP 200，但模型把“DeepSeek 开放平台费用/用户中心”页判成了 study，且只给 1 条 evidence，旧版本会拒绝整段并导致无会话/不计时。v1.0.2 已加入更明确的 Prompt、平台控制台本地守卫、单 evidence 容错、60 秒即时分析门槛和实时计时。
- 开发测试没有额外消耗你的线上额度；协议、鉴权头、JSON 模式/降级、429/5xx/超时、图片 payload、解析与落库均用本地 mock HTTP 服务和单元/集成测试验证。
- 拿到 Key 后：设置 → AI 与 DeepSeek → 填 Key → 测试连接（只发 8 个 token 的文本）→ 勾选“同意向 DeepSeek 发送数据” → 保存。首次真实片段分析建议在实时页点“立即分析”核对结果。
- 如果账号不支持 `deepseek-flash` 的视觉输入，测试连接仍可能通过但视觉请求返回 400/404；此时换成账号实际支持的模型，应用会保留错误码并允许手动重试。
- 没有 Key 时：首次启动可点“稍后设置”，进入纯本地/待连接状态；片段留在本地队列，配置 Key 后自动补跑。
- 设置 → AI 与 DeepSeek → 测试连接，只需要 8 个输出 token。
- 可用 `tools/seed_demo.py` 生成仅供界面预览的临时数据（不要放进真实数据目录）。

---

## 10. 已知限制 / 后续

- 自动像素脱敏依赖 OCR；当前未捆绑 OCR（避免额外内存/模型体积）。可在后续接入 Windows OCR 或 PaddleOCR，在 `services/images.py` 的遮罩之后按文本 box 模糊。
- 跨 00:00 的会话当前按自然日拆分；每日时长统计始终按本地日切分。
- 多显示器默认只采当前活动窗口所在屏；未做“全部屏幕”模式。
- 周报 AI 叙事是“用户触发 + 本地快照”，不是后台每天自动烧 token。
- 未做安装器（NSIS/MSIX）；当前是便携目录。需要安装器时可包一层 Inno Setup/NSIS。
- 项目签名证书、自动更新未包含。

---

## 11. 版本

- 1.0.1（2026-12-04）：修复实时监测状态槽崩溃、学习计时不启动、勾选无对勾；识别 Prompt 升级 v1.5 + 平台控制台本地守卫 + 单证据容错 + 即时分析至少 60 秒；新增数据/缓存目录自由迁移与校验；DeepSeek 视觉/文本、内存/延迟、生命周期、便携 exe 沿用 1.0.0。
- 1.0.2（2026-12-04）：`deepseek-flash` 默认思考模式会耗尽输出 token、返回空 `content`；请求显式关闭 `thinking`，并增加 `reasoning_content` 兜底。桌宠/桌面宠物窗口默认不采集，始终置顶的桌宠区域在截图中自动模糊。修复因此产生的“AI 返回格式异常”和无会话问题。
- 1.0.3（2026-12-04）：新增娱乐识别。Prompt 升级 v1.6，明确短视频、游戏、影视/番剧、综艺、音乐、娱乐直播；B 站/YouTube 区分课程与娱乐内容。新增本地强信号识别（短视频、游戏、音乐、社交）和“本地娱乐/游戏识别”开关；纯本地/无 Key 模式也能把娱乐计入打断时长。仪表盘拆分“娱乐/社交”打断，实时页显示娱乐/社交标签并可一键改判学习。
- 1.0.4（2026-12-05）：新增“开始记录/停止记录”按钮，显式开始记录所有前台窗口，不依赖学习识别；新增“每日总结”10 题回顾，基于当天屏幕片段摘要生成，DeepSeek/本地双通道，答案可逐题展开。
