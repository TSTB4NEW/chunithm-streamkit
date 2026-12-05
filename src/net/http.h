// chunithm-streamkit — net/http.h
// 极简 HTTPS 请求（WinHTTP，动态加载），返回状态码 + 响应体。
// 只覆盖 OAuth / REST 这种一锤子请求；长连接用 net/ws.h。
#pragma once
#include <windows.h>
#include <winhttp.h>
#include <string>
#include "ws.h"

namespace csk {
namespace net {

// method: L"GET" / L"POST"；body 为空时不带请求体
// extraHeaders 需要以 \r\n 结尾（例如 L"Content-Type: application/x-www-form-urlencoded\r\n"）
inline bool Request(const wchar_t* host, const wchar_t* method, const wchar_t* path,
                    const wchar_t* extraHeaders, const std::string& body,
                    std::string& out, DWORD& status) {
    out.clear();
    status = 0;
    Api& api = A();
    if (!api.Load()) return false;

    HINTERNET ses = api.pOpen(L"chunithm-streamkit/1.0", WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
                              WINHTTP_NO_PROXY_NAME, WINHTTP_NO_PROXY_BYPASS, 0);
    if (!ses) return false;
    if (api.pSetTimeouts) api.pSetTimeouts(ses, 8000, 8000, 8000, 8000);
    ApplySessionProxy(ses, api.pSetOption);

    HINTERNET con = api.pConnect(ses, host, 443, 0);
    HINTERNET req = con ? api.pOpenRequest(con, method, path, nullptr,
                                           WINHTTP_NO_REFERER,
                                           WINHTTP_DEFAULT_ACCEPT_TYPES,
                                           WINHTTP_FLAG_SECURE)
                        : nullptr;
    bool ok = false;
    if (req) {
        std::wstring hdr;
        if (extraHeaders && *extraHeaders) hdr += extraHeaders;
        hdr += L"User-Agent: chunithm-streamkit/1.0\r\n";

        LPVOID pdata = body.empty() ? WINHTTP_NO_REQUEST_DATA : (LPVOID)body.data();
        DWORD blen = body.empty() ? 0 : (DWORD)body.size();
        if (api.pSendRequest(req, hdr.c_str(), (DWORD)-1, pdata, blen, 0, 0) &&
            api.pReceiveResponse(req, nullptr)) {
            DWORD code = 0, sz = sizeof(code);
            api.pQueryHeaders(req, WINHTTP_QUERY_STATUS_CODE | WINHTTP_QUERY_FLAG_NUMBER,
                              WINHTTP_NO_HEADER_INDEX, &code, &sz, nullptr);
            status = code;
            char buf[4096];
            for (;;) {
                DWORD got = 0;
                if (!api.pReadData(req, buf, sizeof(buf), &got) || got == 0) break;
                out.append(buf, got);
                if (out.size() > (256 << 10)) break;
            }
            ok = true;
        }
    }
    if (req) api.pClose(req);
    if (con) api.pClose(con);
    api.pClose(ses);
    return ok;
}

// 从 JSON 里取第一个字符串值（够用即可，OAuth/Helix 的响应都很规整）
inline std::string JsonStr(const std::string& s, const char* key, size_t from = 0) {
    std::string pat = std::string("\"") + key + "\"";
    size_t p = s.find(pat, from);
    if (p == std::string::npos) return "";
    p = s.find(':', p + pat.size());
    if (p == std::string::npos) return "";
    ++p;
    while (p < s.size() && (s[p] == ' ' || s[p] == '\t')) ++p;
    if (p >= s.size() || s[p] != '"') return "";
    ++p;
    std::string o;
    while (p < s.size() && s[p] != '"') {
        if (s[p] == '\\' && p + 1 < s.size()) { o += s[p + 1]; p += 2; }
        else o += s[p++];
    }
    return o;
}

} // namespace net
} // namespace csk
