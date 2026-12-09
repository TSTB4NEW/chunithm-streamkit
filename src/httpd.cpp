// chunithm-streamkit — httpd.cpp
#include "httpd.h"
#include "app.h"
#include "util.h"
#include "log.h"
#include "dds.h"
#include "bili.h"
#include "chat.h"
#include "twitch_auth.h"
#include <cstdio>
#include <cstring>
#include <cstdlib>
#include <vector>
#include <algorithm>
#include <string>
#include <winhttp.h>
#include <psapi.h>

namespace csk {

// —— 封面缓存剪枝 ——
// 控制文件数量与总占用，超限时按最后写入时间删除最旧的
static const size_t kCacheMaxFiles = 256;
static const unsigned long long kCacheMaxBytes = 64ull * 1024 * 1024;

struct CacheEntry {
    std::string path;
    unsigned long long size;
    FILETIME write;
};

static void PruneJacketCache(const std::string& dir) {
    if (dir.empty()) return;
    static uint32_t lastPrune = 0;
    uint32_t now = now_ms();
    if (lastPrune && now - lastPrune < 60000) return;   // 60 秒节流，避免频繁列目录
    lastPrune = now;
    std::vector<CacheEntry> items;
    unsigned long long total = 0;
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA((dir + "\\*.png").c_str(), &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
        CacheEntry e;
        e.path = dir + "\\" + fd.cFileName;
        e.size = ((unsigned long long)fd.nFileSizeHigh << 32) | fd.nFileSizeLow;
        e.write = fd.ftLastWriteTime;
        total += e.size;
        items.push_back(e);
    } while (FindNextFileA(h, &fd));
    FindClose(h);

    if (items.size() <= kCacheMaxFiles && total <= kCacheMaxBytes) return;

    std::sort(items.begin(), items.end(), [](const CacheEntry& a, const CacheEntry& b) {
        return CompareFileTime(&a.write, &b.write) < 0;   // 旧的在前
    });

    size_t count = items.size();
    size_t removed = 0;
    for (size_t i = 0; i < items.size(); ++i) {
        if (count <= kCacheMaxFiles && total <= kCacheMaxBytes) break;
        if (DeleteFileA(items[i].path.c_str())) {
            total -= items[i].size;
            if (count > 0) --count;
            ++removed;
        }
    }
    if (removed) L().Info("jacket cache pruned: %zu files removed, %llu KB left",
                          removed, total / 1024);
}

static const char* kHdrJson =
    "HTTP/1.1 200 OK\r\n"
    "Content-Type: application/json; charset=utf-8\r\n"
    "Access-Control-Allow-Origin: *\r\n"
    "Cache-Control: no-store\r\n"
    "X-Content-Type-Options: nosniff\r\n";

static const char* kHdrHtml =
    "HTTP/1.1 200 OK\r\n"
    "Content-Type: text/html; charset=utf-8\r\n"
    "Access-Control-Allow-Origin: *\r\n"
    "Cache-Control: no-store\r\n"
    "X-Content-Type-Options: nosniff\r\n";

static const char* kHdrSse =
    "HTTP/1.1 200 OK\r\n"
    "Content-Type: text/event-stream\r\n"
    "Access-Control-Allow-Origin: *\r\n"
    "Cache-Control: no-store\r\n"
    "X-Content-Type-Options: nosniff\r\n"
    "Connection: keep-alive\r\n\r\n";

static const char* kHdr404 =
    "HTTP/1.1 404 Not Found\r\n"
    "Content-Type: text/plain; charset=utf-8\r\n"
    "Content-Length: 9\r\n"
    "Connection: close\r\n\r\nnot found";

static int HexVal(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static std::string UrlDecode(const std::string& s) {
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size(); ++i) {
        if (s[i] == '%' && i + 2 < s.size()) {
            int hi = HexVal(s[i + 1]), lo = HexVal(s[i + 2]);
            if (hi >= 0 && lo >= 0) {
                out += (char)((hi << 4) | lo);
                i += 2;
                continue;
            }
        }
        out += (s[i] == '+') ? ' ' : s[i];
    }
    return out;
}

static std::string IniTrim(const std::string& s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r')) --b;
    return s.substr(a, b - a);
}

static std::vector<std::string> IniLines(const std::string& text) {
    std::vector<std::string> lines;
    size_t start = 0;
    while (start <= text.size()) {
        size_t e = text.find('\n', start);
        if (e == std::string::npos) e = text.size();
        std::string line = text.substr(start, e - start);
        if (!line.empty() && line.back() == '\r') line.pop_back();
        lines.push_back(line);
        if (e == text.size()) break;
        start = e + 1;
    }
    return lines;
}

static std::string IniGet(const std::string& text, const std::string& section, const std::string& key) {
    auto lines = IniLines(text);
    bool in = false;
    for (const auto& raw : lines) {
        std::string line = IniTrim(raw);
        if (line.size() >= 2 && line.front() == '[' && line.back() == ']') {
            in = (line.substr(1, line.size() - 2) == section);
            continue;
        }
        if (!in || line.empty() || line[0] == ';' || line[0] == '#') continue;
        size_t eq = line.find('=');
        if (eq == std::string::npos) continue;
        if (IniTrim(line.substr(0, eq)) == key) return IniTrim(line.substr(eq + 1));
    }
    return "";
}

static void IniSet(std::string& text, const std::string& section, const std::string& key,
                   const std::string& value) {
    auto lines = IniLines(text);
    size_t sec = std::string::npos, end = lines.size();
    for (size_t i = 0; i < lines.size(); ++i) {
        std::string line = IniTrim(lines[i]);
        if (line.size() >= 2 && line.front() == '[' && line.back() == ']') {
            if (sec == std::string::npos && line.substr(1, line.size() - 2) == section) {
                sec = i;
            } else if (sec != std::string::npos) {
                end = i;
                break;
            }
        }
    }
    if (sec == std::string::npos) {
        if (!lines.empty() && !lines.back().empty()) lines.push_back("");
        lines.push_back("[" + section + "]");
        lines.push_back(key + "=" + value);
    } else {
        size_t found = std::string::npos;
        for (size_t i = sec + 1; i < end; ++i) {
            std::string line = IniTrim(lines[i]);
            if (line.empty() || line[0] == ';' || line[0] == '#') continue;
            size_t eq = line.find('=');
            if (eq != std::string::npos && IniTrim(line.substr(0, eq)) == key) {
                found = i;
                break;
            }
        }
        if (found != std::string::npos) lines[found] = key + "=" + value;
        else lines.insert(lines.begin() + (std::ptrdiff_t)end, key + "=" + value);
    }
    text.clear();
    for (size_t i = 0; i < lines.size(); ++i) {
        if (i) text += "\n";
        text += lines[i];
    }
    text += "\n";
}

static bool ReadTextFile(const std::string& path, std::string& out) {
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (n < 0 || n > (1 << 20)) { fclose(f); return false; }
    out.resize((size_t)n);
    if (n > 0 && fread(&out[0], 1, (size_t)n, f) != (size_t)n) out.clear();
    fclose(f);
    return true;
}

static bool WriteTextAtomic(const std::string& path, const std::string& text) {
    std::string tmp = path + ".tmp";
    FILE* f = fopen(tmp.c_str(), "wb");
    if (!f) return false;
    bool ok = fwrite(text.data(), 1, text.size(), f) == text.size();
    fclose(f);
    if (!ok) { DeleteFileA(tmp.c_str()); return false; }
    return MoveFileExA(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING) != 0;
}

static std::string QueryParam(const std::string& path, const char* key) {
    size_t q = path.find('?');
    if (q == std::string::npos) return "";
    std::string query = path.substr(q + 1);
    std::string k = std::string(key) + "=";
    size_t p = 0;
    while ((p = query.find(k, p)) != std::string::npos) {
        if (p == 0 || query[p - 1] == '&') {
            size_t e = query.find('&', p);
            if (e == std::string::npos) e = query.size();
            return UrlDecode(query.substr(p + k.size(), e - p - k.size()));
        }
        p += k.size();
    }
    return "";
}

bool HttpServer::Start(uint16_t port, const std::string& host, const std::string& webRoot) {
    web_root_ = webRoot;
    WSADATA w;
    if (WSAStartup(MAKEWORD(2, 2), &w) != 0) {
        L().Info("http: WSAStartup failed");
        return false;
    }
    listen_ = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (listen_ == INVALID_SOCKET) {
        L().Info("http: socket() failed");
        return false;
    }
    BOOL reuse = TRUE;
    setsockopt(listen_, SOL_SOCKET, SO_REUSEADDR, (const char*)&reuse, sizeof(reuse));
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = inet_addr(host.c_str());
    if (host == "0.0.0.0" || host == "*" || host.empty()) {
        a.sin_addr.s_addr = htonl(INADDR_ANY);
    } else if (a.sin_addr.s_addr == INADDR_NONE) {
        a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    }
    a.sin_port = htons(port);
    if (bind(listen_, (sockaddr*)&a, sizeof(a)) == SOCKET_ERROR) {
        L().Info("http: bind %s:%u failed (err %d)", host.c_str(), port, WSAGetLastError());
        closesocket(listen_);
        listen_ = INVALID_SOCKET;
        return false;
    }
    if (listen(listen_, 8) == SOCKET_ERROR) {
        closesocket(listen_);
        listen_ = INVALID_SOCKET;
        return false;
    }
    running_ = true;
    accept_thread_ = std::thread(&HttpServer::AcceptLoop, this);
    L().Info("http server on http://%s:%u/", host.c_str(), port);
    return true;
}

void HttpServer::Stop() {
    if (!running_.exchange(false)) return;
    if (listen_ != INVALID_SOCKET) {
        closesocket(listen_);
        listen_ = INVALID_SOCKET;
    }
    {
        std::lock_guard<std::mutex> g(clients_mtx_);
        for (SOCKET c : clients_) {
            shutdown(c, SD_BOTH);
            closesocket(c);
        }
        clients_.clear();
    }
    if (accept_thread_.joinable()) accept_thread_.join();
}

void HttpServer::AcceptLoop() {
    while (running_.load()) {
        SOCKET c = accept(listen_, nullptr, nullptr);
        if (c == INVALID_SOCKET) {
            if (!running_.load()) break;
            Sleep(100);
            continue;
        }
        std::thread(&HttpServer::ClientLoop, this, c).detach();
    }
}

void HttpServer::RegisterClient(SOCKET s) {
    std::lock_guard<std::mutex> g(clients_mtx_);
    clients_.push_back(s);
}
void HttpServer::UnregisterClient(SOCKET s) {
    std::lock_guard<std::mutex> g(clients_mtx_);
    for (size_t i = 0; i < clients_.size(); ++i) {
        if (clients_[i] == s) { clients_.erase(clients_.begin() + i); break; }
    }
}

void HttpServer::SendAll(SOCKET s, const char* b, size_t n) {
    size_t t = 0;
    while (t < n) {
        int k = send(s, b + t, (int)(n - t), 0);
        if (k <= 0) break;
        t += (size_t)k;
    }
}

bool HttpServer::ReadRequest(SOCKET s, std::string& out) {
    int timeoutMs = 1000;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, (const char*)&timeoutMs, sizeof(timeoutMs));
    char buf[2048];
    int tries = 5;
    while (tries-- > 0 && running_.load()) {
        int n = recv(s, buf, sizeof(buf) - 1, 0);
        if (n <= 0) return false;
        buf[n] = 0;
        out += buf;
        if (out.size() > 16384) return false;
        if (out.find("\r\n\r\n") != std::string::npos) return true;
    }
    return false;
}


// —— 手机端授权：一次性配对码 ——
// 局域网观众必须先访问 /pair?k=<token> 拿到 cookie 才能看叠层、点歌。
// token 只存在内存里，插件卸载（退出游戏）即失效。
namespace {
std::mutex g_sessMtx;
std::string g_sessToken;
std::vector<std::string> g_sessDevices;   // 已授权设备 id，最多 kMaxDevices
const size_t kMaxDevices = 2;

std::string MakeToken() {
    static const char* hex = "0123456789abcdef";
    std::string t;
    t.reserve(16);
    unsigned seed = (unsigned)(GetTickCount64() ^ (uintptr_t)&t);
    for (int i = 0; i < 16; ++i) {
        seed = seed * 1103515245u + 12345u;
        t += hex[(seed >> 16) & 0xF];
    }
    return t;
}

std::string SessionToken() {
    std::lock_guard<std::mutex> g(g_sessMtx);
    if (g_sessToken.empty()) g_sessToken = MakeToken();
    return g_sessToken;
}

std::string RotateSession() {
    std::lock_guard<std::mutex> g(g_sessMtx);
    g_sessToken = MakeToken();
    g_sessDevices.clear();
    return g_sessToken;
}

// 扫码配对：发一张设备票；超过 2 台时踢掉最早那台
std::string PairDevice() {
    std::lock_guard<std::mutex> g(g_sessMtx);
    std::string id = MakeToken();
    if (g_sessDevices.size() >= kMaxDevices) g_sessDevices.erase(g_sessDevices.begin());
    g_sessDevices.push_back(id);
    return id;
}

size_t PairedCount() {
    std::lock_guard<std::mutex> g(g_sessMtx);
    return g_sessDevices.size();
}

bool DeviceAuthorized(const std::string& headers) {
    std::lock_guard<std::mutex> g(g_sessMtx);
    std::string key = "csk_dev=";
    size_t p = headers.find(key);
    if (p == std::string::npos) return false;
    size_t e = p + key.size();
    size_t end = headers.find_first_of(";\r\n ", e);
    std::string id = headers.substr(e, end == std::string::npos ? std::string::npos : end - e);
    for (auto& d : g_sessDevices)
        if (d == id) return true;
    return false;
}

bool QueryTokenOk(const std::string& path) {
    std::string tok = SessionToken();
    std::string q = "k=" + tok;
    size_t p = path.find('?');
    return p != std::string::npos && path.find(q, p) != std::string::npos;
}

bool RequestHasToken(const std::string& headers, const std::string& path) {
    return DeviceAuthorized(headers) || QueryTokenOk(path);
}
}  // namespace

void HttpServer::ServeResponse(SOCKET s, const std::string& path, const std::string& method,
                              const std::string& reqHeaders) {
    App& app = App::Get();
    // 登录 / 调试 / 布局接口只允许本机访问；局域网仅开放叠加层与点歌交互
    bool localPeer = true;
    sockaddr_in peer{};
    int peerLen = sizeof(peer);
    if (getpeername(s, (sockaddr*)&peer, &peerLen) == 0)
        localPeer = (peer.sin_addr.s_addr == htonl(INADDR_LOOPBACK));
    if (!localPeer &&
        (path.rfind("/bili/", 0) == 0 || path == "/login.html" ||
         path.rfind("/debug", 0) == 0 || path.rfind("/layout", 0) == 0 ||
         path.rfind("/diag", 0) == 0 || path.rfind("/config", 0) == 0 ||
         path.rfind("/danmaku/", 0) == 0 || path.rfind("/feature/", 0) == 0 ||
         path.rfind("/select", 0) == 0)) {
        const char* body = "{\"ok\":false,\"error\":\"local only\"}";
        char hdr[160];
        snprintf(hdr, sizeof(hdr),
                 "HTTP/1.1 403 Forbidden\r\nContent-Type: application/json\r\n"
                 "Access-Control-Allow-Origin: *\r\nContent-Length: %zu\r\n"
                 "Connection: close\r\n\r\n", strlen(body));
        SendAll(s, hdr, strlen(hdr));
        SendAll(s, body, strlen(body));
        return;
    }
    // 手机扫码配对：/pair?k=<token>  -> 写 cookie 并跳首页
    if (path.rfind("/pair", 0) == 0) {
        if (!app.scoreboard.load()) {
            const char* body = "<!doctype html><meta charset=utf-8>"
                "<meta name=viewport content='width=device-width,initial-scale=1'>"
                "<body style='font:15px/1.8 system-ui;background:#0f1117;color:#e8eaf2;"
                "padding:56px 24px;text-align:center'>"
                "<h3>计分板未开启</h3><p style='color:#8b93a7'>请在启动器里打开「插件」和「计分板」后再扫码。</p>";
            char hdr[200];
            snprintf(hdr, sizeof(hdr),
                     "HTTP/1.1 403 Forbidden\r\nContent-Type: text/html; charset=utf-8\r\n"
                     "Content-Length: %zu\r\nConnection: close\r\n\r\n", strlen(body));
            SendAll(s, hdr, strlen(hdr));
            SendAll(s, body, strlen(body));
            closesocket(s);
            return;
        }
        if (QueryTokenOk(path)) {
            std::string dev = PairDevice();
            std::string hdr = "HTTP/1.1 302 Found\r\nLocation: /mobile.html\r\n"
                              "Set-Cookie: csk_dev=" + dev + "; Path=/; HttpOnly; SameSite=Lax\r\n"
                              "Content-Length: 0\r\nConnection: close\r\n\r\n";
            SendAll(s, hdr.c_str(), hdr.size());
        } else {
            const char* body = "<!doctype html><meta charset=utf-8>"
                "<body style='font:15px/1.7 system-ui;padding:40px;text-align:center'>"
                "<h3>授权码无效</h3><p>请在启动器里重新生成手机授权码后再扫码。</p>";
            char hdr[200];
            snprintf(hdr, sizeof(hdr),
                     "HTTP/1.1 401 Unauthorized\r\nContent-Type: text/html; charset=utf-8\r\n"
                     "Content-Length: %zu\r\nConnection: close\r\n\r\n", strlen(body));
            SendAll(s, hdr, strlen(hdr));
            SendAll(s, body, strlen(body));
        }
        closesocket(s);
        return;
    }

    // 本机：读取 / 重置当前的手机授权码
    if (path.rfind("/session", 0) == 0) {
        if (method == "POST" && path.rfind("/session/rotate", 0) == 0) RotateSession();
        std::string tok = SessionToken();
        char buf[160];
        snprintf(buf, sizeof(buf), "{\"token\":\"%s\",\"paired\":%zu,\"max\":%zu}",
                 tok.c_str(), PairedCount(), kMaxDevices);
        std::string body = buf;
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        closesocket(s);
        return;
    }

    // 局域网：观众页面/接口需要先配对（cookie），否则给提示页
    if (!localPeer) {
        bool viewer = (path == "/" || path.rfind("/index.html", 0) == 0 ||
                       path.rfind("/chat.html", 0) == 0 || path.rfind("/mascot.html", 0) == 0 ||
                       path.rfind("/mobile.html", 0) == 0 ||
                       path == "/state" || path.rfind("/state?", 0) == 0 ||
                       path.rfind("/queue/", 0) == 0 || path.rfind("/pending/", 0) == 0 ||
                       path.rfind("/jacket/", 0) == 0 || path.rfind("/board.html", 0) == 0);
        if (viewer && !RequestHasToken(reqHeaders, path)) {
            if (path.rfind("/state", 0) == 0 || path.rfind("/queue/", 0) == 0 ||
                path.rfind("/pending/", 0) == 0) {
                const char* jb = "{\"ok\":false,\"error\":\"unauthorized\",\"hint\":\"请在启动器里生成手机授权码并扫码\"}";
                char hdr[200];
                snprintf(hdr, sizeof(hdr),
                         "HTTP/1.1 401 Unauthorized\r\nContent-Type: application/json\r\n"
                         "Access-Control-Allow-Origin: *\r\nContent-Length: %zu\r\n"
                         "Connection: close\r\n\r\n", strlen(jb));
                SendAll(s, hdr, strlen(hdr));
                SendAll(s, jb, strlen(jb));
            } else {
                const char* body = "<!doctype html><meta charset=utf-8>"
                    "<meta name=viewport content='width=device-width,initial-scale=1'>"
                    "<body style='font:15px/1.8 system-ui;background:#0f1117;color:#e8eaf2;"
                    "padding:56px 24px;text-align:center'>"
                    "<div style='font-size:34px'>\xF0\x9F\x94\x92</div>"
                    "<h3 style='margin:10px 0 6px'>需要授权</h3>"
                    "<p style='color:#8b93a7'>请扫描启动器里「手机授权」的二维码后再打开本页。</p>";
                char hdr[200];
                snprintf(hdr, sizeof(hdr),
                         "HTTP/1.1 401 Unauthorized\r\nContent-Type: text/html; charset=utf-8\r\n"
                         "Content-Length: %zu\r\nConnection: close\r\n\r\n", strlen(body));
                SendAll(s, hdr, strlen(hdr));
                SendAll(s, body, strlen(body));
            }
            closesocket(s);
            return;
        }
    }

    if (path == "/state" || path == "/state/") {
        std::string body = app.BuildStateJson(true);
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    // 本机网卡清单：给启动器挑一个手机能连上的地址（跳过虚拟网卡）
    if (path.rfind("/net/info", 0) == 0) {
        std::string body = app.BuildNetInfoJson();
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    if (path == "/health" || path == "/health/") {
        std::string body = app.BuildHealthJson();
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    if (path.rfind("/diag", 0) == 0) {
        std::string body = "{\"ok\":true,\"version\":\"" + app.version +
            "\",\"requests\":" + (app.request_enabled.load() ? "true" : "false") +
            ",\"danmaku_running\":" + (chat::AnyRunning() ? "true" : "false") +
            ",\"send_enabled\":" + (bili::SendEnabled().load() ? "true" : "false") +
            ",\"room\":" + std::to_string(bili::CurrentRoomId()) +
            ",\"logged_in\":" + (bili::HasAuth() ? "true" : "false") +
            ",\"uid\":" + std::to_string(bili::CurrentUid()) +
            ",\"db\":" + std::to_string(app.db.size()) +
            ",\"aliases\":" + std::to_string(app.db.AliasCount());
        // 能应答就说明 ASI 已经被 loader 装进游戏进程了
        body += ",\"loaded\":true";
        body += ",\"data_dir\":\"" + json_escape(app.data_dir) + "\"";
        body += ",\"hooks\":{";
        body += "\"score\":" + std::string(app.hook_score ? "true" : "false");
        body += ",\"combo\":" + std::string(app.hook_combo ? "true" : "false");
        body += ",\"song\":" + std::string(app.hook_song ? "true" : "false");
        body += ",\"diff\":" + std::string(app.hook_diff ? "true" : "false");
        body += ",\"max_score\":" + std::string(app.hook_maxscore ? "true" : "false");
        body += ",\"best_score\":" + std::string(app.hook_bestscore ? "true" : "false");
        body += ",\"fastlate\":" + std::string(app.hook_fastlate ? "true" : "false");
        body += "}";
        // 关键三项：分数、曲目、难度。缺任何一个叠层都会显示不全。
        const bool coreHooksOk = app.hook_score && app.hook_song && app.hook_diff;
        body += ",\"hooks_ok\":" + std::string(coreHooksOk ? "true" : "false");
        {
            PROCESS_MEMORY_COUNTERS_EX pmc{};
            if (GetProcessMemoryInfo(GetCurrentProcess(),
                                     reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&pmc),
                                     sizeof(pmc))) {
                body += ",\"mem\":{\"working_mb\":" +
                        std::to_string(pmc.WorkingSetSize / 1048576ull) +
                        ",\"private_mb\":" + std::to_string(pmc.PrivateUsage / 1048576ull) +
                        ",\"peak_mb\":" + std::to_string(pmc.PeakWorkingSetSize / 1048576ull) + "}";
            }
        }
        body += "}";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    if (path.rfind("/config", 0) == 0 && method != "POST") {
        std::string text, host, port, dm, room, send, req;
        if (ReadTextFile(app.config_path, text)) {
            host = IniGet(text, "server", "host");
            port = IniGet(text, "server", "port");
            dm = IniGet(text, "danmaku", "enabled");
            room = IniGet(text, "danmaku", "room_id");
            send = IniGet(text, "danmaku", "allow_send");
            req = IniGet(text, "songrequest", "enabled");
        }
        std::string body = "{\"ok\":true,\"host\":\"" + host +
            "\",\"port\":" + (port.empty() ? "8770" : port) +
            ",\"danmaku\":" + (dm == "1" ? "true" : "false") +
            ",\"room\":\"" + room + "\"" +
            ",\"send\":" + (send == "1" ? "true" : "false") +
            ",\"requests\":" + (req == "1" ? "true" : "false") + "}";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    if (path.rfind("/config/save", 0) == 0 && method == "POST") {
        std::string host = QueryParam(path, "host");
        std::string portS = QueryParam(path, "port");
        std::string dm = QueryParam(path, "danmaku");
        std::string room = QueryParam(path, "room");
        std::string send = QueryParam(path, "send");
        std::string req = QueryParam(path, "requests");
        int port = atoi(portS.c_str());
        bool ok = !app.config_path.empty() && !host.empty() && port >= 1 && port <= 65535 &&
                  inet_addr(host.c_str()) != INADDR_NONE &&
                  (dm == "0" || dm == "1") && (send == "0" || send == "1") &&
                  (req == "0" || req == "1");
        std::string err;
        if (!ok) err = "参数不合法";
        if (ok) {
            std::string text;
            if (!ReadTextFile(app.config_path, text)) {
                ok = false;
                err = "读取 ini 失败";
            } else {
                IniSet(text, "server", "host", host);
                IniSet(text, "server", "port", std::to_string(port));
                IniSet(text, "danmaku", "enabled", dm);
                IniSet(text, "danmaku", "room_id", room);
                IniSet(text, "danmaku", "allow_send", send);
                IniSet(text, "songrequest", "enabled", req);
                if (!WriteTextAtomic(app.config_path, text)) {
                    ok = false;
                    err = "写入 ini 失败";
                } else {
                    L().Info("config saved from setup page");
                }
            }
        }
        std::string body = ok ? "{\"ok\":true}" : ("{\"ok\":false,\"error\":\"" + err + "\"}");
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }

    // —— RE 探针：找「谁持有当前曲目对象」并对内存做 A/B 差分（只为定位选中索引）——
    //   /probe?mode=owners   列出指向 song 对象的指针（= 持有它的结构，候选场景对象）
    //   /probe?mode=snap&tag=a   对这些结构周边 0x800 字节做快照
    //   /probe?mode=diff&tag=a   与快照比，列出变化的 dword（移动一次光标后调用）
    if (path.rfind("/probe", 0) == 0) {
        static std::mutex pmtx;
        static std::vector<std::pair<uintptr_t, uint32_t>> snap;
        static std::vector<uintptr_t> owners;
        std::string mode = QueryParam(path, "mode");
        std::string body = "{\"ok\":true";
        std::lock_guard<std::mutex> g(pmtx);
        uint32_t obj = hook::SongPtr();
        body += ",\"obj\":" + std::to_string(obj);
        if (mode == "owners") {
            owners.clear();
            uint32_t want = obj;
            if (want) {
                std::vector<uint8_t> buf(1 << 20);
                uintptr_t cur = 0x10000;
                while (cur < 0x7FFF0000 && owners.size() < 24) {
                    MEMORY_BASIC_INFORMATION mbi{};
                    if (!VirtualQuery((LPCVOID)cur, &mbi, sizeof(mbi))) break;
                    uintptr_t base = (uintptr_t)mbi.BaseAddress;
                    size_t size = mbi.RegionSize;
                    if (!size) break;
                    uintptr_t next = base + size;
                    bool writable = (mbi.Protect & 0xFF) == PAGE_READWRITE ||
                                    (mbi.Protect & 0xFF) == PAGE_WRITECOPY;
                    if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE && writable &&
                        size <= (64u << 20)) {
                        for (size_t off = 0; off < size && owners.size() < 24; off += 1 << 20) {
                            size_t n = (size - off < buf.size()) ? (size - off) : buf.size();
                            if (!SafeRead(base + off, buf.data(), n)) break;
                            for (size_t i = 0; i + 4 <= n; i += 4) {
                                uint32_t v = 0;
                                memcpy(&v, buf.data() + i, 4);
                                if (v != want) continue;
                                uintptr_t hit = base + off + i;
                                owners.push_back(hit);
                                if (owners.size() >= 24) break;
                            }
                        }
                    }
                    cur = next;
                }
            }
            body += ",\"owners\":[";
            for (size_t i = 0; i < owners.size(); ++i) {
                if (i) body += ",";
                body += std::to_string((unsigned)owners[i]);
            }
            body += "]";
        } else if (mode == "snap") {
            snap.clear();
            std::vector<uintptr_t> bases = owners;
            if (obj) bases.push_back(obj);
            for (uintptr_t b : bases) {
                for (int32_t off = -0x400; off < 0x400; off += 4) {
                    if ((uintptr_t)(b + off) < (uintptr_t)0x10000) continue;
                    uint32_t v = 0;
                    if (SafeReadT(b + off, v)) snap.push_back({b + off, v});
                }
            }
            body += ",\"stored\":" + std::to_string(snap.size()) + ",\"owners\":" + std::to_string(owners.size());
        } else if (mode == "diff") {
            std::string out;
            int changed = 0;
            for (auto& it : snap) {
                uint32_t v = 0;
                if (!SafeReadT(it.first, v)) continue;
                if (v == it.second) continue;
                int64_t d = (int64_t)v - (int64_t)it.second;
                if (d == 0) continue;
                if (changed < 40) {
                    if (!out.empty()) out += ",";
                    out += "{\"addr\":" + std::to_string((unsigned)it.first) +
                           ",\"before\":" + std::to_string(it.second) +
                           ",\"after\":" + std::to_string(v) +
                           ",\"delta\":" + std::to_string((long long)d) + "}";
                }
                ++changed;
            }
            body += ",\"changed\":" + std::to_string(changed) + ",\"list\":[" + out + "]";
        } else {
            body += ",\"modes\":[\"owners\",\"snap\",\"diff\"]";
        }
        body += "}";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    // —— 点歌跳转：把「当前选中曲目」改成目标曲 ——
    auto inGameNow = [&]() -> bool {
        std::lock_guard<std::mutex> g(app.mtx);
        return app.snap.in_game;
    };
    // GET /select?music=<1..8000>&diff=<0..4>
    //   需要 [feature] songjump=1（默认 0）。不开时只回报当前选中曲目，不写内存。
    if (path.rfind("/select", 0) == 0) {
        std::string musicS = QueryParam(path, "music");
        std::string diffS = QueryParam(path, "diff");
        uint32_t wantMusic = (uint32_t)strtoul(musicS.c_str(), nullptr, 10);
        int wantDiff = (int)strtol(diffS.c_str(), nullptr, 10);
        std::string body = "{\"ok\":true";
        bool enabled = app.feat_songjump.load();
        body += ",\"enabled\":" + std::string(enabled ? "true" : "false");
        if (musicS.empty()) {
            // 先看 hook 抓着的实时对象（选歌界面一定有），扫不到结构也不影响
            uint32_t obj = hook::SongPtr();
            uint32_t oid = 0, oenc = 0;
            bool objOk = obj && SafeReadT(obj + 0x60, oid) && SafeReadT(obj + 4, oenc) &&
                         oid >= 1 && oid <= 8000;
            uintptr_t a = 0; uint32_t mid = 0, enc = 0;
            bool scanOk = ScanSongStruct(a, mid, enc);
            if (objOk) { mid = oid; enc = oenc; }
            body += ",\"current\":{\"ok\":" + std::string((objOk || scanOk) ? "true" : "false") +
                    ",\"by\":\"" + std::string(objOk ? "songobj" : "scan") + "\"" +
                    ",\"music\":" + std::to_string(mid) +
                    ",\"diff\":" + std::to_string(enc & 0xFFFF) +
                    ",\"obj\":" + std::to_string((unsigned)(objOk ? obj : (uint32_t)a)) + "}";
        } else if (!enabled) {
            body += ",\"error\":\"feature.songjump=0\"";
        } else if (wantMusic < 1 || wantMusic > 8000 || wantDiff < 0 || wantDiff > 4) {
            body += ",\"error\":\"music 需 1..8000，diff 需 0..4\"";
        } else if (inGameNow()) {
            // 只在选歌界面改写：对局中改「选中曲目」结构没有意义，还可能干扰流程
            body += ",\"error\":\"在对局中，先在选歌界面再跳\"";
        } else {
            // ① 首选：直接写 song hook 抓住的那个「当前选中曲目」对象（地址实时变，不用扫）
            //    +0x60 = music_id（0x9B0648  mov [esi+0x60],eax）
            //    +0x04 = 难度编码 0x40000|diff（SongDiffEnc 读的就是这里）
            uint32_t obj = hook::SongPtr();
            uint32_t objId = 0, objEnc = 0;
            // 只认死一条：+0x60 是曲目 ID（song hook 就是往这里写的）。
            // +0x04 在实测里是 29700 这种值，不是 0x40000|难度 —— 所以它只当"有就顺手改"的可选项。
            bool objOk = obj && SafeReadT(obj + 0x60, objId) && objId >= 1 && objId <= 8000;
            bool wrote = false, diffWrote = false;
            uint32_t m0 = objId, e0 = 0, m1 = objId, e1 = 0;
            int copies = -3;
            uint32_t id94 = 0;
            bool has94 = obj && SafeReadT(obj + 0x94, id94) && id94 >= 1 && id94 <= 8000;
            if (objOk) {
                SafeReadT(obj + 4, e0);
                // 关键：+0x94 才是权威 ID（0x9B04F8 mov ecx,[esi+0x94] / 0x9B063C 从它抄到 +0x60）。
                // +0x60 只是缓存副本 —— 只写它会被游戏下一帧覆盖（已实测）。
                // 默认只写 +0x94：游戏发现 +0x94 与 +0x60 不一致时，会自己走完整的"换曲"流程
                // （重新加载曲目数据、刷新卡片）。两个都写成一样的，它反而判定"没变化"跳过。
                bool mirror = QueryParam(path, "mirror") == "1";
                bool w94 = has94 ? SafeWrite(obj + 0x94, &wantMusic, 4) : false;
                bool w60 = mirror ? SafeWrite(obj + 0x60, &wantMusic, 4) : false;
                wrote = w94 || w60;
                // 只有当 +0x04 看起来就是 0x40000|难度 时才改它（实测通常不是）
                if (((e0 >> 16) == 4u) && (e0 & 0xFFFF) <= 5) {
                    uint32_t nEnc = 0x40000u + (uint32_t)wantDiff;
                    diffWrote = SafeWrite(obj + 4, &nEnc, 4);
                }
                if (wrote) { SafeReadT(obj + 0x60, m1); SafeReadT(obj + 4, e1); }
                body += ",\"by\":\"songobj\",\"obj\":" + std::to_string((unsigned)obj);
                body += ",\"id94_before\":" + std::to_string(id94);
                body += ",\"wrote94\":" + std::string(w94 ? "true" : "false");
                body += ",\"diffWrote\":" + std::string(diffWrote ? "true" : "false");
                body += ",\"enc\":" + std::to_string(e0);
            }
            // ② 兜底：结构扫描（低地址区也算）
            if (!wrote) {
                copies = RetargetSongStruct(wantMusic, (uint32_t)wantDiff);
                uintptr_t a1 = 0; uint32_t mm = 0, ee = 0;
                if (ScanSongStruct(a1, mm, ee)) { m1 = mm; e1 = ee; }
                body += ",\"by\":\"scan\"";
            }
            bool ok0 = objOk, ok1 = wrote || copies > 0;
            body += ",\"want\":{\"music\":" + std::to_string(wantMusic) +
                    ",\"diff\":" + std::to_string(wantDiff) + "}";
            body += ",\"copies\":" + std::to_string(copies);
            body += ",\"before\":{\"ok\":" + std::string(ok0 ? "true" : "false") +
                    ",\"music\":" + std::to_string(m0) + "}";
            body += ",\"after\":{\"ok\":" + std::string(ok1 ? "true" : "false") +
                    ",\"music\":" + std::to_string(m1) + "}";
            body += ",\"match\":" + std::string((ok1 && m1 == wantMusic) ? "true" : "false");
            L().Info("select: want music=%u diff=%d copies=%d after music=%u diff=%u",
                     wantMusic, wantDiff, copies, m1, e1 & 0xFFFF);
        }
        body += "}";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }
    if (path == "/debug" || path == "/debug/") {
        std::string body =
            "<!DOCTYPE html><html><head><meta charset=\"utf-8\"><title>csk debug</title></head>"
            "<body style=\"background:#111;color:#eee;font-family:monospace\">"
            "<h3>chunithm-streamkit debug</h3><pre id=\"p\">waiting...</pre>"
            "<script>const es=new EventSource('/events');"
            "es.addEventListener('state',e=>{p.textContent=JSON.stringify(JSON.parse(e.data),null,2)})"
            "</script></body></html>";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrHtml, strlen(kHdrHtml));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }

    // 自定义布局：读文件（没有则返回 {}）
    if (path == "/layout" || path == "/layout/") {
        std::string body;
        if (!layout_path_.empty()) {
            FILE* f = fopen(layout_path_.c_str(), "rb");
            if (f) {
                fseek(f, 0, SEEK_END);
                long sz = ftell(f);
                fseek(f, 0, SEEK_SET);
                if (sz > 0 && sz < (256 << 10)) {
                    body.resize((size_t)sz);
                    if (fread(&body[0], 1, body.size(), f) != body.size()) body.clear();
                }
                fclose(f);
            }
        }
        if (body.empty()) body = "{}";
        char cl[64];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        SendAll(s, kHdrJson, strlen(kHdrJson));
        SendAll(s, cl, strlen(cl));
        SendAll(s, body.data(), body.size());
        return;
    }

    // 封面：/jacket/<id>.png （id 可为 3 或 0003）
    if (path.rfind("/jacket/", 0) == 0) {
        std::string id = path.substr(8);
        size_t dot = id.find('.');
        if (dot != std::string::npos) id = id.substr(0, dot);
        ServeJacket(s, id);
        return;
    }


    // —— Twitch 账号：设备码登录（POST /twitch/login/device → 用户输码 → state 轮询）——
    if (path.rfind("/twitch/", 0) == 0) {
        std::string text, clientId;
        bool hasCfg = ReadTextFile(app.config_path, text);
        if (hasCfg) clientId = IniGet(text, "twitch", "client_id");

        std::string body;
        if (method == "POST" && path.rfind("/twitch/login/device", 0) == 0) {
            std::string err;
            if (twitchauth::Begin(clientId, err)) {
                bool ready = false;
                twitchauth::Device dev; twitchauth::User u; std::string e2;
                twitchauth::Snapshot(ready, dev, u, e2);
                body = "{\"ok\":true,\"status\":\"pending\",\"user_code\":\"" + dev.userCode +
                       "\",\"verify\":\"" + dev.verifyUri + "\",\"interval\":" +
                       std::to_string(dev.interval) + "}";
            } else {
                body = "{\"ok\":false,\"error\":\"" + err + "\"}";
            }
        } else if (path.rfind("/twitch/login/state", 0) == 0) {
            bool ready = false;
            twitchauth::Device dev; twitchauth::User u; std::string err;
            twitchauth::Snapshot(ready, dev, u, err);
            std::string acc, ref;
            if (twitchauth::ConsumeToken(acc, ref) && hasCfg) {
                IniSet(text, "twitch", "oauth", acc);
                IniSet(text, "twitch", "oauth_refresh", ref);
                if (IniGet(text, "twitch", "channel").empty())
                    IniSet(text, "twitch", "channel", u.login);
                if (IniGet(text, "twitch", "owner").empty())
                    IniSet(text, "twitch", "owner", u.login);
                WriteTextAtomic(app.config_path, text);
                chat::SetTwitchAuth(u.login, acc, u.login);
                L().Info("twitch auth: token saved (login=%s)", u.login.c_str());
            }
            body = std::string("{\"ok\":true,\"status\":\"") + twitchauth::StatusText() +
                   "\",\"ready\":" + (ready ? "true" : "false") +
                   ",\"user_code\":\"" + dev.userCode +
                   "\",\"verify\":\"" + dev.verifyUri +
                   "\",\"interval\":" + std::to_string(dev.interval) +
                   ",\"user\":{\"login\":\"" + u.login +
                   "\",\"display\":\"" + u.display +
                   "\",\"id\":\"" + u.id +
                   "\",\"avatar\":\"" + u.avatar +
                   "\"},\"error\":\"" + err + "\"}";
        } else if (method == "POST" && path.rfind("/twitch/login/cancel", 0) == 0) {
            twitchauth::Cancel();
            body = "{\"ok\":true}";
        } else if (method == "POST" && path.rfind("/twitch/token", 0) == 0) {
            // 手动贴 token：写入 ini + 热重连（免重启游戏）
            std::string tok = QueryParam(path, "token");
            size_t a = tok.find_first_not_of(" \t\r\n");
            size_t b = tok.find_last_not_of(" \t\r\n");
            tok = (a == std::string::npos) ? "" : tok.substr(a, b - a + 1);
            if (tok.empty()) {
                body = "{\"ok\":false,\"error\":\"token 为空\"}";
            } else {
                if (hasCfg) {
                    IniSet(text, "twitch", "oauth", tok);
                    WriteTextAtomic(app.config_path, text);
                }
                chat::SetTwitchAuth("", tok, "");
                L().Info("twitch: token set by api (len=%zu)", tok.size());
                body = "{\"ok\":true}";
            }
        } else if (path.rfind("/twitch/state", 0) == 0) {
            std::string err = twitch::LastError();
            body = std::string("{\"ok\":true,\"running\":") +
                   (twitch::Running() ? "true" : "false") +
                   ",\"joined\":" + (twitch::Joined() ? "true" : "false") +
                   ",\"has_token\":" + (chat::TwitchHasToken() ? "true" : "false") +
                   ",\"channel\":\"" + chat::TwitchChannel() +
                   "\",\"error\":\"" + err + "\"}";
        } else if (method == "POST" && path.rfind("/twitch/logout", 0) == 0) {
            twitchauth::Logout();
            if (hasCfg) {
                IniSet(text, "twitch", "oauth", "");
                IniSet(text, "twitch", "oauth_refresh", "");
                WriteTextAtomic(app.config_path, text);
            }
            chat::SetTwitchAuth("", "", "");
            body = "{\"ok\":true}";
        } else {
            body = "{\"ok\":false,\"error\":\"unknown twitch api\"}";
        }
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }

    // 发送弹幕：POST /chat/send?msg=...
    if (method == "POST" && path.rfind("/chat/send", 0) == 0) {
        std::string msg = QueryParam(path, "msg");
        std::string plat = QueryParam(path, "plat");   // 空 = bili（兼容老调用）
        bool ok = false;
        std::string body;
        if (msg.empty()) {
            body = "{\"ok\":false,\"sent\":{},\"error\":{\"_\":\"内容为空\"}}";
        } else {
            size_t chars = 0;
            for (size_t i = 0; i < msg.size(); ++i) {
                unsigned char c = (unsigned char)msg[i];
                if ((c & 0xC0) != 0x80) ++chars;
            }
            // B站弹幕限 20 字；Twitch 限 400，单发 Twitch 时放宽
            size_t limit = (plat == "twitch") ? 400 : 20;
            if (chars > limit) {
                body = std::string("{\"ok\":false,\"sent\":{},\"error\":{\"_\":\"内容太长\"}}");
            } else {
                body = chat::SendJson(plat, msg);
                ok = (body.find("\"ok\":true") != std::string::npos);
            }
        }
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }

    // 点歌队列：GET /queue 返回 JSON；GET /queue/add?title=...&user=... 便于本地测试
    if (path.rfind("/queue", 0) == 0) {
        std::string body;
        if (path.rfind("/queue/add", 0) == 0) {
            std::string title = QueryParam(path, "title");
            if (title.empty()) title = QueryParam(path, "q");
            std::string user = QueryParam(path, "user");
            std::string st = app.AddSongRequest(user.empty() ? "manual" : user, 0, title);
            body = "{\"ok\":true,\"status\":\"" + st + "\"}";
        } else {
            body = "{\"ok\":true,\"request\":" + app.BuildRequestsJson() + "}";
        }
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }

    // 登录态：/bili/auth 本地状态；/bili/me 代问 B站 nav（验证 cookie 是否有效）
    if (path.rfind("/bili/auth", 0) == 0) {
        std::string body = std::string("{\"logged_in\":") +
                           (bili::HasAuth() ? "true" : "false") +
                           ",\"uid\":" + std::to_string(bili::CurrentUid()) + "}";
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }
    if (path.rfind("/bili/me", 0) == 0) {
        std::string body;
        if (!bili::ProxyGet("api.bilibili.com", "/x/web-interface/nav", body))
            body = "{\"code\":-1,\"message\":\"proxy failed\"}";
        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }

    // 扫码登录代理：/bili/qr         → 生成二维码
    //               /bili/qr/poll?key= → 轮询登录状态
    if (path.rfind("/bili/qr", 0) == 0) {
        std::string body;
        bool ok = false;
        if (path.rfind("/bili/qr/poll", 0) == 0) {
            size_t k = path.find("key=");
            if (k != std::string::npos) {
                std::string key;
                for (size_t i = k + 4; i < path.size(); ++i) {
                    char c = path[i];
                    if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'z') ||
                        (c >= 'A' && c <= 'Z') || c == '_' || c == '-') key += c;
                    else break;
                }
                if (!key.empty()) {
                    std::string pth = "/x/passport-login/web/qrcode/poll?qrcode_key=" + key;
                    ok = bili::ProxyGet("passport.bilibili.com", pth.c_str(), body);
                }
            }
        } else {
            ok = bili::ProxyGet("passport.bilibili.com",
                                "/x/passport-login/web/qrcode/generate", body);
        }
        if (!ok) body = "{\"code\":-1,\"message\":\"proxy failed\"}";

        std::string hdr = std::string(kHdrJson);
        char cl[80];
        snprintf(cl, sizeof(cl), "Content-Length: %zu\r\nConnection: close\r\n\r\n", body.size());
        hdr += cl;
        SendAll(s, hdr.c_str(), hdr.size());
        SendAll(s, body.c_str(), body.size());
        return;
    }

    // 其余路径：仅允许 web 目录下单层安全文件名
    std::string name = path;
    // 去掉 query string（?code=... 之类）
    size_t qpos = name.find('?');
    if (qpos != std::string::npos) name = name.substr(0, qpos);
    if (name == "/" || name.empty()) name = "/index.html";
    if (name[0] == '/') name = name.substr(1);
    if (name.find('\\') != std::string::npos || name.find('/') != std::string::npos ||
        name.empty() || name.size() > 64) {
        SendAll(s, kHdr404, strlen(kHdr404));
        return;
    }
    for (char c : name) {
        if (!((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
              (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-')) {
            SendAll(s, kHdr404, strlen(kHdr404));
            return;
        }
    }
    std::string full = web_root_ + "\\" + name;

    // ---- 文件元信息（用于 ETag / 缓存失效）----
    WIN32_FILE_ATTRIBUTE_DATA fad{};
    if (!GetFileAttributesExA(full.c_str(), GetFileExInfoStandard, &fad)) {
        SendAll(s, kHdr404, strlen(kHdr404));
        return;
    }
    uint64_t fsize = ((uint64_t)fad.nFileSizeHigh << 32) | fad.nFileSizeLow;
    uint64_t stamp = ((uint64_t)fad.ftLastWriteTime.dwHighDateTime << 32) |
                     fad.ftLastWriteTime.dwLowDateTime;
    if (fsize > (16u << 20)) { SendAll(s, kHdr404, strlen(kHdr404)); return; }

    char etag[64];
    snprintf(etag, sizeof(etag), "\"%llx-%llx\"",
             (unsigned long long)fsize, (unsigned long long)stamp);

    std::string ext;
    size_t dot = name.find_last_of('.');
    if (dot != std::string::npos) ext = name.substr(dot);
    bool isHtml = (ext == ".html" || ext.empty());

    // ---- 浏览器已缓存同一版本：回 304，不传正文 ----
    if (!isHtml && reqHeaders.find(etag) != std::string::npos) {
        char h304[256];
        snprintf(h304, sizeof(h304),
                 "HTTP/1.1 304 Not Modified\r\nETag: %s\r\n"
                 "Access-Control-Allow-Origin: *\r\n"
                 "Cache-Control: no-cache\r\n"
                 "Connection: close\r\n\r\n", etag);
        SendAll(s, h304, strlen(h304));
        return;
    }

    // ---- 内存缓存：同一版本不重复读盘 ----
    std::string body;
    bool cached = false;
    {
        std::lock_guard<std::mutex> lk(file_mtx_);
        auto it = file_cache_.find(name);
        if (it != file_cache_.end() && it->second.stamp == stamp) {
            body = it->second.data;
            cached = true;
        }
    }
    if (!cached) {
        FILE* f = fopen(full.c_str(), "rb");
        if (!f) { SendAll(s, kHdr404, strlen(kHdr404)); return; }
        body.resize((size_t)fsize);
        if (fsize > 0 && fread(&body[0], 1, (size_t)fsize, f) != (size_t)fsize) {
            fclose(f);
            SendAll(s, kHdr404, strlen(kHdr404));
            return;
        }
        fclose(f);
        if (fsize < (2u << 20)) {          // 只缓存 2MB 以下
            std::lock_guard<std::mutex> lk(file_mtx_);
            file_cache_[name] = CachedFile{body, stamp};
        }
    }

    const char* ctype = "text/html; charset=utf-8";
    if (ext == ".css")        ctype = "text/css; charset=utf-8";
    else if (ext == ".js")    ctype = "application/javascript; charset=utf-8";
    else if (ext == ".png")   ctype = "image/png";
    else if (ext == ".svg")   ctype = "image/svg+xml";
    else if (ext == ".json")  ctype = "application/json; charset=utf-8";

    char hdr[512];
    snprintf(hdr, sizeof(hdr),
             "HTTP/1.1 200 OK\r\nContent-Type: %s\r\n"
             "Access-Control-Allow-Origin: *\r\n"
             "%s"
             "ETag: %s\r\n"
             "Content-Length: %zu\r\nConnection: close\r\n\r\n",
             ctype,
             isHtml ? "Cache-Control: no-store\r\n" : "Cache-Control: no-cache\r\n",
             etag, body.size());
    SendAll(s, hdr, strlen(hdr));
    SendAll(s, body.data(), body.size());
}

void HttpServer::ServeJacket(SOCKET s, const std::string& idStr) {
    // 归一化为 4 位（music0003）
    int id = 0;
    for (char c : idStr) {
        if (c < '0' || c > '9') break;
        id = id * 10 + (c - '0');
        if (id > 99999) break;
    }
    if (id <= 0) { SendAll(s, kHdr404, strlen(kHdr404)); return; }
    char id4[16];
    snprintf(id4, sizeof(id4), "%04d", id);
    std::string cachePath = cache_root_ + "\\" + id4 + ".png";

    std::vector<uint8_t> png;
    FILE* cf = fopen(cachePath.c_str(), "rb");
    if (cf) {
        fseek(cf, 0, SEEK_END);
        long sz = ftell(cf);
        fseek(cf, 0, SEEK_SET);
        if (sz > 0 && sz < (16 << 20)) {
            png.resize((size_t)sz);
            if (fread(png.data(), 1, png.size(), cf) != png.size()) png.clear();
        }
        fclose(cf);
    }
    if (png.empty()) {
        // 依次在各来源里找（更新包在前，基础包在后）
        std::string ddsPath;
        for (const std::string& root : jacket_roots_) {
            if (root.empty()) continue;
            char pat[MAX_PATH];
            snprintf(pat, sizeof(pat), "%s\\music%s\\CHU_UI_Jacket_*.dds", root.c_str(), id4);
            WIN32_FIND_DATAA fd;
            HANDLE h = FindFirstFileA(pat, &fd);
            if (h == INVALID_HANDLE_VALUE) continue;
            ddsPath = root + "\\music" + id4 + "\\" + fd.cFileName;
            FindClose(h);
            break;
        }
        if (ddsPath.empty()) { SendAll(s, kHdr404, strlen(kHdr404)); return; }

        FILE* df = fopen(ddsPath.c_str(), "rb");
        if (!df) { SendAll(s, kHdr404, strlen(kHdr404)); return; }
        fseek(df, 0, SEEK_END);
        long sz = ftell(df);
        fseek(df, 0, SEEK_SET);
        if (sz <= 0 || sz > (16 << 20)) { fclose(df); SendAll(s, kHdr404, strlen(kHdr404)); return; }
        std::vector<uint8_t> raw((size_t)sz);
        if (fread(raw.data(), 1, raw.size(), df) != raw.size()) { fclose(df); SendAll(s, kHdr404, strlen(kHdr404)); return; }
        fclose(df);

        dds::Image img;
        if (!dds::Decode(raw.data(), raw.size(), img)) { SendAll(s, kHdr404, strlen(kHdr404)); return; }
        // 封面显示尺寸仅 142px，缩到 200px 存储可省一半以上体积
        dds::Downscale(img, 200);
        png = dds::EncodePng(img);

        if (!cache_root_.empty()) {
            CreateDirectoryA(cache_root_.c_str(), nullptr);
            FILE* wf = fopen(cachePath.c_str(), "wb");
            if (wf) { fwrite(png.data(), 1, png.size(), wf); fclose(wf); }
            PruneJacketCache(cache_root_);
        }
    }
    if (png.empty()) { SendAll(s, kHdr404, strlen(kHdr404)); return; }

    L().Info("jacket %s -> %zu bytes", id4, png.size());

    char hdr[256];
    snprintf(hdr, sizeof(hdr),
             "HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: %zu\r\n"
             "Access-Control-Allow-Origin: *\r\nCache-Control: no-store\r\n"
             "Connection: close\r\n\r\n", png.size());
    SendAll(s, hdr, strlen(hdr));
    SendAll(s, (const char*)png.data(), png.size());
}

void HttpServer::ServeSse(SOCKET s) {
    RegisterClient(s);
    int sendTimeout = 3000;
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, (const char*)&sendTimeout, sizeof(sendTimeout));
    SendAll(s, kHdrSse, strlen(kHdrSse));

    App& app = App::Get();
    uint64_t clientSeq = 0;
    {
        std::lock_guard<std::mutex> g(app.mtx);
        clientSeq = app.snap.last_seq; // 只接收连接之后的增量事件
    }
    uint32_t lastState = 0;
    uint32_t lastSong = 0xFFFFFFFFu;
    int lastDiff = -99;
    bool lastInGame = false;
    while (running_.load()) {
        // 1) 增量判定事件
        {
            std::vector<JudgeEvent> fresh;
            {
                std::lock_guard<std::mutex> g(app.mtx);
                for (const auto& ev : app.snap.feed) {
                    if (ev.seq > clientSeq) fresh.push_back(ev);
                }
            }
            for (const auto& ev : fresh) {
                std::string body = app.BuildEventJson(ev);
                std::string pkt = "id: " + std::to_string(ev.seq) + "\ndata: " + body + "\n\n";
                SendAll(s, pkt.data(), pkt.size());
                clientSeq = ev.seq;
            }
        }
        // 2) 全量状态：换歌 / 难度 / 进出游玩 立即推送，其余 50ms 节流
        uint32_t now = now_ms();
        uint32_t mid = 0;
        int diff = -1;
        bool inGame = false;
        {
            std::lock_guard<std::mutex> g(app.mtx);
            mid = app.snap.music_id;
            diff = app.snap.difficulty;
            inGame = app.snap.in_game;
        }
        bool stateChanged = (mid != lastSong) || (diff != lastDiff) || (inGame != lastInGame);
        if (stateChanged || lastState == 0 || now - lastState >= 50) {
            lastState = now;
            lastSong = mid;
            lastDiff = diff;
            lastInGame = inGame;
            std::string body = app.BuildStateJson(false);
            std::string pkt = "data: " + body + "\n\n";
            if (send(s, pkt.data(), (int)pkt.size(), 0) <= 0) break;
        }
        Sleep(10);
    }
    UnregisterClient(s);
    closesocket(s);
}

void HttpServer::ClientLoop(SOCKET s) {
    std::string req;
    if (!ReadRequest(s, req)) {
        closesocket(s);
        return;
    }
    // 解析首行：GET /path HTTP/1.1
    size_t sp1 = req.find(' ');
    size_t sp2 = req.find(' ', sp1 + 1);
    if (sp1 == std::string::npos || sp2 == std::string::npos) {
        SendAll(s, kHdr404, strlen(kHdr404));
        closesocket(s);
        return;
    }
    std::string method = req.substr(0, sp1);
    std::string path = req.substr(sp1 + 1, sp2 - sp1 - 1);

    // 点歌队列操作：POST /queue/clear | /queue/remove?id=N | /queue/add?title=...
    if (method == "POST" && path.rfind("/queue/", 0) == 0) {
        App& app = App::Get();
        bool ok = false;
        if (path.rfind("/queue/clear", 0) == 0) {
            app.ClearRequests();
            ok = true;
        } else if (path.rfind("/queue/remove", 0) == 0) {
            uint64_t id = (uint64_t)strtoull(QueryParam(path, "id").c_str(), nullptr, 10);
            ok = app.RemoveRequest(id);
        } else if (path.rfind("/queue/move", 0) == 0) {
            uint64_t id = (uint64_t)strtoull(QueryParam(path, "id").c_str(), nullptr, 10);
            int to = atoi(QueryParam(path, "to").c_str());
            ok = app.MoveRequest(id, to);
        } else if (path.rfind("/queue/add", 0) == 0) {
            std::string title = QueryParam(path, "title");
            if (title.empty()) title = QueryParam(path, "q");
            std::string user = QueryParam(path, "user");
            std::string st = app.AddSongRequest(user.empty() ? "manual" : user, 0, title);
            ok = (st == "added" || st == "duplicate");
        }
        const char* resp = ok
            ? "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 11\r\n"
              "Connection: close\r\n\r\n{\"ok\":true}"
            : "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 12\r\n"
              "Connection: close\r\n\r\n{\"ok\":false}";
        SendAll(s, resp, strlen(resp));
        closesocket(s);
        return;
    }

    // 候选选择：POST /pending/move?from=0&to=1 | /pending/remove?index=0
    if (method == "POST" && path.rfind("/pending/", 0) == 0) {
        App& app = App::Get();
        bool ok = false;
        if (path.rfind("/pending/move", 0) == 0) {
            int from = atoi(QueryParam(path, "from").c_str());
            int to = atoi(QueryParam(path, "to").c_str());
            ok = app.MovePendingCandidate(from, to);
        } else if (path.rfind("/pending/remove", 0) == 0) {
            int index = atoi(QueryParam(path, "index").c_str());
            ok = app.RemovePendingCandidate(index);
        } else if (path.rfind("/pending/choose", 0) == 0) {
            int index = atoi(QueryParam(path, "index").c_str());
            ok = app.ChoosePendingCandidate(index);
        }
        const char* resp = ok
            ? "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 11\r\n"
              "Connection: close\r\n\r\n{\"ok\":true}"
            : "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 12\r\n"
              "Connection: close\r\n\r\n{\"ok\":false}";
        SendAll(s, resp, strlen(resp));
        closesocket(s);
        return;
    }

    // 运行时开关：POST /danmaku/enable | /disable | /toggle —— 真正建连/断连
    if (method == "POST" && path.rfind("/danmaku/", 0) == 0) {
        bool ok = false, nowOn = chat::AnyRunning();
        if (path.rfind("/danmaku/enable", 0) == 0) {
            chat::SetEnabled(true);
            ok = true;
            nowOn = chat::AnyRunning();
        } else if (path.rfind("/danmaku/disable", 0) == 0) {
            chat::SetEnabled(false);
            ok = true;
            nowOn = false;
            L().Info("danmaku: stopped by api");
        } else if (path.rfind("/danmaku/toggle", 0) == 0) {
            if (chat::AnyRunning()) { chat::SetEnabled(false); nowOn = false; ok = true; }
            else { chat::SetEnabled(true); nowOn = chat::AnyRunning(); ok = nowOn; }
        }
        std::string body = std::string("{\"ok\":") + (ok ? "true" : "false") +
                           ",\"running\":" + (nowOn ? "true" : "false") + "}";
        std::string resp = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                           "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n" + body;
        SendAll(s, resp.c_str(), resp.size());
        closesocket(s);
        return;
    }

    // 运行时总闸：POST /feature/<name>/{enable,disable,toggle}
    //   name = scoreboard | danmaku | songrequest | mascot
    if (method == "POST" && path.rfind("/feature/", 0) == 0) {
        App& app = App::Get();
        std::string rest = path.substr(9);                 // "<name>/<action>"
        size_t slash = rest.find('/');
        std::string name = (slash == std::string::npos) ? rest : rest.substr(0, slash);
        std::string act = (slash == std::string::npos) ? "" : rest.substr(slash + 1);
        auto isOn = [&](std::atomic<bool>& flag) {
            if (act == "enable") flag.store(true);
            else if (act == "disable") flag.store(false);
            else if (act == "toggle") flag.store(!flag.load());
            return flag.load();
        };
        bool ok = true, state = false;
        if (name == "scoreboard") {
            state = isOn(app.scoreboard);
        } else if (name == "danmaku") {
            state = isOn(app.feat_danmaku);
            chat::SetEnabled(state);
            state = chat::AnyRunning();
        } else if (name == "songrequest") {
            state = isOn(app.feat_songrequest);
            app.SetRequestsEnabled(state);
        } else if (name == "mascot") {
            state = isOn(app.feat_mascot);
        } else {
            ok = false;
        }
        std::string body = std::string("{\"ok\":") + (ok ? "true" : "false") +
                           ",\"name\":\"" + name + "\",\"enabled\":" +
                           (state ? "true" : "false") + "}";
        std::string resp = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                           "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n" + body;
        SendAll(s, resp.c_str(), resp.size());
        closesocket(s);
        return;
    }

    // 运行时开关：POST /songrequest/enable | /disable | /toggle
    if (method == "POST" && path.rfind("/songrequest/", 0) == 0) {
        App& app = App::Get();
        bool enabled = app.RequestsEnabled();
        if (path.rfind("/songrequest/enable", 0) == 0) enabled = true;
        else if (path.rfind("/songrequest/disable", 0) == 0) enabled = false;
        else if (path.rfind("/songrequest/toggle", 0) == 0) enabled = !enabled;
        else {
            const char* bad = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                               "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n"
                               "{\"ok\":false}";
            SendAll(s, bad, strlen(bad));
            closesocket(s);
            return;
        }
        app.SetRequestsEnabled(enabled);
        std::string body = std::string("{\"ok\":true,\"enabled\":") +
                           (enabled ? "true" : "false") + "}";
        std::string resp = "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                           "Access-Control-Allow-Origin: *\r\nConnection: close\r\n\r\n" + body;
        SendAll(s, resp.c_str(), resp.size());
        closesocket(s);
        return;
    }

    // CORS 预检
    if (method == "OPTIONS") {
        const char* resp =
            "HTTP/1.1 204 No Content\r\n"
            "Access-Control-Allow-Origin: *\r\n"
            "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
            "Access-Control-Allow-Headers: Content-Type\r\n"
            "Access-Control-Max-Age: 86400\r\nConnection: close\r\n\r\n";
        SendAll(s, resp, strlen(resp));
        closesocket(s);
        return;
    }

    // POST /layout：保存自定义布局
    if (method == "POST" && (path == "/layout" || path == "/layout/")) {
        size_t hdrEnd = req.find("\r\n\r\n");
        std::string body = (hdrEnd == std::string::npos) ? std::string() : req.substr(hdrEnd + 4);
        size_t clPos = req.find("Content-Length:");
        size_t need = 0;
        if (clPos != std::string::npos) need = (size_t)strtoul(req.c_str() + clPos + 15, nullptr, 10);
        while (body.size() < need && body.size() < (256 << 10)) {
            char b[2048];
            int n = recv(s, b, sizeof(b), 0);
            if (n <= 0) break;
            body.append(b, (size_t)n);
        }
        bool ok = false;
        if (!layout_path_.empty() && !body.empty() && body.size() < (256 << 10)) {
            FILE* f = fopen(layout_path_.c_str(), "wb");
            if (f) {
                ok = (fwrite(body.data(), 1, body.size(), f) == body.size());
                fclose(f);
            }
        }
        const char* resp = ok
            ? "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 11\r\n"
              "Connection: close\r\n\r\n{\"ok\":true}"
            : "HTTP/1.1 500 Internal Server Error\r\nContent-Type: application/json\r\n"
              "Access-Control-Allow-Origin: *\r\nContent-Length: 12\r\n"
              "Connection: close\r\n\r\n{\"ok\":false}";
        SendAll(s, resp, strlen(resp));
        closesocket(s);
        return;
    }

    if (method != "GET" && method != "HEAD" &&
        !(method == "POST" &&
          (path.rfind("/chat/send", 0) == 0 || path.rfind("/config/save", 0) == 0 ||
           path.rfind("/danmaku/", 0) == 0 || path.rfind("/feature/", 0) == 0))) {
        SendAll(s, kHdr404, strlen(kHdr404));
        closesocket(s);
        return;
    }
    if (path == "/events" || path == "/events/") {
        ServeSse(s);
        return;
    }
    ServeResponse(s, path, method, req);
    closesocket(s);
}

} // namespace csk
