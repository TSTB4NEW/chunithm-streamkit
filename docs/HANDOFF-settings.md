# 交接：CHUNITHM Streamkit 启动器（设置页重构）

给接手的人（或下一个 AI）。按顺序读，不要跳。

---

## 1. 现在是什么状态

| 项 | 值 |
|---|---|
| 仓库 | `X:\AI\DSH\chunithm tools\chunithm-streamkit` |
| 分支 | `chunithm-streamkit-launcher`（比 `main` 领先 50 个提交） |
| HEAD | `8df22b0`（工作树干净） |
| 程序 | 启动器（C# WinForms + WebView2）+ C++ ASI 插件（Zig 构建）+ web 叠层 |
| 正常模式 | 双击 `launcher\dist\ChunithmStreamkit.Launcher.exe` |
| 测试模式 | `run-test.cmd`（`--fresh`，不读不写真实配置，**没有游戏目录**） |

### 三个存档点（随时可退）

```bash
git checkout restore-before-cardunify   # 7f6dd50  我搞坏界面之前，界面是好的
git checkout restore-current            # be39023  当前可用状态（不含文档）
git checkout chunithm-streamkit-launcher # 回到最新
```
切完都要跑一次 `build-launcher.cmd debug`。

---

## 2. 接手第一件事（10 分钟）

```bash
cd "X:\AI\DSH\chunithm tools\chunithm-streamkit"
set ZIG=X:\AI\DSH\chunithm tools\chunithm-handviewer\grid\_tools\ziglang\ziglang\zig.exe

cmd /c build_zig.cmd                      # C++ 插件（Zig 不在 PATH，必须给 ZIG）
cmd /c build-launcher.cmd debug           # 启动器 Debug
python launcher/check-launcher.py         # 46 条接口断言（headless，不弹窗）
python launcher/check-install.py          # 40 条安装/卸载断言（假游戏目录真装真卸）
python design/check.py                    # 设计稿死 id / 死引用检查
```

全绿再动代码。`check-ui.py` 需要真实窗口，**必须先问用户**再跑。

### 环境坑（血泪）

- `build_zig.cmd` / `tests\run_tests.cmd` 依赖环境变量 `ZIG`，没设会报 `undefined symbol: _GetAdaptersAddresses@20` 之类的假错误。
- **改过 `.cs` 先 `touch` 再构建**：编辑器会保留 mtime，MSBuild 跳过编译 → `dist\*.dll` 还是旧的（症状：新接口 404）。
- **`.cmd` 文件必须 ASCII + CRLF**：cmd.exe 读 UTF-8 中文注释会散架。
- **`launcher/ui-shell/app.js` 一次只改一处**：我在这上面吃过两次大亏，批量脚本改出一个没闭合的括号，整个外壳脚本不执行，页面停在设计稿静态数据上（看起来像“界面坏了”）。

---

## 3. 目录与数据约定（务必先看）

```
游戏目录 <游戏>\bin\
  chunithm_streamkit.asi              ← 只有这个必须在这（loader 只扫 bin\*.asi）
  chunithm_streamkit\chunithm_streamkit.ini   ← 配置，缺失时由安装生成

启动器 <启动器>\
  data\                               ← 插件数据根（ini 的 data_dir 指这里）
    logs\ cache\ web\  auth.txt  songrequest.tsv  layout.json
    music_db.tsv  music_alias.tsv  music_alias_cache.tsv  best.json  plays.json
  plugin\                             ← 待安装源（asi / ini 模板 / 别名表）

%LOCALAPPDATA%\ChunithmStreamkit\    ← 启动器自己的状态
  launcher-state.json  auth.txt  launcher.log  music_alias_cache.tsv  WebView2\
```

规则（用户明文要求过，别违反）：

1. **游戏目录要保持干净**：启动器只在用户确认后写两样——`asi` 和 `ini`。
2. **任何对游戏文件的写/删都要留痕**：走 `launcher/GameDir.cs` 的 `Note/Wrote/Deleted`，日志形如 `gamedir: <原因> -> <路径>`。
3. **启动时不许往游戏目录写任何东西**：`MigrateDataDirOnce` 只有用户点按钮（`POST /api/data/migrate`）才跑。
4. 修改 `segatools.ini` / `start.bat`（启动分辨率）/ `chusanApp.exe`（补丁）必须**显式确认**，服务端对不带 `confirm:true` 的请求返回 409。

细节见 `docs/data-layout.md`。

---

## 4. 这次交接的正题：设置页操作逻辑重构

**方案与问题清单在 `docs/handoff-settings-refactor.md`，接手就从那里开始。**

一句话：设置页有**两套 JS 管线**同时写同一批 DOM、**三种交互模型**（即改即存 / 攒改动保存 / 勾选应用）混在一页、**四五个状态源**各自判断“好了没”。补丁式修不出稳定结果。

建议路径（每步独立提交、可单独回滚）：

| 步 | 做什么 | 验收 |
|---|---|---|
| S1 | 新增 `GET /api/settings`（只读聚合），`paintSettings` 改读它，删设计稿里的重复读取 | 页面数据与旧版逐项一致 |
| S2 | install / uninstall / migrate 接 `plan → apply`（复用现有 dry-run） | 确认卡内容改由后端产出 |
| S3 | segatools / display / patch 接 plan+apply | 后端产出的 changes 与界面显示一致 |
| S4 | 交互模型收敛成两种；删 `alert`；失败进卡内 | — |
| S5 | `capabilities` 替代 `hidden` | `--fresh` 不再有 hidden 补丁 |

**开工前需要用户拍板**：交互模型选 A（即改即存，推荐）还是 B（攒改动再应用）。

---

## 5. 用户的工作方式（照做，别踩）

- 中文交流，回答要短、有证据（命令输出 / 行号），不要长篇解释。
- **不要自己开窗口**。需要真实 DOM 时先问。
- 一次只改一处，改完给一行结果；不要“顺手优化”。
- 不要谎报：说“已就位”之前先看文件/接口的真实返回值。
- 用户对“擅自写游戏目录”非常敏感，见第 3 节。

---

## 6. 已完成 / 未完成

已完成（这 50 个提交里，与本交接相关的）：

- 安装器（计划 + 事务式落地 + 安装台账 `.install.json`）、卸载（可选删数据）
- 数据目录迁移（`POST /api/data/migrate`，只复制不删原件）
- 游戏目录写保护（`GameDir` 留痕 + 补丁/segatools/分辨率 409 确认门）
- 就绪判定改成“看文件是否存在”（`exists` 字段），修掉曲库假绿灯
- 确认卡统一成卡片式（安装 / 卸载 / 补丁 / segatools / 分辨率 / 迁移）
- 布局：页面铺满窗口；缩放只在真溢出时介入
- 测试模式：说明条 + 隐藏依赖游戏目录的两张卡

未完成 / 待决策：

- 设置页重构 S1–S5（本交接主任务）
- `deploy.cmd` 是否还要保留 web 部署能力（现在只铺 asi）
- 插件侧对 `data_dir` 的独立迁移（目前依赖启动器写 ini）
- `check-ui.py` 的断言还是旧口径，重构后要重写

---

## 7. 常用命令速查

```bash
cmd /c build_zig.cmd                 # 插件（需要 ZIG）
cmd /c tests\run_tests.cmd           # C++ 自检（137 PASS）
python tools/verify_songdb.py --db bin/chunithm_streamkit/music_db.tsv
cmd /c build-launcher.cmd debug      # 启动器 Debug
cmd /c build-launcher.cmd            # 发布到 launcher\dist
python launcher/check-launcher.py    # headless 接口断言
python launcher/check-install.py     # 安装/卸载断言
python design/check.py               # 设计稿检查
cmd /c pack.cmd                      # 打绿色包 dist\ChunithmStreamkit-<ver>.zip
```

日志：`%LOCALAPPDATA%\ChunithmStreamkit\launcher.log`（超 512 KB 整份轮转）。

---

## 8. 最后一句

接手时先 `git log --oneline -20` 看一眼，再读 `docs/handoff-settings-refactor.md`。
不确定就别改，先跑一遍第 2 节的命令确认基线是绿的。