// chunithm-streamkit — tests/danmaku_probe.cpp
// 不启动游戏，直接用 ini 跑一遍弹幕抓取：连上就打印收到的弹幕 + 状态。
// 用法：danmaku_probe.exe <ini路径> [秒数]
#include <cstdio>
#include <cstdlib>
#include <windows.h>
#include "chat.h"

int main(int argc, char** argv) {
    const char* iniPath = (argc > 1) ? argv[1] : "chunithm_streamkit.ini";
    int secs = (argc > 2) ? atoi(argv[2]) : 20;
    if (secs < 3) secs = 3;

    csk::L().Init("tests/danmaku_probe.log", 2);

    csk::Ini ini;
    if (!ini.Load(iniPath)) { printf("[x] ini not found: %s\n", iniPath); return 1; }

    printf("platform = \"%s\"\n", ini.Get("danmaku", "platform", "").c_str());
    printf("bili.room_id = \"%s\"  twitch.channel = \"%s\"  twitch.oauth = %s\n",
           ini.Get("bili", "room_id", ini.Get("danmaku", "room_id", "")).c_str(),
           ini.Get("twitch", "channel", "").c_str(),
           ini.Get("twitch", "oauth", "").empty() ? "empty" : "set");

    int bm = 0, tm = 0;
    bool ok = csk::chat::StartFromIni(ini, [&](const csk::chat::Message& m) {
        const char* p = (m.plat == csk::chat::Platform::Twitch) ? "T" : "B";
        if (m.plat == csk::chat::Platform::Twitch) tm++; else bm++;
        printf("  [%s] <%s> %s\n", p, m.user.c_str(), m.text.c_str());
        fflush(stdout);
    });
    printf("start=%d status=%s\n", ok ? 1 : 0, csk::chat::StatusJson().c_str());
    fflush(stdout);

    for (int i = 1; i <= secs; ++i) {
        Sleep(1000);
        if (i % 5 == 0) {
            printf("  ... %2ds status=%s msgs(B=%d/T=%d)\n", i, csk::chat::StatusJson().c_str(), bm, tm);
            fflush(stdout);
        }
    }

    // 不调用 StopAll：bili 的收包线程要等读超时才会退出，会让探针多挂十几秒。
    // 探针是独立进程，直接退出即可（插件里由 /danmaku/disable 负责停）。
    printf("done: bili=%d twitch=%d\n", bm, tm);
    printf("（0 条也可能是房间没开播/没人在聊，看上面 status 是否 bili/twitch 都为 true）\n");
    fflush(stdout);
    // 直接结束进程：还有 joinable 的 std::thread，正常 return 会走 std::terminate
    ExitProcess(0);
}
