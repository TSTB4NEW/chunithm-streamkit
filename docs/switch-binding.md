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
| —（没有开关） | `mate-2.50.max_score.hook` | `hook::InstallMaxScore()`，默认 1 |
| —（没有开关） | `mate-2.50.best_score.hook` | `hook::InstallBestScore()`，默认 1 |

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
| **判定数**（原先空转） | `judgecount` | `html.nojudgecount` → 只藏四个判定数那一行 |
| **显示计分方式**（原先空转） | `scoremode` = `plus`/`minus` | 叠层 SCORE 的 +/−（URL 参数优先，OBS 可单独钉） |

## 四、多对一（同一概念多个入口）

| 键 | 入口数 | 说明 |
|---|---|---|
| `feature.scoreboard` | 3 | 首页卡、计分板页总开关、设置页状态显示 |
| `feature.danmaku` | 2 | 首页直播卡、直播页总开关 |
| `danmaku.enabled` | 2 | 首页直播卡（连 feature 一起写）、直播页「弹幕接收」 |
| `songrequest.enabled` | 2 | 首页点歌卡、直播页「点歌」 |

只读同一处的入口是安全的（改了都会同步显示）；**能写同一键的入口，必须写同样的值**，否则会出现「首页关、直播页开」。

## 五、本轮修掉的两个空转

| 开关 | 之前 | 现在 |
|---|---|---|
| 判定数 | 只往预览 URL 传 `blank=judge`，启动器不保存 | 写 `ui-flags.json` 的 `judgecount`，叠层真的只藏那 4 个数 |
| 显示计分方式 | 只在预览 URL 传 `scoremode`，关窗即丢 | 写 `ui-flags.json` 的 `scoremode`；叠层读它，OBS 也跟上 |

## 六、还没做的

- `max_score.hook` / `best_score.hook` 两个钩子默认常开、界面无开关。
- 「显示最佳成绩」实际依赖 `best_score.hook`，但文案写的是"来自分数 hook"，需要改成准确表述。
- 多对一的入口（danmaku / songrequest）还没做联动：一处关，另一处不会跟着变。

## 七、验证方式

```
python launcher/check-launcher.py     # 74 条断言，含 judgecount / scoremode 结构
```
