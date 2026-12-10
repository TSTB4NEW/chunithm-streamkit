# 2.0.1

修的是 2.0.0 上线后暴露的几个真问题，**不涉及数据格式变化**，覆盖安装即可（ini 不会被覆盖）。

![启动器](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/launcher-2.0-home.png)

| 叠层 · 游玩中 | 叠层 · 待机 |
|---|---|
| ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/overlay-play.png) | ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/overlay-idle.png) |

## 安装 / 升级

1. 解压新包，双击 `ChunithmStreamkit.Launcher.exe`
2. 「游戏设置」选游戏 `bin` → 「插件设置」→ **安装 · 更新插件**
3. 从启动器点「启动游戏」

> 2.0.1 起**游戏目录里只有一个文件** `chunithm_streamkit.asi`。
> 配置搬到 `<启动器>\data\plugin-cfg\`，插件通过启动器注入的 `CSK_INI` 找到它；
> 2.0.0 留下的目录联接会在启动时自动清掉（里面本来就没有真文件）。

## 新功能

- **便携模式**：exe 同级放 `portable.txt`（或 `--portable`），状态存到 `<安装目录>\state\`，
  多份安装互不干扰，且**不再猜游戏目录**
- **多启动器共存提示**：asi 被别的启动器装过时，点安装会弹「接管并安装到当前启动器」确认
- **「点歌冷却」进界面**：直播页 → 细节开关 → 点歌 → 点歌冷却（秒，0 = 不限，改完即写 ini）
- **别名表 → 更新**：一键拉落雪 lxns 在线别名（约 1460 条），游戏运行时也会每 6 小时自动同步

## 修复

- **弹幕发不出去（HTTP 411）**：手机页 / 叠层 / 启动器转发插件三处 POST 都没带 body，被 HttpListener 直接 411
- **未指定难度的点歌不亮 PLAYING**：前端用 `song_id + 难度` 双重比对，`-1` 永远不相等；现在任意难度都算在玩，打完自动出队
- **随机点歌 `14+` 会选到 14.0**：启动器侧把 `14+` `TrimEnd('+')` 当成 14（区间 [14.0, 14.999]）；
  现在 `14+` = 14.5–15.0，且未指定难度时按「任一档命中」判断
- **等级条件解析**：全角 `１４＋／＜＞＝`、零宽字符都能识别；解析不了的数字条件直接报错，不再默默退化成任意等级
- **安装遇到悬空目录联接**报 `Could not find a part of the path`：现在会自愈（删掉死链再建）
- **任务栏图标**：窗口补了 `Form.Icon`（之前是 WinForms 默认图标）
- **别名表 0 条**：安装时本地种子 + 在线更新的文案与按钮补全

## 插件 0.3.3

- 配置定位改为 `%CSK_INI%` → `%LOCALAPPDATA%\ChunithmStreamkit\plugin-cfg\` → 老布局（游戏目录）
- 曲库没加载时点歌会明确回「曲库没加载（data_dir=…）」，不再只说“没找到”
- 随机点歌日志打出解析结果：`random request … (diff=N lv=[14.50,15.00])`

## 已知限制

- 游戏目录只剩 asi，所以**必须从启动器启动游戏**（旧 `start.bat` 快捷方式不会注入 `CSK_INI`）
- 手机页目前只有弹幕发送；手机点歌界面还没做
- 「从服务器抓取成绩」仍是实验性功能，服务器档案要自己在 `chunithm-datasync\servers.json` 里配
