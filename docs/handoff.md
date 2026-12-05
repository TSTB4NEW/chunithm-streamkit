# chunithm-streamkit 交接文档

> 最后更新：2026-12-04（P2 启动器落地：C# WinForms + WebView2）
> 范围：启动器（真应用）+ 手机端 + 弹幕多平台 + 检查工具

---

## 一、一句话现状

**功能层能跑**：B站 + Twitch 双平台弹幕、发送、OBS 三源、手机扫码进手机页。
**启动器也是真的了**：`launcher/` 把 `design/launcher.html` 装进 WebView2 窗口，
双击即可开，后端接口原生实现（启动游戏 / 分辨率 / 本体补丁 / segatools / 插件 ini）。
还剩表单绑定和发布打包（见第七节）。

---

## 二、目录职责（先认清哪些是真的）

```
chunithm-streamkit/
├── src/                    ★ 真功能（C++17，ASI 插件）
│   ├── main.cpp            入口：读 ini、装 hook、起 httpd、起弹幕源
│   ├── app.cpp/.h          /state 快照、点歌队列、BuildNetInfoJson
│   ├── httpd.cpp           HTTP 服务、门禁、/pair 配对、各接口路由
│   ├── bili.h              B站弹幕（游客 uid=0 可读，登录后可发）
│   ├── twitch.h            Twitch IRC over WS（justinfan 只读 / token 可发）
│   ├── chat.h              多源封装：Platform / Message / StartFromIni / Send
│   ├── hook.h/.cpp         inline hook（判定、分数、COMBO…）
│   └── net/ws.h, http.h    WinHTTP 封装（动态加载，无链接依赖）
│
├── web/                    ★ 真页面（浏览器源 + 手机页）
│   ├── index.html          主叠层 1920×1080（曲绘/SCORE/JUDGE/点歌卡）
│   ├── chat.html           弹幕栏 480×720
│   ├── mascot.html         小人 192×192
│   ├── mobile.html         ★ 新增：手机页（接 /state，可真用）
│   ├── board.html          弹幕调试页（开发用）
│   ├── login.html          B站扫码登录
│   └── *.json              素材（判定数字、评级、曲绘索引…）
│
├── design/                 ☆ 原型（只在浏览器里看效果，不进游戏）
│   ├── launcher.html       启动器 8 页
│   ├── mobile.html         手机页设计原型（真版是 web/mobile.html）
│   ├── flat.css / home.css 样式
│   ├── check.py            ★ 静态检查
│   └── check-live.py       ★ 运行时断言（CDP）
│
├── launcher/               ★ 启动器（C# WinForms + WebView2，真应用）
│   ├── Program.cs          入口：单实例、--dev/--port/--shot/--js
│   ├── Server.cs           内建 HTTP：/api/* + 静态文件（契约同 serve.py）
│   ├── MainForm.cs         无边框窗口 + WebView2 + 标题栏消息桥
│   ├── IniFile.cs          ini 读写（保留注释与顺序）
│   ├── DisplayModes.cs     分辨率切换（DEVMODE）
│   ├── PatchEngine.cs      chusanApp.exe 补丁（chuni_patch.py 的 C# 版）
│   ├── ui-shell/           只有窗口里才注入的 app.css / app.js
│   ├── check-launcher.py   ★ 冒烟断言（24 项）
│   └── README.md           接口表与踩坑
│
├── docs/                   文档
├── config/*.ini.example    配置样例
├── build-launcher.cmd      构建启动器（dotnet publish → launcherdist）
└── deploy.cmd              部署（asi + web + launcher）
```

**关键区分**：`design/` 是给人看的设计稿，`web/` 是给 OBS/手机用的真页面。改动不要混。

### 文档索引

| 文件 | 内容 | 状态 |
|---|---|---|
| **handoff.md** | 总交接（本文） | 在维护 |
| launcher-handoff.md | 启动器旧交接，含原型调试参数 | **已归档**，只读参考 |
| danmaku-multi-platform.md | 多平台弹幕设计与协议细节 | 在维护 |
| danmaku-setup.md | 用户配置步骤（B站/ Twitch 拿什么填哪） | 在维护 |
| mascot-handoff.md | 小人系统（精灵、动作、律动） | 在维护 |
| RE-best-score-table.md | 成绩表逆向笔记 | 在维护 |

---

## 三、已实测能跑的能力

| 能力 | 证据 |
|---|---|
| B站弹幕（游客只读） | `status={"bili":true,"twitch":true}`，房间开播时能收到 |
| Twitch 弹幕（token） | `joined #CHANNEL`，`GLOBALUSERSTATE user-id=USER_ID` |
| 发弹幕 | 第三方匿名连接实测收到我们发的消息 |
| 双源同时 | `chat_multi_source_test` 证明 bili + twitch 并行 |
| OBS 三源 | 叠层/弹幕栏/小人 都能出图 |
| 手机扫码 | 302 → `/mobile.html`，页面轮询 `/state` |

---

## 四、本轮做完的四件事

### 1. 扫码跳转到手机页
`src/httpd.cpp`：`Location: /` → `Location: /mobile.html`

### 2. `/net/info` 接口
`src/app.cpp: BuildNetInfoJson()` —— 枚举网卡，跳过虚拟网卡，返回推荐 IP。

```json
{"ok":true,"lan":[{"ip":"192.168.1.23","name":"Intel(R) Wi-Fi","pref":0}]}
```

跳过规则：127.*、169.254.*、**198.18/19.***（代理 TUN，就是之前二维码里那个）、
172.17.*（docker）、10.211.*（VMware）、接口名含 tap/tun/virtual/clash/wireguard/vpn。

启动器生成二维码时用 `pref` 最小的地址。

### 3. `web/mobile.html`（真手机页）
11KB，无框架，每秒轮询 `/state`。点歌删除走 `POST /queue/remove?id=`，发弹幕走 `POST /chat/send?msg=`。

### 4. 检查接进部署
```bash
deploy.cmd check     # 静态检查 + 33 项运行时断言
```

---

## 五、启动器（已落地为真应用）

P2 选型定了 **Win32/WinForms + WebView2**：构建只要 .NET SDK，产物 ~2MB，
运行时复用系统 Edge，不用背 100MB 的 Chromium。

**界面不重写**：`design/launcher.html` 原封不动，构建时拷成 `ui/`，
窗口里由 `Server.ShellTransform` 把 `dev.css`/`dev.js` 摘掉、换成
`/ui-shell/app.css` + `app.js`。浏览器预览还是原样，两边永不跑偏。

```
launcher/
├── Program.cs          单实例 + 参数（--dev / --port / --shot / --js）
├── Paths.cs            静态根、游戏目录、%LOCALAPPDATA%ChunithmBililiveKit 状态
├── Server.cs           HttpListener：/api/* + 静态文件（契约 = serve.py）
├── IniFile.cs          ini 按行回写，保留注释/顺序，写前 .bak
├── DisplayModes.cs     EnumDisplaySettingsW / ChangeDisplaySettingsW
├── PatchEngine.cs      chuni_patch.py 的 C# 移植（签名 + 已知偏移表照搬）
├── MainForm.cs         无边框 + DPI 自适应 + WM_NCHITTEST + postMessage 桥
└── ui-shell/           app.css / app.js
```

### 接口（原生实现，不再是假后端）

| 方法 | 路径 | 作用 | 状态 |
|---|---|---|---|
| GET | /api/status | 游戏进程 / 插件 8770 在线 / 版本 | 新 |
| POST | /api/launch | 跑 `bin\start.bat`（amdaemon + chusanhook 注入 + 切 1920x1080@120 + 退出还原）；在跑或 90s 内重复调用返回 409。`{"dry":true}` 只返回将执行的命令 | 新 |
| GET | /api/session | 配对码 + 推荐 IP + 二维码 URL（插件在线时用插件那份） | 真 |
| GET/POST | /api/display | 当前模式 / 可用刷新率 / 切换 / 还原 | 真 |
| GET/POST | /api/patch | 补丁状态 / 应用 / 还原 / 定位 | 真 |
| GET/POST | /api/segatools | ini 读写（保留注释） | 真 |
| GET/POST | /api/segatools/presets | 预设 保存/应用/改名/删除 | 真 |
| POST | /api/segatools/locate | 手动指定 ini | 真 |
| GET/POST | /api/plugin/config | 插件 ini 全量读 / 写（类型校验）/ 列备份 / 按备份还原 | 新 |
| GET/POST | /api/plugin/profiles | 配置档案：列表 / 存当前为档案 / 应用 / 删除 | 新 |
| GET | /api/best | 本地成绩表：`web\best.json` + `music_db.tsv` + `plays.json` 合成，推分表用 | 新 |
| POST | /api/open | 打开目录（日志、插件目录） | 真 |

`/api/launch`、`/api/plugin/config`、`/api/plugin/profiles` 是这轮补的；
`GET /config/get`、`POST /config/set`、`POST /launch` 这几条旧待办已由它们覆盖。

### 窗口里比原型多做的事

- **▶ 启动卡接真**：`POST /api/launch`，之后每 2s 轮询 `/api/status`，
  跑起来就切运行态、跑表、把 `/health` 的内存和版本灌进卡片
- **预览框接真**：插件在线时 iframe 指向 `127.0.0.1:8770`；
  没在线就换成一张「插件没在运行」的 data: 占位页，不再 404 白屏
- **标题栏按钮生效**：— ▢ ✕ 和拖动、双击最大化都走 postMessage → 原生
- **插件设置页是活的**：整页从 `bin\chunithm_streamkit\chunithm_streamkit.ini` 现读现生成
  （分组、类型、说明都来自 ini 注释），改完「写入 ini」只动改过的那几行，
  留 `.bak`，`[mate-2.50]` 那 60 多项采集参数折叠掉不显示
- **档案页是活的**：OBS 源地址按 ini 的 `server.port` 拼、日志大小读真文件、
  ini 备份列出 `.bak*` 全部副本可逐份还原、配置档案存/应用/删除落到
  `bin\chunithm_streamkit\profiles\<name>.ini`
- **「本地成绩推分」读真数据**：`/api/best` 把
  `bin\chunithm_streamkit\web\best.json`（1589 条，key=`musicId_难度`）、
  `music_db.tsv`（曲名/曲师）、`plays.json`（游玩次数）合起来，
  按「定数降序、同定数分数从低到高」排；变化列 = 离满分 1,010,000 还差多少（满分显示 AJ）。
  不需要游戏在跑；取不到时退回设计稿的示例行并在标题旁标「示例数据」
- **锁定是真锁**：设计稿的 `[data-sw]` 通用绑定不看 `.locked`，锁住的开关照样会被点翻（翻完不写 ini，
  画面和真值就对不上，看着像"点了没反应"）。`app.js` 在**捕获阶段**拦下 `.locked .sw` 的点击并弹
  「先打开『XXX』」；锁定级联本身也按 ini 重算（`applyLocks()`，每次改完 ini 都跑一遍）：
  插件总闸 → 三个页面总开关 → 各卡片组 → 直播页「接收弹幕」→ 发弹幕/点歌队列
- **「显示 xx」开关真的能改 OBS 了**：原来只影响预览 URL 参数，而 OBS 源地址固定
  （设计稿注释：*开关只影响预览，不再改动 OBS 源地址*），所以对实际画面无效。
  现在启动器写 `bin\chunithm_streamkit\web\ui-flags.json`（`GET/POST /api/ui/flags`），
  `index.html` 每 5 秒读一次并加/去 `html.nobest` 这类 class；
  预览框（`/web/index.html`）和 OBS（`8770/index.html`）读的是同一份，两边一起变。
  覆盖：显示歌曲信息/曲绘/最佳成绩/难度排/评级/徽章/SCORE 卡/JUDGE 卡/点歌卡
- **点歌卡 = 叠层页 `?only=queue` 的真实卡片**（同一份代码，改叠层这里就跟着变）：
  `index.html` 里 `only=queue` 会把 `#queuePanel` 从 `#stack` 摘出来、页面尺寸收到卡片大小
  （用 JS 做，不碰布局 CSS，tile 宽度仍由页面自己量）；启动器用 iframe 按容器宽 `zoom` 缩放。
  离线走 `/web/index.html?only=queue&qdemo=1&lite=1`，在线走 `8770/index.html?only=queue`。
- **demo=1 只伪造计分板，队列走真实 /state**：`demo=1` 分支原来根本不调 `pollState()`，
  队列每 900ms 被空 request 清成 `off`（计分板预览里只剩 QUEUE 横条就是这个）。
  现在 demo 分支也 `pollState()` + 2s 轮询，并把 `lastReq/lastPend` 合进 demo 帧
- **点歌开关双向联动**：ini `songrequest.enabled` 是唯一真值。叠层 `/songrequest/enable|disable`
  会写 ini + 同步 `DemoEnabled`；启动器开关写 ini 后服务端同步 `/state`，
  `/api/status.queue_enabled` 驱动界面开关回显
- **仪表盘不再写死假数据**：原来 `上次运行 09:02—10:49 / 1h47m / 6.4s / 42MB / 峰值 58MB`
  都是设计稿里的静态文本。现在 `/api/status` 多了 `run{start,end,ready_ms}`、`mem_mb`、
  `mem_peak_mb`、`ini_mtime`、`best_mtime`：
  - 运行区间/时长/就绪：启动器检测 `chusanApp` 起止 + amdaemon 就绪，存
    `launcher-state.json`（`last_run_start/end/ready_ms`），重启后还在
  - 内存：`chusanApp` 工作集求和 + 本次运行峰值（停止时清零）
  - 配置已应用：ini 的 mtime；曲库扫描：best.json 的 mtime
  - **没有数据就显示「—」「暂无记录」**，不摆假数字
- **曲绘（游戏没开也有）**：`/jacket/<id>.png` → 先查 `cache\jacket`，没有就**本机解 DDS**
  （`bin\option\A*\music\**\CHU_UI_Jacket_<id>.dds`，300×300 DXT1 → RGBA → PNG），
  再不行才问插件 8770；解出来落盘缓存，下次秒回。
  **坑**：`Format32bppArgb` 内存顺序是 B,G,R,A，按 R,G,B 写会红蓝互换（看着像“反色”）演示队列的曲目从 `music_db.tsv` 里挑
  **有封面的**，所以预览里是真实曲绘而不是灰块。
- **折叠/展开是真的**：页面 `postMessage` 的高度现在被接受（之前被 `< 120px` 的守卫挡掉，
  折叠后 44px 的消息全丢，所以点了没反应）；实测 276px → 63px。
- **演示点歌队列（离线也真交互）**：`Server.cs` 里加了内存队列，路由 `GET /state`、
  `POST /queue/remove?id=`、`POST /queue/move?id=&to=`、`POST /songrequest/toggle`，
  JSON 形状与插件 /state 一致（含 `game/song/flow`，否则前端 `applyState` 会早退不渲染）。
  预览页用 `?only=queue&lite=1`（**不传 qdemo**），读的就是这份演示队列 ——
  删除/拖动排序/折叠都是真实走一遍页面自己的交互代码，删掉一张卡下一帧就少一张。
- **位移/缩放会持久化**：per-预览存 `localStorage`（模式 + z/x/y），切模式不再复位，
  只有「适应」或双击才归零
- **预览交互统一为两态，且有自动检查**：`check-previews.py` 跑 board/chat/queue 三个预览，断言
  ①有控制栏 ②默认 interact ③interact 下 `pointer-events:auto` 且 `transform:none`
  ④切 pan 后 `pointer-events:none` ⑤切回恢复 —— 之前"关了拖动还在拖""按钮点不到"就是这几条没被断言
- 交互：**默认"操作模式"**（`pointer-events:auto`）——叠层自己的点击展开详情、× 删除、
  拖动排序都能用；点右上「✥ 拖动」才切到缩放/平移模式（那时才 `pointer-events:none`）。
  卡片高度会变（展开/删除/空态），页面通过 `postMessage({csk:'queue-height',h})` 通知宿主，
  iframe 和容器跟着长高（实测 257→276px）。
  缩放：点歌卡也接了 pan/zoom，但用 `direct` 模式——**zoom 负责布局缩放**（高度自然撑开，
  不会压到下面的复制行），**transform 只负责平移/放大**（纯视觉，不动布局）。
  **坑**：别给它套 `.pv-wrap`（`position:absolute` 的包装），一包就没高度
- **点歌卡裁切要每次重量**：叠层里 `#queuePanel` 的 y 会随"有没有歌/结算"在 322↔774 之间变，
  固定常量会把 SCORE/JUDGE 裁进来。`fitQueueEmbed()` 每次轮询都用同源 iframe 的
  `getBoundingClientRect()` 重量（实测 532×258），再按容器宽度算缩放
- **预览画布统一灰白棋盘格**：`#pvw`（叠层预览）、`#pvwChat`（弹幕栏）、`.qprev`、`.bigprev`（皮肤页）
  统一 16px 双色棋盘（`#fbfbfc` / `#e9ebf0`）。叠层本身是透明底，棋盘格在 OBS 里就是"透明"，
  比原来的深色底更不容易误解成"画布是黑的"
- **左侧导航展开成"图标+文字"**：设计稿是 64px 图标条、文字只在悬停时浮出（分不清），
  `app.css` 里改回 132px 常显标签（`.rail` 不在 `#pages` 里，选择器别写错）；
  展开后内容区变窄，配套收紧了 `.content` 内边距和成绩表列宽（表宽 100%、曲目列弹性）
- **预览框统一交互（和皮肤页一个样）**：`makePannable()` 把 iframe 包进 `.pv-wrap`，
  **只缩放/拖动内容，框不动**（第一版是直接 transform 容器，看起来像"连着画布一起拖"）。
  卡片标题右侧自动出现 **适应 / 1:1 / 百分比**（百分比=有效缩放，例：点歌卡 88% = 471/532）。
  滚轮以指针为锚点缩放（0.15–6×），按住拖动平移，双击复位；皮肤页原有那套不重复绑
- **预览的统一规则**：离线=真页面 demo（本地固定流程），插件在线=换 8770 实时；
  iframe 没有 src / 被置成 about:blank 时也要补上 demo 地址，否则就是一块黑的
- **弹幕平台状态按平台分别显示**：`/api/chat/status` 读插件日志尾部
  （`danmaku: source bili up` / `twitch: connect failed` …），
  连不上时标红并带日志行 —— **别再让「已连接」只表示"插件在跑"**
- **计分板页开关落 ini**：`swCombo` → `mate-2.50.combo.hook`、`score` → `score.hook`、
  `music` → `music_id.hook`、`diff` → `difficulty.hook`、快慢 → `feature.fastlate`、
  流程 → `flow.enabled`；「启用计分板」= `feature.scoreboard`，开着就把设计稿的压暗状态清掉。
  剩下纯显示类的开关（曲绘/BEST/评级…）没对应 ini 键，鼠标悬停会标「暂未映射到 ini」
- **ini 缺键会补写**：要写的键在 ini 里不存在时，补到该 section 末尾（section 也没有就新建），
  返回里用 `added` 区分「改值」和「新增」；插件对缺失键走默认值，所以补写不改变原行为
- **仪表盘四个开关落 ini**：总闸 → `general.enabled`，计分板 → `feature.scoreboard`，
  弹幕 → `feature.danmaku`+`danmaku.enabled`，点歌 → `feature.songrequest`+`songrequest.enabled`，
  小人 → `feature.mascot`；点一下写一次，写完弹「重开游戏生效」

### 命令

```
build-launcher.cmd                 # 发布到 launcher\dist（-r win-x64，框架依赖）
build-launcher.cmd debug           # 调试构建
deploy.cmd launcher                # 同上（转调 build-launcher.cmd）
launcher\dist\ChunithmBililiveKit.Launcher.exe            # 双击即用
launcher\dist\...Launcher.exe --dev                      # 静态根指回仓库，边改 css 边看
launcher\dist\...Launcher.exe --shot=D:\out.png          # 渲染完截一张就退出
launcher\dist\...Launcher.exe --js="...document..."       # 截图前先切页/展开面板
python launcher\check-launcher.py                         # 24 项冒烟断言
```

截图（自查产物，可直接对照）：`docs/launcher-app-home.png`、`-live.png`、`-settings.png`、
`-plugin.png`（插件设置，真 ini）、`-profile.png`（档案 + ini 备份）

### 界面（设计稿，仍是唯一真源）

`design/launcher.html`，1280×800，左栏图标导航 8 页：

| 页 | 内容 | 状态 |
|---|---|---|
| 仪表盘 | 启动卡（大按钮 ▶/Ⅱ + 呼吸波纹）、推分表、插件开关、广告轮播 | 交互已做 |
| 皮肤 | 左：1:1 可缩放预览；右：主题横向切换 + 页面信息 + 地址 | Mate 唯一主题 |
| 计分板 | 叠层预览 + 控制卡（开关 + 补丁面板弹窗）+ 底部手机卡 | 开关联动预览 |
| 直播 | 弹幕平台（B站/Twitch tab + 三层状态）、弹幕栏预览、互动开关、点歌卡预览 | 双平台 |
| 小人 | 皮肤网格 + 播放方式 + 循环对齐 | 静态 |
| 插件设置 | 25 个参数（HTTP/渲染/弹幕/点歌/日志/缓存） | 参数表 |
| 档案 | 配置档案 + OBS 源清单 + ini 备份 | 静态 |
| 游戏设置 | 目录 + Segatools + 显示模式 + 本体补丁 + 体检 + 插件文件 | 静态 + 补丁面板可用 |

### 界面约定（改之前先看）

- 卡片标题 `.card-h` **不放装饰小标签**（`.tag` / `.fname` 只允许放真实文件名）
- 开关统一 `.sw`（52×30，圆点 26×26），不要在局部重定义宽高
- 按钮三种：`.pri`（主，黄）/ `.sm`（次，白）/ `.sm.ghost`（弱，文字）
- 字号：正文 14 / 次要 12.5 / 说明 12
- 页面 id：`pg-home` `pg-settings` `pg-skin` `pg-board` `pg-live` `pg-mascot` `pg-plugin` `pg-profile`

---

## 六、踩过的坑（别重复踩）

| 坑 | 表现 | 正确做法 |
|---|---|---|
| **`[hidden]` 被 `display:flex` 覆盖** | 本该隐藏的输入框一直显示 | 全局加 `[hidden]{display:none !important}` |
| **异步填充的下拉吞掉记忆值** | 显示模式改了刷新就变回 | 填充完选项后再调一次 `window.__cskUiLoad()` |
| **iframe 懒加载 `data-src`** | 改 `src` 被覆盖 | 同时改 `dataset.src` 和 `src` |
| **`gotoPage` 三层包装** | 少一个 `</section>` → 4 个页面点不开 | 改结构后必须跑 `check-live.py` |
| **Twitch 多命令塞一帧** | `Invalid NICK` | 一条 IRC 命令一个 WS 帧 |
| **Twitch 带 token 用 justinfan** | token 不生效，仍是匿名 | `NICK` 必须是 token 所属账号 login |
| **发送队列等 recv 循环** | 发不出去（recv 空闲时永久阻塞） | 直接在主线程发（WinHTTP 允许 1 send + 1 recv 并发） |
| **`.sw` 高度写成 26** | 圆点 26 撑满轨道，看起来变形 | 轨道 30 / 圆点 26，四周留 2px |
| **ASI 放错目录** | 游戏不加载 | 必须在 `bin\chunithm_streamkit.asi`（bin 根），不是数据目录里 |
| **JS 全在一个 script 块里** | 任一处抛异常，后面所有初始化都不执行（二维码不显示、预览黑屏） | 临时加 `window.onerror` 打印到标题排查 |
| **开关缺 `data-sw`** | 点了没反应 | 所有开关必须有 `data-sw` 才被通用绑定接管 |
| **同一元素绑两处 toggle** | 点一下等于点了两下 = 没反应 | 一个开关只绑一个处理器 |
| **Twitch 连不上 / TUN 一开一关就坏** | 插件日志刷 `twitch: connect failed` | WinHTTP 默认**不读** Windows 的"系统代理"（那是 WinINET 的设置），直连又会被 Clash TUN 的假 DNS 带偏（实测 `irc-ws.chat.twitch.tv` 被解析成 Dropbox 的 IP、443 直接超时）。现在 `src/net/proxy.h` 给每个 WinHTTP 会话显式挂代理：`[net] proxy=auto`（默认，先读系统代理，没开就探本机 7890/7897/1080/10808…）→ `off` 直连 → 或写死 `host:port`。启动日志会打 `net: proxy mode=auto resolved=…` |
| **游戏能起但连不上网** | 登录/标题画面网络报错 | `start.bat` 里 amdaemon 是独立一步（`inject_x64 -d -k chusanamhook.dll amdaemon.exe …`）；它挂了游戏照样被 `inject_x86` 拉起来，但**没有网络/认证**。现在 `/api/status` 报 `amdaemon_running`，有游戏没 amdaemon 时卡片直接写「amdaemon 没起来 · 游戏连不上网」。排查顺序：`tasklist | findstr amdaemon` → `ipconfig | findstr 192.168.139`（netenv 网卡）→ 看 start.bat 黑窗口 |
| **改了「启动游戏时」的分辨率没用** | 启动还是 1080P | 那两个下拉原本只调 `/api/display`（**立即**切换）；启动时切分辨率的是 `bin\start.bat` 里写死的 `DISP_W/DISP_H/DISP_HZ`。现在 `/api/display/boot` 读/写这三行（只替换数字，留 `.bak-display`），页面显示"启动将使用 X（start.bat）" |
| **`Regex.Replace` 用 `"$1" + 2560`** | start.bat 三行被吃成 `$12560"` | 替换模板必须写 `"${1}" + value`，否则拼成 `$12560` 被当成组引用。写前再校验目标行还在，不在就放弃写入 |
| **`chat.html` 打开是空白 = 坏了？** | 弹幕栏"加载不出来" | `#card` 默认 `hidden`，`render([])` 直接 return —— **没弹幕时页面就是全透明**；插件没跑时 fetch 静默失败也一样。现在浏览器里会显示"连不上 127.0.0.1:8770 / 等待弹幕…"，OBS 源里不加任何字（按 UA 判断）。排查先 `curl -o NUL -w "%{http_code}" http://127.0.0.1:8770/chat.html` |
| **启动直接拉 chusanApp.exe** | 点 ▶ 后黑屏/很久没画面 | 真正的入口是 `bin\start.bat`：它要 `inject_x64 amdaemon`、`inject_x86 chusanhook`、切分辨率。直接用 `Process.Start(chusanApp.exe)` 会缺这些，表现为启动极慢或根本进不去 |
| **成绩卡表头一条白带** | 卡片变灰 / 滚动时表头出现白条 | `.hc-score .score-tbl th` 写死 `background:#fff` + `position:sticky`，而无数据态卡片底色是 `#f6f7f9`；改成 `var(--card,#fff)`，锁定时同步 `#f6f7f9` |
| **`.cmd` 里写中文** | cmd 窗口乱码 | `preview.cmd` / `deploy.cmd` 纯 ASCII + CRLF |
| **WebView2 里 DPI 二次缩放** | 侧栏塌成图标条、表格被挤断 | 窗口按 `DeviceDpi` 放大物理像素，再设 `ZoomFactor=min(1, cssW/1280, cssH/800)`；`AutoScaleMode=None` |
| **设计稿带着 dev.js 进窗口** | 右下角冒出调试齿轮、`?bar` 参数干扰 | `Server.ShellTransform` 只在窗口里摘掉 dev.css/dev.js、注入 `/ui-shell/app.*` |
| **无边框窗口自己算拖动** | 拖起来卡、跳 | `ReleaseCapture() + SendMessage(WM_NCLBUTTONDOWN, HTCAPTION)` |
| **把预览框一律换成占位页** | 没开游戏就没有预览，"预览还要开游戏" | 设计稿的预览本来就是 `../web/*.html?demo=1` 的**真页面 demo**，离线也该照常显示；只有本地连 `web/` 素材都没有时才顶占位页 |
| **dist 不带 `web/` 素材** | 小人缩略图全白、弹幕栏预览空白 | 构建时把 `web/*.html *.json *.webp *.js` 拷进 `dist/web/`（约 +4MB，别把 demo 音频/frames 几十 MB 带上） |
| **`__cskUiLoad()` 把 ini 状态盖回去** | 开关显示的和 ini 不一致、改了不生效、锁全失效 | 设计稿在异步填充下拉后会再调一次 `__cskUiLoad()`，把 localStorage 里的旧开关状态恢复回来。`app.js` 包了一层：它恢复完再按 ini 画一遍（另有 700ms / 1800ms 兜底重画） |
| **按截图看 UI 就下结论** | 一个 bug 修三遍，按下葫芦浮起瓢 | 用 `launcher/check-ui.py`：起三次启动器、跑 DOM 审计，断言「DOM 真值 == ini 真值」+ 锁定规则 + 点击行为，失败逐条打出来 |
| **曲绘 404 留坏图标** | demo / 缺曲绘时左上角一个破图标 | `web/index.html` 的 `#jacket` error 里二次兜底：重试还失败就换 `window.__DEMO_JACKET` 占位（没有就隐藏） |
| **用 `data:` URL 当占位页** | WebView2 里渲染成空白（同 Chrome 也不稳） | 占位页走启动器自己的路由 `/ui-shell/offline.html` |
| **设计稿预览框是懒加载** | 一开始只有 `data-src`，切页后 `src` 还可能被置成 `about:blank` | 改 src 时把 `about:blank`/空 都当没有，回退到 `dataset.src`，两个都写 |

---

## 七、待办

### ~~P2 · 启动器做成真应用~~ ✅ 已完成（WinForms + WebView2）

选型、接口、自查都落在 `launcher/`（见第五节）。剩下的收尾项：

- ~~插件设置页 25 个参数绑到 /api/plugin/config~~ ✅ 整页由真 ini 生成
- ~~档案页 OBS 清单 / 配置档案~~ ✅ 地址按 ini 拼，档案存进 `profiles\`
- ~~四个开关落 ini~~ ✅ 总闸 / 计分板 / 弹幕 / 点歌 / 小人全部写 ini
- ~~发布包~~ ✅ `build-launcher.cmd full` 出 self-contained（~150MB，不需要装运行时）
- 剩下：计分板页纯显示类开关（曲绘 / BEST / 评级 / 判定面板…）没有对应 ini 键，
  仍旧只是界面状态（悬停有提示）；真要可配置得先给插件加 `[ui]` 段

### P3 · 主题变量化（2-3 天）
`index.html` 174KB 颜色全硬编码。范围限"外壳"（卡片底/文字/强调色/圆角），
图形素材（SCORE 数字、判定面板）不动。目标：`?skin=` 或 `/state.theme` 切换 4 套主题。

**推荐走 `/state.theme`**，不要走 URL 参数——否则换主题要回 OBS 重贴三个源的地址。

### 其他
- 手机端点歌拖拽换序（现在只能删）
- 皮肤页小人预览（`mascot.html` 塞 iframe 会撑破布局，要靠静态封面或 `?preview=1` 模式）
- B站登录后昵称才不打码（`auth.txt` 放一行 Cookie）
- `index.html` 轮询 100ms → 200ms 可选优化

---

## 八、怎么跑

```bash
# 构建（zig，x86 PE32）
zig c++ -target x86-windows-gnu -O2 -std=c++17 -Isrc -Ithird_party/brotli/include \
  -D_WIN32_WINNT=0x0601 -DWIN32_LEAN_AND_MEAN -DNOMINMAX -shared -s \
  -o build_zig/chunithm_streamkit.asi src/main.cpp src/app.cpp src/httpd.cpp src/hook.cpp \
  build_zig/br_*.obj -lws2_32 -lpsapi -liphlpapi

# 部署（ASI 必须在 bin 根目录）
deploy.cmd            # asi + web
deploy.cmd web        # 只更新 web
deploy.cmd check      # 静态检查 + 运行时断言

# 启动器（C#）
build-launcher.cmd    # 发布到 launcher\dist
build-launcher.cmd debug
deploy.cmd launcher   # 转调 build-launcher.cmd
python launcher\check-launcher.py   # 24 项冒烟断言

# 设计原型预览
cd design && python serve.py 8899
# → http://127.0.0.1:8899/design/launcher.html

# 不开游戏看弹幕栏
preview-chat.cmd
```

### 设计原型的调试参数

`design/serve.py` 带假后端（`/api/segatools`、`/api/display`、`/api/patch`、`/api/session`），
所以原型上的下拉、开关、面板都能点。

| URL 参数 | 作用 |
|---|---|
| `?on` | 插件总开关置为「已启用」 |
| `?on&dm` | 额外把弹幕/点歌打开 |
| `#0` … `#7` | 直接进对应页（0 仪表盘 / 1 游戏设置 / 2 皮肤 / 3 计分板 / 4 直播 / 5 小人 / 6 插件设置 / 7 档案） |
| `?pop` | 首页手机授权弹窗常驻（截图用） |
| `?pin` `?panel` | segatools / 补丁面板常开（截图用） |
| `?scroll=N` | 内容区滚到 N px（截图用） |
| `F2` | 调试工具条（圆角/主色/行距/字号、网格、描边、悬停标签） |

**不要同时开两个 serve.py**：会重复绑定端口，请求随机落到旧进程，表现为「页面打不开 / 接口 404」。

### 验证清单（改完必跑）
```
1. deploy.cmd check              → 33 项全过
2. 重启游戏
3. GET /state                    → {"ok":true,...}
4. GET /net/info                 → 有 192.168.x 的地址
5. 手机扫码                      → 进 mobile.html，顶部显示「已连接」
6. python launcher\check-launcher.py  → 30 项全过（接口 + 首页注入，不需要游戏在跑）
7. python launcher\check-ui.py        → 20 项全过（3 个场景：默认 / 关计分板 / 关总闸，
   断言开关真值、锁定规则、锁定项点了不翻、总闸永远能点）
8. launcher\dist\...exe --shot=D:\a.png → 看一眼渲染有没有塌
```

---

## 九、配置要点

`chunithm_streamkit.ini`（游戏目录 `bin\chunithm_streamkit\`）：

```ini
[danmaku]
platform=bili,twitch     ; 两个源可以同时跑
room_id=12345678         ; B站直播间（留空 = 不连接）
allow_send=1

[twitch]
channel=your_channel     ; 频道 login（不带 #；留空 = 不连接）
oauth=                   ; 发弹幕才需要；只读可留空
owner=your_channel
client_id=               ; 只有设备码登录才用，可留空
```

B站登录：`auth.txt` 放一行
`SESSDATA=...; bili_jct=...; DedeUserID=...`
登录后昵称才不打码，且能发 B 站弹幕。

---

## 十、关键设计决策

1. **弹幕只读免登录** —— B站游客 uid=0、Twitch justinfan，不需要任何账号就能收
2. **登录只影响"发"** —— 以及 B站昵称是否打码
3. **主题只有一个 Mate** —— 多主题的机制留了 `?skin=` 钩子，但没做变量表
4. **手机页独立于叠层** —— 手机看叠层体验很差（1920×1080 塞进 390 宽），所以单开一页
5. **检查脚本用 CDP** —— 断言而不是肉眼看截图（这条是硬要求，改完必须跑）
---

## 十一、预览动画与启动器参数坑（2026-12-05）

### 1. 预览里千万别带 `lite=1`

叠层有两套"轻量"规则，都会把卡片动画关掉：

```css
html.lite * { animation-duration: 1ms !important; transition: none !important; }   /* 旧规则 */
html.lite *, html.lite *::before, html.lite *::after { animation: none !important; transition: none !important; }
```

启动器三个预览以前拼的是 `?lite=1`（为了省 CPU），结果就是 **OBS 里卡片有入场/呼吸/跑马灯，启动器预览一动不动**。
现在统一不带 lite：

| 预览 | 地址 |
| --- | --- |
| 计分板（整页叠层） | `../web/index.html`（点「演示」才加 `demo=1`） |
| 点歌卡 | `../web/index.html?only=queue` |
| 弹幕栏 | `../web/chat.html?demo=1` |

设计稿 `design/launcher.html` 里 `#pvframe` 的 `data-src` 写死了 `?demo=1&lite=1`，
启动器由 `app.js fixFrames()` 里的 `boardPreviewSrc()` 覆盖 `data-src`/`src`（只在改地址时才写，避免每次点击都重载 iframe）。

### 2. `/state` 的 `demo` 不等于"对局中"

启动器离线时 `/state` 会带 `demo:1`（意思是"数据是演示队列"），而叠层里 `s.demo` 原本表示"叠层自己的假对局"。
两者同名，导致插件没开时叠层判定 `inGame=true`，曲名区显示 `Music #0` 而不是 `WAITING FOR SELECT`。

现在的判定：

```js
var inGame = (!!s.demo && (g.music_id | 0) > 0) || (flowOk ? flowIdx in {11,12,13} : !!g.in_game);
```

即：`demo` 只有在带真 `music_id` 时才算对局中。

### 3. 启动器只认 `--key=value`

`LaunchOptions.Parse` 全是 `a.StartsWith("--jsfile=")` 这种判断。
写成 `"--jsfile", path`（两个参数）会被**整条忽略**，脚本根本没注入，
而检查脚本读的是"日志里最后一条"，会读到上一次的旧结果 → **假通过**。

- 一律用 `--jsfile=PATH` / `--shot=PATH`
- 检查脚本注入的 JS 要带随机 token，只认本次运行的日志行（`check-previews.py` / `check-anim.py` 都已改成这样）

### 4. 新增检查：`launcher/check-anim.py`

断言四件事，全绿才算"动画还原"：

1. 三个预览的 iframe 文档 `html.lite` 必须为 false
2. 预览文档里 `animationName` 非 none 的元素数量 > 0，且能读到 `cardRise`（卡片入场）
3. 点歌卡预览 `.qslot` 必须有入场动画
4. 把 `app.css` 临时禁用前后各量一遍启动器外壳的 `transition`/`animation`：
   设计稿本来有、补丁后变 none 的，逐条报错（防止补丁 CSS 把设计稿动效吃掉）

实测输出（插件没开，演示数据）：

```
计分板预览 ../web/index.html        lite=False 动画名=logoIdle,decoTwinkle,decoSpin,decoFloat,eqbar,rankPop,cardRise,qmarq,rowIn
点歌卡预览 /web/index.html?only=queue lite=False 动画名=decoTwinkle,decoSpin,decoFloat,eqbar,rankPop,cardRise,rowIn
弹幕栏预览 ../web/chat.html?demo=1  lite=False 动画名=rowIn
外壳: 补丁后带过渡 45 / 设计稿 43，无一条被吃掉
```
---

## 十二、页面收敛：档案页拆掉，重复键合并（2026-12-05）

### 结论

「档案」整页没有做成一页的必要：四张卡里三张改的都是 ini，第四张（OBS 源清单）是别页按钮的重复。

| 原「档案」页的卡 | 处理 | 理由 |
| --- | --- | --- |
| 配置档案 | 移到「插件设置」页顶部（\`#profCard\`） | 应用档案就是覆盖 ini，跟 ini 表同页才顺手 |
| ini 备份 | 移到「插件设置」页（\`#bakCard\`） | 和「写入 ini / 还原 ini.bak」放一起，ini 生命周期集中 |
| 日志与采样 | 移到「插件设置」页（\`#logCard\`） | 开关写的还是 ini 的 \`general.log_level\` |
| OBS 源清单 | **删** | 三条地址在直播页/小人页都各有一份，尺寸信息在皮肤页和小人页都有 |

左侧导航从 8 项变 7 项；\`gotoPage\` 的越界判断同步改成 \`i > 6\`。

### 实现要点（踩过的坑）

- \`buildPluginPage()\` 原来直接 \`sec.innerHTML = html\`，会把同页新加的卡一起洗掉。
  现在 ini 参数块外包一层 \`#iniCols\`，只重画那一块。
- 三张卡都给了固定 id，app.js 不再靠 \`#pg-profile\` + \`querySelector('.card')\` 找元素。

### 重复/冗余的功能键清单

| 位置 | 重复情况 | 处理 |
| --- | --- | --- |
| 游戏设置 · 游戏目录卡「打开」/ Segatools 卡「打开目录」/ 补丁卡「打开目录」/ 补丁弹窗「打开目录」 | **四个按钮调的是同一个 \`POST /api/open {}\`** | 只留「游戏目录」卡的一个，并接线成 \`#stOpenDir\`；其余全删 |
| 游戏设置「恢复默认」 | 没有后端，语义和「还原 ini.bak」重叠 | 删 |
| 插件设置「从备份还原」 vs 备份列表里的「恢复」 | 同一个动作，名字容易混 | 按钮改名「还原 ini.bak」，列表里保留按文件恢复 |
| 游戏设置「备份 ini」 | 没接线（点了没反应） | 补后端 \`POST /api/plugin/config {backup:true}\`（存 \`.bak-yyyyMMdd-HHmmss\`），前端接线 |
| 游戏设置「选择目录」「安装 · 更新插件」 | **没有后端**，点了没反应 | 暂留，待做（需要 \`/api/root\` 目录选择对话框 + \`/api/deploy\` 部署 asi/web/ini） |

两个坑：

1. \`File.Copy\` 会连**修改时间**一起复制，备份列表按 mtime 排序时新备份会排到后面 —— 复制后要
   \`File.SetLastWriteTime(stamp, DateTime.Now)\`。
2. 设计稿里 \`#ptDir\` / \`#ptBrowse\` / \`#stDir\` 都是 \`post('/api/open',{})\`，删掉按钮时
   记得把对应 \`onclick\` 一起删，别留悬空引用。
---

## 十三、点歌卡展开/收回的顺滑度（2026-12-05）

### 症状

- 展开：卡片本身在长（0.7s 缓动），但**曲绘是瞬切**的
- 收回：曲绘先"炸"到整张卡宽，再跟着卡片缩回去

### 三个根因

1. **曲绘盒不参与过渡**
   `.qslot .art` 只有 `width:100%; aspect-ratio:1/1`，展开态 `.qslot.expanded .art{width:112px;height:112px}`
   是**瞬间生效**的；卡片在动、曲绘在跳。

2. **展开时卡片改了 `display`**
   原来是 `.qslot.expanded{display:flex}`：类一加，整块内容立刻重排，曲绘从"标题上方"瞬移到左边。
   现在展开态仍是 `display:block`，曲绘留在流里，详情块改成 `position:absolute` 贴右侧。

3. **游戏皮肤下曲绘是全铺封面**
   `html.skin-game .qslot:not(.expanded) .art{position:absolute; inset:0; width:auto; height:auto}`
   —— `auto` 不可插值。收回时曲绘一帧之内从 112 变成整张卡宽（看着像炸开），
   而百分比和 px 混着插值时，中间值会先鼓到一百多再缩回 112，也不顺。

### 现在的做法

- 卡片过渡 0.7s → **0.44s**，`cubic-bezier(.25,.9,.35,1)`，并把 `padding` 纳入过渡
- 详情行 `.qexp` 从 `display:none` 改成 `max-height + opacity`（display 不能过渡，收回时会"啪"地消失）
- 游戏皮肤的曲绘**不做尺寸插值**：封面图常驻铺满（`inset:0` 不变），
  展开时封面 `opacity 1→0`、左上角 112px 缩略图（`.art::before`，用 JS 写的 `--jkt` 同一张图）`0→1`，
  两个方向都是**交叉淡入淡出**，几何完全不动。缩略图规则两个状态都要写，否则收起时伪元素直接消失，又是瞬切。

### 检查脚本：`launcher/check-queue-anim.py`

跑法固定：把临时页写进 `dist/web/__qtest.html` → 里面 iframe 装 `index.html?only=queue`
→ 点一下展开、再点一下收回，两次都从 t=0 用 rAF 逐帧采样 → 结果用 `chrome.webview` 回传日志 → 断言完删掉临时页。

实测（4 张卡，演示队列）：

```
展开 卡片宽度 42 个中间值   封面透明度 100→1（39 台阶）  缩略图 0→100
收回 卡片宽度 43 个中间值   封面透明度 1→100（39 台阶）  缩略图 100→0
详情区高度 展开 5 台阶 / 收回 20 台阶
```

注意：`--jsfile` 注入的脚本**每次导航后都会再执行一遍**，
所以里面写 `location.replace('/web/__qtest.html?v=' + Date.now())` 会无限刷新
（日志里会看到刷屏的 `navigated ok=True` 和 `jacket failed`）。要用固定版本号 + 路径判断。
### 追加（用户反馈"偏快"后）

时间参数往上抬了一档，并把收回拆成**和展开完全对称的两步**：

| 参数 | 之前 | 现在 |
| --- | --- | --- |
| 卡片过渡 | .44s | **.6s** |
| 旁边卡的错峰步长 `fanStep` | 50ms | **80ms** |
| 展开第二段 `queueFanTimer` | 440ms | **600ms** |
| 封面/缩略图交叉淡入淡出 | .26s | **.38s** |
| 详情行 max-height | .34s | **.46s** |

收回现在是 `closeQueueHover(false)` 的两段：

```
第一步 (600ms)：queueClosing=1，大卡**不动**，旁边卡按展开延迟表的反序把扇形收回去
第二步 (600ms)：queueClosing=2，大卡缩回自己的格子，旁边卡同时回位
```

实测（逐帧）：

```
展开延迟表  ['0ms','0ms','80ms','160ms']
收回延迟表  ['0ms','160ms','80ms','0ms']   ← 大卡 0（第一步不动），旁边卡反序
```

坑：收回第一步不能覆盖 `el.__fanDelay`（原来写的是 `el.__fanDelay = queueFan ? ... : 0`），
一覆盖反序就没依据了，变成所有卡都用最大延迟。
### 再调整（用户："两步反而慢了"、"+N 细条露太早"）

第二步拆开之后总时长 1.2s，反而拖了，所以**退回单步**，只保留"反序错峰"和调慢的时长：

| 项 | 值 |
| --- | --- |
| 卡片过渡 | .6s |
| 错峰步长 | 80ms |
| 大卡收回延迟 | 160ms（= 最大错峰，所以它最后收） |
| 总收回时长 | ≈ 760ms（单步，不是 1.2s） |

收回仍是"展开的反序"：旁边卡的延迟表 `[0,80,160]` → `[160,80,0]`，大卡从"最先动"变成"最后收"。
`closeQueueHover` 里 `queueClosing=1` 一直保持到 900ms 才复位，期间 `layoutQueue` 用反序延迟、
并且**不摘** `fan`/`stacked`（否则文字会在飞行途中冒出来）。

### +N 细条（`.qmore`）

收回时它原来 `opacity` 立刻变 1，卡片还在飞就先露出来了。现在：

```js
qMoreEl.style.transitionDelay = queueClosing ? '520ms' : '0ms';
```

配合 `.qmore{transition:opacity .26s ease}`，等卡片基本归位（~760ms）它才淡进来。
实测：收回前 10 帧透明度一直是 0，末尾到 100%。

`check-queue-anim.py` 已经加了这条断言（`cQm`），顺带把采样窗口拉到 170 帧。

另一个坑：`check-ui.py` 的启动器**不带 --multi**，只要有一个残留实例，
它就会"another instance is running; exit quietly"，三场全是"没有 UI_AUDIT"。
跑检查前先 `taskkill /F /IM ChunithmBililiveKit.Launcher.exe`。
---

## 十四、直播页重排 + 模拟点歌/模拟弹幕（2026-12-05）

### 新布局（`#pg-live`）

```
第一行   弹幕栏预览        |  点歌卡预览
第二行   弹幕控制          |  点歌控制
第三行   弹幕平台          |  直播互动（总开关）
```

控制卡沿用计分板页那种 `.srow` 行 + 开关的样子。三行 `#rowDm / #rowSend / #rowSong` 从
`#gLive` 里拆出来之后，锁定要改成逐行判断（见 `applyLocks`）：

- 插件关 / `#mLive` 关 → 三行全锁
- `#rowDm` 关 → `#rowSend` / `#rowSong` 锁

`__cskAudit()` 的 `RULES` 也同步改了，否则 check-ui 场景 C 会报"锁定不一致"。

### 模拟功能（新增后端）

| 接口 | 作用 |
| --- | --- |
| `POST /chat/simulate {text,user,plat}` | 往 `/state` 的 `chat.items` 里加一条（最多留 12 条） |
| `POST /queue/add {title,user}` | 往演示队列加一首（同名优先，空则随机挑一首带曲绘的） |
| `POST /chat/send?msg=` | 转给插件的 `/chat/send`，插件没开就返回 503 + 原因 |

`/state` 现在带 `chat:{items:[{t,plat,user,text}]}`，种子三条，所以没开游戏也有弹幕可看。

### 前端（`bindLiveSim()`）

- **模拟弹幕**开关（`#rowSim`，存 localStorage `csk.chat.sim`）：
  开着 → 发送框写 `/chat/simulate`（1.2s 内出现在预览里）；关着 → 走 `/chat/send` 真发
- **模拟点歌**：输入歌名（留空=随机）→ `/queue/add`；「清空」按 `/state` 里的 id 逐个 `/queue/remove`
- 设计稿的发送框原本只 `cskToast('原型：…')`，现在被 `bindLiveSim` 接管

### 坑

- 弹幕预览**不能用设计稿的 `?demo=1`**：那是写死的样例，看不到模拟弹幕。
  `fixFrames` 里对 `name === 'chat'` 且有插件离线的情况强制 `/web/chat.html`（读 `/state`）。
- `dotnet publish` 会静默失败：残留启动器进程锁着 `dist\ChunithmLauncher.dll`，
  日志里是 `MSB3027` 但 `grep ' error '` 匹配不到（中文输出）。
  发布前先 `taskkill /F /IM ChunithmBililiveKit.Launcher.exe`，发完看一眼 dll 时间戳。
---

## 十五、直播页对齐 + 弹幕卡重设计（2026-12-05）

### 预览框高低对齐

两张预览卡并排，之前弹幕框是死高 150px、点歌框跟着内容走，两边永远不齐。现在：

- `fitQueueEmbed()` 量出点歌预览的实际高度，直接写进 `#pvwChat.style.height`
- 弹幕页自己按**容器实高**等比缩放（设计稿里 `fit()` 原来写死 `H=720` 再裁掉，现在 `H = 容器高 / k`）
- `chat.html` 的 `html,body{height:100%}`、`#card{height:100%;display:flex;flex-direction:column}`、`#list{flex:1}`，
  卡片铺满整框，不会在下面露出棋盘格

### 去掉预览上的小标签

`updateChatHint()` 原来在 `#pvwChat` 里塞一个 `.chat-chip`（"demo 预览 · 未接插件"），遮弹幕又和下面的说明重复。
现在只更新正文 hint（`#chatHint`），不往预览上盖东西。

### 弹幕卡重设计（`web/chat.html`）

跟 SCORE / JUDGE / QUEUE 同一套卡片语言：

- 底：暖白渐变（`#fffdfb → #fff7f4`）+ 3px 白边 + 16px 圆角 + `0 12px 32px rgba(60,40,20,.22)` 外影
- 头：和 QUEUE 同款的**深灰斜切标题带**（`clip-path` 切右下角），左边 ✎ + `CHAT`，右边条数
- 行：平台徽章 B（粉 `#ffe3ee/#c2185b`）/ T（紫 `#efe4ff/#6f3ecb`）、昵称 MATE 青 `#2f9b8b` 加粗、正文 `#23222a`
- 保留 `.citem` 的 `rowIn` 入场动画（check-anim 在断言它）

### 两个发布期坑（这次被抓到）

1. **`dotnet publish` 不复制前端资源**：csproj 的 `Content` 只有 `CopyToOutputDirectory="PreserveNewest"`，
   publish 走的是增量复制，`dist\ui-shell\app.js` / `dist\web\chat.html` 会一直停在旧版本，
   中间几轮截图看的都是旧资源。改成 `CopyToOutputDirectory="Always" CopyToPublishDirectory="Always"`。
2. `Server.cs` 里 `new JsonArray(hints.ToArray())` 编译不过（`string[]` 不能隐式转 `JsonNode[]`），
   顺手改成逐项 `Add`。之前有几次 publish"成功"其实是编译失败被 `grep` 过滤掉了，发布后要看一眼 dll 时间戳。
---

## 十六、直播页第二轮修正 + 待办（2026-12-05）

### 已修

| 问题 | 原因 | 修法 |
| --- | --- | --- |
| 发送框点了没反应（模拟/真发都一样） | 设计稿在 DOMContentLoaded 里给 `#sendGo` 挂了只弹 toast 的原型处理，我后来写的 `go.onclick` 被它覆盖 | 改成**捕获阶段**监听 + `stopImmediatePropagation`；Enter 同理 |
| 弹幕卡"像被砍了一边" | `body` 固定 `452px` + `zoom:1.261`，和 iframe 的 480 视口对不上，右边被裁 | `body/html` 改 `width:100%;height:100%`、去掉 zoom；卡片宽高吃满，实测 `card 480 = clientWidth 480` |
| 重载按钮挤 | 塞在地址行/标题行 | 并入预览功能按钮行（适应 / 1:1 / 100% / 拖动 / **刷新**），样式自动一致；标题里的 "OBS 同源"、"可拖拽排序" 删掉 |
| 弹幕卡和 QUEUE 撞衫 | 直接抄了 QUEUE 的配色 | 换成 MATE 里偏冷的那套：宝石蓝标题带 `#2f3a5c→#4a6ea8`、字号 27px（QUEUE 是 32）、圆角 14px（QUEUE 16）、冷白底、昵称蓝 `#3f79c4` |

`刷新` 按钮由 `addPreviewRefresh()` 在每次轮询后补进 `.pvbar`（pvbar 在卡片标题行里，不在预览框内部，查找要 `box.closest('.card')`）。

### 待办（用户明确要求记住，不要漏）

1. **点「+N」的行为**：`.qmore` 目前没有 click 处理。要做成：点开显示完整队列（叠层里 `#qselect/#qchoices` 那套现成的列表样式），再点收起。
2. **下面控制盘驱动预览内容**：现在三个开关还是 ini 开关。要像计分板页那样，按 `?nobest / nojacket / noscore / nojudge / nodiffbar / nosong` 这组参数控制**预览里显示哪些信息**（还有 `ui.preview_unload` 那种）。控制盘 = 预览内容开关，不是 ini 开关。
### 这两件已经补上（2026-12-05）

**1. 点「+N」**

`#queuePanel` 里加了一个 `#qall` 面板（复用轻卡片的样式：序号/曲绘/曲名/难度/点歌人）。点 `+N` 展开整条队列并滚动，再点收起；展开时 `#qnormal` 淡出并让出点击。

实测：`#qall.on = true`、6 行；再点一次关掉。

**2. 控制盘 = 预览内容开关**

不再动 ini，改成往**预览地址**拼参数（和计分板页一个思路）：

| 控制行 | 参数 | 作用 |
| --- | --- | --- |
| 弹幕控制 · 平台角标 | `noplat=1` | 预览里隐藏 B/T 徽章 |
| 弹幕控制 · 昵称 | `nouser=1` | 隐藏弹幕用户名 |
| 点歌控制 · 曲绘 | `noqart=1` | 隐藏点歌卡封面 |
| 点歌控制 · 难度标签 | `noqdiff=1` | 隐藏 MASTER/ULTIMA 那行 |

开关状态存 `localStorage`（`csk.flag.<参数>`），`applyPreviewFlags()` 重设两个 iframe 的地址。

实测：关掉「曲绘」后 `qsrc` 变成 `/web/index.html?only=queue&noqart=1`，iframe 里 `html.noqart` 生效。
