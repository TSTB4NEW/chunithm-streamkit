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
