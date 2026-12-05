# 弹幕源配置指南（新用户）

插件支持两个弹幕源：**B站** 和 **Twitch**，可以只开一个，也可以同时开。
所有配置都在数据目录的 `chunithm_streamkit.ini` 里，**改完要重启游戏**（插件启动时只读一次）。

- 数据目录：`<游戏目录>\bin\chunithm_streamkit\chunithm_streamkit.ini`
- 首次使用可以从 `config/chunithm_streamkit.ini.example` 复制一份

---

## 一、最小配置：只开 B 站

```ini
[feature]
danmaku=1

[danmaku]
enabled=1
room_id=123456          ; ← 改成你自己的直播间号
```

`room_id` 填**短号**也行，插件会自动解析成真实房间号。
只做叠层不需要登录；要在网页上发弹幕才需要扫码登录（`allow_send=1`）。

---

## 二、再加 Twitch

```ini
[danmaku]
enabled=1
platform=bili,twitch    ; ← 逗号分隔，两个一起开

[bili]
room_id=123456

[twitch]
channel=your_channel    ; ← 你的 Twitch 频道名，不带 #
```

- `channel` 是**频道名**（浏览器地址栏 `twitch.tv/后面那串`），不是显示昵称，大小写不敏感
- `oauth` **留空即可**：只读弹幕走游客模式（justinfan），不需要账号、不需要 Token
- 只有要「用你的账号在 Twitch 发言」才需要 OAuth，本期没做发送，所以一直留空就行

### 只开 Twitch

```ini
[danmaku]
enabled=1
platform=twitch

[twitch]
channel=your_channel
```

---

## 三、房主（谁可以删歌 / 清空队列）

```ini
[songrequest]
enabled=1
max=12

; B站：填 UID（数字）。留空 = 用扫码登录账号的 UID
owner_uid=12345678

; Twitch：填 login（小写，和频道名同一种写法）
[twitch]
owner=your_login
```

两个平台可以各配一个房主，互不影响；点歌队列是**共用一个**，谁点的都进同一个队列。

---

## 四、确认有没有连上

三个地方看：

1. **日志** `<数据目录>\logs\chunithm_streamkit.log`，出现这两行就是连上了：
   ```
   danmaku: source bili up (room 123456)
   danmaku: source twitch up (#your_channel)
   ```
2. **`http://127.0.0.1:8770/diag`** 里的 `danmaku_running` 是 `true`
3. **弹幕栏**（`chat.html`）：每条弹幕前面有平台角标 —— <kbd>B</kbd> = B站，<kbd>TW</kbd> = Twitch

然后在直播间里发一条 `点歌 曲名`，队列里出现就说明整条链路通了。

---

## 五、常见问题

| 现象 | 原因 / 处理 |
|---|---|
| 日志里没有 `source ... up` | `enabled=0`、`platform` 拼错、或对应段没填（`room_id` / `channel` 为空会被跳过，日志里有 `skipped`） |
| Twitch 连上了但一条弹幕都没有 | 频道没开播或没人在聊。换个人多的房间试；能收到 `ROOMSTATE` 就说明连上了 |
| Twitch 日志出现 `CAP * NAK` / `Invalid NICK` | 旧版本问题，已在当前版本修掉（必须一条命令一个 WS 帧、等 CAP ACK 再登录） |
| B站连上但没弹幕 | 房间没开播；或 `room_id` 填成了别人的房间 |
| 弹幕进了但点歌没反应 | `[songrequest] enabled=0`，或 `[feature] songrequest=0` |
| 房主命令没权限 | 检查 `owner_uid`（B站数字 UID）/ `[twitch] owner`（login 小写），日志里有 `owner denied` |
| 改了 ini 没生效 | 必须重启游戏（插件只在启动时读配置） |

---

## 六、运行时开关（不改配置）

| 接口 | 作用 |
|---|---|
| `POST /danmaku/enable` | 按当前 ini 重新拉起所有平台 |
| `POST /danmaku/disable` | 停掉所有平台的连接 |
| `POST /danmaku/toggle` | 上面两个的切换 |

注意这是**全局开关**：要么全开、要么全停，不是按平台单独控制。
按平台开关需要改 ini 的 `platform` 再重启。

---

## 七、以后接新平台

YouTube / 斗鱼 / 虎牙等在 `docs/danmaku-multi-platform.md` 里有排期。
接进来之后，配置仍然沿用同一套形状：`[danmaku] platform=` 加个名字，再加一个同名 ini 段。
