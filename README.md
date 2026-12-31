# Wisland · Windows 液态灵动岛

贴在屏幕边缘的液态毛玻璃胶囊，悬停弹性展开。Windows 10 / 11，Python + PySide6。

<p align="center"><img src="docs/home.png" width="720"></p>

本仓库基于原项目 [**AsamiAkito/wisland**](https://github.com/AsamiAkito/wisland) 二次开发（MIT），在原版基础上做了一轮功能精简与问题修复，改动汇总见下文「本次修复内容」。

## 安装

1. 安装 **Python 3.10 或更新版本**：<https://www.python.org/downloads/windows/>
   （安装时勾选 **Add python.exe to PATH**）
2. 下载本项目：`git clone https://github.com/chuangwang384-eng/wisland.git`
   （或点右上角 **Code → Download ZIP** 后解压）。路径里最好不要有特殊字符。
3. 双击 **`setup.bat`**：自动创建 `.venv`、补齐 pip、安装依赖（PyPI 连不上时自动改用清华镜像），需要几分钟。
4. 双击 **`wisland.vbs`** 启动。还没运行过 `setup.bat` 时，它会提示并帮你运行。

开机自启：右键灵动岛 → 开机自启。

## 一键部署：把这段发给 Agent

不想手动装环境？把下面整段复制给任意 AI Agent（MiniMax Code / Claude Code / Cursor / Codex 等），它会自检环境、按你的批准补装依赖、问你要部署目录、从 GitHub 拉代码，并直接把灵动岛启动起来。

> 这一段是「自然语言指令」，不是一条 shell 命令；Agent 需要有本机终端权限才能执行。

```text
帮我把 wisland（Windows 液态灵动岛）部署到本机并启动起来。
仓库：https://github.com/chuangwang384-eng/wisland.git
严格按下面步骤执行，每一步做完再进入下一步；不要跳步，不要擅自删除或覆盖我已有的文件。

1. 只读环境自检（这一步不要安装任何东西）：
   - 确认系统是 Windows 10/11；
   - Git：git --version（没有就记为缺失项）；
   - Python：py -0p，要求 3.10 及以上，优先用 3.12 / 3.13（已实测：3.12.10 + PySide6 6.12.0 依赖可全部导入；PySide6-Essentials 6.12.1 对 3.10–3.15 都有官方 wheel）；
   - winget：winget --version（没有的话，安装环节改用官网下载安装包）。
2. 缺什么先问我再装：把缺失项和将要执行的命令列出来，得到我明确同意后才执行。
   - Git：winget install --id Git.Git -e
   - Python：winget install --id Python.Python.3.12 -e
   - 需要管理员权限时提前说明；装完提醒我重开一个终端再继续。
3. 问我要部署目录：让我给一个目标文件夹路径（默认可建议 D:\wisland，路径尽量不要带空格和中文）。
   - 目录不存在 → git clone https://github.com/chuangwang384-eng/wisland.git "<目录>"
   - 目录已存在且是这个仓库的克隆 → 先 git -C "<目录>" pull --ff-only 更新；严禁 git reset --hard，严禁覆盖我没提交的改动
   - 目录已存在但不是本仓库 → 停下来问我，不要擅自删除或覆盖
4. 装依赖（不要运行 setup.bat：它结尾会阻塞在交互提问上）：
   - py -3.12 -m venv "<目录>\.venv"（没有 3.12 就用检测到的 3.10+ 版本）
   - "<目录>\.venv\Scripts\python.exe" -m pip install -U pip
   - "<目录>\.venv\Scripts\python.exe" -m pip install -r "<目录>\requirements.txt"
     （PyPI 不通就追加 -i https://pypi.tuna.tsinghua.edu.cn/simple 重试）
   - 校验："<目录>\.venv\Scripts\python.exe" -c "import PySide6.QtWidgets, httpx, winrt.runtime"
5. 启动灵动岛：
   - 先确认是否已经有 wisland 在运行（Get-Process pythonw -ErrorAction SilentlyContinue），避免同时开两个岛；
   - 启动：Start-Process wscript.exe -ArgumentList "<目录>\wisland.vbs"（等价于双击 wisland.vbs）；
   - 等 5~10 秒，读 "<目录>\data\wisland.log" 最后 20 行，确认没有报错。
6. 汇报结果：用了哪个 Python 版本、仓库 commit（git -C "<目录>" rev-parse --short HEAD）、依赖是否装全、灵动岛是否已起来、日志路径；
   并提醒我 config.json 里可能存了 API Key，不要提交到 Git。
```

### 手动执行版（不用 Agent）

```powershell
git clone https://github.com/chuangwang384-eng/wisland.git D:\wisland
cd D:\wisland
py -3.12 -m venv .venv          # 没有 3.12 就换成检测到的 3.10+ 版本，例如 py -3.13
.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Start-Process wscript.exe -ArgumentList "$PWD\wisland.vbs"
```

> `winget install` 需要管理员权限时请以管理员身份打开 PowerShell；装完 Python 后记得重开终端，否则 `py` 找不到新版本。

## 功能

- **液态外形**：与屏幕边缘以表面张力相连；按住拖动会拉丝、断开，松手吸附到最近的边缘
- **收起态**：时间 + 随机仓库 / 小形象 / 正在播放，滚轮切换；**点胶囊上的仓库名就能换一个随机仓库**；开始播放音乐时自动显示**滚动歌词**（加宽显示完整一句，右侧可直接播放 / 暂停）；音量、股票提醒以动画浮现
- **小形象**：发光双眼，跟随鼠标，靠近时随机变换表情；按压会被挤歪
- **宠物**：岛上养着一只「小岛」，只能靠用其他功能喂——完成待办、翻译成功、收藏 / 屏蔽仓库、岛上累计停留 10 分钟（听歌不算）；不喂会随饱食度下降变蔫（不会消失），喂一次即可恢复，经验够了从幼年进化到少年、成年；宠物页看形态、进化进度、饱食度与最近喂食记录，数据存在本地 `data/pet.json`
- **音乐**：网易云音乐（直接读取本地播放日志，无需插件）、QQ 音乐、Spotify、B 站 / 浏览器等；歌词来自网易云公开歌词（含翻译）
- **常驻任务栏条**：岛展开时在所有页面都能看到系统任务栏的窗口与应用（贴顶 / 贴左右边时在内容区最下方，贴底边时在导航栏上方）。顺序与系统任务栏一致，固定的应用也在里面；左键切换 / 启动，右键关闭窗口，运行中与前台有指示；**可以直接拖拽换位**，顺序会记住；岛收起后停止读取，不占资源
- **待办**：今日清单，一句话回车添加；**行高不设限，待办细则全部显示**；点圆圈划掉，**点文字直接复制**（状态行提示），右侧 ✎ **在行内直接编辑**、🗑 删除；**左侧手柄按住拖动改顺序**（只有手柄能拖，落位顺滑），**有几条待办，岛就拉多高，全部直接显示在岛里**（超过约 12 条才在列表里滚动）；数据存在本地 `data/todos.json`，不联网、不上传
- **股票**：A 股行情与分时（腾讯财经公开接口），点 + 搜索添加，鼠标移到行尾出现 ✕ 或右键删除
- **GitHub 探索**：随机抽一个仓库，**矢量猫头**图标，给出**完整的中文简介**（自动调用翻译模型，没配模型就显示英文原文）、Star 收藏数、Fork 数、最后更新日期；点「在 GitHub 中查看」用默认浏览器打开，可**收藏**到本地收藏夹（`data/github_favorites.json`），点「**屏蔽**」把作者拉黑到 `data/github_blocklist.json`（该作者的仓库不再抽到），点「换一个」再抽一个；**抽过的仓库不会重复出现**（记住展示过的，抽干才重抓，重抓时随机翻页与排序）；搜索条件之外还在**客户端兜底过滤** fork / 归档 / 体积 / 账龄，避开刷星和引流仓库
- **控制**：音量、亮度、WLAN、蓝牙（不读取 Wi-Fi 名称，因此不会触发 Windows 的位置访问）；检测到 Clash Verge 时显示代理控制
- **剪贴板**：最近 10 条文字 / 图片，点击复制
- **翻译**：按 `Ctrl+Alt+J` 翻译剪贴板内容，自动判断方向——英文译成中文、中文（含日文假名 / 韩文）译成英文、中英混排时让你选「译成中文 / 译成英文」；还没配置模型时，点翻译页右上角的**齿轮**进入配置引导
- **主题**：深色 / 浅色 / 胭脂撞色 / 晴空渐变

操作：悬停展开（停在上次看的页面），鼠标离开收起；**双击**灵动岛切换「长关」（不再自动展开）；右键打开菜单（主题、展开方式、可穿透、编辑配置等）。

热键（可在 `config.json → hotkeys` 改）：`Ctrl+Alt+I` 显示 / 收起，`Ctrl+Alt+J` 翻译剪贴板，`Ctrl+Alt+V` 打开剪贴板页。

## 可选设置

配置文件是 `config.json`（首次启动自动生成；右键灵动岛 → 编辑配置，改完后右键 → 重新加载配置）。

| 功能 | 需要什么 |
| --- | --- |
| 翻译 | 翻译页右上角齿轮 → 配置引导（DeepSeek 官方，或本地 Ollama）；也可直接填 `translate.api_key` / `translate.base_url` / `translate.model` |
| GitHub 探索 | 无需配置即可用；`github.token` 可选（个人访问令牌把搜索配额从 10 次/分钟提到 30 次/分钟），`github.query` 换候选仓库的搜索条件 |
| 自选股 | 股票页点 **+** 搜索添加，或编辑 `stocks.watchlist` |
| 常驻条顺序 | 直接拖拽换位即可，顺序存在 `island.dock_order`；删掉这一项就恢复跟随系统任务栏 |

## 常见问题

- **双击 vbs 报错 80070002 / 没反应 / No module named 'PySide6'**：依赖没装进 `.venv`，运行 `setup.bat`（不要用全局的 `pip install`）；还不行就删掉 `.venv` 文件夹再运行一次。日志在 `data\wisland.log`。
- **setup.bat 提示找不到 Python**：装 Python 时没勾选 Add to PATH；重新运行安装程序选 Modify 勾上即可。
- **没显示正在播放 / 没有歌词**：网易云无需设置（读取它的本地日志）；QQ 音乐需在 设置 → 常规设置 中勾选「显示系统媒体传输控制(SMTC)」。没有接入系统媒体控件的播放器，播放按钮会改发键盘媒体键。周杰伦等网易云没有版权的歌曲没有歌词。
- **不想自动切到音乐 / 不要歌词**：`config.json → media.auto_show` / `media.lyrics` 改为 false。
- **蓝牙磁贴是灰色**：电脑没有蓝牙适配器或驱动不支持系统开关，点击会打开系统蓝牙设置。
- **热键无效**：可能被其他软件占用，在 `config.json → hotkeys` 里改。
- **翻译提示「还没配置翻译模型」**：点翻译页右上角的齿轮，按引导填 API Key（DeepSeek），或选「本地 Ollama」（需先 `ollama pull qwen2.5:3b` 并保持 Ollama 在运行）。Key 以明文存在 `config.json` 里，不要把 `config.json` 提交到仓库。
- **翻译很慢 / 超时**：读取超时已放宽到 60 秒（本地小模型冷启动要读几 GB 权重）；单次请求的整体上限同样是 60 秒，超过仍会失败，可以换更小的模型或让模型保持常驻。
- **常驻条是空的 / 顺序乱了**：常驻条在岛展开时才读取任务栏，收起即停；顺序被拖乱时，删掉 `config.json` 里的 `island.dock_order` 就恢复跟随系统任务栏。

## 本次修复内容

在原版基础上做的改动，按「功能调整 / 问题修复 / 性能与体验」汇总。

### 功能调整

- **移除实时字幕、单词本与点词查词**（含后台同步与相关依赖），界面更干净
- **移除天气页，换成 GitHub 仓库探索**：随机仓库 + 中文简介 + Star 收藏数 + 最后更新日期，地址点击直达浏览器，可收藏到本地；收起态胶囊同步显示仓库名与收藏数
- **任务栏窗口条升级为岛级常驻条**：所有页面可见，左键切换 / 启动、右键关闭窗口，**可拖拽换位并记住顺序**；岛收起后停止读取，不占资源
- **股票只保留 A 股**，行尾删除按钮改为悬停显示
- **清掉零引用代码与配置**：移除从未注册的「窗口切换 / 性能」页面及其服务、13 个零引用图标码位、未使用导入，以及已删单词本模块遗留的 `learn.*` 配置键（旧配置启动时自动丢弃）
- **翻译自动判断方向**：英文译中文、中文译英文、中英混排时手动选择；新增**三步式模型配置引导**（DeepSeek 官方 / 本地 Ollama 预设，保存后自动做连通性测试），未配置模型时按热键直接进入引导

### 问题修复

- **灵动岛跳动**：按压判定与悬停轮询互相干扰造成的位置跳动已修复，真实点击压力测试偏移 0 px
- **胶囊按钮文字被截断**：含空格的文案不再被砍掉尾巴
- **常驻条偶发变空、拖好的顺序被重置**：读取任务栏的异常不再被静默吞掉，拖拽期间的刷新推迟到松手之后
- **翻译超时**：读取超时由 20 秒放宽到 60 秒，本地小模型冷启动不再被掐断
- **待办编辑弹出独立窗口**：编辑框改为挂在待办行上、就地铺在标题区，不再弹新窗口
- **GitHub 随机仓库重复度高**：记住展示过的仓库，抽干才重抓；每次重抓随机翻页与排序，候选池不再总是同一批
- **待办拖拽时卡片消失、落位硬跳**：行改为按槽位真实移动（自绘平移会被控件自身裁掉，卡片直接消失）；被拖的行置顶并 1:1 跟手，其余行由单一定时器按真实帧间隔弹簧让位；收起灵动岛时没松手的行会自己归位

### 性能与体验

- 股票页渲染耗时由 4.76 ms 降到 2.03 ms（字体与位图缓存）
- 「控制」页重排：磁贴与滑块顶对齐，高度按内容自适应，去掉大片空白

> 本仓库为本地版本整体覆盖，未包含上游的安装包脚本（`packaging/`）与测试，请按上文「安装」从源码运行。
>
> 自带 `tests/` 覆盖待办排序与重排、GitHub 数字缩写 / 中文判断 / 客户端过滤与屏蔽名单（不联网）、翻译语种粗判，以及宠物服务逻辑、离屏绘制与宠物页面（测试里会离屏构造 `QApplication` 渲染 Qt，不弹窗口、不碰真实 `data/`），用 `python -m pytest` 跑；`.github/workflows/ci.yml` 在 push / PR 时跑 `compileall` + `pytest`。`pytest` 是开发依赖，不在 `requirements.txt` 里。

## 效果图

<p align="center">
<img src="docs/compact_clock.png" height="56">&nbsp;
<img src="docs/compact_music.png" height="56">&nbsp;
<img src="docs/compact_pet.png" height="56">
</p>

<p align="center"><img src="docs/expressions.png" width="860"></p>

<p align="center">
<img src="docs/theme_light.png" width="280">
<img src="docs/theme_rouge.png" width="280">
<img src="docs/theme_sky.png" width="280">
</p>

---

MIT License · 原项目：[AsamiAkito/wisland](https://github.com/AsamiAkito/wisland)
