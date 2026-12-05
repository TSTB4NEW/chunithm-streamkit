# 点歌匹配层改动交接（2026-12-05）

> 分支状态、未提交清单、待决事项、接手顺序 → 见 `docs/handoff-branch-and-todos.md`。

给主线会话合并用。按「文件 → 函数」列，不贴 diff：`songdb.h` 相对 HEAD 有 1300+ 行未提交改动，
diff 里混着 11-05 之后的所有开发，分不干净，所以只能按函数指。

**本轮没有编译**（本机无 zig/clang/cl），只有静态复核 + Python 复刻验算。

---

## 新增文件

### `src/jpnorm.h`（新，约 280 行，纯头文件，仅依赖 STL）

| 符号 | 作用 |
|---|---|
| `jp::DecodeOne` / `jp::AppendUtf8` | UTF-8 单码点解码/编码；非法字节按 1 字节原样吐出，不丢字 |
| `jp::KataToHira` | 片假名 `U+30A1..30F6` → 平假名（减 0x60） |
| `jp::HansMap` | 233 条码点映射：218 条日文新字体 + 15 条高频繁体 |
| `jp::ToHans` | 上面两步合成：`千本桜` → `千本樱` |
| `jp::HasKana` | 假名 ≥2 个返回 true，用来决定要不要建罗马音索引 |
| `jp::RomajiPair` / `RomajiSingle` | 33 条拗音 + 80 条单假名 |
| `jp::KanaToRomaji` | 促音复制下一音节首字母、长音 `ー` 丢弃、非假名原样保留 |

表全部写成十六进制码点，不依赖源文件编码。

### `tools/verify_songdb.py`（新）

无编译器时的回归脚本。从 `src/jpnorm.h` 反向解析三张表，复刻 `NormQuery` 与打分，
拿真实 `music_db.tsv` 跑三组命中率，低于 95% 退出码 1。

```bash
python tools/verify_songdb.py --db bin/chunithm_streamkit/music_db.tsv
```

### `docs/song-match.md`（新）

匹配层的现状说明：归一化三步、索引、13 档打分表、难度四切分、入队五道闸、验证方法、已知边界。
改这块之前先读它。

---

## 修改的函数

### `src/songdb.h`

| 位置 | 改动 |
|---|---|
| 顶部 include | 加 `#include <utility>` 和 `#include "jpnorm.h"` |
| `LoadTsv()` 末尾 | `if (n > 0) RebuildNorm();` |
| `ImportXml()` 末尾 | `RebuildNorm();` |
| `LoadAliases()` | 别名归一化 `NormText` → `NormQuery` |
| `MergeAliasesJson()` | 同上 |
| **新增** `NormQuery()` | NormText → ToHans → 剥离假名；剥离后不足 2 字或低于原长一半则回退保留原串 |
| **新增** `is_subseq()` | 子序列判定 |
| **新增** `RebuildNorm()` | 建 `norm_` 缓存（归一化标题 + 罗马音） |
| **新增** `struct NormEntry` / 成员 `norm_` | `{ title, romaji }` |
| `FindCandidates()` | 查询改 `NormQuery`；标题用缓存；新增 `asciiQ`/`qCodes`；**加罗马音档（900/720/520）与子序列档（360，≥3 字）** |

原打分档位全部保留，新档只在前面落空时兜底。

### `src/app.cpp`

| 位置 | 改动 |
|---|---|
| `DifficultyFromToken()` | 认 `绿谱/黄谱/红谱/紫谱/黑谱/彩谱` 与 `绿标…彩标`；`彩`/`彩谱` → WORLD'S END |
| `TakeDifficulty()` | 尾 token 之后加第 4 种切分：无空格中文难度后缀（`千本樱红谱`） |
| `TakeLeadingDifficulty()` | `kColors` 加 `"彩"`，循环 5 → 6 |
| `ConfigureRequests()` | 签名加 `maxPerUser = 0`、`cooldownSecs = 0` |
| `QueueCandidateLocked()` | 去重之后、队满之前插入：每人配额、冷却；成功入队后记 `last_req_ms`，超 512 条按 TTL 清理 |

**去重逻辑没动**——原来就有（同 `song_id` + 同 `difficulty` 才算重复）。

### `src/app.h`

`request_max_per_user` / `request_cooldown_s` / `last_req_ms` 三个成员；`ConfigureRequests` 加默认参数。

### `src/main.cpp`

读 `[songrequest] max_per_user` / `cooldown_secs`，日志行补两项。

### `src/httpd.cpp`

删掉 `POST /dm` 整块（87 行）。死端点，全仓无调用方，只打日志回 ok。
联调用 `GET /queue/add?title=...&user=...`，走完整 `AddSongRequest`。

### `config/chunithm_streamkit.ini.example`

`[songrequest]` 加 `max_per_user=0`、`cooldown_secs=0` 及注释。

### `tests/songdb_test.cpp`

TSV 加两首（`千本桜` / `エピクロスの虹はもう見えない`），断言 6 条：简体命中、原文命中、
简体前缀、片假名归一化、罗马音前缀、罗马音多词前缀、子序列缩写。

### `tests/queue_test.cpp`

断言 9 条：中文难度后缀、每人配额（命中 / 他人不受影响 / uid 0 绕过）、冷却（命中 / 他人不受影响 / uid 0 绕过）。

---

## 验证结果

```
tables: hans=233 pair=33 single=80
songs 2292
[A 简体化标题] 357 首 → 命中自身 357 (100.0%)
[B 罗马音    ] 331 首 → 命中自身 331 (100.0%)
[C 去假名串  ] 748 首 → 命中自身 748 (100.0%)
归一化后为空 6 首；撞名组 250（多数是同曲不同版本）
PASS
```

静态检查：6 个改动文件花括号/圆括号/方括号配平差值为 0。

---

## 合并顺序建议

1. `jpnorm.h`（纯新增，无依赖，先落）
2. `songdb.h`（依赖 1；这是核心，验完 `verify_songdb.py` 再往上叠）
3. `app.cpp` / `app.h` / `main.cpp`（难度 + 限流，独立性强）
4. `httpd.cpp` 的删除（最独立，随时可做）
5. 测试与 ini 示例
6. 文档

## 回退方式

- `jpnorm.h` 整个删掉、`songdb.h` 里去掉 `#include "jpnorm.h"` 和新加的 5 处调用即可回到改造前；
- `app.cpp` 的限流两块是独立 `if`，删掉不影响其它；
- `/dm` 的删除如果要恢复，按 `git log` 里 1.0.4 那版重写（本来就是死代码，建议别恢复）。

---

## 已知边界（别在主线重复踩）

- 繁体只覆盖 15 个高频字，冷僻的仍要靠别名库；
- 罗马音只对假名有效，汉字没有读音表，`senbonzakura` 查不到 `千本桜`（走简体化档）；
- 剥离假名会让不同歌落进同一串，靠「不足 2 字 / 低于一半」的回退挡住，不是根除；
- 归一化后为空的 6 首（纯符号标题）只能靠 ID 或别名点到。

## 第二轮补充（同日）

| 项 | 改动 |
|---|---|
| 繁体映射 | 233 → 238 条：补 `類號選際麗`（扫全库，只有这 5 个出现，共 7 首歌次） |
| 别名落盘 | 新增 `SongDb::SaveAliases()`；在线别名合并成功后写 `music_alias_cache.tsv`，启动时先读手写表再读快照 |
| 限流默认 | 代码与 ini 示例改成 `max_per_user=2` / `cooldown_secs=20`（ini 写 0 可全放开） |
| 难度降级 | 指定难度不存在时降到该曲最高可用难度并提示，不再直接 `diff_missing`；仅残缺条目才拒 |
| 失败反馈 | 前端 `showQNotice()` 本来就有分色 + 4 秒浮层，本轮只补了降级文案，**未改前端** |

验算：`hans=238`，A 组 361 首（+4）100%、B 331 首 100%、C 748 首 100%。

---

## 第三轮：数据目录分离 + 生效可见性

### C++（插件）

| 位置 | 改动 |
|---|---|
| `util.h` | 新增 `EnsureDir` / `FileExists` / `CopyIfMissing` / `MigrateDataOnce` |
| `main.cpp` | ini 固定从游戏目录读；按 `[general] data_dir` 决定数据根，为空回退旧行为；首次迁移 auth/queue/layout/alias |
| `main.cpp` | hook 安装结果写进 `App`；`hint` 分三档：未定位到判定数据 / 分数类 hook 全失败 / 曲库未加载 |
| `app.h` | 新增 `data_dir` 与 7 个 `hook_*` 布尔 |
| `httpd.cpp` `/diag` | 新增 `loaded`、`data_dir`、`hooks{score,combo,song,diff,max_score,best_score,fastlate}`、`hooks_ok` |
| `app.cpp` `/health` | 新增 `hooks_ok`、`data_dir`、`hint` |
| `ini.example` | `[general] data_dir=` 与说明 |

### C#（启动器）

| 位置 | 改动 |
|---|---|
| `Paths.cs` | 新增 `PluginConfigDir`（游戏目录）与 `PluginDataDir`（读 ini 的 `data_dir`） |
| `Server.cs` | 6 处硬编码 `GameBin\chunithm_streamkit` 改成走 `PluginDataDir`：music_db、封面缓存、日志、ui-flags、dataDir |
| `Server.cs` | 新增 `GET /api/plugin/doctor`：asi 是否在 bin 根、是否误放子目录、loader 特征、数据目录是否落在游戏目录、`verdict` |

约定见 `docs/data-layout.md`。

---

## 本轮被推翻的判断（别写进主线文档）

- ~~「项目在用油猴脚本转发弹幕」~~ —— 注释是历史遗留，全仓无调用方；
- ~~「队列没有去重」~~ —— `QueueCandidateLocked` 一直有，只是按「同曲同难度」判；
- ~~「给 /dm 加 allow_inject 开关」~~ —— 端点已删，开关一并删掉。
