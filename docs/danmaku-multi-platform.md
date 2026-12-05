# 多平台弹幕接入 — 方案与实施路径（2026-12-04）

范围：**只读抓取**（弹幕 → 点歌 / 叠层）。发送、礼物、SC、粉丝团先不做。
目标顺序：**Twitch → YouTube Live → 国内平台（斗鱼 / 虎牙 → 抖音 / 快手）**。

> **进度（2026-12-04）**：M0 + M1 完成并跑通真连 —— `src/net/ws.h`、`src/chat.h`、`src/twitch.h` 落地，
> B 站迁进统一抽象，Twitch 游客只读实测收到真实弹幕。本轮只做 Twitch，YouTube 与国内平台留到后续版本。

---

## 一、现状（代码事实，不是设想）

| 位置 | 内容 |
|---|---|
| `src/bili.h`（36 KB，header-only） | 完整 B 站客户端：`detail::Api` 用 `LoadLibrary(winhttp.dll)` 动态取函数，`WinHttpWebSocketCompleteUpgrade` 完成 wss 升级，独立线程收包，brotli 解压（`brotli_dec.h`） |
| `bili::Start(Config, Callback)` / `Stop()` / `Running()` / `Restart()` | 生命周期；`Config{roomId, protover}`；`Event{uid, user, text}` |
| `src/main.cpp:431-532` | 读 `[danmaku] enabled/room_id/protover`，构造 `dmCb`（**100 行的指令解析器**：点歌 / 取消 / 1-9 选择 / 房主命令），`bili::Start(bc, dmCb)` |
| `App::AddDanmaku(user, text)` | 弹幕进环形缓冲，`/state` 的 `chat.items` 给 `web/chat.html`（1.2s 轮询） |
| `src/httpd.cpp` | `POST /danmaku/{enable,disable,toggle}`、`POST /feature/danmaku/...`、`/state` 里 `danmaku_running`、SSE 端点 |
| `config/chunithm_streamkit.ini.example:170` | `[danmaku] enabled / room_id / protover / allow_send` |
| `tests/` | 已有 `bili_ws_test.exe`、`parse_test.exe` —— 独立 exe 直连/解析测试的先例，新平台照抄这套 |

关键结论：**指令解析（dmCb）本身与平台无关**，只有 `bili::Event` 这个类型和 `uid` 的语义绑死了 B 站。
所以多平台的核心不是重写业务，而是**把「事件源」抽象出来**，业务层一行不用改。

---

## 二、架构

```
ini ──► chat::StartFromIni(app)
          │
          ├─ bili   (bili.h,  已有)  ─┐
          ├─ twitch (twitch.h, 新增)  ├─► hub.Publish(Message) ─► dmCb（原样复用）
          ├─ youtube(youtube.h,新增)  │                          └─► app.AddDanmaku(plat,user,text)
          ├─ douyu  (douyu.h, 新增)   │
          └─ huya   (huya.h,  新增)  ─┘
```

### 2.1 新增 `src/chat.h`（约 150 行）

```cpp
namespace csk { namespace chat {

enum class Platform { Bili, Twitch, YouTube, Douyu, Huya, Douyin, Kuaishou };
const char* Name(Platform);                 // "bili"/"twitch"/...

struct Message {
    Platform    plat;
    std::string uid;      // 平台内唯一 ID（B站数字串 / Twitch user-id / YT channelId）
    std::string user;     // 显示名（Twitch display-name / YT authorName）
    std::string text;     // 纯文本，指令匹配只看这个
    uint32_t    color = 0;  // 0 = 无（Twitch color / B站 弹幕颜色），前端可选
    uint64_t    ts_ms = 0;
};

using Sink = std::function<void(const Message&)>;

// 各平台源统一形状（与 bili 现有 API 对齐，便于逐个接入）
struct Source {
    bool (*start)(const std::string& iniSection, Sink);
    void (*stop)();
    bool (*running)();
};

void Register(Platform, Source);
bool StartFromIni(const std::string& iniText, Sink);   // 按 [danmaku] platform= 起多个源
void StopAll();
bool AnyRunning();
Platform ActiveMask();                                  // 给 /state 用
}}
```

### 2.2 `Message.uid` 是 `std::string`

B 站 uid 是数字，Twitch 是 `user-id` 数字串，YouTube 是 24 位 channelId，抖音是数字串。
统一用字符串，业务层比较时按 `plat + ":" + uid` 组 key。

**这是唯一会波及业务的地方**：`main.cpp` 里 `e.uid == ap->owner_uid`（房主判定）现在比的是数字。
改法：`App::owner_uid` 保留，新增 `App::owner_key`（`"bili:123"` 这种），判定改成 `OwnerKey(msg)` 比较；
ini 每平台多一个 `owner=` 字段。B 站老配置自动映射 `"bili:" + owner_uid`，行为不变。

### 2.3 线程 / 缓冲

- 每个源**一个线程**（现有 bili 就是这样；Twitch/斗鱼/虎牙都是长连接，天然一线程）
- YouTube 是 HTTP 轮询，同样独立线程 + `Sleep`/事件等待，`Stop()` 用 `std::atomic<bool>` 让线程退出
- `hub.Publish` 只在回调里加一把 `std::mutex` 写环形缓冲，不做网络 IO
- 断线重连：指数退避 `1→2→4→8→16→30s` 封顶，每次重连写 `L().Info`，连续失败 10 次停源并在 `/state` 标 `degraded`

### 2.4 从 bili.h 抽出 WebSocket 传输层（M0 必做）

`bili::detail::Api` 现在藏在 `detail` 里，Twitch/斗鱼/虎牙都要用同一套 winhttp 封装。
M0 把它提到 `src/net/ws.h`：`net::Load()`、`net::Connect(host, port, path, tls)`、`net::Upgrade()`、`net::Send/Recv`、`net::Close()`。
`bili.h` 改成 include 它，**行为零变化**（先跑一遍 B 站回归）。

---

## 三、配置

```ini
[danmaku]
enabled=1
platform=bili,twitch        ; 逗号分隔，可多开；留空 = 沿用老的 bili 行为
allow_send=0

; —— B站（老键位保留，兼容旧配置）——
room_id=
protover=3
owner_uid=

[twitch]
channel=                    ; 不带 #，例如 shroud
oauth=                      ; 留空 = 匿名只读（justinfan）
owner=                      ; 房主 login（小写）

[youtube]
video_id=                   ; 直播的 video id（watch?v= 后面那串）
mode=innertube              ; innertube（默认，无 key）| dataapi（需 api_key）
api_key=
owner=                      ; 房主 channelId 或 handle

[douyu]
room_id=
[huya]
room_id=
```

`[danmaku] platform` 为空时行为与现在完全一致 —— 保证旧用户升级不掉线。

---

## 四、Twitch（已完成 2026-12-04）

实现：`src/twitch.h`（IRC over WS，复用 `net/ws.h`），配置在 `[twitch] channel / oauth / owner`。

实测踩到的三个坑，写下来免得重犯：

1. **一条 IRC 命令必须单独一个 WebSocket 帧**。把 `NICK` + `JOIN` 拼成多行一帧发出去，
   Twitch 把整帧当成一条命令，回 `NOTICE * :Invalid NICK` 然后断开。
2. **注册分两步**：先 `CAP REQ`，等 `CAP * ACK` 再发 `NICK/JOIN`。一次性全发会收到
   `CAP * NAK`，之后连接还在但永远不会真正进频道（表现为「连上但零消息」）。
3. **匿名不用 `PASS`**。留空即可，只有发弹幕才需要 `PASS oauth:<token>`。

验证：`tests/twitch_parse_test.exe`（17 条断言，离线）全绿；
`tests/twitch_live_test.exe xqc` 实连 15 秒收到真实弹幕，display-name / user-id / 文本均正确。

### 4.1 协议（原计划，保留备查）

IRC over WebSocket，**纯文本，无握手签名，无 protobuf**，是所有平台里最简单的。

```
WSS  wss://irc-ws.chat.twitch.tv:443      （443 走 TLS，正好复用现有 upgrade 代码）
→ CAP REQ :twitch.tv/tags twitch.tv/commands
→ PASS SCHMOOPIIE            ← 匿名；有 token 时 PASS oauth:<token>
→ NICK justinfan<随机5位>
→ JOIN #<channel>
```

收包（带 tags 后）：

```
@badge-info=;badges=;color=#FF7F50;display-name=Foo;emotes=;id=<uuid>;mod=0;
room-id=123;tmi-sent-ts=1730000000000;user-id=456;user-type=
:foo!foo@foo.tmi.twitch.tv PRIVMSG #bar :点歌 天火明命
```

### 4.2 解析要点

- 一行一条，`\r\n` 分隔；可能一次 recv 里有多行 → 按行切
- `@tags ... :prefix PRIVMSG #chan :text`，text 在**最后一个** ` :` 之后（文本里含冒号不会断）
- 必须处理 `PING` → 回 `PONG :tmi.twitch.tv`（否则 ~5 分钟内被踢）
- `RECONNECT` → 主动断开重连
- `CLEARCHAT` / `CLEARMSG`（删弹幕）→ 可选，先忽略
- 字段映射：`user-id→uid`、`display-name→user`、`color→color`、`tmi-sent-ts→ts_ms`

### 4.3 匿名够不够

匿名（justinfan）能读任意公开频道，**只读场景完全够**。
只有要发弹幕才需要 OAuth（`chat:edit` + `chat:read`），而发送本期不做 → `[twitch] oauth` 可以先留空。

### 4.4 限流

- 读：无速率限制（单连接）
- 写：20 条 / 30 秒（本期不用）
- 单连接最多 JOIN 20 个频道（我们只 1 个）

### 4.5 实现步骤

1. `src/net/ws.h` 抽好，Twitch 用它连 443
2. `src/twitch.h`：`Config{channel, oauth}`、`Start/Stop/Running`，形状照抄 `bili.h`
3. 用 `tests/` 的套路写 `tests/twitch_irc_test.cpp`：喂假帧（PING/tags/私聊/多行粘包）跑解析，不联网也能测
4. 真连一次公开频道做冒烟，日志打 `twitch: joined #xxx` 和收包计数

---

## 五、YouTube Live（第二个，估 3-5 天）

### 5.1 两条路，先走内网接口

| 方案 | 鉴权 | 配额 | 结论 |
|---|---|---|---|
| **InnerTube**（`youtubei/v1/live_chat/get_live_chat`） | 无需 key，靠 `continuation` token | 无官方配额 | ✅ 主路线 |
| Data API v3（`liveChat/messages`） | API key / OAuth | 10,000 units/天，每次 5 units → **1s 轮询只够 33 分钟** | ⚠️ 只作 fallback，用户自备 key |

### 5.2 InnerTube 流程

1. `GET https://www.youtube.com/watch?v=<video_id>`（普通 GET，带 UA + `Accept-Language`）
2. 从 HTML 里抠：
   - `INNERTUBE_API_KEY`（`ytcfg.set({...})` 里的 `INNERTUBE_API_KEY`）
   - `liveChatRenderer.continuations[0].reloadContinuationData.continuation`（在 `ytInitialData` 里）
3. 循环 POST：

```
POST https://www.youtube.com/youtubei/v1/live_chat/get_live_chat?key=<apiKey>&prettyPrint=false
{"context":{"client":{"clientName":"WEB","clientVersion":"2.20240101.00.00","hl":"zh-CN","gl":"CN"}},
 "continuation":"<token>"}
```

4. 响应里取 `liveChatContinuation.actions[].addChatItemAction.item.liveChatTextMessageRenderer`：
   `authorName.simpleText`、`authorExternalChannelId`、`message.runs[].text`(拼接)、`id`、`timestampUsec`
5. 下一页 token：`continuations[0].invalidationContinuationData.continuation` 或 `timedContinuationData.continuation`（**每轮都要换**，用旧的会重复/空转）
6. 轮询间隔 1.5-3 s；拿不到新 token 就重拉 watch 页

### 5.3 风险与对策

- **PO token**：2024 起部分频道对匿名请求要求 `serviceIntegrityDimensions.poToken`。对策：失败时自动降级到「用户填 api_key 的 Data API 模式」，并在 `/state` 暴露 `youtube: degraded`
- **地区限制**：`gl`/`hl` 用 `CN/zh-CN` 可能拿不到某些直播，失败重试换 `US/en`
- **HTML 结构变动**：抠 `continuation` 的路径要容错（多写几个正则兜底 + 解析失败日志里 dump 前 2KB）

### 5.4 字段映射

`user = authorName.simpleText`（可能是 CJK / 已被折叠的 `@handle`）
`uid = authorExternalChannelId`（`UCxxxx`）
`text = runs 拼接`（注意 `emoji` 节点只有 `emojiId`，跳过或映射成短码）

---

## 六、国内平台（后续）

| 平台 | 传输 | 难点 | 估时 |
|---|---|---|---|
| **斗鱼** | wss `danmuproxy.douyu.com:8506`，STT 文本协议 | 需要 `rid`（页面 JSON）+ `gid=-9999` 进全量弹幕组；心跳 45s；`@S`/`@A` 转义 | 1-2 天 |
| **虎牙** | wss `broadcastlv.chat.huya.com:443`，Tars 二进制 | 要手写 Tars 解码（SNDR/CONTENT）；roomid + 任意 uid；心跳 60s | 2-3 天 |
| **抖音** | wss `webcast*-ws-web*.douyin.com`，protobuf | 需要 `ttwid` cookie + `X-Bogus/a_bogus` 签名（JS 算法移植）+ PushFrame→Response 解包 | 5-8 天 |
| **快手** | wss + protobuf | `__NS_sig3` 签名 + protobuf | 5-8 天 |

建议：**斗鱼 → 虎牙**先做（纯协议、无签名），抖音/快手单独排期，做完再做启动器 UI。

斗鱼包格式（备忘）：

```
[4B len][4B len][2B type=689][2B enc=0][2B rsv=0][payload][\0]   （小端）
login:    type@=loginreq/roomid@=<rid>/
join:     type@=joingroup/gid@=-9999/rid@=<rid>/
heartbeat type@=keeplive/tick@=<unix>/            每 45s
msg:      type@=chatmsg/nn@=<nick>/uid@=<uid>/txt@=<text>/...
```

---

## 七、对现有代码的改动面（按文件）

| 文件 | 改动 | 风险 |
|---|---|---|
| `src/net/ws.h`（新） | 从 `bili.h` 抽出 winhttp 封装 | 低（纯搬运，先跑 B 站回归） |
| `src/chat.h`（新） | 抽象层 + hub + ini 分发 | 低 |
| `src/twitch.h` 等（新） | 各平台源 | — |
| `src/bili.h` | 只改 include，逻辑不动 | 低 |
| `src/main.cpp` | `bili::Start` → `chat::StartFromIni`；`dmCb` 形参换 `chat::Message`；房主判定改 key | **中**（业务核心，需回归点歌全流程） |
| `src/app.h` | `AddDanmaku` 加 `plat` 参数；新增 `owner_key` | 低 |
| `src/httpd.cpp` | `/state` 的 `chat.items` 加 `plat`；`danmaku_running` → `danmaku{sources:[...]}` | 低 |
| `web/chat.html` | 可选：显示平台角标 | 低 |
| `config/*.ini.example` | 新增段 | 低 |

---

## 八、测试策略

1. **解析器单测（离线，必做）**：把真实帧存成 `tests/fixtures/*.txt`，`parse_test.exe` 跑断言（Twitch 的 PING/多行粘包/tags 缺字段、斗鱼的 STT、虎牙的 Tars）
2. **连接冒烟（在线，可选）**：`twitch_irc_test.exe --channel shroud` 跑 30s，打印收包计数
3. **回归**：接完 chat.h 后先只开 bili，验证点歌 / 1-9 选择 / 房主命令 三条链路不变
4. **多源并发**：bili + twitch 同时开，验证两条流都进 `chat.items` 且 `/state` 不卡

---

## 九、里程碑

| 阶段 | 内容 | 产出 | 估时 |
|---|---|---|---|
| **M0** | 抽 `net/ws.h` + `chat.h` + bili 接入 + ini 兼容 | 行为零变化，日志显示 `danmaku: source bili up` | 1 天 |
| **M1** | Twitch 只读 + tags + 重连 | `danmaku: source twitch up #xxx` | 2-3 天 |
| **M2** | YouTube InnerTube + fallback | 弹幕能进点歌 | 3-5 天 |
| **M3** | 斗鱼 + 虎牙 | 同上 | 3-5 天 |
| **M4** | 抖音 / 快手 | 需签名移植 | 5-8 天 / 平台 |
| **M5** | 启动器 UI（平台选择、连接状态、房主设置） | 设计稿已有直播页，按 `/state` 渲染 | 2 天 |

---

## 十、明确不做的

- 发送弹幕（各平台都要 OAuth/OAuth2，且风控不同）—— 等只读链路稳定再单独排期
- 礼物 / SC / 舰长 / 粉丝牌
- 弹幕表情图片化（只保留文本，表情用短码）
- 第三方中转服务（隐私 + 稳定性都不划算）
