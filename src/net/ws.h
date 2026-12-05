// chunithm-streamkit — net/ws.h
// winhttp WebSocket 薄封装：动态加载 winhttp.dll，不增加链接依赖。
// 与 bili.h 里的 detail::Api 是同一套做法；先给 twitch 用，bili 后续可以迁过来。
#pragma once
#include <windows.h>
#include <winhttp.h>
#include <string>
#include <mutex>
#include "proxy.h"

namespace csk {
namespace net {

struct Api {
    HMODULE mod = nullptr;
    decltype(&WinHttpOpen) pOpen = nullptr;
    decltype(&WinHttpConnect) pConnect = nullptr;
    decltype(&WinHttpOpenRequest) pOpenRequest = nullptr;
    decltype(&WinHttpSendRequest) pSendRequest = nullptr;
    decltype(&WinHttpReceiveResponse) pReceiveResponse = nullptr;
    decltype(&WinHttpReadData) pReadData = nullptr;
    decltype(&WinHttpQueryHeaders) pQueryHeaders = nullptr;
    decltype(&WinHttpCloseHandle) pClose = nullptr;
    decltype(&WinHttpSetOption) pSetOption = nullptr;
    decltype(&WinHttpSetTimeouts) pSetTimeouts = nullptr;
    decltype(&WinHttpWebSocketCompleteUpgrade) pWsUpgrade = nullptr;
    decltype(&WinHttpWebSocketSend) pWsSend = nullptr;
    decltype(&WinHttpWebSocketReceive) pWsRecv = nullptr;
    decltype(&WinHttpWebSocketClose) pWsClose = nullptr;

    bool Load() {
        static std::mutex m;
        std::lock_guard<std::mutex> g(m);
        if (mod) return true;
        mod = LoadLibraryA("winhttp.dll");
        if (!mod) return false;
        pOpen       = (decltype(pOpen))GetProcAddress(mod, "WinHttpOpen");
        pConnect    = (decltype(pConnect))GetProcAddress(mod, "WinHttpConnect");
        pOpenRequest= (decltype(pOpenRequest))GetProcAddress(mod, "WinHttpOpenRequest");
        pSendRequest= (decltype(pSendRequest))GetProcAddress(mod, "WinHttpSendRequest");
        pReceiveResponse = (decltype(pReceiveResponse))GetProcAddress(mod, "WinHttpReceiveResponse");
        pReadData   = (decltype(pReadData))GetProcAddress(mod, "WinHttpReadData");
        pQueryHeaders = (decltype(pQueryHeaders))GetProcAddress(mod, "WinHttpQueryHeaders");
        pClose      = (decltype(pClose))GetProcAddress(mod, "WinHttpCloseHandle");
        pSetOption  = (decltype(pSetOption))GetProcAddress(mod, "WinHttpSetOption");
        pSetTimeouts= (decltype(pSetTimeouts))GetProcAddress(mod, "WinHttpSetTimeouts");
        pWsUpgrade  = (decltype(pWsUpgrade))GetProcAddress(mod, "WinHttpWebSocketCompleteUpgrade");
        pWsSend     = (decltype(pWsSend))GetProcAddress(mod, "WinHttpWebSocketSend");
        pWsRecv     = (decltype(pWsRecv))GetProcAddress(mod, "WinHttpWebSocketReceive");
        pWsClose    = (decltype(pWsClose))GetProcAddress(mod, "WinHttpWebSocketClose");
        return pOpen && pConnect && pOpenRequest && pSendRequest && pReceiveResponse &&
               pReadData && pClose && pWsUpgrade && pWsSend && pWsRecv;
    }
};

inline Api& A() {
    static Api a;
    return a;
}

// 一条 WebSocket 连接（wss）。线程安全由调用方保证：一个连接只在一个线程里用。
class Ws {
public:
    std::wstring proxy_;   // 本连接实际用的代理（空=直连）
    Ws() = default;
    ~Ws() { Close(); }
    Ws(const Ws&) = delete;
    Ws& operator=(const Ws&) = delete;

    // origin / extraHeaders 可为空；port 通常是 443（TLS）
    bool Open(const wchar_t* host, unsigned port, const wchar_t* path,
              const wchar_t* origin, const wchar_t* extraHeaders) {
        Api& api = A();
        if (!api.Load()) return false;

        ses_ = api.pOpen(L"chunithm-streamkit/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                         WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
        if (!ses_) return false;
        // 读超时同时决定 Stop() 的响应速度：线程卡在 recv 里要能 3 秒内退出
        if (api.pSetTimeouts) api.pSetTimeouts(ses_, 3000, 3000, 3000, 3000);
        // 系统代理（Clash 等）要显式挂上，否则 WinHTTP 直连会被 TUN 的假 DNS 带偏
        proxy_ = ApplySessionProxy(ses_, api.pSetOption);

        con_ = api.pConnect(ses_, host, (INTERNET_PORT)port, 0);
        if (!con_) { Close(); return false; }

        req_ = api.pOpenRequest(con_, L"GET", path, nullptr, origin,
                                WINHTTP_DEFAULT_ACCEPT_TYPES, WINHTTP_FLAG_SECURE);
        if (!req_) { Close(); return false; }

        api.pSetOption(req_, WINHTTP_OPTION_UPGRADE_TO_WEB_SOCKET, nullptr, 0);

        std::wstring hdr;
        if (extraHeaders && *extraHeaders) hdr += extraHeaders;
        hdr += L"User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64)\r\n";

        if (!api.pSendRequest(req_, hdr.c_str(), (DWORD)-1, WINHTTP_NO_REQUEST_DATA, 0, 0, 0) ||
            !api.pReceiveResponse(req_, nullptr)) {
            Close();
            return false;
        }
        ws_ = api.pWsUpgrade(req_, 0);
        if (!ws_) { Close(); return false; }
        return true;
    }

    bool SendText(const std::string& s) {
        if (!ws_) return false;
        DWORD rc = A().pWsSend(ws_, WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE,
                               (void*)s.data(), (DWORD)s.size());
        return rc == ERROR_SUCCESS;
    }

    bool SendBinary(const void* p, size_t n) {
        if (!ws_) return false;
        DWORD rc = A().pWsSend(ws_, WINHTTP_WEB_SOCKET_BINARY_MESSAGE_BUFFER_TYPE,
                               (void*)p, (DWORD)n);
        return rc == ERROR_SUCCESS;
    }

    // 读一次（内部会把分片拼完）。
    //   返回 false → 连接已断，需要重连
    //   timeout=true  → 这轮没数据（读超时），可以继续
    bool Recv(std::string& out, bool& timeout) {
        timeout = false;
        if (!ws_) return false;
        Api& api = A();
        uint8_t buf[8192];
        for (;;) {
            DWORD got = 0;
            WINHTTP_WEB_SOCKET_BUFFER_TYPE type = WINHTTP_WEB_SOCKET_UTF8_MESSAGE_BUFFER_TYPE;
            DWORD rc = api.pWsRecv(ws_, buf, (DWORD)sizeof(buf), &got, &type);
            if (rc == ERROR_WINHTTP_TIMEOUT) { timeout = true; return true; }
            if (rc != ERROR_SUCCESS) return false;
            if (got) out.append((const char*)buf, got);
            if (type == WINHTTP_WEB_SOCKET_UTF8_FRAGMENT_BUFFER_TYPE ||
                type == WINHTTP_WEB_SOCKET_BINARY_FRAGMENT_BUFFER_TYPE) {
                continue;   // 还有分片
            }
            return true;
        }
    }

    void Close() {
        Api& api = A();
        if (ws_) { if (api.pWsClose) api.pWsClose(ws_, 1000, nullptr, 0); ws_ = nullptr; }
        if (req_) { if (api.pClose) api.pClose(req_); req_ = nullptr; }
        if (con_) { if (api.pClose) api.pClose(con_); con_ = nullptr; }
        if (ses_) { if (api.pClose) api.pClose(ses_); ses_ = nullptr; }
    }

    bool ok() const { return ws_ != nullptr; }

private:
    HINTERNET ses_ = nullptr;
    HINTERNET con_ = nullptr;
    HINTERNET req_ = nullptr;
    HINTERNET ws_  = nullptr;
};

} // namespace net
} // namespace csk
