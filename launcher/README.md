# launcher —— 启动器（C# WinForms + WebView2）

把 `design/` 里那套界面做成真正双击就能开的窗口。界面本身**不重写**：
`design/launcher.html` 原封不动，构建时拷进 `ui/`，浏览器预览和启动器用的是同一份。

## 为什么是这套

| 方案 | 体积 | 备注 |
|---|---|---|
| Electron | 100MB+ | 要 node 工具链，包体最大 |
| Tauri | ~10MB | 要 Rust |
| **Win32/WinForms + WebView2** | ~2MB（依赖系统 WebView2 运行时） | 复用 Edge，构建只要 .NET SDK |

选了第三条。机器上装 Edge 就一定有 WebView2 运行时；真没有会弹提示（`launcher.log` 里有原始异常）。

## 目录

```
launcher/
├── ChunithmStreamkit.Launcher.csproj   目标 net6.0-windows，引用 Microsoft.Web.WebView2
├── Program.cs                入口：单实例、解析 --root/--port/--dev/--shot
├── Paths.cs                  路径与外部状态（%LOCALAPPDATA%\ChunithmStreamkit\）
├── Server.cs                 内建 HTTP：/api/* + 静态文件（契约同 design/serve.py）
├── IniFile.cs                ini 解析/回写（保留注释与顺序）
├── DisplayModes.cs           分辨率切换（Win32 DEVMODE）
├── PatchEngine.cs            chusanApp.exe 补丁（chuni_patch.py 的 C# 移植）
├── MainForm.cs               无边框窗口 + WebView2 + 标题栏消息桥
└── ui-shell/                 只有窗口里才注入的 app.css / app.js
```

## 构建

```
build-launcher.cmd            # 发布到 launcher\dist
build-launcher.cmd debug      # 调试构建
deploy.cmd launcher           # 同上（deploy 里转调）
```

## 跑

```
launcher\dist\ChunithmStreamkit.Launcher.exe            # 正常启动
launcher\dist\ChunithmStreamkit.Launcher.exe --dev      # 静态根指回仓库（改 css 直接生效）
launcher\...exe --port=8900                               # 端口被占时换一个
launcher\...exe --shot=D:\out.png                        # 渲染完截一张就退出（自查用）
```

## 接口（Server.cs）

契约与 `design/serve.py` 一致，所以设计稿一行不改也能跑：

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | /api/status | 游戏进程 / 插件 8770 是否在线 / 版本 |
| POST | /api/launch | 跑 `bin\start.bat`（amdaemon + 注入 + 切分辨率）；在跑/90s 内重复调用 409；`{"dry":true}` 只回命令 |
| GET | /api/session | 手机配对码 + 推荐 IP + 二维码 URL（插件在线时用插件那份） |
| GET/POST | /api/display | 当前分辨率、可用刷新率、切换/还原 |
| GET/POST | /api/patch | chusanApp.exe 补丁状态 / 应用 / 还原 / 定位 |
| GET/POST | /api/segatools | segatools.ini 读写（保留注释，写前 .bak） |
| GET/POST | /api/segatools/presets | 预设 保存 / 应用 / 改名 / 删除 |
| POST | /api/segatools/locate | 手动指定 segatools.ini |
| GET/POST | /api/plugin/config | 插件 ini 全量读 / 写（类型校验）/ 列备份 / 按备份还原 |
| GET/POST | /api/plugin/profiles | 配置档案：列表 / 存当前为档案 / 应用 / 删除 |
| GET | /api/plugin/health | 代理插件 :8770/health |
| GET | /api/best | 本地成绩表（best.json + music_db.tsv + plays.json），推分表用 |

## 预览框的优先级（`ui-shell/app.js` · `fixFrames`）

| 条件 | 预览显示什么 |
|---|---|
| 插件在 8770 在线 | `http://127.0.0.1:8770/<page>.html`（真实时画面） |
| 离线，且本地有 `web/` 素材 | **设计稿原本的 demo 页**（`../web/index.html?demo=1&lite=1`、`chat.html?demo=1`）—— 不需要开游戏 |
| 离线，本地没有 `web/`（只拷了 exe） | `/ui-shell/offline.html` 占位 |

皮肤页的 1:1 预览（`.bigprev` 里的框）不插手，它自己管主题/缩放/换页。
`web/` 素材由 csproj 在构建时拷进 `dist/web/`（只带 html/json/webp/js，约 4MB；整个 dist 6.1MB）。
少了这个目录，小人缩略图、弹幕栏预览、叠层 demo 全部会白/空——**只拷 exe 是不行的**。

## 界面自检（改 UI 前后都跑）

```
python launcher/check-ui.py                       # 默认测 bin\Debug
python launcher/check-ui.py --exe launcher/dist/...exe
```

跑三次启动器、三个场景，跑完把 ini 原样还原：

| 场景 | 断言 |
|---|---|
| A 默认 | 17 个开关映射都能找到、DOM 开关状态 == ini 真值、14 条锁定规则符合 |
| B `feature.scoreboard=0` | 计分板组必须锁；点锁住的开关**不许翻** |
| C `general.enabled=0` | 全部下级锁死；**总闸本身仍然能点**（否则关掉就再也开不回来） |

断言逻辑在 `ui-shell/app.js` 的 `window.__cskAudit()`，注入脚本是 `tools/ui-audit.js`，
结果写进 `launcher.log` 的 `UI_AUDIT` / `UI_PROBE` / `UI_MASTER` 行。

**它抓到的真问题**：设计稿在异步填完下拉后会再调一次 `window.__cskUiLoad()`，
把 localStorage 里的旧开关状态盖回来 —— 表现就是"开关显示和 ini 不一致 / 改了不生效 / 锁定全失效"。
现在 `app.js` 包了 `__cskUiLoad`：它恢复完，立刻按 ini 重画。

## ini 写回的三条规则

1. 已存在的键**只改 value**，注释、顺序、空行全部保留（按行号原位替换）
2. 不存在的键**补到该 section 末尾**；整个 section 都没有就在文件末尾新建 `[section]`
   （插件对缺失键走默认值，补写不改变它原本的行为）
3. 写前先 `.bak`（覆盖同名），返回里 `applied` 是改值、`added` 是新增；
   `GET /api/plugin/config` 会列出目录下所有 `.bak*`，可以按名字逐份还原

## 窗口细节（踩过的坑）

- **DPI**：设计稿按 1280×800 CSS px 画。窗口按 `DeviceDpi` 放大物理尺寸，
  再按 `min(1, cssW/1280, cssH/800)` 设 `ZoomFactor`；不这么做，150% 缩放下
  CSS 视口只剩 855px，侧栏会塌成图标条、表格被挤断。
- **无边框**：标题栏由页面画，原生只处理 `WM_NCHITTEST`（8 个方向的拉伸）和
  `postMessage` 过来的 `drag/min/max/close`。拖动用 `ReleaseCapture + HTCAPTION`，
  不要自己算鼠标偏移。
- **dev.js 不注入**：窗口里由 `Server.ShellTransform` 把 `dev.css` / `dev.js` 摘掉，
  换成 `/ui-shell/app.css` + `app.js`。设计稿保持干净，浏览器预览仍是原样。
- **autoScaleMode**：必须 `None`，否则 WinForms 会二次缩放，跟 ZoomFactor 打架。

## 页面里哪些是真数据（`ui-shell/app.js`）

| 页 | 真数据来源 |
|---|---|
| 仪表盘 | `/api/status` 轮询：运行态、内存、版本；▶ 调 `/api/launch`；四个开关写 `general.enabled` / `feature.*` / `danmaku.enabled` / `songrequest.enabled`；推分表读 `/api/best`（本地 best.json，不需要游戏在跑） |
| 游戏设置 | `/api/segatools` 现读 ini，改了写回（保留注释）、预设存 `segatools.presets.json`；分辨率走 `/api/display`；补丁走 `/api/patch` |
| 计分板 | `/api/session` 二维码 + `/api/status` 在线状态；`combo/score/music_id/difficulty.hook`、`flow.enabled`、「启用计分板」写回 ini；预览框离线时换成 `/ui-shell/offline.html` |
| 直播 | 同计分板（配对码/在线） |
| 插件设置 | `/api/plugin/config`：整页由 ini 生成（分组/类型/说明取自 ini 注释），只写改过的行、留 .bak；`[mate-2.50]` 采集段折叠 |
| 档案 | OBS 地址按 ini 的 `server.port` 拼；日志大小读真文件；`.bak*` 逐份还原；档案存 `profiles\<名>.ini` |

## 现状 / 下一步

- 已接：启动游戏、配对码、分辨率、本体补丁、segatools 读写与预设、插件 ini 全量读写与备份还原、配置档案
- 未接：计分板页「12 项采集」那批开关还没映射到 `[mate-2.50]` 的 `xxx.hook`
- 未接：主题（P3）—— 皮肤页仍只有一个 Mate
