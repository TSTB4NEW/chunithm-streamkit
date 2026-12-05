# 「游戏设置」操作逻辑重构 — 交接与方案

> 状态：**方案待确认**。本文件只做问题清单与分步计划，不改界面。
> 原则：一次只动一步，每步可单独回滚；不开窗口验证前先问。

## 0. 一句话结论

设置页现在有**两套 JS 管线**同时写同一批元素、**两种交互模型**（即改即存 / 攒改动再保存）混在一页、
**四五个状态源**各自判断“好了没”，确认与错误提示各说各话。补丁式修不出稳定结果，需要按“单一状态源 + 命令层”重构。

## 1. 现状：谁在写设置页

| 管线 | 位置 | 负责 |
|---|---|---|
| A（设计稿自带） | `design/launcher.html` 内联 script | `/api/segatools`(1462)、`/api/segatools/presets`(1457)、`/api/display`(1627,1654)、`/api/patch`(1744)、`/api/session`(1914) |
| B（外壳） | `launcher/ui-shell/app.js` | `paintSettings`(2768)、`paintDoctor`(2340)、`loadPluginConfig`(783)、`refreshReady`(2844)：读 `/api/plugin/doctor`、`/api/plugin/install`、`/api/status` |

两条管线**都能写同一批 DOM**（例如 segatools 段的 pin 列表、模式下拉），谁后返回谁生效。
历史上“开关真值和 ini 对不上”修了四遍，根因就在这里。

## 2. 问题清单（按严重度）

### P0 数据源分裂
- 同一个“装好了没”，四个地方各算一次：`readyItems()`（标题栏灯）、`paintSettings`（② 卡五行）、`/api/plugin/doctor.verdict`、`/api/plugin/install` 计划。
- 例子：`music_db.tsv` 就出现过“计划说 skip、卡片说就位、实际没有文件”——因为三处判定口径不同（`action` vs `exists` vs `file exists`）。

### P0 交互模型混用
- ① 游戏目录、② 插件文件、③ 数据：**改完立刻生效**。
- Segatools：**攒 dirty，点「保存到文件」才写**。
- 补丁面板：**勾选后点「应用选中」**。
- 同一页三种心智模型，用户无法预期“我这次点击会不会落盘”。

### P0 写入没有统一的“预演 → 确认 → 提交”
- 现在：安装有 `GET /api/plugin/install`（dry-run）+ 确认卡；补丁 / segatools / 分辨率是“UI 先 confirm，再 POST 带 confirm:true”。
- 两条路径互不复用：后端的 409 说明和界面的确认文案得手动保持一致，天然会漂移。

### P1 刷新不一致
- 有的写入后 `refreshDoctor()+refreshReady()`，有的只 toast，有的要手动点「重新检查」。
- 结果：卡片停在旧值，用户以为没生效，再点一次 → 重复写入。

### P1 错误/提示有五种呈现
`window.confirm`、`alert`、`toastMessage`、卡内 `stMsg`、`dmMsg`/`bootMsg`。同一类失败在不同卡里表现不一样。

### P1 入口重复
- `/api/open` 被 4 处以不同参数调用（无参 / data_dir / logs）；用户点两处“打开”到的地方不一样。
- 「使用这个目录」和「浏览…」最终都走 `/api/gamebin`，但一个用输入框值、一个用选择器返回值，行为分叉。

### P2 测试模式靠 hidden 打补丁
- `--fresh` 下用 `hidden` 藏卡（Segatools / 显示模式）、藏行（启动分辨率），没有统一的能力声明。
- 新增卡就得再补一次 hidden，容易漏。

## 3. 目标形态

### 3.1 单一状态源
新增 `GET /api/settings`，一次返回设置页需要的全部只读状态：

```json
{
  "fresh": false,
  "capabilities": { "gameDir": true, "segatools": true, "patch": true, "boot": true },
  "paths": { "game_bin": "…", "ini": "…", "data": "…" },
  "plugin": { "asi": true, "loader": true, "verdict": "ok", "ledger": {…} },
  "files":  [ { "name": "music_db.tsv", "exists": false, "path": "…" } ],
  "segatools": { "path": "…", "sections": 14 },
  "display": { "current": {...}, "boot": { "w": 2560, "h": 1440, "hz": 120 } },
  "patch": { "exe": "…", "items": [...] }
}
```

页面只渲染这个对象；**不再有任何元素由两条管线各写一遍**（管线 A 的 `/api/segatools|display|patch` 读取调用删掉，写调用走下面）。

### 3.2 命令层：预演 + 确认 + 提交
所有会改文件的动作统一成两步：

1. `POST /api/<domain>/plan`（domain ∈ plugin / data / segatools / display / patch）
   → 返回 `{ plan_id, changes:[{path, from, to, reason}], backup, needs_confirm:true }`
2. `POST /api/<domain>/apply { plan_id, confirm:true }`
   → 服务端校验 plan_id 未过期未变，执行并返回执行结果 + 新的 `settings` 快照

好处：
- “改什么、影响、怎么还原”由后端产出，界面只负责显示（不再手工同步文案）；
- 计划可过期（默认 2 分钟），防止界面状态漂移后拿旧计划去写；
- 每个动作都能记进 `gamedir:` 日志（已有 `GameDir.Note`）。

### 3.3 交互模型二选一（**需要你拍板**）

| 方案 | 说明 | 代价 |
|---|---|---|
| **A. 即改即存** | 每次改动立刻走 plan→apply（带确认卡）。底部不设“应用”按钮 | 点击多时有确认疲劳；适合“一次配置一次”的场景 |
| **B. 攒改动再应用** | 整页维护 dirty 集合，底部固定一条“应用 N 处改动”＋改动清单 | 需要处理“切页/关窗有未保存改动”；与 ① ③ 的即时性冲突 |

建议：**A**（现在 80% 的操作已经是即时的），只把 Segatools / 补丁的“攒改动”拆成独立弹窗（弹窗内仍是“改完点保存”），页面上不再有第三种模型。

### 3.4 提示与错误统一
- 一律走“底部 toast + 卡内一行状态”两种之一：**失败进卡内**（带可点的修复入口），**成功进 toast**。
- 删掉 `alert`；`window.confirm` 只保留启动器本地动作（清凭据 / 删档案）。

### 3.5 能力声明替代 hidden
`capabilities` 里为 false 的域，页面渲染成“这一块现在不可用：原因 + 一个入口”，而不是 hide。

## 4. 分步计划（每步独立可回滚）

| 步 | 内容 | 验收 |
|---|---|---|
| **S1** | 新增 `GET /api/settings`（只读聚合），`paintSettings` 改读它；删除管线 A 的读取调用 | 页面数据与旧版逐项一致；`check-launcher` 加 6 条断言 |
| **S2** | 命令层：install / uninstall / migrate 先接 plan+apply（复用现有 dry-run） | 三处动作行为不变，确认卡内容由后端产出 |
| **S3** | segatools / display / patch 接 plan+apply；确认文案统一 | 后端产出的 changes 与界面显示一致（断言比对） |
| **S4** | 交互模型收敛（按 3.3 拍板结果）；删 `alert`；失败进卡内 | 三种模型收敛为两种（页面即时 + 弹窗保存） |
| **S5** | `capabilities` 替代 hidden；测试模式只声明能力 | `--fresh` 不再有 hidden 补丁 |

## 5. 验证方式（不弹窗优先）

- 服务端：`check-launcher.py`（headless）加 `/api/settings` 结构断言、plan/apply 的幂等与过期断言。
- 页面：需要真实 DOM 时跑 `check-ui.py`（**必须先问用户**），断言 `__cskAudit` 里的 settings 快照与接口一致。
- 每一提交都过：`build-launcher.cmd debug` → `check-launcher` → `design/check.py`。

## 6. 明确不做

- 不动设计稿的视觉（`design/*.css` 只做必要覆盖，写在 `ui-shell/app.css`）。
- 不引入前端框架；仍是原生 JS。
- 不在没有 plan 的情况下加新的“直接写文件”接口。