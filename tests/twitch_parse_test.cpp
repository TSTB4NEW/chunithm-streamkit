// chunithm-streamkit — tests/twitch_parse_test.cpp
// Twitch IRC 行解析的离线单测（不联网）。
// 构建：zig c++ -Isrc tests/twitch_parse_test.cpp -o tests/bin/twitch_parse_test.exe
#include <cstdio>
#include <string>
#include "twitch.h"

using namespace csk;

static int g_fail = 0, g_run = 0;

static void eqs(const char* what, const std::string& got, const std::string& want) {
    ++g_run;
    if (got != want) {
        ++g_fail;
        printf("FAIL %-18s got=\"%s\" want=\"%s\"\n", what, got.c_str(), want.c_str());
    }
}
static void eqi(const char* what, long long got, long long want) {
    ++g_run;
    if (got != want) {
        ++g_fail;
        printf("FAIL %-18s got=%lld want=%lld\n", what, got, want);
    }
}

int main() {
    twitch::Line l;

    // 1) 心跳
    eqi("ping.kind", twitch::ParseLine("PING :tmi.twitch.tv", l) ? l.kind : -1, twitch::Line::Ping);

    // 2) 服务器要求重连
    eqi("reconnect.kind", twitch::ParseLine("RECONNECT", l) ? l.kind : -1, twitch::Line::Reconnect);

    // 3) 完整 tags 的消息（display-name 里 \s 要还原成空格，文本里的冒号不能截断）
    const std::string full =
        "@badge-info=;badges=;color=#FF7F50;display-name=Foo\\sBar;emotes=;id=abc;mod=0;"
        "room-id=123;tmi-sent-ts=1730000000000;user-id=456;user-type= "
        ":foo!foo@foo.tmi.twitch.tv PRIVMSG #bar :hello: world 点歌 天火明命";
    bool ok = twitch::ParseLine(full, l);
    eqi("full.ok", ok ? 1 : 0, 1);
    eqi("full.kind", l.kind, twitch::Line::Privmsg);
    eqs("full.user", l.user, "Foo Bar");
    eqs("full.uid", l.uid, "456");
    eqs("full.color", l.color, "#FF7F50");
    eqs("full.text", l.text, "hello: world 点歌 天火明命");
    eqi("full.ts", (long long)l.ts, 1730000000000LL);

    // 4) 无 tags：昵称从 prefix 里取
    ok = twitch::ParseLine(":foo!foo@foo.tmi.twitch.tv PRIVMSG #bar :hi", l);
    eqi("plain.ok", ok ? 1 : 0, 1);
    eqs("plain.user", l.user, "foo");
    eqs("plain.text", l.text, "hi");
    eqs("plain.uid", l.uid, "");

    // 5) 纯文本弹幕里的中文与空格
    ok = twitch::ParseLine(":a!a@a PRIVMSG #c :点歌  World Vanquisher", l);
    eqs("cjk.text", l.text, "点歌  World Vanquisher");

    // 6) 非聊天行（欢迎信息）返回 false
    eqi("welcome", twitch::ParseLine(":tmi.twitch.tv 001 justinfan1 :Welcome, GLHF!", l) ? 1 : 0, 0);

    // 7) 空行
    eqi("empty", twitch::ParseLine("   ", l) ? 1 : 0, 0);

    // 8) 只有 tags 没有 PRIVMSG
    eqi("tags-only", twitch::ParseLine("@color=#fff;user-id=9 :x!x@x JOIN #c", l) ? 1 : 0, 0);

    printf("\n%d checks, %d failed\n", g_run, g_fail);
    return g_fail ? 1 : 0;
}
