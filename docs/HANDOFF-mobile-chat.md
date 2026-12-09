# 手机页 / CHAT 卡 交接（2026-12-08）

> 这轮改了「手机扫码页」和「主叠层里的 CHAT 卡」。**没有提交 git**，全部改动在工作区。
> 结论先行：现在的方案是 **B（四张独立白卡）**；A（四张卡合并成一张白卡）试过，空闲态会塌，原因见「未完成」。

## 1. 现在的结构

```
手机 → /pair → /web/mobile.html
                └─ <iframe src="/web/index.html?mobile=1">   ← 就是主叠层本体
                └─ 固定发送条（B/T + 输入 + 发送）
```

- 手机页 **不重画卡片**，直接内嵌 `index.html`，所以曲绘、SCORE、QUEUE 的观感和 OBS 一致
- 手机屏幕比设计宽度窄时**整页等比缩放**（`index.html` 末尾的 fit：`BASE=586`，
  `body.style.width=586px; body.style.zoom=innerWidth/586`）。所以手机是"主叠层的等比缩小版"，
  **任何手机专属的字号 / 曲绘尺寸 / 卡片尺寸覆盖都是多余的**，加了就会变成"另一版设计"。
- `?mobile=1` 才生效的规则（`html.mobile`）现在只做三件事：
  1. `body{padding:46px 10px 10px}`（顶部留给骑在卡上的 MATE 标志）
  2. `#stack/#queuePanel{width:100%}`
  3. `#chatPanel{display:block}`（CHAT 卡只在手机视图出现）
- OBS 地址**不带** `?mobile=1` → `#chatPanel` 保持 `display:none`，输出不变

## 2. CHAT 卡

`index.html` 里新增（`#stack` 内、`#queuePanel` 之后）：

```html
<div id="chatPanel" class="sidecard"><div id="chatList"></div></div>
```

CSS 完全照 QUEUE：

| 项 | 值 |
|---|---|
| 卡本体 | `border:3px solid #fff; border-radius:16px; padding:58px 16px 16px; margin-top:16px` |
| 阴影 | `0 3px 10px rgba(150,120,100,.10)` |
| 彩带 | `::before` 232×47，斜纹 + `linear-gradient(95deg,#123a6b,#3f8ae0)`，`clip-path` 斜切 |
| 标题 | `::after` `CHAT`，`left:20px`、`32px/44px`、900、白字 + 阴影 |
| 列表 | `.chatRow`（平台角标 `.cp` + 用户名 `.cu` + 正文 `.ct`，与 `chat.html` 的 `.citem` 同一套字）、空态 `.chatEmpty` 居中 |

彩带尺寸已改成共用变量（`html.skin-game body`）：

```css
--band-w:232px; --band-h:47px; --band-title:32px; --band-line:44px;
```

SCORE 原本是 250px，统一到 232px（这是之前“看着不一致”的根因）。

### 2.0 队列卡「正在打」高亮 + 打完自动消（2026-12-08 补）

前端 `index.html` 的 `syncQueuePlaying(s)`（`applyState` 开头调用，也挂在
`window.__syncQueuePlaying` 便于自检）：

- **匹配键 = 曲目 id + 难度**。同一首歌的不同难度是两条独立点歌，只有完全一致的才亮 / 才删，
  另外一条不动（题目里的要求）。
- **开打**：`flow.index === 11`（或插件 `game.in_game`）且 `music_id > 0` 时，
  给那条打 `it.playing = true` → `renderCard` 加 `.qslot.playing` →
  PLAYING 角标（`.pbadge`）＋ 呼吸描边（`.qslot.playing::after` + `playPulse`）。
  > 之前没反应是因为后端 `ReqItem.Playing` 从来没人赋值，永远 false。
- **打完**：进入结算（12/13）或回到选曲（`in_game=false`）时，key 从"有"变"空"，
  按**开打时记下的那条 id** 发 `POST /queue/remove?id=`，同曲不同难度不会误删。

实测（假 /state 注入，屏蔽真实 SSE）：队列里放 928/3、928/2、777/3 三条，
播放 928/3 时只有第一条 `diff playing d3` 且角标 `display:block`，另两条无变化、无删除请求；
切回选曲后正好发一次 `/queue/remove?id=1`。

**已后端化（2026-12-09）**：同一套 key 逻辑搬进了启动器——
`launcher/SongReq.cs` 的 `MarkPlaying(songId, diff)` / `RemovePlayed(songId, diff)`，
由 `Server.BuildStateJson()` 开头的 `TrackPlayedSong()` 调（解析 `_asiGame` 的
`in_game` / `music_id` / `difficulty`，800ms 的 `RefreshAsi` 缓存顺手复用）。
所以现在**不开任何页面也会**打标 + 打完自动删队列；前端那套保留作兜底（两边都按
「曲目+难度」匹配、按 id 删，重复调用是幂等的，不会删错）。

发布会锁 `launcher\dist\ChunithmStreamkit.Launcher.exe`（正在跑），所以流程是：
先 publish 到 `launcher\dist.new` → 停进程 → `robocopy dist.new dist /E` → 用原参数重启。
本次已这么做过一次（旧 exe/dll 留了 `*.bak`），`python launcher/check-launcher.py` 94 项全过。

### 2.1 弹幕行：手机卡照 OBS「弹幕栏」（`web/chat.html`）还原

方向是**手机 → 弹幕栏**，不是反过来：`chat.html` 是 OBS 单独的浏览器源，**这次一个字没动**
（彩带 196×45、标题 27px、圆角 14 全部保持原样）。动的是手机卡里那几行弹幕，现在跟
`chat.html` 的 `.citem` 长一样：

| 元素 | 值（与 `chat.html` 一致） |
|---|---|
| 平台角标 `.cp` | 9px / 900；`B` #c2185b on #ffe8f0、`T` #5b46c8 on #ece6ff；`plat=sys` 不显示 |
| 用户名 `.cu` | 14.5px / 800 / `#3f79c4`，max-width 110，单行省略 |
| 正文 `.ct` | 15px / 700 / `#232830` |
| 系统行 `.chatRow.sys` | 用户名 #8b8b95、正文 #6d7685 / 600 |
| 分隔线 | `border-top:1px solid rgba(40,52,70,.10)`，首行没有 |

数据来自 `/state` 的 `chat.items`（`plat` / `user` / `text`），最多 5 条（后端本来就只留 5 条）。
卡片的位置/宽度不受影响：仍与 `#queuePanel` 同一父级，实测 left / right / width 差值都是 0。
截图：`docs/phone-chat-rows.png`。

## 2.4 OBS 源：不开游戏也要能上墙（2026-12-09）

`8770` 是**游戏内插件**的端口，游戏没开就没有它 —— OBS 里源填 `http://127.0.0.1:8770/…` 会白屏。
启动器自己也能出同样的页面（`<data>\web` 静态根）：

```
主叠层  http://127.0.0.1:<启动器端口>/web/index.html   (1920×1080)
弹幕栏  http://127.0.0.1:<启动器端口>/web/chat.html    (452×210)
```

启动器当前跑在 `--port=9037`，所以是 `…:9037/web/index.html`；`/state`、`/jacket/*`、`/queue/*`
都在同一端口，离线时队列/首页照常，只有判定和成绩是待机值。

界面上的「OBS 浏览器源」现在会自动切：`/api/status.plugin_up` 为真显示 `8770`，
为假显示 `<启动器端口>/web/…`（`obsUrl()`，每 4 秒刷一次），不用自己猜端口。

## 2.45 OBS 里"怎么这么小 / 卡卡的"（2026-12-09）

- **主叠层源是「窄高」的，别用 1920×1080**：页面按 `BASE=586` 排版（`body{width:586px}`，
  两侧各 10px → 卡片 570），只在 `innerWidth < 586` 时整体缩小；**宽了保持 1:1，不按画布放大**
  （按宽度放大会把卡拉成 1920 宽、高度溢出被裁 —— 试过，错的方向）。
  源固定 **586 × 1090**：宽=卡片宽，高=对局满态；卡片贴顶，开歌时判定卡往下铺开，上面不动。
  实测 `#stack` bottom（586 宽、1:1）：
  ```
  待机                603
  对局满态            1073.8   ← BEST 徽章行 + 难度块 + SCORE 带 + 判定卡(278) + 队列(258)
  启动器里 890 那版    错：脚本强制展开时没把对局布局拉全，少算了 BEST/难度/SCORE 行
  ```
  所以给 **1090**（1074 + 底部 10 + 一点余量）；下面多出来的是透明区，留多了也不影响。
  启动器「页面信息」里的 OBS 尺寸也改成 586 × 1090 了。
- **弹幕栏尺寸**：`chat.html` 是 `width/height:100%` 自适应的，OBS 浏览器源的「宽度/高度」
  必须按 **452×210** 设，再在场景里用变换缩放；设成 1127×683 之类的大画布，字会按大画布排，
  和启动器预览（452×210）完全对不上。
- **卡顿**：`#stack` / `.qslot` 的 `backdrop-filter: blur(6~7px)` + 一堆常驻循环动画
  （logo 呼吸、星光闪烁、光带扫过、卡片 cardRise）在 OBS 的 CEF 里非常贵。
  现在 UA 带 `OBS` 时给 `<html>` 加 `.obs`：模糊全关、这些装饰动画 `animation:none`，
  一次性过渡（位移/淡入）保留。实测 `backdrop-filter: none`、`.qslot animation-name: none`。

## 2.5 手机入口：连接数 / 局域网开关（2026-12-09）

两个老问题，根子都在"显示的和实际跑的不是一回事"：

1. **"0 台已连接"**：卡片原来拿 `paired` 当连接数，而 `paired` 是**插件** `/session` 里
   "授权了几个设备"，插件离线时写死 0。现在 `MobileHost` 自己数：每个请求记下非 loopback 的
   远端 IP，`Clients` = 最近 25 秒内出现过的设备数（手机开着手机页就会一直轮询 `/state`），
   `/api/session` 多返回一个 `connected` 字段，UI 的「N 台已连接」和圆点都改读它。
   `paired` 仍保留给「已授权」文案用。
2. **开关关了还能连**：开关写的是 `server.host`（`0.0.0.0` / `127.0.0.1`），但
   `MobileHost.Start()` 以前无脑绑 `IPAddress.Any`、也没人读这个键 —— 所以关掉只是改了 ini。
   现在 `Server.ApplyMobileHost()` 读 `server.host`：只有 `0.0.0.0`/`::` 才 `Start(true)`，
   否则直接 `Stop()`（不监听 8771..，手机 TCP 都连不上）。
   而且 `/api/plugin/config` 保存时**立即**调用一次，所以开关是即时生效，
   `restart_needed` 里也把 `server.host` 排除了；界面上的「重启生效」改成「立即生效」。

实测（9048 端口那台启动器）：

```
host=127.0.0.1  → /api/session mobile_host:false, connected:0, 8771 refused
切到 0.0.0.0     → 立刻 mobile_host:true, port 8771
从 192.168.31.206:8771 拉一次网页 → connected:1
切回 127.0.0.1   → 立刻 mobile_host:false, port 8771 refused（不用重启启动器）
```

## 3. 对齐的实测值（390 宽，iframe 内坐标）

```
#queuePanel  left=18.28  right=371.72  width=353.44
#chatPanel   left=18.28  right=371.72  width=353.44
GAP queue.bottom → chat.top = 10（布局 px；页面 zoom 后渲染 6.64）
```

实现方式（已改，不再是补偿）：`#chatPanel` 在 JS 里并入 `#panel`，与 `#queuePanel` 同一父级、
同一内容盒；`html.mobile #chatPanel{width:auto; margin:10px 0 0}` 让它自动占满。
**没有** `calc(100% - 16px)`，也**没有** `margin-left` 手调——父级 padding 怎么改，两张卡一起走。
实测 360 / 390 / 420 三档：`#chatPanel` 与 `#queuePanel` 的 left / right / width 差值全是 0。

截图：`docs/phone-chat-aligned.png`（空态）、`docs/phone-chat-content.png`（带 4 条弹幕）。

## 4. 发送条

- 位置：`mobile.html` 里 `position:fixed`，**不在画布里**
- 平台选择存 `localStorage['csk.mplat']`
- 发送走 `POST /chat/send?msg=…&plat=bili|twitch`（后端本来就支持 `plat`）

## 5. 文件与部署

改过的文件：

```
web/index.html          # 新增 #chatPanel + 彩带变量 + html.mobile 规则
web/mobile.html         # 手机壳：iframe + 固定发送条 + 高度自适应
```

必须同步**五处**（只有 data\web 会被启动器直接发出去，但安装/更新会从插件包覆盖回来）：

```
web\                                  ← 源文件
launcher\dist\data\web\              ← 启动器实际在发的静态根
launcher\dist\plugin\web\            ← 安装/更新时用来覆盖 data\web 的"发布包副本"
launcher\dist\web\                   ← 同上（PickDir 的另一个候选）
launcher\bin\Release\...\web\       ← build-launcher 产物
```

> **不要**再往 `<游戏>\bin\chunithm_streamkit\web\` 写：插件 ini 里 `data_dir` 指向
> `launcher\dist\data`，它的 web/cache/music_db 全从那儿读，游戏目录那份纯属历史副本
> （2026-12-09 已删，34MB → 游戏目录里我们只剩 0.08MB：asi + ini(+bak) + profiles + hook log）。

**坑（2026-12-08 又踩一次）**：只改 `web\` + `data\web`，然后在启动器里点一次"安装/更新"
（`PluginInstall.PluginInstall` 里 `web` 是 `Always = true`，源是 `plugin\web` / `web`），
`data\web` 会被**旧版**覆盖回去 —— 表现就是"改了没生效 / 又回到最开始的样子"。
所以 `plugin\web` 和 `dist\web` 必须一起换。

历史遗留的三处同步（只有 `data\web` 还有意义）：

```
web/
launcher\dist\data\web/
<游戏>\bin\chunithm_streamkit\web/
```

启动器发布：`cmd /c build-launcher.cmd`（或 `dotnet publish … -o launcher\dist`）。
**发布前先退出启动器**，否则 exe 被占用只更新 ui-shell。

## 6. 怎么验证

```powershell
# 1) 手机页 200 + 内嵌叠层
Invoke-WebRequest http://127.0.0.1:8771/web/mobile.html -UseBasicParsing
# 2) OBS 叠层不带 CHAT（不带参数时 #chatPanel 应 display:none）
Invoke-WebRequest 'http://127.0.0.1:8771/web/index.html' -UseBasicParsing
```

截图（无头 Chrome，走 design_capture 或 launcher `--shot`）：

```
目标 http://127.0.0.1:8771/web/mobile.html  视口 390x1000
```

## 7. 未完成 / 已知坑

1. **A 方案（四张卡合并成一张白卡）没做成**
   JUDGE 在 `.playonly` 里，空闲态 `max-height:0`；判定面板 `jinner/jchart` 是绝对定位，依赖
   `.judges{height:262px; padding:54px 16px 202px}`。
   直接去掉白卡边框会塌：SCORE 带压到曲目行、JUDGE 消失、QUEUE 带上移。
   要做 A 必须先把 `.playonly` 和 JUDGE 内部改成流式布局（会改 OBS 的垂直节奏）。

2. ~~CHAT 宽度是 calc 补偿~~ **已修**
   `#chatPanel` 已并入 `#panel`（JS 那行在 `queuePanel` 并入之后），宽度交给父级内容盒，
   `calc()` / `margin-left` 全部删掉。以后要动 SCORE/JUDGE/QUEUE 的列宽，只改 `#panel` 的 padding 即可，
   四张卡不会再各自跑偏。

3. ~~queue 的窄宽布局是覆盖实现~~ **已删（2026-12-08）**
   原来 `html.mobile #qnormal{display:flex;flex-wrap:wrap}` + `.qslot{position:relative;width:84px}`
   把 `layoutQueue()` 算好的绝对定位全部压掉（样式表 `!important` 比内联样式优先级高），
   于是手机上的曲绘小卡变成 84px 换行、点开只有半套动画——这正是"手机 QUEUE 和主叠层不一样"的根因。
   现在这些覆盖全删了，队列在手机上走的还是同一套 `layoutQueue()`：
   4 个槽位等宽绝对定位（手机上 116 布局 px，渲染 77.2），点击展开到 `W*0.68`、
   600ms 后其余卡 `fan` 扇形展开（`rotate(-4deg)`），和 OBS 完全一致。
   截图：`docs/phone-queue-expand.png`（展开态）、`docs/phone-mobile-parity.png`（常态）。

4. **OBS 输出只应改在彩带变量**
   SCORE 彩带 250→232 是唯一外观变化；其余（CHAT 卡）在 OBS 下不显示。

5. **工作区未提交**：`src/`、`launcher/`、`design/`、`web/` 都有未提交改动，
   其中 C++ 那批已能编译、自检通过（`cmd /c build_zig.cmd`、`cmd /c tests\run_tests.cmd`）。

## 8. 这轮踩过的坑（别再踩）

- **右下角流程胶囊的秒数是 17 亿**：`flow.since` 来自插件 `GetTickCount()`（开机毫秒），
  而前端 `nowTs` 是 `Date.now()`（纪元毫秒），两者基准不同，直接相减再 /1000 就是 1.79e9 秒。
  现在改成"本地第一次看到这个 since 的时刻"起算（`f.since` 变了就重新计时），>6 小时的值不显示。
  隐藏/显示走启动器面板：**计分板控制 → 流程判断 → 「流程胶囊」**，写 `web/ui-flags.json` 的
  `flow`（`UiFlagKeys` 白名单里要有它），叠层 5 秒内跟上；`?flow=0` 只留作兜底，OBS 源地址保持干净。

- `#chatPanel` 用 iframe 嵌 `chat.html`：样式/尺寸对不上，且 iframe 里的卡不受叠层布局约束
- 运行时 fetch chat.html 再注入 DOM：改 id 会让它的 CSS 全部失配（`#card` 选择器）
- 手机页 `transform:scale(570→390)`：1px 误差被放大，卡片永远差几像素
- `html.mobile body{padding:10px}` 会把 `padding-top:46px` 覆盖掉 → MATE 标志被切
- 启动器开着时 `dotnet publish` 覆盖不了 exe，只更新 `ui-shell`
- **队列排序改成自定义指针拖拽**（2026-12-08 第三版，原生 HTML5 拖拽彻底不用了）
  踩过的三个坑：① `draggable=true` 时长按拖出的是曲绘幽灵；② 用 `(pointer: coarse)` 关 `draggable`
  会连鼠标一起废掉（触屏笔记本 / 远程桌面 / DevTools 触屏模拟都命中）；③ 清理挂在 `pointerup` 上
  会在拖拽中途清掉 `dragState`，drop 白拖。所以：
  - `card.draggable = false`，不用原生拖拽；
  - `pointerdown` 记起点 → `pointermove` 横向位移 > 8px 才进拖拽态（竖滑照常滚页面）→
    `pointerup` 用 `elementFromPoint` 找落点，再 `POST /queue/move?id=&to=`；
  - 拿起后卡片**跟手走**（像手机上长按 App 图标）：内联
    `transform: translate3d((dx+shift)/zoom, dy/zoom, 0) scale(1.06) rotate(±1.5deg)` + 加重阴影；
  - 让位**不改 DOM**：其余卡按目标下标打 `translateX(±间距)` 预览（间距取相邻卡
    `offsetLeft` 差，是布局 px，别再除 zoom）；松手才真正换 DOM 顺序 + `layoutQueue()`；
    > 踩坑：第一版是拖拽中直接 `appendChild` 换位。DOM 一移动，`.qslot` 的 `cardRise`
    > 进场动画就重启，而 CSS 动画的优先级**高于内联 transform** —— 手里的卡会"啪"地弹回槽位，
    > 看着只剩"卡槽在切换"。改成 transform 预览后动画不再重启；
  - 松手：**FLIP 收势**——先记下卡片此刻的视觉 rect，换 DOM + `layoutQueue()` 之后用
    `translate3d(rect0-rect1) scale(1.06)` 补回差量，下一帧过渡到 0（`.22s`），所以是
    "从手里滑进槽位"而不是弹回；换位时把这几张卡的 `left/transform` 过渡临时设成 `none`，
    否则 left 的 .6s 过渡会和 FLIP 叠成两段位移；
  - **换 DOM 会重启 `.qslot` 的 cardRise（进场动画）**，而 CSS 动画优先级高于内联 transform：
    松手瞬间整排卡会闪一下、手里的卡被弹回槽位。落位时对参与的卡片设 `style.animation='none'`
    （新卡仍会播），新点歌的闪光改用 `.qslot.qflash{animation:...!important}` 单独保住；
  - 最后 `POST /queue/move?id=&to=`；`.qslot{touch-action:pan-y}` 让横向手势交给 JS；
  - 松手后 `dragGuardUntil = now + 350`，避免同一下"鼠标抬起→click"顺手把详情点开。
  - **拿起有两种触发**：触屏/笔 `pointerdown` 停 320ms 自动"拿起"（`.qslot.dragging`：
    `scale(1.06)` + 黄环 + 投影），鼠标则是横向一拖 8px 拿起。触屏轻点（<320ms 松手）
    照旧是打开详情，不会误触拖拽。
  实测（8899 真页）：长按 420ms → `.dragging`，transform `matrix(1.0594,0.0276,-0.0276,…)`（放大 + 1.5° 倾斜）；
  真实鼠标事件：卡在 `translate3d(90px…, scale 1.06, rotate -1.5°)` 跟手，相邻卡
  `translateX(-118px)`（正好一格）让位，面板左边界不外溢；松手 90ms 时 scale 已衰减到 0.98（收势动画），
  400ms 后 `.dragging` 清掉、四张卡 transform 全部回到单位矩阵，并发出 `/queue/move?id=1&to=1`；
  触摸长按 320ms 同样生效；轻点仍能打开详情；鼠标按住不动不拿起、横移 8px 才拿起。
- **详情不再"鼠标移出就收起"**：原来 `#queuePanel` 的 `mouseleave` 和 `window.blur` 都会 600ms 后
  `closeQueueHover()`，手机上滑一下详情就没了。现在这两个监听都删了，详情只在
  「再点同一张卡」「点开另一张卡」时切换（12s 无操作的空闲兜底还在）。
- **收回时文字要跟动画一起回来**：`.stacked`（`.qinfo` opacity:0）以前要等 900ms 那次 `layoutQueue()`
  才去掉，而卡片 0.6s 就已经归位，中间一大段"有卡没字"。现在收回分支里对非展开卡**立刻**去掉 `stacked`
  （几何仍按 fan 延迟走）：实测关闭后 150ms 文字 0.85、300ms 回到 1。
- **标题跑马灯的位移是按当时宽度算的**：`setQueueTitle()` 里 `--qshift = -(scrollWidth - clientWidth + 6)`。
  卡片从展开（宽 210 ）收回格子（宽 89）时不会重算，旧的位移会把字号推到框外——看上去就是"这张卡的
  歌名没了"。现在 `layoutQueue()` 末尾调 `refreshQueueTitles()`：宽度变化超过 2px 就按新宽度重算一次。
- 曲绘 `img`：`draggable=false` + `pointer-events:none` + `-webkit-user-drag:none` +
  `-webkit-touch-callout:none`，长按不会选中/拖出图片；卡片本身也 `user-select:none`。

## 2.46 流畅优先（原“省电模式”）（2026-12-09）

页面里**没有任何人为限帧 / JS 节流**；只有两处主动降级：`.obs`（UA 带 OBS 自动：关模糊 + 装饰动画）
和 `?lite=1`（未启用）。OBS 里还卡就用启动器开关：

**计分板控制 → 性能 → 流畅优先（原“省电模式”）**（默认关）→ 写 `ui-flags.json` 的 `perf` → 叠层加 `html.perf`：
`animation`/`transition` 全关，`box-shadow` / `backdrop-filter` 全关（复用 `.lite` 那套规则）。
实测 `perf: true` 时 `#stack` 的 `box-shadow` 变 `none`；关掉后阴影回来。

OBS 侧还要检查：浏览器源属性里「自定义帧率」设 60（默认 30 是最常见的“卡”来源）、勾选硬件加速。

### 2.47 对局中自动「流畅优先」（2026-12-09）

打歌时最怕 CEF 每帧重绘去和游戏抢 GPU。叠层本来就知道 `in_game`，于是：

```js
// perf 手动开 or (perfauto 且 in_game) → html.perf
var force = flags && flags.perf === true;
var auto  = !(flags && flags.perfauto === false);   // 缺省 = 开
document.documentElement.classList.toggle('perf', force || (auto && inGame));
```

面板：**计分板控制 → 性能 → 对局中自动流畅**（默认开）。
实测（注入假 /state）：`perfauto=true` 时 in_game→`perf` on、回选曲→off；
`perfauto=false` 时 in_game 也保持 off。

### 2.48 分数刷新被压成 1.25Hz 的真凶（2026-12-09）

`/events`（SSE）本来就是 **150ms 推一帧**，但 `Server.RefreshAsi()` 里有一个 **800ms 的状态缓存**
（当年为了"别让每个叠层轮询都打一趟 8770"），结果 SSE 每 150ms 推的都是同一份旧快照 ——
分数/连击看着就是"固定 1.25 秒跳一次"。

改成 **120ms**：本机 127.0.0.1 的一次 `/state` 是微秒级，8 次/秒完全无压力。
实测：`/events` 2 秒收 **14 帧**（7Hz，ts 各不相同）；间隔 130ms 连打两次 `/state`，ts 差 147ms（不再吃旧缓存）。
