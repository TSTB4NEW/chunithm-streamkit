// chunithm-streamkit — twitch.h
// Twitch 弹幕（IRC over WebSocket，游客只读）
//
// 设计要点：
//   * 匿名 justinfan，不需要账号/Token；要发弹幕才需要 oauth
//   * 纯文本协议，无 protobuf、无签名
//   * 复用 net/ws.h 的 winhttp WebSocket 封装
//   * 断线自动重连：1s → 2s → … → 30s 封顶
//
// 用法：
//   csk::twitch::Config cfg; cfg.channel = "shroud";
//   csk::twitch::Start(cfg, [](const Line& l) { ... });
//   csk::twitch::Stop();
#pragma once
#include <windows.h>
#include <string>
#include <functional>
#include <atomic>
#include <thread>
#include <mutex>
#include <vector>
#include <algorithm>
#include <cstdlib>
#include <cstdint>
#include "net/ws.h"
#include "log.h"

namespace csk {
namespace twitch {

struct Config {
    std::string channel;   // 不带 #，要收弹幕的频道
    std::string oauth;     // 空 = 匿名只读
    std::string login;     // token 所属账号的 login（带 token 登录时必须对）
    std::string owner;     // 房主 login（仅记录）
};

struct Line {
    enum Kind { Other = 0, Privmsg, Ping, Reconnect };
    int kind = Other;
    std::string uid;       // user-id（数字串）
    std::string user;      // display-name
    std::string text;
    std::string color;     // #RRGGBB，可能为空
    uint64_t ts = 0;       // tmi-sent-ts
};

using Callback = std::function<void(const Line&)>;

namespace detail {

inline std::string TrimWs(const std::string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

// IRCv3 tag 值里的转义（Twitch 只用 \s 表示空格）
inline std::string UnescapeTag(const std::string& v) {
    std::string out;
    out.reserve(v.size());
    for (size_t i = 0; i < v.size(); ++i) {
        if (v[i] == '\\' && i + 1 < v.size()) {
            char c = v[++i];
            if (c == 's') out += ' ';
            else if (c == ':') out += ';';
            else if (c == 'r') out += '\r';
            else if (c == 'n') out += '\n';
            else out += c;
        } else {
            out += v[i];
        }
    }
    return out;
}

} // namespace detail

// 单行解析（导出给单测，不依赖网络）
inline bool ParseLine(const std::string& raw, Line& out) {
    out = Line();
    std::string s = detail::TrimWs(raw);
    if (s.empty()) return false;

    size_t pos = 0;
    std::string tags;
    if (s[0] == '@') {
        size_t sp = s.find(' ');
        if (sp == std::string::npos) return false;
        tags = s.substr(1, sp - 1);
        pos = sp + 1;
        while (pos < s.size() && s[pos] == ' ') ++pos;
    }

    if (s.compare(pos, 4, "PING") == 0) { out.kind = Line::Ping; return true; }
    if (s.compare(pos, 9, "RECONNECT") == 0) { out.kind = Line::Reconnect; return true; }

    size_t pm = s.find(" PRIVMSG ", pos);
    if (pm == std::string::npos) return false;

    std::string prefix;
    if (pos < s.size() && s[pos] == ':') prefix = s.substr(pos + 1, pm - pos - 1);

    size_t colon = s.find(" :", pm);
    if (colon == std::string::npos) return false;
    out.text = s.substr(colon + 2);
    out.kind = Line::Privmsg;

    if (!prefix.empty()) {
        size_t bang = prefix.find('!');
        out.user = (bang == std::string::npos) ? prefix : prefix.substr(0, bang);
    }

    size_t p = 0;
    while (p < tags.size()) {
        size_t sep = tags.find(';', p);
        std::string kv = tags.substr(p, sep == std::string::npos ? std::string::npos : sep - p);
        size_t eq = kv.find('=');
        if (eq != std::string::npos) {
            std::string k = kv.substr(0, eq);
            std::string v = detail::UnescapeTag(kv.substr(eq + 1));
            if (k == "display-name" && !v.empty()) out.user = v;
            else if (k == "user-id") out.uid = v;
            else if (k == "color") out.color = v;
            else if (k == "tmi-sent-ts") out.ts = (uint64_t)_strtoui64(v.c_str(), nullptr, 10);
        }
        if (sep == std::string::npos) break;
        p = sep + 1;
    }
    return true;
}

namespace detail {

struct State {
    std::atomic<bool> running{false};
    std::atomic<bool> joined{false};   // 收到 001，真正进了频道
    std::mutex errMtx;
    std::string lastErr;               // "Login authentication failed" 之类
    std::thread th;
    Config cfg;
    Callback cb;
    // 发送：WinHTTP 允许同一 WS 句柄「一个 send + 一个 receive」并发，
    // 所以发送不再排队等 recv 循环（那个循环会阻塞到有数据为止）。
    std::atomic<net::Ws*> liveWs{nullptr};
    std::mutex sendMtx;
    std::atomic<DWORD> lastSendAt{0};
};
inline State& S() { static State s; return s; }

inline std::string RandomNick() {
    unsigned n = 10000 + (GetTickCount() % 80000);
    return "justinfan" + std::to_string(n);
}

inline void MainLoop() {
    State& s = S();
    int backoff = 1000;

    while (s.running.load()) {
        net::Ws ws;
        if (!ws.Open(L"irc-ws.chat.twitch.tv", 443, L"/", L"https://www.twitch.tv", nullptr)) {
            L().Info("twitch: connect failed, retry in %dms", backoff);
            Sleep((DWORD)backoff);
            backoff = std::min(backoff * 2, 30000);
            continue;
        }

        // 两步注册：先 CAP REQ，等到 ACK 再 PASS / NICK / JOIN。
        // 一次性全发的话 Twitch 回 "CAP * NAK"，之后不会真正进频道。
        if (!ws.SendText("CAP REQ :twitch.tv/tags twitch.tv/commands\r\n")) {
            ws.Close();
            Sleep((DWORD)backoff);
            continue;
        }

        bool loggedIn = false;
        auto doLogin = [&]() {
            if (loggedIn) return;
            loggedIn = true;
            // 每条命令一个 WS 帧：多行塞一帧会被 Twitch 当成一条命令，
            // 表现为 "Invalid NICK"
            // 带 token 时 NICK 必须是 token 所属账号的 login，不能用 justinfan
            std::string nick;
            if (!s.cfg.oauth.empty()) {
                ws.SendText("PASS oauth:" + s.cfg.oauth + "\r\n");
                nick = s.cfg.login.empty() ? s.cfg.channel : s.cfg.login;
            } else {
                nick = RandomNick();
            }
            ws.SendText("NICK " + nick + "\r\n");
            ws.SendText("JOIN #" + s.cfg.channel + "\r\n");
            L().Info("twitch: login sent (#%s as %s)", s.cfg.channel.c_str(), nick.c_str());
        };
        DWORD loginDeadline = GetTickCount() + 4000;

        std::string buf;
        DWORD lastPing = GetTickCount();
        s.joined.store(false);
        s.liveWs.store(&ws);
        while (s.running.load()) {
            bool timeout = false;
            if (!ws.Recv(buf, timeout)) { L().Info("twitch: connection closed"); break; }
            DWORD now = GetTickCount();
            if (!loggedIn && now > loginDeadline) doLogin();
            if (now - lastPing > 240000) {
                lastPing = now;
                ws.SendText("PING :tmi.twitch.tv\r\n");
            }
            if (timeout) continue;

            size_t nl;
            bool drop = false;
            while ((nl = buf.find("\r\n")) != std::string::npos) {
                std::string raw = buf.substr(0, nl);
                buf.erase(0, nl + 2);
                if (raw.find(" CAP ") != std::string::npos &&
                    raw.find("ACK") != std::string::npos) {
                    doLogin();
                    continue;
                }
                if (raw.find(" 001 ") != std::string::npos) {
                    L().Info("twitch: joined #%s", s.cfg.channel.c_str());
                    s.joined.store(true);
                    { std::lock_guard<std::mutex> g(s.errMtx); s.lastErr.clear(); }
                    backoff = 1000;
                    continue;
                }
                // 登录失败（token 无效 / 过期）会被服务端踢下线，这里记下来给 /twitch/state 看
                if (raw.find("Login authentication failed") != std::string::npos ||
                    raw.find("Improperly formatted auth") != std::string::npos) {
                    std::lock_guard<std::mutex> g(s.errMtx);
                    s.lastErr = "登录失败：OAuth token 无效或已过期";
                    L().Info("twitch: login failed (bad token)");
                    continue;
                }
                Line l;
                if (!ParseLine(raw, l)) {
                    L().Debug("twitch raw: %s", raw.c_str());
                    continue;
                }
                if (l.kind == Line::Ping) {
                    ws.SendText("PONG :tmi.twitch.tv\r\n");
                } else if (l.kind == Line::Reconnect) {
                    L().Info("twitch: server requested reconnect");
                    drop = true;
                    break;
                } else if (l.kind == Line::Privmsg) {
                    if (s.cb) s.cb(l);
                }
            }
            if (drop) break;
            if (buf.size() > 64 * 1024) buf.clear();   // 异常长行保护
        }
        s.liveWs.store(nullptr);
        ws.Close();
        if (s.running.load()) Sleep((DWORD)backoff);
    }
}

} // namespace detail

inline bool Start(const Config& cfg, Callback cb) {
    auto& s = detail::S();
    if (s.running.load()) return true;
    if (cfg.channel.empty()) return false;
    s.cfg = cfg;
    s.cb = std::move(cb);
    s.running.store(true);
    s.th = std::thread(&detail::MainLoop);
    return true;
}

inline void Stop() {
    auto& s = detail::S();
    s.running.store(false);
    if (s.th.joinable()) s.th.join();
}

inline bool Running() { return detail::S().running.load(); }

inline bool Joined() { return detail::S().joined.load(); }

inline std::string LastError() {
    auto& s = detail::S();
    std::lock_guard<std::mutex> g(s.errMtx);
    return s.lastErr;
}

// 运行时换 token（/twitch/token 用）：停掉旧连接，用新 token 重连
inline void SetToken(const std::string& token) {
    auto& s = detail::S();
    Config cfg = s.cfg;
    cfg.oauth = token;
    bool wasRunning = s.running.load();
    if (wasRunning) Stop();
    Start(cfg, s.cb);
}

// 发送一条弹幕。注意：Twitch 匿名（justinfan）不能发言，必须配 [twitch] oauth
inline bool Send(const std::string& text, std::string& err) {
    auto& s = detail::S();
    if (text.empty()) { err = "内容为空"; return false; }
    if (!s.running.load()) { err = "未连接"; return false; }
    if (s.cfg.oauth.empty()) { err = "未登录（Twitch 发送需要 OAuth）"; return false; }
    if (!s.joined.load()) { err = "还没进频道，稍等"; return false; }

    // Twitch 限速 20 条 / 30 秒，这里给一个保守的 1.2s 间隔
    DWORD now = GetTickCount();
    DWORD last = s.lastSendAt.load();
    if (last && now - last < 1200) { err = "发送太快，等一下"; return false; }

    net::Ws* w = s.liveWs.load();
    if (!w) { err = "连接已断开"; return false; }
    std::lock_guard<std::mutex> g(s.sendMtx);
    bool ok = w->SendText("PRIVMSG #" + s.cfg.channel + " :" + text + "\r\n");
    if (!ok) { err = "发送失败（连接已断）"; return false; }
    s.lastSendAt.store(now);
    L().Info("twitch: sent -> %s", text.c_str());
    return true;
}

} // namespace twitch
} // namespace csk
