> **已归档（2026-12-04）**：本文写于 2026-12-03。此后直播页、皮肤页、计分板页、插件设置页全部重做过，
> 页面清单与问题列表都已过期。**现状请看 [handoff.md](handoff.md)**；
> 本文只保留两样仍然有效的东西：设计原型的调试参数、计分板分组的信息链思路。

# 启动器交接（2026-12-03 · 已归档）
范围：`chunithm-streamkit/design/`（启动器原型） + 插件侧为配合界面所做的改动。
下一段工作：**直播界面**。

---

## 一、怎么跑

```bat
chunithm-streamkit\design\preview.cmd        :: 默认 8899，自动开浏览器
preview.cmd 8900                              :: 换端口
```

- 端口被占用时不会报错退出，会直接打开已运行的那个
- 服务在 `design/serve.py`（Python，带 `/api/*` 假后端）
- **不要同时开两个**：早期版本会重复绑定同一端口，请求随机落到旧进程上，表现为“页面打不开/接口 404”

调试参数：

| URL | 作用 |
|---|---|
| `?on` | 插件总开关置为“已启用” |
| `?on&dm` | 额外把弹幕/点歌打开 |
| `#2` `#3` `#4` `#5` | 直接进 计分板 / 直播 / 小人 / 档案 |
| `?pop` | 首页手机授权弹窗常驻（截图用） |
| `?pin` `?panel` | segatools / 补丁面板常开（截图用） |
| `?scroll=N` | 内容区滚到 N px（截图用） |
| `F2` | 调试工具条（圆角/主色/行距/字号、网格、描边、悬停标签） |

---

## 二、文件职责

| 文件 | 内容 |
|---|---|
| `design/launcher.html` | 全部页面结构 + 所有交互 JS（单个大 `<script>`，见下方“坑”） |
| `design/flat.css` | 基础：调色板、卡片、按钮、开关 `.sw`、表格、输入框 |
| `design/home.css` | 页面级布局（约 700 行，后加的都堆在末尾） |
| `design/dev.js` `dev.css` | F2 调试工具条 |
| `design/serve.py` | 预览服务 + 假后端：`/api/segatools`、`/api/display`、`/api/patch`、`/api/session` |
| `design/preview.cmd` | 启动脚本（纯 ASCII + CRLF，别用非 ASCII，否则 cmd 乱码） |

插件真实实现在 `src/`，`build_zig.cmd` 编译，`deploy.cmd` 部署到 `X:\Game\Chunithm\SDHD - MATE\bin`。

---

## 三、已完成（这一轮）

### 1. 页面结构

| 页 | 内容 |
|---|---|
| 仪表盘 | 状态卡、插件总开关、四个功能卡（计分板/弹幕/点歌/小人）、上次运行、实时内存 |
| 游戏设置 | 游戏目录、Segatools 设置、显示模式、游戏本体补丁、启动前体检、插件文件 |
| 计分板 | 手机与网络 → 左：叠层预览（可拖宽）／右：计分板控制（分组卡片） |
| 直播 | B站账号、弹幕与点歌、直播参数、弹幕栏预览 ← **待改造** |
| 小人 | 皮肤九宫格、播放方式、循环与对齐 |
| 档案 | 配置档案、OBS 源清单、ini 备份、日志条 |

左栏顺序：仪表盘 / 计分板 / 直播 / 小人 / 档案 / **游戏设置（固定最底）**。

### 2. 手机授权（插件侧已实现）

- 扫码配对：`GET /pair?k=<token>` → 写 Cookie `csk_dev` → 跳首页
- **最多 2 台**，第 3 台顶掉最早那台
- 未配对访问叠层/`/state`/队列 → 401（页面给提示页，接口给 JSON）
- `/session` 返回 `{token, paired, max}`；`/session/rotate` 换码
- token 只在内存 → 游戏退出即全部失效
- 门禁依赖：`计分板` 功能开（`features.scoreboard`）

### 3. 计分板控制分组（按信息链）

```
歌曲信息
  显示歌曲信息             ← 整块总开关（关掉连占位一起消失）
    曲目 ID  hook
      显示曲绘
      显示最佳成绩
      显示难度
        当前难度  hook
流程判断
  流程  扫描
SCORE 卡
  显示 SCORE 卡
    分数  hook
      显示计分方式（累计/极限）
    显示评级
    显示达成徽章
    连击  hook
JUDGE 卡
  显示 JUDGE 卡
    判定数  读取
    快慢  hook
点歌板
  显示点歌卡
```

- 每行带标签：`hook` / `读取` / `扫描` / `兜底`，以及 `内存 无/极小/小/中/大`
- 分组用浅灰底卡片 + 黄色竖条标题
- 从属关系用缩进 + 左侧竖线表达

### 4. 叠层（`web/index.html`）新增的参数

| 参数 | 作用 |
|---|---|
| `?skin=classic` | 原版字体（默认 `game`） |
| `?scoremode=minus` | 极限分显示 |
| `?noqueue=1` | 点歌板整块不显示 |
| `?nofast=1` | 快慢柱子+数字不显示 |
| `?nocombo=1` | COMBO 不显示 |
| `?norank=1` | 评级（S/SS/SSS）不显示 |
| `?nobadge=1` | 达成徽章（AJ/FC）不显示 |
| `?nobest=1` | BEST 徽章不显示 |
| `?nojacket=1` | 曲绘不显示 |
| `?nodiffbar=1` | 难度色块不显示 |
| `?nosong=1` | 整块歌曲区不显示（不留占位） |
| `?blank=score,music,diff,judge,flow` | 模拟“采集被关掉”的空数据（仅 demo） |
| `?lite=1` | 停动画 + demo 节奏放慢（预览专用） |

### 5. 插件侧其他改动

- `[feature] scoreboard / danmaku / songrequest / mascot / fastlate` 总闸
- `POST /danmaku/{enable,disable,toggle}`：真正建连/断连
- `POST /feature/<name>/{enable,disable,toggle}`
- `/state` 增 `features{scoreboard,danmaku,songrequest,mascot,fastlate,combo}`
- 局域网门禁扩展：`/danmaku/*`、`/feature/*` 也限本机

### 6. 淘汰

- `web/panel.html`（旧网页控制台）已删除
- 难度全内存扫描（`difficulty.scan`）代码已删，存档在
  `X:\AI\DSH\chunithm tools\_archive\retired-difficulty-scan-20261203\`

---

## 四、下一段：直播界面（待做）

当前直播页：

```
B站账号（二维码/登录态）  |  弹幕与点歌（总闸 + 接收弹幕 / 允许网页发弹幕 / 点歌队列）
直播参数（房间号/点歌容量/房主UID） | 弹幕栏预览（chat.html + 地址）
```

已知要处理的问题：

1. **卡片高度不齐**：左右两列高度差明显，底部没对齐（计分板页已用 `align-items:stretch` 解决，直播页还没做）
2. **弹幕栏预览太窄**：480×720 的图缩在 150px 宽里，看不清内容
3. **登录区信息密度低**：二维码占一大块，登录后那块空白浪费
4. **「允许网页发弹幕」仍是重启生效**：服务端还没做运行期接口（`/danmaku/send`）——要做的话后端十几行
5. 弹幕栏的「显示条数」是假标签，实际由 `chat.html` 决定
6. 直播参数（房间号等）改动后**需要重启游戏**，界面没标

---

## 五、坑（重要）

1. **`launcher.html` 的 JS 全写在一个 `<script>` 里**——任何一处抛异常，后面所有初始化都不执行。典型表现：二维码不显示、预览黑屏。排查方式：临时加
   `window.onerror=function(m,s,l){document.querySelector('h1').textContent='ERR '+l+': '+m;}`
   然后截图看标题。
2. **锁定时要存快照**：`lockGroup()` 会把子项状态存进 `dataset.prev`，解锁时按快照恢复。早期直接清零导致“解开也回不来”。
3. **`data-sw` 属性别忘了**：开关必须有 `data-sw` 才会被通用绑定接管切换，否则点了没有任何反应（这个错误犯过两次）。
4. **同一个元素别绑两处 toggle**：`masterSw` 曾经被绑两次，点一下开关等于点了两下 = 没反应。
5. **demo 的 `blank=` 只清显示所需字段**：清 `diff` 时别把 `consts` 一起清空，否则难度色块会消失（曲库数据和 hook 数据是两路）。
6. **预览 iframe 很吃 CPU**：已加 `lite=1` + 离开页面卸载 iframe。改预览相关代码时别把这两层去掉。
7. **`preview.cmd` 只能是 ASCII + CRLF**，写中文注释会乱码。
