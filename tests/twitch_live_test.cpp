// chunithm-streamkit — tests/twitch_live_test.cpp
// 连一个公开频道跑 15 秒，验证握手 / PING-PONG / 收包。
// 用法：twitch_live_test.exe [channel]
#include <cstdio>
#include <string>
#include <windows.h>
#include "twitch.h"

int main(int argc, char** argv) {
    csk::L().Init("tests/twitch_live.log", 2);
    std::string ch = (argc > 1) ? argv[1] : "shroud";
    csk::twitch::Config cfg;
    cfg.channel = ch;
    int n = 0;
    ULONGLONG t0 = GetTickCount64();
    bool ok = csk::twitch::Start(cfg, [&](const csk::twitch::Line& l) {
        if (n < 20) printf("[%5llums] <%s> %s\n", (unsigned long long)(GetTickCount64() - t0),
                           l.user.c_str(), l.text.c_str());
        fflush(stdout);
        ++n;
    });
    printf("start=%d channel=%s\n", ok ? 1 : 0, ch.c_str());
    fflush(stdout);
    Sleep(15000);
    csk::twitch::Stop();
    printf("messages=%d\n", n);
    return ok ? 0 : 1;
}
