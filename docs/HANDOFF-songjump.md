# 点歌跳转（/select）— 试验功能 · 开关与回退

> 2026-12-08 · 版本 0.2.7 · **仅测试用**，默认关闭

## 一、它做什么

GET /select?music=<1..8000>&diff=<0..4> → 把游戏内存里「当前选中曲目」结构的**所有副本**改写成目标曲目。
结构 = [难度 0..4][曲目ID 1..8000][0x40000|难度][9]，就是 sigscan.h:377 那个扫描器认的东西。

GET /select（不带参数）→ 只回报当前选中曲目，**不写任何内存**。

## 二、开关（三层回退，从轻到重）

### L0 即时关闭（推荐）

在 [feature] 段把 songjump 改成 0，然后**重开游戏**：

```ini
[feature]
songjump=0
```

之后带参数的 /select 只会返回 feature.songjump=0，一个字节都不写；不带参数仍然可以读当前曲目。
这就是「功能等于不存在」的状态 —— 代码留着，但不执行。

### L1 整份 ini 还原

改动前的完整副本（今天动之前拷的）：

```
X:\Game\Chunithm\SDHD - MATE\bin\chunithm_streamkit\chunithm_streamkit.ini.bak-20261208-songjump
```

还原命令（在游戏数据目录下执行）：

```cmd
copy /y "chunithm_streamkit.ini.bak-20261208-songjump" "chunithm_streamkit.ini"
```

回退后同样要重开游戏。

### L2 代码整体摘除（要重编 ASI）

本次新增一共 6 处，互相独立，删掉即回到 0.2.5 的形状：

| 文件 | 新增内容 |
|---|---|
| src/memory.h | SafeWrite() |
| src/sigscan.h | RetargetSongStruct()（在「当前难度扫描」注释之前） |
| src/app.h | std::atomic<bool> feat_songjump{false}; |
| src/main.cpp | 读 feature.songjump + app.feat_songjump.store() + 一行日志 |
| src/httpd.cpp | /select 路由块（含 inGameNow() lambda）+ local-only 白名单一项 |
| web/probe.html | 底部「跳到曲目」控件（doSelect + 两个输入 + selOut） |

删完照常 build_zig.cmd 重编。

## 三、当前状态（2026-12-08 21:15）

- build_zig/chunithm_streamkit.asi = launcher/dist/plugin/chunithm_streamkit.asi = md5 6646e8ddb3d6d702375f7b1fc8d78017
- 游戏 ini 里 [feature] songjump=1（已用 TEMP 注释标出，紧跟在 fastlate=1 后面）
- ini 备份：chunithm_streamkit.ini.bak-20261208-songjump

## 四、测试步骤与三种结果

1. 重开游戏（ini 只在启动时读）→ 进选歌界面
2. 面板 http://127.0.0.1:8770/probe.html 底部「跳到曲目」：填 music id、选难度、点「跳过去」
3. 结果行形如：copies=7  before 2584/3  after 900/3  match=1

| 结果 | 含义 | 下一步 |
|---|---|---|
| 画面卡片跳到目标，确认进曲也对 | 游戏确实读这些副本 | 接点歌队列，一键/自动跳 |
| match=1 但画面不动 | 改的不是 UI 那份 | 给每份副本打不同标记，筛出权威副本 |
| 画面跳了但确认后仍是旧曲 | 确认流程读索引 | 走索引方案（CE 抓一次写入点） |
| 游戏异常 | 这份结构不该被外部改 | L0/L1 回退，改走索引方案 |

## 五、安全边界（已做在代码里）

- 只写堆上的数据副本，**不 patch 任何指令**，不碰代码段
- [feature] songjump=0 时整条路径不可达
- **对局中拒绝写**（inGameNow() 检查 snap.in_game），只在选歌界面生效
- 目标值校验 music 1..8000 / diff 0..4，不合理直接拒
- /select 只允许本机访问（和 /diag 同级别门禁）

## 六、2026-12-09 结论：这条路走不通（停止）

实测链路全部走完，逐层否决：

| 尝试 | 结果 |
|---|---|
| 写 `[obj+0x60]`（song hook 写入的那个字段） | 能写、读回一致，但**确认还是原曲** |
| 全内存改写「曲目结构」的所有副本 | `copies=0`（该结构在当前版本已不存在，扫描器失效） |
| 写 `[obj+0x94]`（反汇编里看像权威 id 的字段） | 该偏移实际是计数/表下标（值 = 22），不是 id |
| 找「谁持有 obj 的指针」 | **全内存只有插件自己的变量**（`chunithm_streamkit.asi+DC7DC`） |

**结论**：`obj`（song hook 抓到的那个地址）是**大结构内嵌的成员**，不是独立对象；
它是"选曲事件"的产物，游戏不保留引用，改它必被下一次事件覆盖。
真正决定选中项的状态在别处（场景对象 / 输入层），而场景对象无从定位
（`ScanSongStruct` 的签名在当前版本失效，object 也不在 0x50 以上区域）。

**因此 `/select` 保持关闭（`[feature] songjump=0`），代码留档不再推进。**

### 如果将来还想做「点歌自动跳转」，正确的方向不是改游戏内存

游戏的输入来自 IO 层（`chuniio.dll` / `brokenithm.dll` / `aimeio*.dll` 那一套，见 `bin\`）。
要"按一下方向键"应该往**输入通道**里注入，而不是改界面状态：

1. 看 `chuniio.dll` 是否走共享内存/命名管道（常见做法是 32 点触摸 + 按键的共享块）
2. 找到那个块后，插件往里面写一次"右键按下/抬起"，游戏自己会走完整的选曲流程
3. 配合已能读到的「当前选中曲目」（song hook），可以做成闭环：一路按 → 直到读到目标

这条路要重新做 RE，但边界清楚、不改游戏内存、失败也只是"没按到"。
