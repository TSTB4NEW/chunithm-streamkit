// chunithm-streamkit — chat.h
// 多平台弹幕统一入口：把各平台的原始连接收敛成一条 Message 流。
//
//   ini ──► chat::StartFromIni(ini, sink)
//             ├─ bili   (bili.h)
//             └─ twitch (twitch.h)
//
// [danmaku] platform=bili,twitch   ← 逗号分隔；留空 = 只开 bili（老配置行为不变）
#pragma once
#include <string>
#include <vector>
#include <functional>
#include <atomic>
#include <cstdlib>
#include "ini.h"
#include "bili.h"
#include "twitch.h"

namespace csk {
namespace chat {

enum class Platform { Bili = 0, Twitch = 1 };

inline const char* Name(Platform p) {
    switch (p) {
        case Platform::Twitch: return "twitch";
        default: return "bili";
    }
}

struct Message {
    Platform    plat = Platform::Bili;
    std::string uid;      // 平台内唯一 ID
    std::string user;     // 显示名
    std::string text;     // 纯文本
    std::string color;    // #RRGGBB，可能为空
    uint64_t    ts_ms = 0;
};

using Sink = std::function<void(const Message&)>;

// 把字符串 uid 压成 unsigned（点歌队列/待选择状态用的是 unsigned）
//   B站、Twitch 的 uid 都是数字，直接转；其它平台做 FNV-1a（保证非 0）
inline unsigned UidKey(const std::string& uid) {
    if (uid.empty()) return 0;
    bool digits = true;
    for (char c : uid) {
        if (c < '0' || c > '9') { digits = false; break; }
    }
    if (digits) {
        unsigned long long v = _strtoui64(uid.c_str(), nullptr, 10);
        return (unsigned)v;
    }
    unsigned h = 2166136261u;
    for (char c : uid) {
        h ^= (unsigned char)c;
        h *= 16777619u;
    }
    return h ? h : 1u;
}

namespace detail {

inline std::string LowerStr(std::string s) {
    for (char& c : s) if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
    return s;
}

inline std::string TrimStr(const std::string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

inline std::vector<std::string> SplitList(const std::string& s) {
    std::vector<std::string> out;
    size_t p = 0;
    while (p <= s.size()) {
        size_t c = s.find(',', p);
        std::string item = TrimStr(s.substr(p, c == std::string::npos ? std::string::npos : c - p));
        if (!item.empty()) out.push_back(LowerStr(item));
        if (c == std::string::npos) break;
        p = c + 1;
    }
    return out;
}

struct Ctx {
    bool haveBili = false;
    bool haveTwitch = false;
    bool configured = false;
    bili::Config biliCfg;
    twitch::Config twCfg;
    Sink sink;
    std::function<void(const twitch::Line&)> twCb;
    std::atomic<bool> enabled{false};
};

inline Ctx& C() {
    static Ctx c;
    return c;
}

inline void StartTwitch() {
    Ctx& c = C();
    if (!c.haveTwitch || !c.twCb) return;
    if (twitch::Running()) return;
    twitch::Start(c.twCfg, c.twCb);
}

} // namespace detail

// 读 ini 启动配置里的所有平台；返回是否至少起来一个
inline bool StartFromIni(const Ini& ini, Sink sink) {
    detail::Ctx& c = detail::C();
    c.sink = std::move(sink);
    c.haveBili = c.haveTwitch = false;
    c.configured = true;

    // —— B站：新键 [bili] 优先，老的 [danmaku] room_id 兜底 ——
    std::string room = ini.Get("bili", "room_id", "");
    if (room.empty()) room = ini.Get("danmaku", "room_id", "");
    c.biliCfg.roomId = (unsigned)strtoul(room.c_str(), nullptr, 10);
    c.biliCfg.protover = atoi(ini.Get("bili", "protover",
                                      ini.Get("danmaku", "protover", "1")).c_str());
    bili::SetSendEnabled(atoi(ini.Get("danmaku", "allow_send", "0").c_str()) != 0);

    // —— Twitch ——
    c.twCfg.channel = detail::TrimStr(ini.Get("twitch", "channel", ""));
    if (!c.twCfg.channel.empty() && c.twCfg.channel[0] == '#') c.twCfg.channel.erase(0, 1);
    c.twCfg.oauth = detail::TrimStr(ini.Get("twitch", "oauth", ""));
    // 带 token 登录时 NICK 必须是 token 所属账号；没单独填就用 channel 兜底
    c.twCfg.login = detail::TrimStr(ini.Get("twitch", "login", ""));
    if (c.twCfg.login.empty()) c.twCfg.login = c.twCfg.channel;
    c.twCfg.owner = detail::LowerStr(detail::TrimStr(ini.Get("twitch", "owner", "")));

    // B站回调 → 统一 Message
    Sink sk = c.sink;
    (void)sk;
    c.twCb = [sk](const twitch::Line& l) {
        Message m;
        m.plat = Platform::Twitch;
        m.uid = l.uid;
        m.user = l.user;
        m.text = l.text;
        m.color = l.color;
        m.ts_ms = l.ts;
        if (sk) sk(m);
    };

    std::vector<std::string> plats = detail::SplitList(ini.Get("danmaku", "platform", ""));
    if (plats.empty()) plats.push_back("bili");

    bool any = false;
    for (const std::string& p : plats) {
        if (p == "bili" && !c.haveBili) {
            if (c.biliCfg.roomId == 0) {
                L().Info("danmaku: bili enabled but room_id empty, skipped");
                continue;
            }
            c.haveBili = true;
            Sink s2 = c.sink;
            bili::Start(c.biliCfg, [s2](const bili::Event& e) {
                Message m;
                m.plat = Platform::Bili;
                m.uid = std::to_string(e.uid);
                m.user = e.user;
                m.text = e.text;
                m.ts_ms = now_ms();
                if (s2) s2(m);
            });
            L().Info("danmaku: source bili up (room %u)", c.biliCfg.roomId);
            any = true;
        } else if (p == "twitch" && !c.haveTwitch) {
            if (c.twCfg.channel.empty()) {
                L().Info("danmaku: twitch enabled but channel empty, skipped");
                continue;
            }
            c.haveTwitch = true;
            detail::StartTwitch();
            L().Info("danmaku: source twitch up (#%s)", c.twCfg.channel.c_str());
            any = true;
        }
    }
    c.enabled.store(any);
    return any;
}

// 运行时总开关（/danmaku/{enable,disable,toggle} 用）
inline void SetEnabled(bool on) {
    detail::Ctx& c = detail::C();
    if (!on) {
        if (c.haveBili) bili::Stop();
        if (c.haveTwitch) twitch::Stop();
        c.enabled.store(false);
        return;
    }
    if (!c.configured) return;
    if (c.haveBili && !bili::Running()) bili::Restart();
    if (c.haveTwitch && !twitch::Running()) detail::StartTwitch();
    c.enabled.store(bili::Running() || twitch::Running());
}

inline void StopAll() { SetEnabled(false); }

// 登录成功后热更新 Twitch 配置（频道 / token / 房主），运行中会重连让新 token 生效
inline void SetTwitchAuth(const std::string& channel, const std::string& oauth,
                          const std::string& owner) {
    detail::Ctx& c = detail::C();
    if (!channel.empty()) c.twCfg.channel = channel;
    c.twCfg.oauth = oauth;
    if (!owner.empty()) c.twCfg.owner = detail::LowerStr(owner);
    if (c.haveTwitch) {
        if (twitch::Running()) twitch::Stop();
        detail::StartTwitch();
        L().Info("twitch: auth updated, reconnecting");
    }
}

inline std::string TwitchChannel() {
    return detail::C().twCfg.channel;
}

inline bool TwitchHasToken() {
    return !detail::C().twCfg.oauth.empty();
}

inline bool AnyRunning() {
    detail::Ctx& c = detail::C();
    return (c.haveBili && bili::Running()) || (c.haveTwitch && twitch::Running());
}

// —— 发送 ——
// 每个平台的登录态/限速都不一样：B站走 Cookie，Twitch 走 OAuth + IRC PRIVMSG
inline bool Send(Platform p, const std::string& text, std::string& err) {
    if (p == Platform::Twitch) return twitch::Send(text, err);
    return bili::SendDanmaku(text, err);
}

// plat: "bili" / "twitch" / "all"（空 = bili，兼容老调用）
// 返回 {"ok":bool,"sent":{"bili":true,"twitch":false},"error":{"twitch":"原因"}}
inline std::string SendJson(const std::string& plat, const std::string& text) {
    std::vector<std::string> targets;
    if (plat.empty() || plat == "bili") {
        targets.push_back("bili");
    } else if (plat == "twitch") {
        targets.push_back("twitch");
    } else if (plat == "all") {
        targets.push_back("bili");
        targets.push_back("twitch");
    } else {
        return "{\"ok\":false,\"sent\":{},\"error\":{\"_\":\"未知平台\"}}";
    }

    std::string sent = "{", errs = "{";
    bool firstSent = true, firstErr = true, anyOk = false;
    for (const std::string& t : targets) {
        std::string err;
        bool ok = (t == "twitch") ? twitch::Send(text, err) : bili::SendDanmaku(text, err);
        if (ok) anyOk = true;
        if (!firstSent) sent += ",";
        firstSent = false;
        sent += "\"" + t + "\":" + (ok ? "true" : "false");
        if (!ok) {
            if (!firstErr) errs += ",";
            firstErr = false;
            errs += "\"" + t + "\":\"" + err + "\"";
        }
    }
    sent += "}";
    errs += "}";
    return std::string("{\"ok\":") + (anyOk ? "true" : "false") +
           ",\"sent\":" + sent + ",\"error\":" + errs + "}";
}

inline std::string StatusJson() {
    detail::Ctx& c = detail::C();
    std::string s = "{";
    s += "\"bili\":" + std::string(c.haveBili && bili::Running() ? "true" : "false");
    s += ",\"twitch\":" + std::string(c.haveTwitch && twitch::Running() ? "true" : "false");
    s += "}";
    return s;
}

} // namespace chat
} // namespace csk
