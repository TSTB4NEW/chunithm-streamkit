# 开关 → 后端：关系确认表

> 目的：每个能点的开关，都能说清「写到哪、谁读、什么时候生效」。
> 依据：`launcher/ui-shell/app.js` 的 FEATURE_MAP / INI_SWITCHES / UI_FLAGS，
> `src/main.cpp` 的门控，`web/index.html` 的消费端。核对时间 2026-12-06。

## 三层结构

| 层 | 存在哪 | 谁读 | 生效时机 |
|---|---|---|---|
| 功能总闸 | ini | 插件启动时 | **重开游戏** |
| 采集细项 | ini | 插件启动时（装不装 hook） | **重开游戏** |
| 显示开关 | `data\web\ui-flags.json` | 叠层网页（5 秒轮询） | **立刻**，OBS 同步 |

## 一、功能总闸（ini）

| 界面 | 键 | 关掉会怎样 |
|---|---|---|
| 首页「启用插件」 | `general.enabled` | 插件整体不启动（`main.cpp:223`） |
| 计分板页「启用计分板」/ 首页卡 | `feature.scoreboard` | `sbOn` 掐掉 → 下面 6 个 hook + 流程全部不装 |

## 二、采集钩子（ini，重开生效）

| 开关 | 键 | 代码 |
|---|---|---|
| 曲目 ID | `mate-2.50.music_id.hook` | `hook::InstallSong()` 0x9B0648 |
| 当前难度 | `mate-2.50.difficulty.hook` | `hook::InstallDiff()` 0x8B76CF |
| 分数 | `mate-2.50.score.hook` | `hook::Install()` 0x7B2E5B |
| 连击 | `mate-2.50.combo.hook` | `hook::InstallCombo()` 0x7B81F6 |
| 快慢 | `feature.fastlate` | `hook::InstallFastLate()` 0x7B2E1D |
| 流程 | `flow.enabled` | `FlowWatcher`（vtable 扫描） |
| —（没有开关） | `mate-2.50.max_score.hook` | `hook::InstallMaxScore()` 0x96A427，默认 1 |
| —（没有开关） | `mate-2.50.best_score.hook` | `hook::InstallBestScore()` 0x6E09D9，默认 1 |

## 三、显示开关（ui-flags.json，立刻生效）

| 界面 | 键 | 叠层里的效果 |
|---|---|---|
| 显示歌曲信息 | `songinfo` | `html.nosong` |
| 显示曲绘 | `jacket` | `html.nojacket` |
| 显示最佳成绩 | `best` | `html.nobest` |
| 显示难度 | `diffbar` | `html.nodiffbar` |
| 显示评级 | `rank` | `html.norank` |
| 显示达成徽章 | `badge` | `html.nobadge` |
| 显示 SCORE 卡 | `scorecard` | `html.noscore` |
| 显示 JUDGE 卡 | `judgecard` | `html.nojudge` |
| 显示点歌卡 | `queue` | `#queuePanel.hidden` |
| 判定数 | `judgecount` | `html.nojudgecount` → 只藏四个判定数那一行 |
| 显示计分方式 | `scoremode` = `plus`/`minus` | 叠层 SCORE 的 +/−（URL 参数优先） |

## 四、多对一（同一概念多个入口）

| 键 | 入口数 | 说明 |
|---|---|---|
| `feature.scoreboard` | 3 | 首页卡、计分板页总开关、设置页状态显示 |
| `feature.danmaku` | 2 | 首页直播卡、直播页总开关 |
| `danmaku.enabled` | 2 | 首页直播卡（连 feature 一起写）、直播页「弹幕接收」 |
| `songrequest.enabled` | 2 | 首页点歌卡、直播页「点歌」 |

## 五、哪些功能不在 asi 里

| 功能 | 运行代码 | 说明 |
|---|---|---|
| 弹幕收发 | **启动器**（`Server.cs:80 StartDanmaku`） | 连 B站 WS / Twitch IRC，读 ini 与 auth.txt；改配置会当场重连 |
| 小人律动 | **网页**（`web/mascot.html`） | asi 只有 `feat_mascot` 开关和静态文件服务 |
| 点歌 | 两边都有（见 §八） | — |

## 六、还没做的

- `max_score.hook` / `best_score.hook` 默认常开、界面无开关。
- 多对一的入口（danmaku / songrequest）还没做联动。

## 七、验证方式

```
python launcher/check-launcher.py     # 75 条断言
```

## 八、点歌队列的归属（2026-12-06 收口）

之前是两套实现、两份文件：

| | 插件（asi） | 启动器 |
|---|---|---|
| 逻辑 | `app.cpp` 解析/排队/随机/出队 | `SongReq.cs`（同样全有，含 JpNorm） |
| 文件 | `<data>\songrequest.tsv` | `%LOCALAPPDATA%\...\songrequest.tsv` |

两份互不相通：启动器里改的队列，游戏里 / OBS 看不到。

现在的规则：**文件是唯一真值源，两边都跟着文件走。**

| 谁 | 做什么 |
|---|---|
| 插件 | 收弹幕点歌 → 改内存队列 → 写文件；打完一首 `OnSongEnded` 移除并写文件 |
| 插件 | worker 每轮查文件 mtime，变了就整份重载（`MaybeReloadQueueFromFile`） |
| 启动器 | 队列路径改成 `<data>\songrequest.tsv`，首次升级把旧 StateDir 那份复制过来 |
| 启动器 | `Snapshot()` / `Add()` 前查 mtime，变了就重载 |
| 两头 | 自己写完记录 mtime → 不会自己重载自己，也不会互相打架 |

结果：不管从哪边改，另一边一个 tick 内跟上；叠层和 OBS 读插件内存，也就同步了。

**自动出队不需要单独做**：插件 `OnSongEnded` 已经移除并写文件，启动器靠 mtime 重载跟上。
