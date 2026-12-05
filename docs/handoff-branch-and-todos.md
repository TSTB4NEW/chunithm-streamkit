# 交接：分支状态与待决事项（2026-12-05）

给主任务线程接手用。**这一份只讲「现在在哪、还差什么」**，实现细节看另外三份：

- `docs/song-match.md` —— 点歌匹配层现状（归一化 / 打分 / 难度 / 入队规则）
- `docs/song-match-changes-2026-12-05.md` —— 三轮改动清单（按函数列）+ 被推翻的判断
- `docs/data-layout.md` —— 数据目录与安装约定

---

## 1. 分支

```
* chunithm-streamkit-launcher   ← 当前
  main                          ← 插件本体的历史线（HEAD 停在 5717387，11-05）
```

11-05 之后的全部开发（多平台弹幕、启动器、皮肤、点歌匹配层）已经在
2026-12-05 拆成两个 commit 落到本分支上，**不再只存在于磁盘**：

| commit | 内容 | 文件数 |
|---|---|---|
| `2a2c5d7` feat(plugin) | 插件线：匹配层 / 多平台弹幕 / 数据目录外置 / 测试夹具 / 文档工具 | 115 |
| `7e1a3ea` feat(launcher) | 启动器线：`launcher/` + `design/` + `build-launcher.cmd` + 启动器文档截图 | 63 |

工作树现在是干净的，唯一还挂在 `?? archive/re-tooling/`（194 个逆向脚本，见 §4-②）。

`HANDOFF.md` 仍被 `.gitignore` 忽略（`HANDOFF*.md`），改动不进版本库。

---

## 2. 编译与验收结果（2026-12-05 实测）

**zig 不在 PATH 上**，用工作区里现成的那份（0.13.0，正好是脚本要求的最低版本）：

```powershell
$env:ZIG = "X:\AI\DSH\chunithm tools\chunithm-handviewer\grid\_tools\ziglang\ziglang\zig.exe"
```

| 步骤 | 命令 | 结果 |
|---|---|---|
| 插件编译 | `cmd /c build_zig.cmd` | ✅ asi 1.10 MB + test_host.exe，只剩宏重定义/libunwind 的告警 |
| 插件测试 | `tests\run_tests.cmd` | ✅ 137 项全绿（parse / songdb / queue / bili_auth） |
| 曲库匹配 | `python tools/verify_songdb.py --db <游戏>\bin\chunithm_streamkit\music_db.tsv` | ✅ 2292 首，[A]361 [B]331 [C]748 全部 100% |
| 启动器编译 | `build-launcher.cmd debug` | ✅ 0 error（2 个 WebView2/DPI 旧告警） |
| 启动器接口 | `python launcher/check-launcher.py` | ✅ 41 / 41（含安装器 8 条、启动器版本 1 条） |
| 界面审计 | `python launcher/check-ui.py` | ✅ 26 / 26（三场景 + 引导卡 + guard 计数），连跑五次稳定 |
| 安装器端到端 | `python launcher/check-install.py` | ✅ 12 / 12（假游戏目录真装一遍，不碰真实目录） |
| 部署到游戏目录 | `cmd /c deploy.cmd` | ✅ asi 哈希一致、web 65 个文件全同步、ini 没被动（`[general]` 里仍无 `data_dir`，还在旧布局） |

> 仓库里没有 `bin\chunithm_streamkit\music_db.tsv`（`bin/` 不入库），
> 验曲库要用游戏目录那份：`X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\music_db.tsv`。

### 这一轮编译暴露并修掉的真问题

| 问题 | 现象 | 修法 |
|---|---|---|
| `queue_test` 调 `AddDanmaku(user,text)` | 编译直接失败（签名早就是 `plat,user,text`） | 两处调用补 `"bili"`，并加一条「chat 带 plat」断言 |
| `run_tests.cmd` 链接缺库 | `undefined symbol: _GetAdaptersAddresses@20`（app.cpp 取网卡 MAC 用了 iphlpapi） | 加 `LIBS=-lws2_32 -lpsapi -liphlpapi -ladvapi32`，和 build_zig.cmd 对齐 |
| `queue_test` 冷却/配额状态串场 | 「难度不存在」「random by genre/version」等 8 条断言假失败（uid 301/205 在前面的冷却段被打上时间戳） | 冷却段测完立刻 `ConfigureRequests(true,12,0,0)` 复位 |
| 「难度不存在」断言过期 | 文档 §4 已改成**降级到最高难度**，测试还在断言 `diff_missing` | 断言改成 added + 落到的难度；另外补一条真·残缺条目用例 |
| 「MATE selects MATE song」会随机红 | 夹具里 1003 / 1009 的版本都是 MATE | 断言改成「命中 1003 或 1009」，不再钉死某一首 |
| `#rowSong` 没跟 `feature.songrequest` 联动 | 总闸关了这行还能点，进去以为点了就生效 | `applyLocks` 按 `feature.songrequest AND songrequest.enabled` 上锁 |
| 首页「点歌」卡用「任一为 1」画状态 | `feature.songrequest=0` + `songrequest.enabled=1` 时显示开启 | 这张卡改成 and 语义（`FEATURE_MAP.and`），审计表同步 |
| 总闸点了会闪回 | 启动早期的 `repaintFromIni` 拿旧 ini 盖掉刚点的开关 | 点开关先把意图写进本地 `PLUGIN_CFG.values`（`mergeLocalCfg`），随后以服务端真值覆盖 |
| `/api/status` 的 `queue_enabled` 直接拨 DOM | 会绕过 and 语义把首页卡点亮 | 先写本地模型再 `repaintFromIni()` 统一重画 |
| `tests/songdb_test.tsv` 在 .gitignore 里 | 干净检出跑不了测试（夹具没入库） | 从忽略表移出并入库；新增的 `tests/queue_test_extra.tsv` 一并入库 |

```
另：songdb.h 的 LoadTsv 里有一行重复的 we_tag 赋值，已删。
```

---

## 3. 待决（用户说「先不急」，但必须有人拍板）

### ① 拆 commit —— ✅ 已完成
见 §1 的两个 commit。要继续分线就 `git checkout -b plugin-line 2a2c5d7` 之类自行切。

### ② `launcher/` 与 `design/` 入库 —— ✅ 已完成
已随 `7e1a3ea` 入库。`.gitignore` 只忽略 `launcher/bin|obj|dist`、`design/.cdp-profile/`（60 MB Chrome 调试档案）、
`.design-audit/`、`.tmp/`、以及由 `tools/*.py` 从游戏资源重新生成的 `web/demo`、`web/frames`、`web/mascot`。

`archive/re-tooling/`（194 个逆向脚本 + music_db / 别名快照）已随 `971c3dc` 入库：
AGENTS.md 里那套 hook 流程就是靠这批 `scan_/find_/dump_/probe_` 脚本趟出来的，丢了等于重走一遍。

工作树现在是干净的（`git status` 空）。

### ③ 命名统一 —— ✅ 已完成

| 位置 | 现值 |
|---|---|
| git 分支 | `chunithm-streamkit-launcher` |
| 目录 | `launcher/`（沿用，它就是个启动器子目录） |
| csproj | `ChunithmStreamkit.Launcher.csproj` |
| AssemblyName | `ChunithmStreamkit.Launcher` |
| 输出 exe | `ChunithmStreamkit.Launcher.exe` |
| Product / 窗口标题 / 单实例名 | `Chunithm Streamkit` |
| 状态目录 | `%LOCALAPPDATA%\ChunithmStreamkit`（旧目录自动迁移） |

**迁移**：`Paths.PrepareStateDir()` 在 `Program.Main` 第一行、写日志之前调；
旧目录 `%LOCALAPPDATA%\ChunithmBililiveKit` 在、新目录不在 → `Directory.Move` 整目录搬一次，
搬完 `game_bin` / `chusan_path` / `auth.txt` / `songrequest.tsv` 全在，老用户不用重配重扫码。
实测：搬完旧目录消失、新目录 7 个文件齐全、日志 `state: migrated ...`。

**踩过的坑（别再犯）**：一开始用静态构造 `static Paths()` 触发迁移，永远不会生效——
`Log.LogPath` 拼路径用的是 `Paths.AppName` 这个 **const**（编译期内联，读它不触发静态构造），
日志一写就把新目录建出来了，迁移判「新目录已存在」直接 return。
所以必须有显式的 `PrepareStateDir()` 调用点，不能靠类型初始化兜底。

### ⑤ 旧的安装壳子已删，不再做独立 Setup.exe —— ✅ 结论已定

`setup/SetupApp.cs`（1060 行 WinForms，`StreamKitSetup` 0.1.0）已删除：它做的每件事
（选游戏目录 / 拷 payload / 写 ini / B 站扫码 / 起游戏 / 运行检查）现在都在启动器里，
而且做得更细（有 dry-run 计划、安装台账、体检 verdict、能复检）。

**不另做 Setup.exe 的四条理由**

1. 启动器本身就是安装器：`/api/plugin/install` + `/api/plugin/uninstall` 已经覆盖装、卸、更新。
2. 绿色包解压即用：没有注册表、没有服务、没有驱动；卸载 = 删目录 + 删游戏目录里两处。
3. 多一个 exe 就多一份要改名、要自检、要写版本号的东西（这次改名动了 22 个文件）。
4. Setup.exe 只能"装一次就忘"，启动器能随时复检（doctor / 台账 / 更新提示）。

**真要"正规安装感"时**（Program Files + 开始菜单 + 控制面板卸载项 + 提权）：
用 Inno Setup 写 20 行脚本去包 `pack.cmd` 出来的 zip，不要手写 C# Setup 壳子。

### ④ 启动器安装功能 —— ✅ 已完成（见 `docs/data-layout.md` §6、§7）
`GET/POST /api/plugin/install` + `launcher/PluginInstall.cs`：复制 asi 到 `bin` 根、其余进
`<启动器>\data`、写 `[general] data_dir`；ini 与登录/点歌/布局这三样用户数据永不覆盖（首装算迁移）。
发不出去的情况（缺 `chusanApp.exe`、发布包缺 asi）直接拒并说明原因。
界面：游戏设置页的「安装 · 更新插件」（先出计划再确认）+ 状态 chips + 首页轮播第一张说现状。
自检：`check-launcher.py` 的 8 条安装器断言，全程只跑 dry run，不写游戏目录。

---

## 4. 已删除 / 已废弃（避免重复讨论）

| 东西 | 处理 | 原因 |
|---|---|---|
| `POST /dm` 端点 | 删掉 87 行 | 死代码，全仓无调用方，只打日志回 ok |
| `[danmaku] allow_inject` | 一并删掉 | 端点没了就没意义 |
| `release/1.0.7/Chunithm Streamkit.exe` | 删除 | 旧设置工具（35 KB），不是启动器 |
| `_ref/ChuniPicker-Live/` | 删除 | 外部参考项目，不该留在工作区 |
| 「项目在用油猴转发弹幕」 | 更正 | 代码注释是历史遗留，实际没有调用方 |
| 「队列没有去重」 | 更正 | `QueueCandidateLocked` 一直按「同曲同难度」去重 |

---

## 5. 建议的接手顺序

1. ~~`cmd /c build_zig.cmd` + `tests\run_tests.cmd`~~ —— ✅ 已过
2. ~~`python tools/verify_songdb.py`~~ —— ✅ 三组 100%
3. ~~`build-launcher.cmd debug` + 两个 check 脚本~~ —— ✅ 30/30 + 20/20
4. ~~拆两个 commit（插件线 / 启动器线）~~ —— ✅ `2a2c5d7` / `7e1a3ea`
5. ~~`git add launcher design build-launcher.cmd`~~ —— ✅
6. **下一步二选一**：命名统一（含状态目录迁移） 或 `POST /api/plugin/install` + 首页体检卡。
   安装器风险更低、收益更直接；命名统一要动 exe 名字和 `%LOCALAPPDATA%` 目录，得先确认用户愿不愿意搬配置。
