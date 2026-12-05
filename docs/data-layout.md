# 数据目录与安装约定

目标：**游戏目录只留插件本体和一份配置**，其余全部落在启动器目录，方便卸载、备份、多开。

---

## 1. 目录布局

### 游戏目录（只读区，安装时写一次）

```
<游戏>\bin\
  chunithm_streamkit.asi                 ← 只能在这，loader 只扫 bin\*.asi
  chunithm_streamkit\
    chunithm_streamkit.ini               ← 配置（部署指针，不跟数据目录跑）
```

### 启动器目录（可写的家）

```
ChunithmBililiveKit\
  ChunithmBililiveKit.Launcher.exe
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
| 安装 | `POST /api/plugin/install`（待实现） | 复制 `plugin\*` → 游戏目录 + `data\`；写 `data_dir`；已存在不覆盖 |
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

## 5. 待办（需要编译 + 截图才能验收）

- `POST /api/plugin/install` 的文件复制与回执
- 启动器首页的「体检卡片」：把 `verdict` 翻成人话 + 一键修复（补 asi、补 data_dir）
- 首次启动的引导：选游戏目录 → 安装 → 扫码 → 起游戏，串成一步
