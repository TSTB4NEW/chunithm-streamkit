// chunithm-streamkit — tests/twitch_send_test.cpp
// 端到端验证「发弹幕」：连上后往自己频道发一条，看能不能收回来。
// 用法：twitch_send_test.exe <ini路径> ["消息"]
#include <cstdio>
#include <cstdlib>
#include <windows.h>
#include "chat.h"

int main(int argc, char** argv) {
    const char* iniPath = (argc > 1) ? argv[1] : "chunithm_streamkit.ini";
    const char* text = (argc > 2) ? argv[2] : "StreamKit send test";
    csk::L().Init("tests/twitch_send.log", 2);

    csk::Ini ini;
    if (!ini.Load(iniPath)) { printf("[x] ini not found\n"); return 1; }

    int echoed = 0;
    csk::chat::StartFromIni(ini, [&](const csk::chat::Message& m) {
        if (m.plat == csk::chat::Platform::Twitch) {
            printf("  [T] <%s> %s\n", m.user.c_str(), m.text.c_str());
            if (m.text.find(text) != std::string::npos) echoed++;
        }
    });
    printf("status=%s\n", csk::chat::StatusJson().c_str());

    for (int i = 0; i < 8; ++i) { Sleep(1000); if (i == 4) break; }
    std::string json = csk::chat::SendJson("twitch", text);
    printf("send -> %s\n", json.c_str());
    fflush(stdout);

    for (int i = 0; i < 10; ++i) Sleep(1000);
    // Twitch 不一定把「自己发的」消息回显给同一条连接，所以 echoed 只作观察，
    // 不作为成败判据（用第三方匿名连接验证更可靠）。
    printf("echoed=%d (0 不代表失败，自己发的不一定回显)\n", echoed);
    fflush(stdout);
    ExitProcess(0);
}
