# HANDOFF：选歌界面 BEST（叠层徽章）没接对

> 交接时间 2026-12-06 20:1x · 分支 `chunithm-streamkit-launcher`
> 现状：叠层 BEST 徽章显示 `99`，游戏里那首歌实际 BEST 是 1,006,862（Angel dust MASTER）。
> 结论：**BEST 从来没被成功抓到过一次**，现在显示的是脏值。

## 一、已经确认能用的

| 钩子 | RVA | 状态 |
|---|---|---|
| score_cur（当前分） | 0x1F528 | ❌ 字节是 `E9 ...`，RVA 不对（默认关） |
| theory（理论最高） | 0x1F534 | ❌ 同上（默认关） |
| song（曲目） | 0x9B0648 | ✅ ok |
| diff（难度） | 0x8B76CF | ✅ ok |
| max_score（理论最高分） | 0x96A427 | ✅ ok |
| fastlate | 0x7B2E1D | ✅ ok |
| result_score（结算分） | 0x7FA06E | ✅ ok，实测能写 plays_log |
| **best_score** | 0x6E031A（读指令） | ⚠️ 装上但**从不触发** |

## 二、试过的三个地址，全失败

CE 里针对 BEST 值（1000566/1007889）找到的指令：

```
写：00AE09DA  89 91 4C 02 00 00   mov [ecx+0x24C], edx     count 5
写：00AE0A4D  89 91 58 02 00 00   mov [ecx+0x258], edx     count 5
读：00AE031A  8B 83 58 02 00 00   mov eax,[ebx+0x258]      count 6536   ← 现用
读：00AE0093  66 0F 6E 81 4C020000 movd xmm0,[ecx+0x24C]
```

证据（`bin\chunithm_streamkit\logs\csk_hook.log`，201 行）：

```
hook: installed at 00AE031A (back=00AE0320)
best_score hook: ok
```

**但全文件 0 条 `best_score captured:`。** 说明：

- 两条写指令在选歌界面根本不执行（这就是最早失败的原因）
- 换成读指令后装了，但 `csk_hook_best_score` 仍是 0 → profile 里
  `if (bs != best_sticky_) L().Info("best_score captured: ...")` 从不触发

## 三、99 是哪来的（未定，三种可能）

1. `[ebx+0x258]` 在别的调用点不是 BEST（count 6536 说明 ebx 指向很多不同对象）
2. 叠层页读的是启动器的 `/state`，里面 `best_score` 字段是 0，
   然后走 `bestOf()` 兜底 —— 但 `best.json` 里 137_3 是 1006062，不是 99
3. 浏览器里那份页面缓存了旧值

**排查顺序**：先在浏览器控制台打 `fetch('/state').then(r=>r.json()).then(d=>console.log(d.game.best_score))`，
确认插件到底送了什么；再决定是插件侧脏还是页面侧脏。

## 四、建议的下一步（别再盲试）

### 方案 A：CE 找“显示 BEST”的所属结构（推荐）
1. 选歌界面选中 Angel dust，CE 搜 `1006862`
2. 右键 → **Find out what accesses**
3. 看读指令里的**基寄存器**和偏移（如 `mov eax,[ebx+0x258]` 的 ebx）
4. 用 CE 的 **Pointer scan** 找到 ebx 的稳定基址链（偏移链）
5. 在 `profile.h` 里像 `jc/ju/at/mi` 那样加一个 `F_BEST` 字段：读 `[base]+offset`

> 关键点：**不要 hook 指令，要读结构体**。jc/ju/at/mi 一直准，就是因为它读结构体，
> 不依赖“谁在什么时候写它”。

### 方案 B：放弃实时 BEST，只用本地表
- `best.json`（目前 1589 条，11-02 的快照）已经能显示大部分歌的 BEST
- 缺点：新打的分不会进去
- 好处：零风险，今天就能收尾

### 方案 C：用 plays_log 自建 BEST
- `plays_log.jsonl` 已经正常工作，每局一行、含结算分
- 启动器加一步：把 plays_log 按 (曲目,难度) 取最大值，回写 `best.json`
- 这样 BEST 只会包含“本机打过的”，但**一定是真值**，且自动增长

## 五、仓库状态

- 最近相关提交：`b6f2853`（BEST 改 hook 读指令）、`42193af`（去掉 >=10000 过滤）、
  `9c9feb9`（按 曲目+难度 清空）、`8fefddc`（空态不画徽章）
- 构建：`build_zig.cmd`（编完自动同步到 `launcher\dist\plugin`）
- 启动器：`build-launcher.cmd`；叠层：`deploy.cmd web`
- 自检：`python launcher/check-launcher.py`（78 项）+ `tests/bin/queue_test.exe`
- 插件版本显示在「插件设置 → 插件文件 → 版本」，现在是 `asi <sha12> · <时间>`

## 六、给接手人的一句话

BEST 这条链路**不要再用“hook 写入指令”的思路**，那两条写在选歌界面不执行；
读指令虽然执行但 ebx 上下文不唯一。正确方向是找到显示 BEST 的那个结构体基址，
按 `F_XXX` 的方式定时读——和判定数一样的机制。

---

## 七、实测结论（2026-12-06 20:xx 复核，推翻上文“从不触发”的判断）

`best_score captured:` 是 `L().Info` 写的，落在 **`logs/chunithm_streamkit.log`**，
不在 `csk_hook.log` 里。翻主日志（9279 行）可以看到 **950 条** captured：

```
350 次  99
190 次  2
 43 次  89     40 次  0      32 次  9/1    26 次 999
 28 次  16     22 次  15     19 次 14     15 次 9999/13
  9 次 444444   8 次 5124 ...
  8 次 1007197   3 次 1006190   3 次 1000566   2 次 1006862   ← 真值
```

所以：hook 装对了、也在跑，**问题不是“不触发”，是“触发太多次、读到的多半不是成绩对象”**。

- 0x6E031A 是**读**指令，选歌界面里 ebx 轮着一堆对象过，`+0x258` 在别的对象上
  是 99 / 2 / 89 这种界面小整数；只有极少数命中，ebx 才真的指向谱面成绩对象。
- 真值确实抓到过（1006862 出现 4 次），但随后又被 99 覆盖；profile 原来的
  `if (bs <= 1010000)` 等于全放行 → 徽章停在 99。**99 不是 /state 的 0，也不是浏览器缓存。**
- CE 里“搜值 → Find out what accesses”之所以看着对：它只证明**这个地址被这条指令读过**，
  不证明这条指令读的就是 BEST；而其它 hook 全是**事件型写入**（结算写分、选曲写 ID），
  指令只在那个事件执行、寄存器上下文唯一，所以一装一个准。这是两者的本质差别。

### 已落地的修法（不改 CE 思路，只加筛选）

1. `hook.cpp` stub 里把 `ebx` 存进 `csk_hook_best_base`，新增 `BestScoreBase()`，
   方便在 CE 里对着 base 反查是不是成绩对象。
2. `hook.h` 加 `kBestScoreMinPlausible = 500000`。
3. `profile.h` 只接受 `bs >= 500000 && bs <= 1010000`，或“还没拿到过真值时的 0”；
   换曲/换难度重置 `best_confirmed_`。日志改成 `best_score captured: %u (music %u, base %08X)`。

按新规则回放这 950 条日志：留下 22 条，全部是 1000566 / 1006190 / 1006862 / 1007197
这类真谱面分，最后一条落在当前难度的 BEST 上。

### 还没解决的

- 真值命中率低（22/950），切歌/切难度后要等到下一次命中才刷新；想即时显示就得锁 base
  做结构读（`[base+0x258]`），但要先能校验 base 属于当前 (曲目,难度)，否则会把上一首的分带过来。
- 阈值 500000 会把“打得很烂的谱面”的 BEST 当成没打过（显示回落 best.json）。
  要收低分就把 `kBestScoreMinPlausible` 往下调，同时接受误报变多。

---

## 八、最终方案（2026-12-07 定稿）

BEST 不再从游戏内存读。`0x6E031A` 那条读指令会命中内嵌模板记录（555555 / 999999 / 123456），
抓不准，**代码已整体移除**（main.cpp 不再安装，hook.cpp/hook.h 的 stub 与声明已删）。

现在的数据链路：

```
① 私服抓取   tools/fetch_scores.py --profile <档案名> --user <id> --max 4000
② 按账号存   data/web/accounts/<服务器>_<userId>.json   （同账号内取高分）
③ 激活       best.json = 该账号（旧文件留 .bak，最多 3 份）+ accounts/index.json
④ 每局追加   插件读 data/account.txt → plays_<账号>.json [最高分, 次数, 最近一局]
⑤ 叠层显示   bestOf() = max(best.json, plays_<账号>.json, harvest.json)
```

### 关键约束（都是踩过的坑）

| 规则 | 原因 |
|---|---|
| 成绩必须按账号（userId）分文件 | 一个账号一套成绩；混在一起会 A 卡覆盖 B 卡 |
| 账号键只允许 `[A-Za-z0-9_]` | 它会被拼进文件名，`../` 能写到别处 |
| **导入成绩也要走账号合并** | 以前直接 `File.Copy` 覆盖 best.json，一份旧快照就能把 1668 条打回 1589 条 |
| 结算分记账后 `playResultDone=true` | 否则退出时用局内最高分（score hook 失效时是 0）再记一次，明细重复、聚合表被 0 覆盖 |
| 放置局（0 分）也要记 | 只能靠退出分支记一次 0；结算 hook 对 0 分无输出 |
| 闪退不记 | 没有结算分，也不该凭空造分 |

### 数据安全

- `config.json` 的 serial / user_id → DPAPI（`*_enc`），`tools/secret.py` 管理
- 本地 API 令牌 `X-CSK-Token`（页面注入，`/api/score/*` 校验）
- 日志脱敏：userId、账号键只留打码形式
- 抓包产物有「清理抓包」入口；`accounts/*.bak` 与 `best.json.bak` 各留 3 份
- （历史）建议真要做干净：CE 在命中 1006862 时记下 EBX，和给出 99 的 EBX 对比，
  两者不同则按方案 A 做 pointer scan，拿到静态基址链后彻底改成结构读。

### 构建（本机没有 zig 在 PATH 上，用这个）

```
zig: X:\AI\DSH\chunithm tools\chunithm-handviewer\grid\_tools\ziglang\ziglang\zig.exe  (0.13.0)
```

`build_zig.cmd` 里的 `where zig` 找不到它，直接调 zig 或先 `set ZIG=<上面的路径>`。
已按 `build_zig.cmd` 的同一套参数编过一遍，产物 1,112,576 字节，
已同步到 `launcher\dist\plugin\chunithm_streamkit.asi`；`python launcher/check-launcher.py` → 78 passed, 0 failed。
