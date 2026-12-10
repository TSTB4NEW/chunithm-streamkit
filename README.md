# chunithm-streamkit

**CHUNITHM 的只读直播叠层**：判定、分数、连击、曲目、封面、点歌队列，全部在 OBS 浏览器源里实时显示。
配一个 WebView2 桌面启动器 —— 装、调、预览都不用再碰配置文件。

> **只读原则**：插件只做内存读取 + inline hook 取值，不写游戏内存、不改判定逻辑、不影响成绩与结算。

![启动器](docs/launcher-2.0-home.png)

---

## 叠层长什么样

| 游玩中 | 待机 |
|---|---|
| ![游玩中](docs/overlay-play.png) | ![待机](docs/overlay-idle.png) |

> 两张都是 **586 × 1090 原始尺寸**（OBS 浏览器源 1:1），游玩那张是 `?demo=1` 假对局，数据是模拟的。

- **曲目卡**：MATE 徽标、封面、曲名/曲师、六档难度（选中项放大），最佳成绩（次数 / FC / AJ）
- **SCORE 卡**：游戏结算画面的大号数字贴图 + 评级字母（SSS+ ~ D）+ 达成徽章 + COMBO；右上角切 SCORE+ / SCORE−
- **JUDGE 卡**：四行判定（游戏判定行素材）+ 右侧 LATE / FAST 双向条形
- **QUEUE 卡**：点歌队列，可折叠
- 背景层取自游戏 `CHU_UI_Common_BK_*` 的图形元素，卡片半透明透出装饰
- 深色玻璃 + Mate 黄色强调；**素材直接来自游戏资源**（DDS / SRD 切图），不是临摹重画

---

## 启动器

| 皮肤（真实页面预览） | 计分板（卡片级开关） |
|---|---|
| ![皮肤](docs/launcher-2.0-skin.png) | ![计分板](docs/launcher-2.0-board.png) |
| **直播（弹幕栏 / 点歌卡预览）** | **小人（皮肤 + 律动参数）** |
| ![直播](docs/launcher-2.0-live.png) | ![小人](docs/launcher-2.0-mascot.png) |

- **一键启停**：启动/结束游戏，总闸和分类开关直接写 ini，即时生效
- **真实预览**：四块预览嵌入的是 OBS 里同一个页面（不是截图），支持 适应 / 1:1 / 拖动平移 / 复制地址 / 刷新；
  皮肤页和计分板还多一个「演示」按钮（`?demo=1` 假对局，不开游戏也能看涨分）
- **安装 · 更新插件**：asi、ini 模板、网页素材一次到位；卸载可以选择连数据一起删
- **版本对账**：启动器 / 运行中插件 / 发布包插件三行对比，对不上就出红条一键更新
- **手机页 + 局域网**：扫码配对，手机当点歌板用

---

## 功能一览

| 模块 | 说明 |
|---|---|
| 判定计数 | JUSTICE CRITICAL / JUSTICE / ATTACK / MISS 四项实时读取 |
| 分数 | inline hook 捕获；SCORE+ 实时累计 / SCORE− 极限分数两种模式 |
| 连击 / 最大连击 | 由判定差值推断，不需要额外 hook |
| 曲名 / 曲师 | 内置 2300+ 曲库（含本地更新包），超长自动滚动 |
| 封面 | 直接解码游戏内 DDS（DXT1/DXT5）转 PNG，带磁盘缓存 |
| 难度栏 | 六档定数，当前难度放大突出，颜色取自游戏 UI 素材 |
| 达成状态 | FULL COMBO / ALL JUSTICE / AJC，按判定实时切换 |
| LATE / FAST | 按判定类型统计早/晚，双侧条形 |
| 谱面密度条 | 把谱面切 10 段统计密度并归类（前半型 / 后半型 / 中盤型…） |
| 点歌队列 | Web 面板 / 手机页 / 弹幕指令都能点歌，队列卡片实时刷新 |
| 弹幕栏 | B站 / Twitch 双平台，独立页面给 OBS 单独挂 |
| 小人律动 | 精灵图角色跟随 BPM 律动，尺寸/循环/偏移可调 |

---

## 安装（解压即用）

1. 解压 `ChunithmStreamkit-<版本>.zip` 到任意目录（**别解压进游戏目录**），双击 `ChunithmStreamkit.Launcher.exe`
2. 「游戏设置」→ 选中游戏的 `bin` 目录（里面有 `chusanApp.exe` 的那个）
3. 「插件设置」→ **安装 · 更新插件** → 正常启动游戏

装完**游戏目录里只多一个文件**：

```
<游戏>\bin\chunithm_streamkit.asi          插件本体（loader 只扫 bin\*.asi）
```

配置、日志、缓存、网页素材全在 `<启动器>\data\`。插件通过启动器注入的 `CSK_INI`
环境变量找到 ini；**没有再往游戏目录放目录联接**（老版本留下的会在启动时自动清理）。

### 运行环境

| 需要 | 说明 |
|---|---|
| Windows 10 1607+ / 11 | WebView2 不支持 Win7/8.1，本程序依赖 WebView2 |
| **.NET Desktop Runtime 6.0 或更高** | [下载](https://dotnet.microsoft.com/download/dotnet)（选 ".NET Desktop Runtime"）。装 6/8/9/10 都行，启动器设了 `RollForward=LatestMajor` |
| WebView2 Runtime | Win11 自带；Win10 多半随 Edge 已有 |
| 游戏侧 ASI loader | segatools / chusanhook；发布包**不附带** loader，也不修改游戏文件 |

### 便携模式（多份安装互不影响）

默认状态下启动器把"配置记忆"放在 `%LOCALAPPDATA%\ChunithmStreamkit`，**所有解压出来的拷贝共用这一份** ——
第二次解压的包一打开就会继承游戏目录、登录态、队列。

在 exe 同级放一个空的 `portable.txt`（或加参数 `--portable`），状态就改放到 `<安装目录>\state\`：

```
ChunithmStreamkit-2.0.0\
  ChunithmStreamkit.Launcher.exe
  portable.txt          ← 有它就进便携模式
  data\  state\         ← 首次启动自动创建
```

便携模式下**不会猜游戏目录**，没选过就是空的 —— 适合做演示、装多份对比、丢进 U 盘带走。

### 两个包怎么选

| 包 | 大小 | 需要 |
|---|---|---|
| `ChunithmStreamkit-<版本>.zip` | **4.4 MB** | 已装 .NET Desktop Runtime |
| `ChunithmStreamkit-<版本>-full.zip` | **64.7 MB** | 自带运行时，解压双击即用 |

---

## OBS 配置

浏览器源地址用启动器「皮肤 / 直播」页给的那条（一键复制），端口随启动器实例变化。

| 用途 | 页面 | 尺寸 |
|---|---|---|
| 主叠层 | `/web/index.html` | **586 × 1090** |
| 弹幕栏 | `/web/chat.html` | 452 × 210 |
| 手机页 | `/web/mobile.html` | 390 × 844（不进 OBS） |
| 小人 | `/web/mascot.html?skin=act01` | 素材尺寸 × 缩放（默认 192×192） |

> 叠层按 **1:1** 设计：`1:1` 时字号、间距和你在 OBS 里看到的完全一致。
> 尺寸不对会出现留白或裁切，别用「适应窗口」拉伸。

---

## 数据在哪

```
<启动器>\data\
  web\          叠层页面与素材（OBS 读的就是这里）
  plugin-cfg\   ini / profiles / 日志（游戏里通过目录联接读同一份）
  cache\        封面缓存
  backups\      改过的 exe / ini / start.bat / aime.txt 备份
  logs\
```

包里的用户数据（成绩、登录凭据、缓存、备份、面板开关）**一律不打包**，首次启动是干净的。

---

## 版本约定

| 线 | 含义 |
|---|---|
| **2.x** | 启动器 + 插件（当前主线）。2.0.0 起附带桌面启动器 |
| 1.0.x | 纯插件时代，最后一版 1.0.7，已停止维护 |

- Release **标题只写数字**（`2.0.0`），tag 一律带 `v`（`v2.0.0`）
- 插件自身版本（如 `0.3.2`）不进标题，只在「插件设置 → 版本」和 `/api/status` 显示
- 只有**数据布局 / 安装方式**变了才跳大版本

---

## 构建

```cmd
cmd /c build-launcher.cmd            :: 编译启动器（debug）
cmd /c pack.cmd                      :: 打默认包  dist\ChunithmStreamkit-<版本>.zip
cmd /c pack.cmd full                 :: 打自包含包（自带运行时）
python launcher/check-launcher.py    :: 后端自检（99 项）
python launcher/check-previews.py    :: 预览交互自检（36 项）
python launcher/check-install.py     :: 安装/卸载自检（40 项）
```

前端页面在 `web\`，改完用启动器「插件设置 → 安装」或直接拷到 `data\web`。
插件源码在 `src\`（C++ / zig 构建），协议与数据布局见 [docs/INDEX.md](docs/INDEX.md)。

---

## 文档

- [说明书](说明书.md) —— 给用户的三步安装 + 常用操作
- [docs/CHANGELOG.md](docs/CHANGELOG.md) —— 完整更新日志
- [docs/INDEX.md](docs/INDEX.md) —— 插件文档索引（协议、数据结构、踩坑）
- [docs/data-layout.md](docs/data-layout.md) —— 数据目录约定

---

## 许可

见 [LICENSE](LICENSE)。游戏素材版权归 SEGA / 版权方所有，本项目仅用于本地直播展示。
