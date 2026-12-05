// chunithm-streamkit — net/proxy.h
// WinHTTP 默认不会读 Chrome/Clash 的"系统代理"（那是 WinINET 的设置），
// 所以 Twitch/B站 走直连时会被 TUN 的假 DNS 带偏，或者干脆被墙。
// 这里读一次 Internet Settings 的 ProxyEnable/ProxyServer，会话上显式设代理：
//   - 系统代理开着 → 走它（Clash 混合同端口），DNS 也由代理解析，不受 TUN 影响
//   - 没开 → 保持直连
// ini: [net] proxy=auto（默认）/ off / 127.0.0.1:7890
#pragma once
#include <windows.h>
#include <winhttp.h>
#include <winsock2.h>
#include <ws2tcpip.h>
#include <string>

namespace csk {
namespace net {

inline std::wstring& ProxyMode() {
    static std::wstring mode = L"auto";
    return mode;
}

inline void SetProxyMode(const std::string& m) {
    if (m.empty() || m == "auto") { ProxyMode() = L"auto"; return; }
    if (m == "off" || m == "0" || m == "direct") { ProxyMode() = L"off"; return; }
    std::wstring w(m.begin(), m.end());
    ProxyMode() = w;
}

inline bool RegStr(HKEY root, const wchar_t* sub, const wchar_t* name, std::wstring& out) {
    wchar_t buf[1024];
    DWORD cb = sizeof(buf);
    DWORD type = 0;
    if (RegGetValueW(root, sub, name, RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ, &type, buf, &cb) != ERROR_SUCCESS)
        return false;
    out.assign(buf, cb / sizeof(wchar_t));
    while (!out.empty() && out.back() == L'\0') out.pop_back();
    return true;
}

// 解析 "127.0.0.1:7890" 或 "http=127.0.0.1:7890;https=127.0.0.1:7890"
inline std::wstring PickServer(const std::wstring& raw, const wchar_t* scheme) {
    if (raw.find(L'=') == std::wstring::npos) return raw;
    std::wstring key = std::wstring(scheme) + L"=";
    size_t p = 0;
    while (p < raw.size()) {
        size_t e = raw.find(L';', p);
        std::wstring part = raw.substr(p, e == std::wstring::npos ? std::wstring::npos : e - p);
        if (part.compare(0, key.size(), key) == 0) return part.substr(key.size());
        if (e == std::wstring::npos) break;
        p = e + 1;
    }
    return L"";
}

// 本机某个端口有没有在监听（用来找 Clash / v2ray 的混合端口）
inline bool PortOpen(int port) {
    SOCKET s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == INVALID_SOCKET) return false;
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons((u_short)port);
    a.sin_addr.s_addr = inet_addr("127.0.0.1");
    bool ok = (connect(s, (sockaddr*)&a, sizeof(a)) == 0);
    closesocket(s);
    return ok;
}

// 系统代理没开时，按常见端口猜一个本机代理（Clash 7890 / Clash Verge 7897 / v2ray 10808 …）
inline std::wstring ProbeLocalProxy() {
    static const int kPorts[] = {7890, 7897, 7891, 10809, 10808, 1080, 8080};
    for (int p : kPorts) {
        if (PortOpen(p)) return L"127.0.0.1:" + std::to_wstring(p);
    }
    return L"";
}

// 按 mode + 注册表算出最终要用哪个代理（空=直连），不碰会话
inline std::wstring ResolveProxyServer() {
    static const wchar_t* kSub = L"Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings";
    std::wstring mode = ProxyMode();

    std::wstring server;
    if (mode == L"off") return L"";
    else if (mode == L"auto") {
        wchar_t en[8] = {0};
        DWORD cb = sizeof(en), type = 0;
        bool on = false;
        if (RegGetValueW(HKEY_CURRENT_USER, kSub, L"ProxyEnable",
                         RRF_RT_REG_DWORD | RRF_RT_REG_SZ, &type, en, &cb) == ERROR_SUCCESS)
            on = (type == REG_DWORD) ? (*(DWORD*)en != 0) : (en[0] == L'1');

        if (on) {
            std::wstring raw;
            if (RegStr(HKEY_CURRENT_USER, kSub, L"ProxyServer", raw)) {
                server = PickServer(raw, L"https");
                if (server.empty()) server = PickServer(raw, L"http");
                if (server.empty()) server = raw;
            }
        }
        // 系统代理没开（典型：只开 TUN 或干脆全关）→ 自己找本机代理端口
        if (server.empty()) server = ProbeLocalProxy();
    } else {
        server = mode;
    }
    return server;
}

// 给一个 WinHTTP 会话按当前设置挂上代理；返回最终用的代理串（空=直连）
inline std::wstring ApplySessionProxy(HINTERNET ses, decltype(&WinHttpSetOption) setOpt) {
    std::wstring server = ResolveProxyServer();
    if (server.empty() || !ses) return L"";

    // 系统里的 ProxyOverride（Clash/IE 设置里那串 *zhihu.com;...;192.168.*）要照抄，
    // 否则本该直连的地址也被塞进代理
    std::wstring bypass;
    {
        static const wchar_t* kSubOv = L"Software\\Microsoft\\Windows\\CurrentVersion\\Internet Settings";
        std::wstring ov;
        if (RegStr(HKEY_CURRENT_USER, kSubOv, L"ProxyOverride", ov) && !ov.empty() && ov != L"<local>") {
            bypass = ov;
        }
    }
    if (bypass.empty()) bypass = L"<local>;127.0.0.1;localhost";
    else {
        if (bypass.find(L"<local>") == std::wstring::npos) bypass = L"<local>;" + bypass;
        bypass += L";127.0.0.1;localhost";
    }
    WINHTTP_PROXY_INFO info{};
    info.dwAccessType = WINHTTP_ACCESS_TYPE_NAMED_PROXY;
    info.lpszProxy = (LPWSTR)server.c_str();
    info.lpszProxyBypass = (LPWSTR)bypass.c_str();
    if (setOpt) setOpt(ses, WINHTTP_OPTION_PROXY, &info, sizeof(info));
    return server;
}

}  // namespace net
}  // namespace csk
