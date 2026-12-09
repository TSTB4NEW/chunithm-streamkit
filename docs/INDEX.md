# 文档索引（先看这份）

> 2026-12-08 · 仓库里 HANDOFF 有 20+ 份，互相有矛盾。**以本页列出的「权威」为准**，其余当历史。

## 权威（当前有效）

| 文档 | 内容 |
|---|---|
| `docs/HANDOFF-2026-12-08.md` | 总体交接：BEST 表驱动、SCORE+ 公式、账号隔离、数据流、坑 |
| `docs/patch-bytes.md` | 游戏本体四个补丁的字节对照（map / tracks / clamp / total） |
| `docs/HANDOFF-score-cur-struct.md` | SCORE+ 的 hook 结论（0x7B8336）+ 两次误判复盘 |
| `docs/HANDOFF-track-progress.md` | 曲目进度 TRACK n 的定位记录（**未完成，钩子默认关**） |
| `docs/RE-CHECKLIST.md` | CE 定位铁律与验证流程（每次加新数据前读一遍） |
| `AGENTS.md` | 开发约定：部署路径、构建、验证顺序 |

## 已过期的说法（不要再引用）

- `0x1F528` / `0x1F534` 作为 score_cur / theory 的 RVA —— 文件里根本不是 `89 4F 38`，早就废了
- "BEST 从游戏内存读" —— 已整体移除，改表驱动（best.json + plays + 账号文件）
- "SCORE+ 走公式" —— 现在优先走 hook（`0x7B8336`），公式只做兜底
- "`0x6E09DA mov [ecx+0x24C],edx` 是当前分" —— 那是通用 `(int,double,flag)` setter，抓到过 52
- `theory hook` / `best_score hook` / `harvest` —— 代码里已删除或停用

## 当前插件版本

`0.3.2`（唯一真源：`src/main.cpp` 的 `app.version`；`pack.cmd` 会把它写进发布包的 `plugin/VERSION`，
启动器用这个文件和插件 `/health` 报的版本对账，不一致时「插件设置」页出红条）；构建产物 `build_zig/chunithm_streamkit.asi`
→ 同步到 `launcher/dist/plugin/chunithm_streamkit.asi`（启动器从这里装）。
