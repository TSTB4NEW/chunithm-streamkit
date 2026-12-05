// chunithm-streamkit — tests/chat_multi_source_test.cpp
// 验证「多个弹幕源可以同时运行」：一次 StartFromIni 同时拉起 bili + twitch。
#include <cstdio>
#include <windows.h>
#include <string>
#include "chat.h"

int main() {
    csk::L().Init("tests/chat_multi.log", 2);

    // 临时 ini
    const char* path = "tests/multi.ini";
    FILE* f = fopen(path, "wb");
    if (!f) { printf("cannot write ini\n"); return 1; }
    fputs("[danmaku]\n"
          "enabled=1\n"
          "platform=bili,twitch\n"
          "[bili]\n"
          "room_id=6\n"
          "protover=1\n"
          "[twitch]\n"
          "channel=xqc\n", f);
    fclose(f);

    csk::Ini ini;
    ini.Load(path);

    int biliMsgs = 0, twMsgs = 0;
    bool ok = csk::chat::StartFromIni(ini, [&](const csk::chat::Message& m) {
        if (m.plat == csk::chat::Platform::Bili) biliMsgs++;
        else if (m.plat == csk::chat::Platform::Twitch) {
            twMsgs++;
            printf("  [twitch] <%s> %s\n", m.user.c_str(), m.text.c_str());
        }
    });

    printf("start=%d status=%s\n", ok ? 1 : 0, csk::chat::StatusJson().c_str());
    fflush(stdout);

    Sleep(7000);

    printf("after 7s: status=%s bili_msgs=%d twitch_msgs=%d\n",
           csk::chat::StatusJson().c_str(), biliMsgs, twMsgs);
    fflush(stdout);

    // 两个源都要显式停掉：std::thread 析构时若仍 joinable 会直接 terminate
    csk::chat::StopAll();
    printf("after stop: status=%s\n", csk::chat::StatusJson().c_str());
    return (ok && biliMsgs + twMsgs > 0) ? 0 : 2;
}
