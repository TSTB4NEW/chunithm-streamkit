// chunithm-streamkit — twitch_auth.h
// Twitch 设备码登录（Device Code Grant）：
//   1) POST /oauth2/device            → 拿 user_code（ABCD-1234）+ 轮询间隔
//   2) 用户去 twitch.tv/activate 输码
//   3) 轮询 POST /oauth2/token        → 拿 access/refresh token
//   4) GET  helix/users               → 昵称 / 头像 / uid / login
//
// 不需要 client_secret，只需要 [twitch] client_id。
#pragma once
#include <windows.h>
#include <string>
#include <mutex>
#include <thread>
#include <atomic>
#include "net/http.h"
#include "log.h"

namespace csk {
namespace twitchauth {

struct Device {
    std::string userCode;    // ABCD-1234
    std::string verifyUri;   // https://www.twitch.tv/activate
    std::string deviceCode;  // 内部用
    int interval = 5;
};

struct User {
    std::string id;
    std::string login;
    std::string display;
    std::string avatar;
};

enum class Status { Idle = 0, Pending, Ready, Error };

struct Ctx {
    std::mutex mtx;
    Status st = Status::Idle;
    std::string err;
    std::string clientId;
    Device dev;
    User user;
    std::string access, refresh;
    bool hasNewToken = false;
    std::thread th;
    std::atomic<bool> stop{false};
};

inline Ctx& C() { static Ctx c; return c; }

inline const char* StatusText() {
    Ctx& c = C();
    std::lock_guard<std::mutex> g(c.mtx);
    switch (c.st) {
        case Status::Pending: return "pending";
        case Status::Ready:   return "ready";
        case Status::Error:   return "error";
        default:              return "idle";
    }
}

inline void Snapshot(bool& ready, Device& dev, User& user, std::string& err) {
    Ctx& c = C();
    std::lock_guard<std::mutex> g(c.mtx);
    ready = (c.st == Status::Ready);
    dev = c.dev;
    user = c.user;
    err = c.err;
}

// 从 ini 预载已保存的 token
inline void SetToken(const std::string& access, const std::string& refresh) {
    Ctx& c = C();
    std::lock_guard<std::mutex> g(c.mtx);
    c.access = access;
    c.refresh = refresh;
}

// 取出「刚拿到的新 token」（只会返回一次），供调用方写回 ini
inline bool ConsumeToken(std::string& access, std::string& refresh) {
    Ctx& c = C();
    std::lock_guard<std::mutex> g(c.mtx);
    if (!c.hasNewToken) return false;
    c.hasNewToken = false;
    access = c.access;
    refresh = c.refresh;
    return true;
}

inline std::string UrlEncode(const std::string& s) {
    static const char* hex = "0123456789ABCDEF";
    std::string o;
    for (unsigned char ch : s) {
        if ((ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') ||
            (ch >= '0' && ch <= '9') || ch == '-' || ch == '_' || ch == '.' || ch == '~') {
            o += (char)ch;
        } else {
            o += '%';
            o += hex[ch >> 4];
            o += hex[ch & 0xF];
        }
    }
    return o;
}

// 拉当前登录用户信息（拿 token 之后才能调）
inline bool FetchUser(const std::string& access, const std::string& clientId, User& u, std::string& err) {
    std::wstring hdr = L"Authorization: Bearer ";
    {
        std::wstring w(access.begin(), access.end());
        hdr += w;
    }
    hdr += L"\r\nClient-Id: ";
    {
        std::wstring w(clientId.begin(), clientId.end());
        hdr += w;
    }
    hdr += L"\r\n";

    std::string body;
    DWORD st = 0;
    if (!net::Request(L"api.twitch.tv", L"GET", L"/helix/users", hdr.c_str(), "", body, st) || st != 200) {
        err = "读取账号信息失败（HTTP " + std::to_string(st) + "）";
        return false;
    }
    std::string id = net::JsonStr(body, "id");
    std::string login = net::JsonStr(body, "login");
    std::string disp = net::JsonStr(body, "display_name");
    std::string avatar = net::JsonStr(body, "profile_image_url");
    if (id.empty() || login.empty()) { err = "账号信息为空"; return false; }
    u.id = id;
    u.login = login;
    u.display = disp.empty() ? login : disp;
    u.avatar = avatar;
    return true;
}

namespace detail {

inline std::wstring Widen(const std::string& s) {
    if (s.empty()) return L"";
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), nullptr, 0);
    std::wstring w((size_t)n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), &w[0], n);
    return w;
}

inline void PollLoop(std::string clientId, std::string deviceCode, int interval, int expiresIn) {
    Ctx& c = C();
    ULONGLONG deadline = GetTickCount64() + (ULONGLONG)expiresIn * 1000;
    int wait = interval < 5 ? 5 : interval;

    while (!c.stop.load()) {
        // 可中断的等待
        for (int i = 0; i < wait && !c.stop.load(); ++i) Sleep(1000);
        if (c.stop.load()) return;
        if (GetTickCount64() > deadline) {
            std::lock_guard<std::mutex> g(c.mtx);
            c.st = Status::Error;
            c.err = "验证码已过期，请重新获取";
            return;
        }

        std::string path = "/oauth2/token?client_id=" + UrlEncode(clientId) +
                           "&scopes=" + UrlEncode("chat:read chat:edit") +
                           "&device_code=" + UrlEncode(deviceCode) +
                           "&grant_type=" + UrlEncode("urn:ietf:params:oauth:grant-type:device_code");
        std::string body;
        DWORD st = 0;
        net::Request(L"id.twitch.tv", L"POST", Widen(path).c_str(), nullptr, "", body, st);

        std::string token = net::JsonStr(body, "access_token");
        if (st == 200 && !token.empty()) {
            std::string refresh = net::JsonStr(body, "refresh_token");
            User u;
            std::string err;
            FetchUser(token, clientId, u, err);
            std::lock_guard<std::mutex> g(c.mtx);
            c.access = token;
            c.refresh = refresh;
            c.user = u;
            c.hasNewToken = true;
            c.st = Status::Ready;
            c.err.clear();
            L().Info("twitch auth: logged in as %s (%s)", u.login.c_str(), u.id.c_str());
            return;
        }

        std::string msg = net::JsonStr(body, "message");
        if (msg == "slow_down") {
            wait += 5;
        } else if (msg == "expired_token") {
            std::lock_guard<std::mutex> g(c.mtx);
            c.st = Status::Error;
            c.err = "验证码已过期，请重新获取";
            return;
        } else if (msg != "authorization_pending" && !msg.empty()) {
            std::lock_guard<std::mutex> g(c.mtx);
            c.st = Status::Error;
            c.err = msg;
            return;
        }
    }
}

} // namespace detail

// 开始一次设备码登录；clientId 为空时直接报错
inline bool Begin(const std::string& clientId, std::string& err) {
    Ctx& c = C();
    if (clientId.empty()) { err = "未配置 [twitch] client_id"; return false; }
    if (c.th.joinable()) { c.stop.store(true); c.th.join(); }
    c.stop.store(false);

    std::string path = "/oauth2/device?client_id=" + UrlEncode(clientId) +
                       "&scopes=" + UrlEncode("chat:read chat:edit");
    std::string body;
    DWORD st = 0;
    if (!net::Request(L"id.twitch.tv", L"POST", detail::Widen(path).c_str(), nullptr, "", body, st)) {
        err = "请求设备码失败（网络）";
        return false;
    }
    std::string dc = net::JsonStr(body, "device_code");
    std::string uc = net::JsonStr(body, "user_code");
    std::string vu = net::JsonStr(body, "verification_uri");
    if (dc.empty() || uc.empty()) {
        err = net::JsonStr(body, "message");
        if (err.empty()) err = "设备码为空（HTTP " + std::to_string(st) + "）";
        return false;
    }

    int interval = 5, expires = 1800;
    // interval / expires_in 是数字，JsonStr 取不到，简单抠一下
    auto num = [&](const char* key, int def) {
        size_t p = body.find(std::string("\"") + key + "\":");
        if (p == std::string::npos) return def;
        p += std::string(key).size() + 3;
        int v = 0;
        while (p < body.size() && body[p] >= '0' && body[p] <= '9') { v = v * 10 + (body[p] - '0'); ++p; }
        return v > 0 ? v : def;
    };
    interval = num("interval", 5);
    expires = num("expires_in", 1800);

    {
        std::lock_guard<std::mutex> g(c.mtx);
        c.clientId = clientId;
        c.dev.userCode = uc;
        c.dev.verifyUri = vu.empty() ? "https://www.twitch.tv/activate" : vu;
        c.dev.deviceCode = dc;
        c.dev.interval = interval;
        c.st = Status::Pending;
        c.err.clear();
        c.hasNewToken = false;
    }
    c.th = std::thread(&detail::PollLoop, clientId, dc, interval, expires);
    L().Info("twitch auth: device code %s (interval %ds)", uc.c_str(), interval);
    return true;
}

inline void Cancel() {
    Ctx& c = C();
    c.stop.store(true);
    if (c.th.joinable()) c.th.join();
    std::lock_guard<std::mutex> g(c.mtx);
    if (c.st == Status::Pending) c.st = Status::Idle;
}

inline void Logout() {
    Cancel();
    Ctx& c = C();
    std::lock_guard<std::mutex> g(c.mtx);
    c.st = Status::Idle;
    c.access.clear();
    c.refresh.clear();
    c.user = User();
    c.err.clear();
    c.hasNewToken = false;
}

} // namespace twitchauth
} // namespace csk
