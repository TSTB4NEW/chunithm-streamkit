// chunithm-streamkit — tests/chatd.cpp
// 不开游戏，单独把弹幕源 + 弹幕栏页面跑起来：
//   chatd.exe <ini路径> <web目录> [--demo]
// 访问 http://127.0.0.1:8770/chat.html 就能看到真实弹幕滚动。
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <cstdio>
#include <cstring>
#include <string>
#include <deque>
#include <mutex>
#include <thread>
#include "chat.h"

#pragma comment(lib, "ws2_32.lib")

struct Item { std::string plat, user, text; uint64_t t; };
static std::mutex g_mtx;
static std::deque<Item> g_items;
static std::string g_web;

static std::string Esc(const std::string& s) {
    std::string o;
    for (char c : s) {
        if (c == '"' || c == '\\') { o += '\\'; o += c; }
        else if ((unsigned char)c < 0x20) o += ' ';
        else o += c;
    }
    return o;
}

static void Push(const std::string& plat, const std::string& user, const std::string& text) {
    std::lock_guard<std::mutex> g(g_mtx);
    Item it{plat, user, text, GetTickCount64()};
    g_items.push_back(it);
    while (g_items.size() > 20) g_items.pop_front();
}

static std::string StateJson() {
    std::lock_guard<std::mutex> g(g_mtx);
    // 只回最近 8 条，chat.html 自己取前 5 条
    std::string s = "{\"ok\":true,\"chat\":{\"max\":8,\"items\":[";
    size_t start = g_items.size() > 8 ? g_items.size() - 8 : 0;
    bool first = true;
    for (size_t i = start; i < g_items.size(); ++i) {
        if (!first) s += ",";
        first = false;
        s += "{\"plat\":\"" + Esc(g_items[i].plat) + "\"";
        s += ",\"user\":\"" + Esc(g_items[i].user) + "\"";
        s += ",\"text\":\"" + Esc(g_items[i].text) + "\"";
        s += ",\"t\":" + std::to_string((unsigned long long)g_items[i].t) + "}";
    }
    s += "]}}";
    return s;
}

static bool ReadFileStr(const std::string& path, std::string& out) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    char buf[4096];
    size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0) out.append(buf, n);
    fclose(f);
    return true;
}

static void Respond(SOCKET s, int code, const char* type, const std::string& body) {
    char hdr[256];
    snprintf(hdr, sizeof(hdr),
             "HTTP/1.1 %d OK\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
             "Cache-Control: no-store\r\nAccess-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n",
             code, type, body.size());
    send(s, hdr, (int)strlen(hdr), 0);
    send(s, body.data(), (int)body.size(), 0);
}

static void DemoLoop() {
    static const char* users[] = {"小星星", "player_one", "夜猫", "mochi_dev", "手残党"};
    static const char* texts[] = {"这判定也太稳了吧", "点歌 天火明命 MASTER", "MISS 0 是真的吗",
                                  "点歌 World Vanquisher", "这首 AP 冲一下", "开局就全连了？"};
    int i = 0;
    for (;;) {
        Sleep(2500);
        Push((i % 2) ? "twitch" : "bili", users[i % 5], texts[i % 6]);
        ++i;
    }
}

int main(int argc, char** argv) {
    const char* iniPath = (argc > 1) ? argv[1] : "chunithm_streamkit.ini";
    g_web = (argc > 2) ? argv[2] : "web";
    bool demo = false;
    for (int i = 1; i < argc; ++i) if (strcmp(argv[i], "--demo") == 0) demo = true;

    csk::L().Init("chatd.log", 2);

    csk::Ini ini;
    if (!ini.Load(iniPath)) { printf("[x] ini not found: %s\n", iniPath); return 1; }

    csk::chat::StartFromIni(ini, [](const csk::chat::Message& m) {
        const char* p = (m.plat == csk::chat::Platform::Twitch) ? "twitch" : "bili";
        printf("  [%s] <%s> %s\n", (m.plat == csk::chat::Platform::Twitch) ? "T" : "B",
               m.user.c_str(), m.text.c_str());
        fflush(stdout);
        Push(p, m.user, m.text);
    });
    printf("sources: %s\n", csk::chat::StatusJson().c_str());
    if (demo) std::thread(DemoLoop).detach();

    WSADATA wsa;
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) { printf("[x] WSAStartup failed\n"); return 1; }
    SOCKET srv = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (srv == INVALID_SOCKET) { printf("[x] socket failed\n"); return 1; }
    int opt = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, (const char*)&opt, sizeof(opt));
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(8770);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(srv, (sockaddr*)&addr, sizeof(addr)) != 0) {
        printf("[x] bind 8770 failed (游戏是不是开着？)\n"); return 1;
    }
    listen(srv, 16);
    printf("http://127.0.0.1:8770/chat.html  (Ctrl+C 结束)\n");
    fflush(stdout);

    for (;;) {
        SOCKET c = accept(srv, nullptr, nullptr);
        if (c == INVALID_SOCKET) continue;
        char req[2048];
        int n = recv(c, req, sizeof(req) - 1, 0);
        if (n <= 0) { closesocket(c); continue; }
        req[n] = 0;
        std::string line(req);
        size_t sp1 = line.find(' ');
        size_t sp2 = line.find(' ', sp1 + 1);
        std::string path = (sp1 == std::string::npos || sp2 == std::string::npos)
                               ? "/" : line.substr(sp1 + 1, sp2 - sp1 - 1);
        size_t q = path.find('?');
        if (q != std::string::npos) path = path.substr(0, q);

        if (path == "/state" || path == "/api/state") {
            Respond(c, 200, "application/json", StateJson());
        } else if (path == "/" ) {
            Respond(c, 302, "text/html", "<a href=\"/chat.html\">chat.html</a>");
        } else if (path.find("..") != std::string::npos) {
            Respond(c, 403, "text/plain", "forbidden");
        } else if (path == "/chat.html") {
            std::string body;
            if (!ReadFileStr(g_web + "\\chat.html", body)) body = "<h1>chat.html not found</h1>";
            Respond(c, 200, "text/html; charset=utf-8", body);
        } else {
            Respond(c, 404, "text/plain", "not found");
        }
        closesocket(c);
    }
    return 0;
}
