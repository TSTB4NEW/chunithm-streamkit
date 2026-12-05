// 临时探针：验证 net/proxy.h 解析出的代理，以及经它能否连上 Twitch IRC。
// 编译：zig c++ -target x86-windows-gnu -O1 -Isrc -o build_zig/proxy_ws_probe.exe tests/proxy_ws_probe.cpp -lws2_32
#include <winsock2.h>
#include <ws2tcpip.h>
#include <cstdio>
#include <string>
#include "net/ws.h"

static std::string narrow(const std::wstring& w) {
    std::string s;
    for (wchar_t c : w) s += (char)c;
    return s;
}

int main() {
    WSADATA w{};
    WSAStartup(MAKEWORD(2, 2), &w);

    std::wstring px = csk::net::ResolveProxyServer();
    printf("mode=%s resolved=%s\n", narrow(csk::net::ProxyMode()).c_str(),
           px.empty() ? "direct" : narrow(px).c_str());

    // 1) 走解析出来的代理（或直连）开一条 Twitch IRC WebSocket
    csk::net::Ws ws;
    bool open = ws.Open(L"irc-ws.chat.twitch.tv", 443, L"/", nullptr, nullptr);
    printf("ws open = %d\n", (int)open);

    if (open) {
        ws.SendText("CAP REQ :twitch.tv/tags twitch.tv/commands\r\n");
        ws.SendText("NICK justinfan99999\r\n");
        ws.SendText("JOIN #CHANNEL\r\n");
        for (int i = 0; i < 3; i++) {
            std::string msg;
            bool timeout = false;
            if (!ws.Recv(msg, timeout)) { printf("recv failed (timeout=%d)\n", (int)timeout); break; }
            std::string line = msg.substr(0, msg.find('\n'));
            printf("recv[%d]: %.160s\n", i, line.c_str());
            if (line.find("366") != std::string::npos || line.find("PING") != std::string::npos) break;
        }
    }
    return open ? 0 : 1;
}
