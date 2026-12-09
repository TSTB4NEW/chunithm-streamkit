# 2.0.0 — 启动器版

![启动器 2.0.0](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/launcher-2.0-home.png)

| 叠层 · 游玩中 | 叠层 · 待机 |
|---|---|
| ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/overlay-play.png) | ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/overlay-idle.png) |

| 皮肤页（真实页面预览） | 直播页（弹幕栏 / 点歌卡） |
|---|---|
| ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/launcher-2.0-skin.png) | ![](https://raw.githubusercontent.com/TSTB4NEW/chunithm-streamkit/main/docs/launcher-2.0-live.png) |


> **1.0.7 是纯插件时代的最后一版。** 2.0.0 起附带桌面启动器，
> **数据布局有变化，请按「解压 → 选游戏目录 → 安装」重装一次**（老配置会被迁移，不会丢）。

## 怎么装（三步）

1. 解压压缩包到任意目录（**不要解压进游戏目录**），双击 `ChunithmStreamkit.Launcher.exe`
2. 「游戏设置」→ 选中游戏的 `bin` 目录（里面有 `chusanApp.exe` 的那个）
3. 「插件设置」→ 点 **安装 · 更新插件**，然后正常启动游戏

装完**游戏目录只多两样**：

```
<游戏>\bin\chunithm_streamkit.asi          插件本体
<游戏>\bin\chunithm_streamkit\  →  <启动器>\data\plugin-cfg\   （目录联接）
```

网页素材、日志、缓存、备份都在**启动器目录**的 `data\` 下。

## 选哪个包

| 文件 | 大小 | 需要 |
|---|---|---|
| `ChunithmStreamkit-2.0.0.zip` | 4.4 MB | 机器已装 **.NET Desktop Runtime 6.0 或更高** |
| `ChunithmStreamkit-2.0.0-full.zip` | 64.7 MB | 自带运行时，解压双击即用 |

> 运行环境：Windows 10 1607+ / 11（WebView2 不支持 Win7）；游戏侧需要 ASI loader（segatools / chusanhook）。
> 本包**不附带** loader，也不修改游戏文件。

## 这版有什么

**新增桌面启动器**（WebView2 界面，和设计稿同一套 HTML/CSS）

- 仪表盘：一键启停、最近游玩、插件状态、上次运行/内存、曲库广告位
- 皮肤页：真实页面预览（适应 / 1:1 / 拖动 / 复制 / 刷新 / 演示），OBS 源地址一键复制
- 计分板：卡片级开关全部直连 ini，改动即时生效
- 直播：弹幕栏 / 点歌卡预览、平台连接、点歌开关
- 小人：皮肤列表（读 `web/mascot_index.json`）、真实页面预览、循环/偏移/速度校正
- 插件设置：版本对账（启动器 / 运行中插件 / 发布包插件，不一致出红条一键更新）、ini 参数、配置档案

**界面对齐与清理**

- 应用图标（多尺寸 ICO，含 16px 简化版）；导航改为纯文字栏
- 四块预览统一成一套控件（适应 / 1:1 / 拖动 / 复制 / 刷新）；皮肤页额外保留「演示」
- 卡头统一成「黄色短杠 + 14px 加粗」，去掉字符图标
- 修掉 SCORE 卡总开关不跟 ini 同步的问题

**体积与结构**

- 小人律动 / BPM 相关素材与工具拆到独立仓库，本仓库 `web\` 62 MB → **3.8 MB**，默认包 34 MB → **4.4 MB**

**修复**

- 卸载时勾选「连数据一起删」会被备份文件只读属性卡住（Access denied）
- 开发/测试版构建会把游戏目录的配置联结点改指到调试目录

## 已知限制

- **需要游戏侧自带 ASI loader**，包内不带
- 「从服务器抓取成绩」是实验性功能：协议靠抓包逆推，只验证过少数服务端；**服务器档案要自己在 `chunithm-datasync\servers.json` 里配**，仓库不预置任何服务器地址
- `?demo=1` 演示对局是纯计时驱动，**没有音频**
