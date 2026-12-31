# 待办功能方案（替代消息模块）

> 状态：**已按本文件施工完成**（2026-12-30）。本文件是本轮唯一的方案文档。
> 参考项目：[super-productivity](https://github.com/super-productivity/super-productivity)（MIT，离线优先的个人任务管理器）
> 目标项目：E:\wisland（Windows 液态灵动岛，PySide6）

---

## 1. 已确认的两项决策

| 决策点 | 你的选择 |
| --- | --- |
| 功能范围 | **只做核心**：今日清单 + 勾选完成 + 快速添加 |
| 消息模块去留 | **彻底删除**：连 notify 服务、配置、徽标一起清掉 |

---

## 2. 从 super-productivity 借什么、不借什么

super-productivity 的完整链路是「采集 → 排期 → 专注 → 复盘」，包含项目、标签、子任务、
看板（Kanban / 艾森豪威尔矩阵）、时间追踪与工时表、多端同步、插件。
（这一段已对照仓库 master 分支的 README 核实：README 的 "How it works" 四步正是
Capture it → Plan your day → Focus → Finish the day，Features 段列出的
sub-tasks/projects/tags、planner/schedule、Kanban/Eisenhower、Pomodoro/Flowtime、
timeboxing/timesheet、插件与自定义主题，与下表一一对应。）

**只借它的「采集 + 今日清单」这一段**，理由是灵动岛是一条胶囊，不是全屏应用：
把 SP 的功能集照搬进来会让页面撑破玻璃气泡，也会让 JSON 数据结构背上用不到的字段。

| super-productivity 概念 | 本方案 | 理由 |
| --- | --- | --- |
| Capture（快速采集，一句话建任务） | **采用**，且做得更轻：输入框回车即建任务，不解析自然语言 | 胶囊里没有输入 @@明天@@ 的余量 |
| 今日任务 / 计划视图 | **采用**，做成「今日清单」 | SP 的 Planner 依赖全屏日历，胶囊放不下 |
| 勾选完成 | **采用** | 最核心的闭环动作 |
| 项目 / 标签 / 子任务 | **不采用** | 需要多列多级 UI 与筛选器，超出胶囊容量 |
| Kanban / 艾森豪威尔矩阵 | **不采用** | 看板本质是二维空间，胶囊是单条 |
| 番茄钟 / Flowtime 专注模式 | **不采用**（见 §7 备选） | 需要常驻计时状态与额外页面 |
| 时间追踪 / 工时表 / 复盘 | **不采用** | 需要历史统计与导出，收益远低于成本 |
| 离线优先、本地存储、无账号 | **采用**（完全一致） | 与 wisland 现有 data/*.json 模式天然契合 |
| 插件 / 主题扩展 | **不采用** | 架构成本高，与本次目标无关 |

> 一句话：**借 SP 的「采集 → 今日清单 → 完成」最小闭环，其余全部砍掉。**

---

## 3. 用户体验

### 3.1 导航位置

待办页**占用消息页原来的位置**（导航第 2 项，home 之后），避免动其它页面的顺序：

| 位置 | 现状 | 改造后 |
| --- | --- | --- |
| 1 | 主页 | 主页（不变） |
| 2 | **消息** | **待办** |
| 3-7 | 股票 / 天气 / 控制 / 剪贴板 / 翻译 | 不变 |

### 3.2 待办页长什么样

页面高度 320px（与剪贴板页 400 / 翻译页 330 同量级），自上而下三块：

    ┌────────────────────────────────────────────┐
    │  [ 今天要做什么…                    ]  回车添加 │  ← 快速添加（单行输入框）
    ├────────────────────────────────────────────┤
    │  ○  写周报                                   │  ← 未完成（白字）
    │  ○  买菜                                     │
    │  ✓  倒垃圾                                   │  ← 已完成（灰字 + 删除线）
    ├────────────────────────────────────────────┤
    │  今日 1/3 未完成              [ 清空已完成 ]  │  ← 状态行
    └────────────────────────────────────────────┘

- **快速添加**：顶部单行输入框，回车即建任务并清空输入框；输入框获得焦点时灵动岛临时接受键盘焦点（复用现有 Page.want_focus() 机制，与翻译页同一套）。
- **勾选完成**：点击整行即完成 / 取消完成，划线变灰；已完成项排在下面。
- **删除**：已完成项右侧悬停出现 ✕；未完成项不提供删除入口（避免误删），如需删除可先勾选再删。
- **状态行**：显示「今日 N/M 未完成」；无任务时显示「今天还没有待办」。

### 3.3 紧凑态（收起的小胶囊）

- 收起态**不显示**待办数量。理由：胶囊宽度只有 150px 起，塞数字会挤掉时间与天气；且待办是需要主动查看的内容，不是需要实时广播的状态。
- 导航栏「待办」标签旁保留现有的**红点徽标**（nav.set_badge），未完成数 > 0 时亮一个红点 —— 这是现有消息徽标的同一套机制，只是换成待办计数。

---

## 4. 数据模型

新增 data/todos.json（data/ 已在 .gitignore 中，不进仓库）：

    {
      "items": [
        {"id": 1, "title": "写周报", "done": false, "created": 1767000000.0, "done_at": null}
      ]
    }

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | int | 自增主键 |
| title | str | 任务标题，空格裁剪，最长 200 字 |
| done | bool | 是否完成 |
| created | float | 创建时间（Unix 时间戳） |
| done_at | float / null | 完成时间；未完成为 null |

**刻意不加的字段**（SP 有、这里不需要）：project、tags、priority、estimate、notes、repeat、subtasks。
没有需求就不要字段 —— 它们是数据迁移和 UI 的长期负债。

**「今日」的判定**：created 是今天 → 今天新建的任务。历史任务不做跨天自动顺延，
昨天没做完今天仍在列表里（列表显示的是全部未完成项），但不单独分组。

---

## 5. 代码改动清单

### 5.1 新增

| 文件 | 内容 |
| --- | --- |
| wisland/services/todo.py | TodoService(QObject)：加载 / 保存 / 增删改查，changed 信号；沿用 clipboard.py 的「临时文件 + os.replace」原子写与 JSON 持久化套路 |
| wisland/ui/pages/todo.py | TodoPage(Page)：key="todo"、glyph=G.CHECK、title="待办"、height=320；快速添加行 + 任务列表 + 状态行 |

TodoPage 的绘制复用现有控件，不新造轮子：PillButton（清空已完成）、ScrollArea（任务列表）、
Hoverable + painter()（自定义行绘制，参照 ClipRow 的做法）、Label（状态行）。

### 5.2 修改

| 文件 | 改动 |
| --- | --- |
| wisland/app.py | ① :167 删除 `from .services.notify import NotifyService`；② :175 去掉 `MessagesPage`；③ :179 去掉 `KIND_COLORS`（仅 :323 的消息回调在用）；④ :190 删 `ctx.notify = NotifyService()`，改成 `ctx.todo = TodoService()`；⑤ :199-200 删 `ctx.notify.opener` / `ctx.notify.notice` 两行接线；⑥ :204 pages 列表 `MessagesPage` → `TodoPage`；⑦ :316-336 整个「消息提醒」段删掉，换成待办徽标接线（`island.nav.set_badge("todo", n)`）；⑧ :489 / :499 启停服务列表里 `ctx.notify` → `ctx.todo` |
| wisland/core/config.py | 删除 DEFAULTS 里的 `"notify"` 整块（:49-68）；`_drop_removed()` 里把 `"notify"` 加进 `for key in ("live", "mail")` 那个循环（顶部整键丢弃），并删掉下面三行针对 notify 子键的 pop |
| config.example.json | 删除 `"notify"` 整块（:39 起） |
| README.md | :74 「新消息…以动画浮现」去掉「新消息」；:78 消息那条整行换成待办；:112 FAQ「点 QQ 提醒没反应」删掉；:122 / :128 两条「本次修复内容」里提到消息的删掉 |

### 5.3 删除（消息模块整体移除）

| 目标 | 说明 |
| --- | --- |
| wisland/services/notify.py | 整个文件删除（含 wpndatabase.db 轮询、HSHELL_FLASH 映射、resolve_exe 路径探测） |
| wisland/ui/pages/home.py | 删除 `AppTile`(:749)、`HistoryList`(:792)、`MessagesPage`(:830) 三个类；顺带清理因此空出来的引用：:14 的 `KIND_COLORS`、:15 的 `ScrollArea`（:843 是唯一用处）、:743 的 `cfg_path()`（全仓无调用者，已 grep 确认）；文件头 docstring 里的「消息页」也要改 |
| wisland/ui/island.py | 删除 `HSHELL_FLASH`(:47)、`flash` 信号(:206)、`_shell_msg` 初始化(:275)、`showEvent` 里的 `RegisterWindowMessageW("SHELLHOOK")` + `RegisterShellHookWindow`(:1327-1329)、`nativeEvent` 的 SHELLHOOK 分支(:1362-1364)、`closeEvent` 里的 `DeregisterShellHookWindow`(:1385)、:58 的 `RegisterWindowMessageW.restype` |
| wisland/ui/compact.py | 删除 `self.badges`(:282)、`_badges()`(:476-486) 及其三处调用(:474/:496/:527)、size_hint 里的 `nb` 计算(:382)；:14 的 `KIND_COLORS` 一并去掉 |
| wisland/ui/theme.py | 删除 `KIND_COLORS`(:281)；删除 `G.WECOM`(:18) 与 `G.CHAT`(:53)（只剩被删代码在用）。**保留** `G.MESSAGE`（app.py:390 用它提示「打不开 config.json」）与 `G.BELL`（compact.py:625 兜底图标） |
| wisland/ui/nav.py | **不动**：nav.py 自己的 `badges` 字典是导航栏红点（不是消息徽标），待办计数复用它 |

### 5.4 一处连带影响

island.py 的 RegisterShellHookWindow 目前**只为** HSHELL_FLASH 注册。删掉消息模块后，
这个 shell hook 没有其它用途，一并删除即可（省一个系统级窗口钩子）。
RegisterWindowMessageW 的导入若因此不再使用，一并清理。

---

## 6. 实施顺序

1. **先加后删**：新建 todo.py 服务与 TodoPage，在 app.py 里接上，确认能跑通再动旧的。
2. **删消息模块**：按 §5.3 顺序清理 notify.py → home.py 三个类 → island.py shell hook →
   compact.py 徽标 → theme.py KIND_COLORS。
3. **收尾**：config.py / config.example.json / README.md 同步。
4. **验证**：
   - .venv\Scripts\python.exe -c "import wisland.app" 通过；
   - 离屏自检脚本（放 scratch/，已被 gitignore）：建任务 → 勾选 → 删除 → 写盘 → 重读，
     断言 todos.json 内容与内存一致（新增逻辑必须有这个自检，仓库本身没有测试框架）；
   - 启动应用（wisland.vbs），展开待办页 → 回车建任务 → 点行划掉 → 重启后数据仍在；
   - 导航第 2 项显示「待办」，红色徽标在有未完成项时亮起；
   - git status 只剩预期改动。

## 7. 本次不做（留作以后）

- 番茄钟 / 专注计时（可作为独立特性后续加，需要额外页面与常驻计时状态）
- 项目 / 标签 / 优先级 / 子任务
- 到期日与重复任务
- 待办数据的导入导出与同步

## 8. 风险与说明

- **删掉消息模块 = 失去 QQ/微信/企业微信提醒**，包括点通知跳到对应窗口。你已确认接受。
- 老用户 config.json 里的 notify 段会在下次启动时被 _drop_removed() 丢弃并自动重写文件，
  这一步依赖 config.py 的 _merge / save 现有逻辑，无需额外迁移代码。
- data/todos.json 写坏了（非法 JSON）时服务应退回空列表而不是崩溃 —— 与 clipboard.py 的容错方式保持一致。

---

## 9. 施工结果（2026-12-30）

已按本文件全部施工完毕，改动清单见 `git diff`：

| 文件 | 实际改动 |
| --- | --- |
| wisland/services/todo.py | **新增**（约 100 行）：TodoService，加载/保存/增删改查 + changed 信号 |
| wisland/ui/pages/todo.py | **新增**（约 150 行）：TodoPage + TodoRow |
| wisland/app.py | 接入 TodoService / TodoPage，移除 NotifyService 全部接线与消息回调 |
| wisland/core/config.py | 删除 DEFAULTS 的 notify 段；_drop_removed 改为整键丢弃 "notify" |
| config.example.json | 删除 notify 段 |
| README.md | 消息条目换成待办；删除 3 处提到消息的说明 |
| wisland/services/notify.py | **删除**（380 行） |
| wisland/ui/pages/home.py | 删除 AppTile / HistoryList / MessagesPage / cfg_path 与随之空出的导入 |
| wisland/ui/island.py | 删除 flash 信号、HSHELL_FLASH、SHELLHOOK 注册与注销 |
| wisland/ui/compact.py | 删除 self.badges / _badges() / nb 计算（紧凑态徽标整套） |
| wisland/ui/theme.py | 删除 KIND_COLORS、G.WECOM、G.CHAT（保留 G.MESSAGE 与 G.BELL） |

净删除 604 行。

### 验证结果

- 待办闭环自检（`scratch/todo_verify.py`）：建任务 → 勾选 → 删除 → 清空已完成 → 写盘 → 重读，全部断言通过
- 端到端落盘（`scratch/todo_e2e.py`）：输入回车建任务 → 点行完成 → `data/todos.json` 内容与内存一致
- 配置迁移：老 `config.json` 里的 `notify` 段在启动时被 `_drop_removed()` 丢弃并自动重写文件（已实测）
- 全量页面构造 + 整岛集成：7 个页面（home/todo/stock/weather/ctl/clip/trans）全部构造成功，导航徽标 `{'todo': 2}` 正确
- 应用实机重启后日志无新增内容（`data/wisland.log` 大小不变），无启动异常
- 真实窗口渲染（`scratch/todo_real.png`）：导航「待办」带红点、输入框、两条未完成、一条已划线并带 ✕、底部「今日 2/3 未完成」，中文字体正常

### 施工中发现并修正的问题

1. `QPainter.setBrush(Qt.PenStyle.NoBrush)` 不存在（应为 `Qt.BrushStyle.NoBrush`）—— 画圆圈时抛异常导致整页渲染崩溃
2. 待办服务没有 start/stop 生命周期方法，因此**不进** app.py 的服务启停列表（原方案写的是替换 ctx.notify，实际直接删除更干净）
3. `TodoRow.mouseReleaseEvent` 覆盖了 `Hoverable` 的实现却没复位按压弹簧（`_press.to(0)`）—— 点过的行会永远以 16ms 频率重绘。已补上复位
4. 原实现里「按下位置与松开位置」不做比较，在滚动列表里拖动会误触发勾选。已加 6px 阈值判定
5. 删除按钮的命中矩形原本只在 paintEvent 里赋值，首绘前点击会漏判。改为按几何实时计算

### 交互验证（`scratch/todo_click.py`）

模拟真实鼠标事件序列，逐项断言：
- 点击行 → 变为已完成
- 按压弹簧：按下时 target=1、x 涨到 1.0；释放后 target=0、x 回到 0.0（证明不复位就会一直重绘）
- 按下 (120,15) 松开 (120,3) 模拟列表内拖动 → 状态不变，未误触发勾选
- 点击已完成项右侧 ✕ → 条目被删除

---

## 附：本次已交付的修复（与本方案无关，独立完成）

**翻译输入框提示文字与输入法组合串重叠** —— 根因：Qt 的占位提示在文档为空时一直绘制，
而输入法的组合串画在同一位置（光标处），两段文字叠在一起。

修复：wisland/ui/widgets.py 的 LineEdit / TextEdit 在**获得焦点**时撤下占位提示、
失焦且仍为空时恢复。覆盖翻译页输入框，也顺带覆盖股票搜索 / 城市搜索 / API Key 三个共用该控件的输入框。

验证：离屏合成输入法预编辑事件下，「组合期渲染」与「无提示渲染」像素差为 0（无重叠）；
组合结束提示自动恢复；普通输入不受影响。

---

## 附二：2026-12-30 增强轮（待办交互 + GitHub 仓库探索）

### 一、待办：编辑 / 复制 / 拖拽排序 / 展开全部

| 能力 | 交互 | 落点 |
| --- | --- | --- |
| 全文显示 | 行高不设上限，文字按宽度折行，行高随内容长 | `TodoRow._fit_height` |
| 编辑 | 右侧 ✎ → 就地变多行输入框；回车或失焦保存，Esc 取消 | `TodoRow.start_edit` / `_commit` |
| 复制 | 点文字即复制整条待办，状态行提示「已复制」 | `TodoRow.copied` → `TodoPage._copy` |
| 删除 | 右侧 🗑 直接删除（不再要求先勾选） | `TodoRow.deleted` → `TodoService.remove` |
| 拖拽排序 | **只有左侧手柄能拖**：按住手柄拖动，被拖的行跟着指针，其余行用弹簧让位；松手按新顺序存盘 | `TodoRow.drag_*` → `TodoPage._drag_*` → `TodoService.reorder` |
| 自动高度 | 页面高度跟着条数走：几条待办就把岛拉高几行，**全部直接显示在岛里**；超过约 12 条（列表区 380px）才在列表里滚动 | `TodoPage._apply_height` |

**数据模型没有新字段。** 未完成待办的顺序以 `data/todos.json` 里 items 的排列为准，
`reorder(ids)` 按新顺序写回；已完成待办仍按完成时间倒序排在后面，不参与拖拽。

**勾选语义的变化**：点圆圈 = 完成 / 取消，点文字 = 复制，右侧 ✎ / 🗑 = 编辑 / 删除。
（原先是「点整行即完成」；这一轮让整块文字承担「复制」，完成与否交给圆圈。）

**拖拽动画**：行不交给布局，页面按槽位手动 `move()` —— 在控件里自绘平移会被自身 rect 裁掉，
卡片会直接消失。被拖的行 `raise_()` 置顶、1:1 跟指针；其余行由页面单一定时器按真实帧间隔
推弹簧让位（`Spring(300, 0.72)`）；松手后每行从当前真实位置滑到新槽位，没有硬跳。

**列表刷新不再重建行控件**：条目没变时只就地更新内容，重建会让正在编辑的那一行被丢掉，
旧行在真正销毁前还会留在列表里（新旧两行叠着，看着像多了一条空行）。
条目集合变了才重建，且旧行先 \`hide()\` 再脱离布局。

### 二、GitHub 仓库探索（整体替换天气模块）

天气服务与天气页整体删除：`wisland/services/weather.py`、`wisland/ui/pages/info.py` 的天气段
（GlyphLabel / Hourly / Daily / CityChip / WeatherPage / Facts 及天气专用的字体缓存）、
`wisland/core/config.py` 默认值里的 `weather` 块、`wisland/app.py` 里的接线。
导航里天气原来的位置换成 GitHub 页；收起态胶囊上原来的天气图标 + 温度换成仓库名 + Star 数。

| 文件 | 内容 |
| --- | --- |
| wisland/services/github.py | `GitHubService`：GitHub 搜索 API 取候选池（一次 100 条，30 分钟有效）→ 随机抽一个；本地收藏夹 `data/github_favorites.json`；简介中文翻译走**独立实例**的 `TranslateService`（不写翻译历史，也不打断用户正在进行的翻译） |
| wisland/ui/pages/github.py | `GitHubPage`：**矢量猫头**（导航栏与头像方块共用 `draw_github_cat`）/ 仓库名 / Star 收藏数 / **完整的中文简介**（翻译后不再另起一行显示英文原文）/ 最后更新日期 / Fork；右侧两张统计卡（图标居中）；入口是中文的「在 GitHub 中查看」（用系统默认浏览器打开）；「换一个」「收藏」「收藏夹」三个按钮 |
| wisland/ui/compact.py | 收起态画仓库名 + Star 数，并记录 `repo_rect` |
| wisland/ui/island.py | 新增 `repo_refresh_requested` 信号与命中判定：点胶囊上的仓库名 = 换一个随机仓库（不展开灵动岛） |

**配额**：免 Key 时 GitHub 搜索 API 只有 10 次/分钟，所以只在池子过期时联网，
点「换一个」只在池子里随机挑；`github.token` 可选，填个人访问令牌把配额提到 30 次/分钟，
`github.query` 换候选仓库的搜索条件。

**中文简介**：仓库简介是英文，调用 `translate.*` 配置的模型翻成中文；
没配 Key 或模型没起来就直接显示英文原文，不报错、不阻塞。
原简介本来就是中文时不再重复翻译，简介完整显示（不截断），页面高度跟着简介长度走。
