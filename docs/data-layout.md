# 数据目录与安装约定

目标：**游戏目录只留插件本体和一份配置**，其余全部落在启动器目录，方便卸载、备份、多开。

---

## 1. 目录布局

### 游戏目录（只读区，安装时写一次）

> `deploy.cmd` 只做第一件事（拷 asi）。`chunithm_streamkit.ini` 由启动器首次启动时从
> `plugin\chunithm_streamkit.ini.example` 生成；`web\*` 铺到 `<启动器>\data\web`。

```
<游戏>\bin\
  chunithm_streamkit.asi                 ← 只能在这，loader 只扫 bin\*.asi
  chunithm_streamkit\
    chunithm_streamkit.ini               ← 配置（部署指针，不跟数据目录跑）
```

### 启动器目录（可写的家）

```
ChunithmStreamkit\
  ChunithmStreamkit.Launcher.exe
  *.dll  ui\  ui-shell\                  ← 启动器自身
  plugin\                                ← 待安装的插件文件（发布包自带）
    chunithm_streamkit.asi
    chunithm_streamkit.ini.example
    music_db.tsv  music_alias.tsv
    web\
  data\                                  ← 插件运行时数据（首次安装后生成）
    logs\  cache\  web\
    auth.txt  songrequest.tsv  layout.json
    music_alias_cache.tsv  best.json  plays.json
```

**卸载 = 删 `bin\chunithm_streamkit.asi` + `bin\chunithm_streamkit\`，启动器目录整个删掉即可**，
不会在游戏目录留下日志、缓存或账号凭据。

---

## 2. ini 的 `data_dir`

```ini
[general]
data_dir=<启动器>\data
```

- 插件启动顺序：先读 `<bin>\chunithm_streamkit\chunithm_streamkit.ini`；
  再按 `data_dir` 决定数据根；为空则回退 `<bin>\chunithm_streamkit`（旧行为）。
- 数据根确定后，这些全部跟着它走：`logs\`、`cache\`、`auth.txt`、`songrequest.tsv`、
  `layout.json`、`music_alias_cache.tsv`、`music_db.tsv`、`music_alias.tsv`、`web\`、`plays.json`。
- `web_root` 为空时按 `<数据根>\web` 解析，找不到再回退 `<bin>\web`（旧布局）。
- 填绝对路径时，`web\` 与 `music_db.tsv` 也要在那个目录下，否则叠层会 404、点歌会「曲库尚未加载」。

### 首次迁移

新数据根为空、旧位置有文件时，一次性复制这四样（**不覆盖新位置已有文件**）：

`auth.txt`、`songrequest.tsv`、`layout.json`、`music_alias.tsv`

日志与封面缓存不迁（可再生）。

---

## 3. 启动器职责

| 动作 | 接口 | 说明 |
|---|---|---|
| 安装 | `POST /api/plugin/install` | 复制 `plugin\*` → 游戏目录 + `data\`；写 `data_dir`；用户数据不覆盖 |
| 体检 | `GET /api/plugin/doctor` | 返回 asi 是否存在、loader 特征、数据目录、`verdict` |
| 状态 | `GET /api/plugin/health` | 转发插件 `/health` |

`verdict` 取值：

| 值 | 含义 | 用户该做什么 |
|---|---|---|
| `not_installed` | `bin\` 下没有 `chunithm_streamkit.asi` | 跑一次安装 |
| `not_loaded` | asi 在，但插件不应答 `/diag` | loader 没装 / 游戏没起 |
| `hooks_missing` | 插件活着，但 `hooks_ok=false` | 游戏版本与 profile 不匹配，看 `logs\csk_hook.log` |
| `ok` | 三项核心 hook 都装上了 | — |

启动器里所有插件路径（`music_db.tsv`、`cache\`、`logs\`、`ui-flags.json`）都走
`Paths.PluginDataDir`，它读的就是 ini 的 `data_dir`，与插件侧规则一致，不会两边打架。

---

## 4. 兼容矩阵

| 场景 | 数据根 | 行为 |
|---|---|---|
| 全新安装（启动器写 `data_dir`） | `<启动器>\data` | 游戏目录只有 asi + ini |
| 老用户，ini 里没有 `data_dir` | `<bin>\chunithm_streamkit` | 与升级前完全一致 |
| 手填绝对路径 | 任意 | `web\` / `music_db.tsv` 要一起搬 |
| 填了但目录不可写 | 创建失败 | 日志报错，插件仍会尝试写；启动器 doctor 里 `data_dir` 可见 |

---

## 5. 待办

- ~~`POST /api/plugin/install` 的文件复制与回执~~ —— 已实现，见 §6
- ~~启动器首页的「体检卡片」（`verdict` 翻人话 + 一键修复）~~ —— 已实现，见 §6
- 首次启动的引导：选游戏目录 → 安装 → 扫码 → 起游戏，串成一步（还没做）

---

## 6. 安装器实现（2026-12-05）

代码：`launcher/PluginInstall.cs`（计划与复制）+ `Server.cs` 的 `/api/plugin/install`
+ `ui-shell/app.js` 的 `installPlugin()` / `paintDoctor()`。

**接口**

| 方法 | 语义 |
|---|---|
| `GET /api/plugin/install` | 只出计划（`dry_run: true`），不碰磁盘；自检脚本用它 |
| `POST /api/plugin/install` | body `{dry_run?, game_bin?, overwrite?, force?}`，真装或干跑 |

回执字段：`ok / dry_run / game_bin / config_dir / data_dir / ini / package_dir / package_ok /
files[{name,from,to,action,bytes}] / missing[] / errors[] / warnings[] / counts{create,replace,same,keep,skip} / restart`。

`action` 取值：`create`（目标不存在）、`replace`（内容不同且允许更新）、`same`（大小一致，跳过）、
`keep`（目标已存在且策略是不覆盖，比如曲库、ini）、`skip`（没有源）、`missing`（必需文件找不到）。

**文件策略**

| 文件 | 来源（按顺序找） | 目标 | 覆盖 |
|---|---|---|---|
| `chunithm_streamkit.asi` | `plugin\`、`build_zig\` | `<游戏>\bin\` | 内容不同就更新 |
| `chunithm_streamkit.ini` | `plugin\*.ini.example`、`config\` | `<游戏>\bin\chunithm_streamkit\` | **只在缺失时生成** |
| `music_db.tsv` | `plugin\`、游戏目录旧布局 | `<启动器>\data\` | 默认不覆盖（`overwrite=true` 才更新） |
| `music_alias.tsv` | `plugin\`、`config\`、游戏目录旧布局 | `<启动器>\data\` | 同上 |
| `auth.txt` / `songrequest.tsv` / `layout.json` | 游戏目录旧布局 | `<启动器>\data\` | **永不覆盖**（首装算迁移） |
| `web\**` | `plugin\web\`、启动器 `web\`、游戏目录旧 `web\` | `<启动器>\data\web\` | 内容不同就更新 |

装完写 `[general] data_dir=<启动器>\data`（绝对路径）。`logs\`、`cache\` 目录顺手建好。
游戏目录缺 `chusanApp.exe` 时直接拒（除非传 `force`），避免装到目录。

**发布包**：`launcher\dist\plugin\`（`ChunithmStreamkit.Launcher.csproj` 里从 `build_zig\` 与 `config\` 拷），
开发态没有 `plugin\` 会自动回退到仓库里的 `build_zig\` / `config\` / `web\`，所以 debug 也能装。

**自检**：`check-launcher.py` 里 8 条安装器断言（计划可出、asi 目标在 bin 根、数据目录在启动器侧、
两处 dry run 都不动磁盘、doctor 带 `package_ok`），全程不写游戏目录；
`check-install.py` 用假游戏目录真装真卸一遍（29 项：装 → 台账 → 幂等 → 卸载 → 重装）。

---

## 7. 卸载 / 台账 / 发布包（2026-12-05）

| 动作 | 接口 | 行为 |
|---|---|---|
| 卸载计划 | `GET /api/plugin/uninstall` | 列出要删的文件，不落盘 |
| 卸载 | `POST /api/plugin/uninstall` | `{dry_run?, game_bin?, remove_ini?, remove_data?}` |

默认只删两处 asi：`bin\chunithm_streamkit.asi`，以及历史上误放进 `bin\chunithm_streamkit\` 的那份。
**ini 与 `data\` 默认保留**（配置、登录凭据、曲库、点歌队列），要一起删得显式传 `remove_ini` / `remove_data`。
台账 `install.json` 跟卸载一起删。

**安装台账** `<启动器>\data\install.json`：装完写一次 `{asi_sha256, asi_size, launcher_version, installed_at, files, data_dir}`。
`doctor` 回传 `installed` 与 `update_available`（拿台账里的哈希和当前发布包的 asi 比），
界面据此显示「已装 v1.2.0」或「发布包有更新」，不用等插件跑起来问 `/health`。

**发布包**：`pack.cmd` → `dist\ChunithmStreamkit-<版本>.zip`（约 3.9 MB）。

```
ChunithmStreamkit-<版本>\
  ChunithmStreamkit.Launcher.exe  *.dll  ui\  ui-shell\  web\
  plugin\                       ← asi + ini 模板 + 别名表（安装按钮就取这里）
  README.md  说明书.md
```

解压即用：启动器的「安装 · 更新插件」从 `plugin\` 取文件；`web\` 是预览用的叠层页面，
真实叠层仍由插件从 `data\web`（或游戏目录）提供。**不提供独立 Setup.exe**，理由见
`docs/handoff-branch-and-todos.md` §3-⑤。
