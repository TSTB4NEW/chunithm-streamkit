# 小人律动叠层 · 交接文档

> 2026-11-27 整理。范围：`chunithm-streamkit/web/` 下与 mascot 相关的页面、素材、生成脚本。
> 插件（C++）**一行没动**，全部是网页侧实现。

---

## 1. 这是什么

OBS 里额外加一个浏览器源，显示一个按**音乐节奏跳动**的小人：

| 场景 | 行为 |
|---|---|
| 游玩中（flow 11 / `status=playing`） | 按**谱面分段 BPM** 变速，变速曲会跟着快慢 |
| 其它（菜单 / 选曲 / 结算） | 按 **GIF 原始帧时长**匀速播放 |

每个皮肤 = 一个独立源，一条 URL。没加进 OBS 的皮肤不会被请求、不占内存。

---

## 2. 页面

| 文件 | 作用 |
|---|---|
| `web/mascot.html` | **给 OBS 用的源**，透明背景，只画小人 |
| `web/mascot-cutter.html` | **动作裁剪器**：从拆好的逐帧 PNG 里框选一段，服务端合成雪碧图并存成新皮肤 |
| `web/mascot-preview.html` | 早期四宫格预览（已边缘化，面板够用） |
| `web/tempo-listen.html` | 对拍试听：游戏原曲 + 节拍器 + 小人，验证 BPM 对齐 |
| `web/tempo-demo.html` | 纯前端节奏演示（历史产物） |

### URL 参数（mascot.html）

```
?skin=act01          皮肤名（对应 mascot_<名字>.json）
?sheet=xxx           显示名与素材解耦：skin=amiya&sheet=act05
?scale=0.5           缩放
?loopBeats=2         覆盖"一个动画循环占几拍"
?speed=1.5           循环时长整体倍率（BPM 模式）
?natural=1.5         原速模式倍率
?offset=30           拍点整体偏移 ms
?mode=natural        调试：强制原速
?flow=11             调试：强制场景索引
?key=2328_0          调试：强制用某张谱的 BPM 段
?debug=1             左上角显示 mode / BPM / 循环秒数
```

---

## 3. 素材与皮肤

现役 9 个（`web/mascot_index.json` 是清单）：

| 名字 | 内容 | 帧 | 尺寸 | 循环 |
|---|---|---|---|---|
| `act01`–`act04` | 普瑞赛斯 四组动作（用户手工裁） | 8 | 480² | 2 拍 |
| `act05` | 阿米娅 收尾段（用户裁） | 8 | 480² | 2 拍 |
| `act06` | 阿米娅 正面段 | 8 | 250² | 2 拍 |
| `alice` | 爱丽丝（房间背景那张） | 4 | 236×298 | 1 拍 |
| `amiya` | 阿米娅 原版（转一圈） | 27 | 296² | 6 拍 |
| `kirby` | 卡比（像素抖动） | 15 | 350×305 | 1 拍 |

素材源：`web/mascot/`（原始雪碧图 + json，母版）、`web/frames/<名字>/`（逐帧 PNG，裁剪器用）、`web/gifs/`。

**分发产物**在 `web/` 根目录：`mascot_<名字>.webp` + `mascot_<名字>.json`。

---

## 4. 关键坑（都是踩过的）

### 4.1 插件 httpd 不支持子目录
`/mascot/xxxx` 一律 **404**。所以素材必须**平铺在 `web/` 根目录**，名字前缀 `mascot_`。
`tools/flatten_mascot.py` 负责：限宽 480px → 转 WebP → 平铺 → 生成 `mascot_index.json`。

### 4.2 拍点必须"连续相位"
早期实现按 BPM 段重新起拍 + `floor()`，加速段每段不足一拍就生成 0 个拍点 → 中段完全没声/闪。
现在：`t += 60/bpm` 连续累加。

### 4.3 循环边界才重启动画
之前每拍都 `restart`，导致"8 拍一组动作"被压进一拍疯狂抽搐。
现在：`beat % loopBeats === 0` 才从第 1 帧重来；BPM 变化只改 `animation-duration`。

### 4.4 状态轮询不能重置时钟
早期每 150ms 轮询都把 `t0` 清零 → 每秒重播 6 次 = "飞速播放"。
现在：只在**进入游玩**或**换歌**时重置；轮询 300ms。

### 4.5 原速 = GIF 原帧时长
切图脚本一度把每帧写死 20ms，导致 alice 0.08s 一圈。
现在 json 里存真实 `durations`（alice 90/80/80/90），`naturalMul` 可微调。

### 4.6 显存
720px/帧、5.5MB 总量会让游戏掉帧。现在 480px + WebP，总量 1.3MB。

---

## 5. 数据：分段 BPM

- 来源：游戏 `data\A000\music\musicXXXX\XXXX_NN.c2s` 的 `BPM` / `MET` 事件；
- 生成：`python tools/gen_tempo_map.py --build` → `web/tempo_map.json`（每首一份，取**最低难度**谱面，1699 首 / 236KB）；
- 时间换算：**固定 4 拍/小节**，BPM 逐段积分；变速段用梯形（起止 BPM 均值）减少累计误差；
- `MET` 只影响谱面显示，**不参与** tick→时间 换算（早期按拍号算时长会偏 3 倍）。

---

## 6. 生成/调试脚本

| 脚本 | 用途 |
|---|---|
| `tools/prepare_frames.py` | GIF → 逐帧 PNG（720px）+ `web/frames/index.json`；加新图：`--add 名字=路径.gif` |
| `tools/gif2sprite.py` | GIF/静图 → 横排雪碧图 + json（ffmpeg 拆帧，处理 disposal 叠影） |
| `tools/flatten_mascot.py` | 母版 → 限宽 WebP 平铺到 `web/` 根 + 索引 |
| `tools/mascot-cutter` 后端 | `serve_demo.py` 的 `POST /api/cut`：按帧区间合成新皮肤 |
| `tools/serve_demo.py` | 本地预览服务器（no-store、代理 `/state`、`/api/cut`） |
| `tools/gen_tempo_map.py` | 生成 `tempo_map.json` |
| `tools/prepare_demo_audio.py` | `.awb` → mp3（vgmstream + ffmpeg），试听用 |

工作流：**改完 web → `cmd /c deploy.cmd web` → OBS 源右键刷新**

---

## 7. OBS 设置建议

- 每个皮肤一个**浏览器源**，URL 从启动器的「小人」页复制；
- 宽高填面板里「按尺寸建源」给的真实像素，别让 OBS 缩放；
- **FPS 设 30**；勾「源不可见时关闭」；
- 背景透明，叠加位置自定。

---

## 8. 环境层面的坑（与本功能间接相关）

1. `dsh-design-audit/lib/cdp.js` 在页面打不开时会留下未处理拒绝 → **DSH 闪退**。
   已补 `loaded.catch(() => {})`，备份 `cdp.js.bak-20261123`；插件升级会覆盖，需重打。
2. 游戏里若 `/state` 显示 `plugin.version = 0.1.0`，说明跑的还是**老 ASI**（部署的是 1.0.7），
   重启游戏才会加载新版；`flow.ok=false` 时就靠 `game.status/in_game` 判断是否在游玩。

---

## 9. 待办 / 可继续

- [ ] 面板高亮"当前正在用哪个皮肤"（读取 OBS 场景信息，或手动标记）；
- [ ] 逐段校准：`tempo_map` 里变速谱仍有 ±100ms 级误差（MET 语义没完全解）；
- [ ] 只在游玩场景显示（OBS 场景切换），进一步省渲染；
- [ ] 素材体积还能再压（act01–05 都是 480²，实际显示 300px 内）。
