// chunithm-streamkit — main.cpp
// ASI 插件入口：DllMain 启动工作线程；工作线程负责
//   加载配置 → 定位地址（只读）→ 周期采样 → 本机 HTTP/SSE。
// 全程不写游戏内存、不挂钩子、不改判定逻辑。
#include <windows.h>
#include <atomic>
#include <thread>
#include <mutex>
#include <string>
#include <cstdio>
#include <cstring>
#include <vector>
#include <unordered_map>
#include <cstdlib>

#include "app.h"
#include "httpd.h"
#include "plays.h"
#include "net/proxy.h"

static std::string g_playsPath;    // web\plays.json（聚合：最高分/次数）
static std::string playsLogPath;   // web\plays_log.jsonl（每局一行明细）

// —— 账号隔离 ——
// 一个「卡 + 服务器」就是一套成绩，plays 也必须按账号分开存：
// 同一台机换张卡玩，A 的成绩不该被 B 的 BEST 读走。
// 账号键由启动器写到 <data_dir>\account.txt（不写游戏目录），形如 shiroaura_10229。
static std::string g_webRoot;   // <data_dir>\web
static bool g_acctWarned = false;   // 「account.txt 缺失」只提示一次

static std::string TrimAscii(const std::string& s) {
    size_t b = 0, e = s.size();
    while (b < e && (s[b] == ' ' || s[b] == '\r' || s[b] == '\n' || s[b] == '\t')) ++b;
    while (e > b && (s[e-1] == ' ' || s[e-1] == '\r' || s[e-1] == '\n' || s[e-1] == '\t')) --e;
    return s.substr(b, e - b);
}

static std::string PlaysAccount() {
    if (g_webRoot.empty()) return "";
    std::string p = g_webRoot + "\\..\\account.txt";
    FILE* f = fopen(p.c_str(), "rb");
    if (!f) return "";
    char buf[80] = {0};
    size_t n = fread(buf, 1, sizeof(buf) - 1, f);
    fclose(f);
    std::string s = TrimAscii(std::string(buf, n));
    for (auto& c : s) if (!(isalnum((unsigned char)c) || c == '_')) c = '_';
    return s;
}

static std::string PlaysSuffix() {
    std::string a = PlaysAccount();
    return a.empty() ? std::string() : ("_" + a);
}

static std::string PlaysFile()    { return g_webRoot + "\\plays" + PlaysSuffix() + ".json"; }
static std::string PlaysLogFile() { return g_webRoot + "\\plays_log" + PlaysSuffix() + ".jsonl"; }
#include "ini.h"
#include "log.h"
#include "memory.h"
#include "profile.h"
#include "bili.h"
#include "chat.h"

#include "hook.h"
#include "flow.h"
#include "sigscan.h"
#include "state.h"
#include "util.h"

namespace csk { std::string AccountKey() { return PlaysAccount(); } }

namespace csk {

static std::atomic<bool> g_stop{false};
static std::atomic<bool> g_started{false};
static HMODULE g_module = nullptr;
static HttpServer g_http;
static std::thread g_worker;
static HANDLE g_workerDone = nullptr;

static std::string DirOf(const std::string& path) {
    size_t p = path.find_last_of("\\/");
    return p == std::string::npos ? std::string(".") : path.substr(0, p);
}

static std::string BaseName(const std::string& path) {
    size_t p = path.find_last_of("\\/");
    return p == std::string::npos ? path : path.substr(p + 1);
}

static std::string DllDir() {
    char buf[MAX_PATH]{};
    if (g_module) GetModuleFileNameA(g_module, buf, sizeof(buf));
    return DirOf(buf);
}

// 启动早期跟踪（调试用）：在任何依赖初始化前直接写文件
static std::vector<std::string>& EarlyBootLines() {
    static std::vector<std::string> v;
    return v;
}

// 加载器锁内（DllMain）不做任何文件 I/O：capnhook 的 iohook 未初始化时
// 拦截文件 API 会断言。先把行缓冲在内存里，工作线程起来后再落盘。
static void BootTrace(const char* what) {
    char line[512];
    snprintf(line, sizeof(line), "[%u] %s", (unsigned)GetTickCount(), what);
    if (!csk::IoReady()) {
        EarlyBootLines().push_back(line);
        return;
    }
    char exeBuf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
    std::string p = DataDirOf(DirOf(exeBuf)) + "\\logs\\csk_boot.log";
    FILE* f = fopen(p.c_str(), "a");
    if (f) {
        fprintf(f, "%s\n", line);
        fclose(f);
    }
}

static void FlushEarlyBoot() {
    if (EarlyBootLines().empty()) return;
    char exeBuf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
    std::string p = DataDirOf(DirOf(exeBuf)) + "\\logs\\csk_boot.log";
    FILE* f = fopen(p.c_str(), "a");
    if (!f) return;
    for (auto& l : EarlyBootLines()) fprintf(f, "%s\n", l.c_str());
    fclose(f);
    EarlyBootLines().clear();
}

static void TerminateHandler() {
    char exeBuf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
    std::string p = DataDirOf(DirOf(exeBuf)) + "\\logs\\csk_boot.log";
    FILE* f = fopen(p.c_str(), "a");
    if (f) {
        fprintf(f, "[%u] std::terminate called!\n", (unsigned)GetTickCount());
        fclose(f);
    }
    // 不重新抛异常，直接结束
    ExitProcess(0xDEAD);
}

// —— 演示模式：无需游戏即可验证 OBS 链路 ——
static void DemoThread() {
    App& app = App::Get();
    static const char* demoSongs[][3] = {
        {"928", "Grievous Lady", "Team Grimoire vs Laur"},
        {"2080", "HECATONCHEIR", "kors k"},
        {"15", "Climax", "USAO"},
    };
    int idx = 0;
    uint32_t songStart = now_ms();
    uint64_t jc = 0, ju = 0, at = 0, mi = 0;
    uint32_t score = 0;
    while (!g_stop.load()) {
        Sleep(250);
        uint32_t t = now_ms();
        if (t - songStart > 45000) { // 45s 换一首
            idx = (idx + 1) % 3;
            songStart = t;
            jc = ju = at = mi = 0;
            score = 0;
        }
        std::lock_guard<std::mutex> g(app.mtx);
        Snapshot& s = app.snap;
        s.demo = true;
        s.in_game = true;
        s.status = "demo";
        s.profile_ok = true;
        s.plugin_version = app.version;
        s.db_size = (uint32_t)app.db.size();
        s.profile_name = "demo";
        s.music_id = (uint32_t)strtoul(demoSongs[idx][0], nullptr, 10);
        s.difficulty = 3;
        int r = rand();
        if (r % 5 == 0) { ++mi; }
        else if (r % 7 == 0) { ++at; s.combo = 0; }
        else {
            if (r % 3 == 0) ++jc; else ++ju;
            s.combo = (s.combo + 1) % 10000;
            if (s.combo > s.max_combo) s.max_combo = s.combo;
            score += 1010;
            if (score > 1009000) score = 1009000;
        }
        s.jc = jc; s.ju = ju; s.at = at; s.mi = mi;
        s.score = score;
        s.note_total = s.max_combo;
        JudgeEvent ev;
        ev.seq = ++s.last_seq;
        ev.t_ms = t;
        ev.type = (r % 5 == 0) ? JUDGE_MI : (r % 7 == 0) ? JUDGE_AT : (r % 3 == 0) ? JUDGE_JC : JUDGE_JU;
        ev.lane = (uint8_t)(r % 16);
        ev.delta_ms = (int32_t)((r % 24) - 12);
        s.feed.push_back(ev);
        while (s.feed.size() > 256) s.feed.pop_front();
        // 歌曲名（演示用内置数据）
        SongInfo si;
        si.id = s.music_id;
        si.title = demoSongs[idx][1];
        si.artist = demoSongs[idx][2];
        si.bpm = 174.0;
        si.diff_const[3] = 13.7;
        si.known = true;
        app.demoSongs[s.music_id] = si;
    }
}

static void WorkerThread() {
    // 采样/扫描都不和渲染线程抢 CPU
    SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
    // 工作线程：先等游戏主流程跑起来，避开 capnhook iohook 的初始化窗口，
    // 期间不做任何文件 I/O（ini 读取也在等待之后）。
    Sleep(1500);
    csk::IoReady() = true;
    FlushEarlyBoot();
    csk::hook::FlushEarlyLog();
    BootTrace("worker start");
    App& app = App::Get();
    // 版本号带构建时间戳（build_zig.cmd 每次生成 build_stamp.h）：
    // 装完到底跑的是哪一次编译，看界面「插件版本」或日志 plugin build 就知道
    app.version = std::string("0.3.3");   // /select 只写 +0x94（让游戏自己走换曲流程），mirror=1 才同步 +0x60
    L().Info("plugin build: %s", app.version.c_str());
    std::string dllDir = DllDir();
    BootTrace(("dllDir=" + dllDir).c_str());

    // —— 配置：固定放游戏目录 ——
    // ini 是「部署指针」（插件在哪、连哪个端口、数据目录去哪），不跟着数据目录跑。
    // 配置定位顺序（尽量别往游戏目录写东西）：
    //   1) %CSK_INI%             —— 启动器拉起游戏时注入，指到 <启动器>\data\plugin-cfg\chunithm_streamkit.ini
    //   2) %LOCALAPPDATA%\ChunithmStreamkit\plugin-cfg\chunithm_streamkit.ini —— 没走启动器启动时兜底
    //   3) <bin>\chunithm_streamkit\chunithm_streamkit.ini —— 老布局（目录联接）
    //   4) <bin>\chunithm_streamkit.ini                    —— 更老的单文件布局
    Ini ini;
    std::string iniPath;
    {
        char envBuf[MAX_PATH * 4]{};
        DWORD n = GetEnvironmentVariableA("CSK_INI", envBuf, (DWORD)sizeof(envBuf));
        if (n > 0 && n < sizeof(envBuf) && ini.Load(std::string(envBuf))) {
            iniPath = envBuf;
        }
        if (iniPath.empty()) {
            char local[MAX_PATH * 4]{};
            DWORD m = GetEnvironmentVariableA("LOCALAPPDATA", local, (DWORD)sizeof(local));
            if (m > 0 && m < sizeof(local)) {
                std::string p = std::string(local) +
                    "\\ChunithmStreamkit\\plugin-cfg\\chunithm_streamkit.ini";
                if (ini.Load(p)) iniPath = p;
            }
        }
        if (iniPath.empty()) {
            std::string old1 = dllDir + "\\chunithm_streamkit\\chunithm_streamkit.ini";
            if (ini.Load(old1)) iniPath = old1;
            else {
                std::string legacy = dllDir + "\\chunithm_streamkit.ini";
                if (ini.Load(legacy)) iniPath = legacy;
            }
        }
        BootTrace((std::string("ini=") + (iniPath.empty() ? "(none)" : iniPath)).c_str());
    }

    // —— 数据目录 ——
    // [general] data_dir 非空时用它（启动器安装会写成 <启动器>\data），
    // 这样日志 / 封面缓存 / 登录态 / 点歌队列都不落在游戏目录里。
    // 为空时回退旧行为 <bin>\chunithm_streamkit，老配置不受影响。
    std::string dataDir = trim(ini.Get("general", "data_dir", ""));
    if (!dataDir.empty()) {
        std::string oldDir = dllDir + "\\chunithm_streamkit";
        EnsureDir(dataDir);
        EnsureDir(dataDir + "\\logs");
        MigrateDataOnce(oldDir, dataDir);   // 只在首次、且新位置没有时各迁一次
    } else {
        dataDir = DataDirOf(dllDir);        // <bin>\chunithm_streamkit
    }
    app.data_dir = dataDir;
    int logLevel = parse_i32(ini.Get("general", "log_level", "1"));
    std::string logFile = ini.Get("general", "log_file", "chunithm_streamkit.log");
    if (logFile.find(':') == std::string::npos && logFile.find('\\') == std::string::npos)
        logFile = dataDir + "\\logs\\" + logFile;
    L().Init(logFile, logLevel);
    L().Info("chunithm-streamkit %s starting (ini=%s)", app.version.c_str(),
             iniPath.empty() ? "(none)" : iniPath.c_str());
    app.config_path = iniPath;

    if (ini.Get("general", "enabled", "1") == "0") {
        L().Info("plugin disabled by [general] enabled=0");
        return;
    }

    int pollMs = parse_i32(ini.Get("general", "poll_ms", "16"), 16);
    if (pollMs < 4) pollMs = 4;
    std::string profileName = ini.Get("general", "profile", "mate-2.50");
    app.snap.profile_name = profileName;

    // —— 计分板总闸：关闭时整条采集链都不启动（hook / 采样 / 判读）——
    // 网络出口：auto=跟随系统代理（Clash 等），off=直连，或写死 host:port
    csk::net::SetProxyMode(ini.Get("net", "proxy", "auto"));
    {
        std::wstring px = csk::net::ResolveProxyServer();
        std::string narrow;
        for (wchar_t c : px) narrow += (char)c;      // 代理串都是 ASCII
        L().Info("net: proxy mode=%s resolved=%s",
                 ini.Get("net", "proxy", "auto").c_str(),
                 narrow.empty() ? "direct" : narrow.c_str());
    }

    bool sbOn = ini.Get("feature", "scoreboard", "1") != "0";
    bool featDm = ini.Get("feature", "danmaku", "1") != "0";
    bool featSong = ini.Get("feature", "songrequest", "1") != "0";
    bool featMascot = ini.Get("feature", "mascot", "1") != "0";
    bool featFastLate = ini.Get("feature", "fastlate", "1") != "0";
    bool featSongJump = ini.Get("feature", "songjump", "0") != "0";
    app.scoreboard.store(sbOn);
    app.feat_danmaku.store(featDm);
    app.feat_songrequest.store(featSong);
    app.feat_mascot.store(featMascot);
    app.feat_fastlate.store(featFastLate);
    app.feat_songjump.store(featSongJump);
    L().Info("feature gates: scoreboard=%d danmaku=%d songrequest=%d mascot=%d",
             sbOn, featDm, featSong, featMascot);
    if (!sbOn) L().Info("feature: scoreboard disabled — no hooks, no sampling");
    L().Info("feature: songjump=%d (%s)", featSongJump ? 1 : 0,
             featSongJump ? "/select 可改写选中曲目" : "/select 只读，不写内存");


    // —— 歌曲库 ——
    app.snap.db_size = (uint32_t)app.db.size();
    std::string dbHint;
    std::string tsv = dataDir + "\\music_db.tsv";
    if (!app.db.LoadTsv(tsv)) {
        if (tsv != (dllDir + "\\music_db.tsv") && app.db.LoadTsv(dllDir + "\\music_db.tsv")) {
            tsv = dllDir + "\\music_db.tsv";   // 兼容旧位置
        }
    }
    if (app.db.size() == 0) {
        char exeBuf[MAX_PATH]{};
        GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
        std::string gameRoot = DirOf(exeBuf);
        std::string xmlSrc = app.db.TryImportXml(gameRoot);
        if (!xmlSrc.empty()) {
            app.db.SaveTsv(tsv);
            L().Info("auto-imported song db to %s", tsv.c_str());
        } else {
            L().Info("no music_db.tsv and no importable music.xml found; "
                     "song titles will be unavailable (raw id only)");
            dbHint = "未找到 music_db.tsv 或 music.xml：请运行 tools/build_music_db.py 生成歌曲库，"
                     "或把 music_db.tsv 放到插件数据目录";
        }
    }
    app.snap.db_size = (uint32_t)app.db.size();
    if (app.db.size() > 0) {
        std::string aliasPath = dataDir + "\\music_alias.tsv";
        if (!app.db.LoadAliases(aliasPath) && aliasPath != (dllDir + "\\music_alias.tsv"))
            app.db.LoadAliases(dllDir + "\\music_alias.tsv");
        // 在线别名的本地快照：上次拉取到的结果，断网时也能用
        const std::string aliasCachePath = dataDir + "\\music_alias_cache.tsv";
        app.db.LoadAliases(aliasCachePath);

        // 在线别名：启动后拉取落雪列表，并在长时间开播时每 6 小时刷新
        App* aliasApp = &app;
        std::thread([aliasApp, aliasCachePath] {
            for (;;) {
                std::string body;
                // 在线接口只允许补充别名；标题、曲师、定数、分类、版本一律以本地 music_db.tsv 为准
        if (bili::HttpGetText(L"maimai.lxns.net",
                                      L"/api/v0/chunithm/alias/list", body)) {
                    size_t added = aliasApp->db.MergeAliasesJson(body);
                    L().Info("online aliases merged: +%zu, total %zu", added,
                             aliasApp->db.AliasCount());
                    if (added > 0) aliasApp->db.SaveAliases(aliasCachePath);
                } else {
                    L().Info("online alias fetch failed; using local music_alias.tsv");
                }
                Sleep(6 * 60 * 60 * 1000);
            }
        }).detach();
    }

    // —— 定位器 ——
    std::string moduleName = ini.Get("general", "module", "");
    if (moduleName.empty()) {
        char exeBuf[MAX_PATH]{};
        GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
        moduleName = BaseName(exeBuf);
    }
    ModuleScanner scanner;
    if (!scanner.Init(moduleName)) {
        L().Info("warning: module '%s' not loaded yet; base-relative offsets unavailable",
                 moduleName.c_str());
    }
    Profile profile;
    profile.Load(ini, profileName);

    // —— 场景流程（vtable 扫描，独立线程）——
    // 用堆对象：扫描线程 detach 后不在退出时 join，避免加载器锁/悬垂访问
    FlowWatcher* flow = nullptr;
    bool wantFlow = sbOn && parse_i32(ini.Get("flow", "enabled", "1"), 1) != 0;
    if (wantFlow && scanner.base()) {
        flow = new FlowWatcher();
        flow->Start(scanner.base() + kFlowVptrRva);
        L().Info("flow: watching vptr %p", (void*)(scanner.base() + kFlowVptrRva));
    } else if (wantFlow) {
        L().Info("flow: module base unknown, disabled");
    }

    // —— 分数/连击写入指令 inline hook（只捕获，不改变游戏逻辑）——
    // 是否安装由配置决定，方便出问题时一键关闭回退到「只读判定」
    // 0x7B2E5B 那条旧分数 hook 已废弃（抓的是指针不是分数）；分数走 0x1F528
    bool wantComboHook = sbOn && (parse_i32(ini.Get(profileName, "combo.hook", "0"), 0) != 0 ||
                                   parse_i32(ini.Get(profileName, "max_combo.hook", "0"), 0) != 0);
    bool wantSongHook = sbOn && parse_i32(ini.Get(profileName, "music_id.hook", "0"), 0) != 0;
    bool wantDiffHook = sbOn && parse_i32(ini.Get(profileName, "difficulty.hook", "0"), 0) != 0;
    bool hookOk = false;   // 下面 score_cur 装好后回填
    bool comboHookOk = wantComboHook ? hook::InstallCombo() : false;
    bool songHookOk = wantSongHook ? hook::InstallSong() : false;
    bool diffHookOk = wantDiffHook ? hook::InstallDiff() : false;
    bool wantMaxScoreHook = sbOn && parse_i32(ini.Get(profileName, "max_score.hook", "1"), 1) != 0;
    bool maxScoreHookOk = wantMaxScoreHook ? hook::InstallMaxScore() : false;
    // SCORE− 那条写入（0x1F534）：默认开，装不上自动退化成推算
    // 0x1F528 这个 RVA 实测对不上（字节是 E9 xx xx xx xx，不是 mov），先默认关
    // 现在 score_cur 不另开 hook：只读 max_score 捕获的分数结构体 +0x184，默认开
    // 曲目进度（第几首）：写入点未锁定（0x6D4744 被多个对象共用），默认关。
    // 详见 docs/HANDOFF-track-progress.md —— 换 track.hook=1 会抓到别的对象的整数。
    bool wantTrackHook = sbOn && parse_i32(ini.Get(profileName, "track.hook", "0"), 0) != 0;
    bool trackHookOk = wantTrackHook ? hook::InstallTrack() : false;
    bool wantScoreCurHook = sbOn && parse_i32(ini.Get(profileName, "score_cur.hook", "1"), 1) != 0;
    bool scoreCurHookOk = wantScoreCurHook ? hook::InstallScoreCur() : false;
    // 装不上（换版本 RVA 变了）就把候选点扫出来，方便重新定位
    bool wantResultHook = sbOn && parse_i32(ini.Get(profileName, "result.hook", "1"), 1) != 0;
    bool resultHookOk = wantResultHook ? hook::InstallResultScore() : false;
    bool bestAltOk = false;   // 已改用读 hook，写 hook 不再安装
    // BEST 不再从游戏内存读：0x6E031A 那条读指令会命中内嵌模板记录（555555 这类整齐数），
    // 抓不准。叠层改用 best.json（私服抓取的账号成绩）+ plays.json（本机每局记录）。
    const bool bestScoreHookOk = false;
    // FAST/LATE 计数 hook：捕获统计数组元素地址，用于定位各计数器偏移
    bool flHookOk = (sbOn && featFastLate) ? hook::InstallFastLate() : false;
    if (sbOn && !featFastLate) L().Info("feature: fastlate disabled — FAST/LATE will stay 0");
    // 判定探针（临时调试，定位判定时机差值用；默认关闭）
    bool wantJudgeProbe = parse_i32(ini.Get("general", "judge_probe", "0"), 0) != 0;
    bool probeOk = wantJudgeProbe ? hook::InstallJudgeProbe() : false;
    if (wantJudgeProbe) L().Info("judge probe: %s", probeOk ? "installed" : "failed");
    if (!flHookOk) {
        L().Info("FAST/LATE hook FAILED — early/late stats will stay 0. "
                 "Game update may have changed bytes at RVA 0x7B2E1D; "
                 "see logs\\csk_hook.log for details.");
    }
    hookOk = scoreCurHookOk;   // 「分数」这一项现在就是 score_cur 的安装结果
    L().Info("combo hook: %s", comboHookOk ? "installed" : (wantComboHook ? "failed" : "disabled"));
    L().Info("song hook: %s", songHookOk ? "installed" : (wantSongHook ? "failed" : "disabled"));
    L().Info("diff hook: %s", diffHookOk ? "installed" : (wantDiffHook ? "failed" : "disabled"));
    L().Info("max_score hook: %s", maxScoreHookOk ? "installed" : (wantMaxScoreHook ? "failed" : "disabled"));
    L().Info("score_cur hook: %s", scoreCurHookOk ? "installed" : (wantScoreCurHook ? "failed" : "disabled"));
    L().Info("track hook: %s", trackHookOk ? "installed" : (wantTrackHook ? "failed" : "disabled"));
    L().Info("result_score hook: %s", resultHookOk ? "installed" : (wantResultHook ? "failed" : "disabled"));
    L().Info("best_score_alt hook: %s", bestAltOk ? "installed" : "failed");
    L().Info("best_score hook: removed — BEST comes from best.json + plays.json");
    // 存到 App：/diag 与叠层提示要用，用户不该靠翻日志才能知道插件有没有生效
    app.hook_score = scoreCurHookOk;
    app.hook_combo = comboHookOk;
    app.hook_song = songHookOk;
    app.hook_diff = diffHookOk;
    app.hook_maxscore = maxScoreHookOk;
    app.hook_bestscore = bestScoreHookOk;
    app.hook_fastlate = flHookOk;

    // —— HTTP 先启动：内存扫描可能耗时，先让 OBS 能连上 ——
    uint16_t port = (uint16_t)parse_i32(ini.Get("server", "port", "8770"), 8770);
    std::string host = ini.Get("server", "host", "127.0.0.1");
    std::string webRoot = ini.Get("server", "web_root", "");
    // 相对路径按插件数据目录解析（兼容旧版 web_root=web）
    if (webRoot.empty() ||
        (webRoot.find(':') == std::string::npos && webRoot.find('\\') == std::string::npos)) {
        std::string sub = webRoot.empty() ? "web" : webRoot;
        webRoot = dataDir + "\\" + sub;
        if (GetFileAttributesA((webRoot + "\\index.html").c_str()) == INVALID_FILE_ATTRIBUTES)
            webRoot = dllDir + "\\" + sub;   // 旧版布局兜底
    }
    g_webRoot = webRoot;
    g_playsPath = PlaysFile();
    playsLogPath = PlaysLogFile();
    bool playsLoaded = plays::Load(g_playsPath);
    L().Info("plays: %s (%zu entries)", playsLoaded ? "loaded" : "new", plays::Table().size());
    g_http.Start(port, host, webRoot);

    // 封面：DDS 分散在 bin\option\A*（版本更新包）和 data\A000（基础包）
    {
        std::string gameRoot = dllDir;
        size_t pos = gameRoot.find_last_of("\\/");
        if (pos != std::string::npos) gameRoot = gameRoot.substr(0, pos);

        std::vector<std::string> packs;
        WIN32_FIND_DATAA fd;
        HANDLE h = FindFirstFileA((dllDir + "\\option\\*").c_str(), &fd);
        if (h != INVALID_HANDLE_VALUE) {
            do {
                if (!(fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY)) continue;
                if (fd.cFileName[0] == '.') continue;
                packs.push_back(fd.cFileName);
            } while (FindNextFileA(h, &fd));
            FindClose(h);
        }
        // 版本号大的优先（更新的包覆盖旧的）
        std::sort(packs.begin(), packs.end(),
                  [](const std::string& a, const std::string& b) { return a > b; });

        std::vector<std::string> roots;
        for (const std::string& p : packs)
            roots.push_back(dllDir + "\\option\\" + p + "\\music");
        roots.push_back(gameRoot + "\\data\\A000\\music");

        // 每次启动清空封面缓存，避免长期累积；运行期还有数量/容量剪枝兜底
        std::string cacheDir = dataDir + "\\cache";
        {
            WIN32_FIND_DATAA fd;
            HANDLE h = FindFirstFileA((cacheDir + "\\*").c_str(), &fd);
            if (h != INVALID_HANDLE_VALUE) {
                size_t removed = 0;
                do {
                    if (fd.dwFileAttributes & FILE_ATTRIBUTE_DIRECTORY) continue;
                    if (DeleteFileA((cacheDir + "\\" + fd.cFileName).c_str())) ++removed;
                } while (FindNextFileA(h, &fd));
                FindClose(h);
                if (removed) L().Info("jacket cache cleared on start: %zu files", removed);
            }
        }

        g_http.SetJacketRoots(roots, cacheDir);
        g_http.SetLayoutPath(dataDir + "\\layout.json");
        bili::SetAuthPath(dataDir + "\\auth.txt");
        bili::LoadAuth();
        L().Info("jacket roots: %zu (packs=%zu)", roots.size(), packs.size());
    }

    // —— 地址定位（只读；找不到时周期性重扫，重扫次数受控）——
    profile.Resolve(scanner);
    app.snap.profile_ok = profile.AnyOk();

    // —— 演示模式 ——
    bool demo = parse_i32(ini.Get("general", "demo", "0")) != 0;
    std::thread demoThread;
    if (demo) demoThread = std::thread(&DemoThread);

    // —— 点歌模块（默认关闭，ini [songrequest] enabled 控制）——
    {
        bool reqOn = featSong && atoi(ini.Get("songrequest", "enabled", "0").c_str()) != 0;
        int reqMax = parse_i32(ini.Get("songrequest", "max", "12"), 12);
        // 默认值：每人 2 首、20 秒间隔。想全放开就在 ini 里都写 0。
        int reqPerUser = parse_i32(ini.Get("songrequest", "max_per_user", "2"), 2);
        int reqCool = parse_i32(ini.Get("songrequest", "cooldown_secs", "20"), 20);
        app.ConfigureRequests(reqOn, reqMax, reqPerUser, reqCool);
        app.SetQueuePath(dataDir + "\\songrequest.tsv");
        if (reqOn) app.LoadQueue();
        unsigned ownerCfg =
            (unsigned)strtoul(ini.Get("songrequest", "owner_uid", "").c_str(), nullptr, 10);
        unsigned ownerUid = ownerCfg ? ownerCfg : bili::CurrentUid();
        app.owner_uid = ownerUid;
        // 多平台房主：统一用 "plat:id" / "plat:login" 键；B站老配置自动映射
        app.owner_uids.clear();
        if (ownerUid) app.owner_uids.push_back("bili:" + std::to_string(ownerUid));
        {
            std::string twOwner = ini.Get("twitch", "owner", "");
            if (!twOwner.empty()) {
                for (char& ch : twOwner) if (ch >= 'A' && ch <= 'Z') ch = (char)(ch - 'A' + 'a');
                app.owner_uids.push_back("twitch:" + twOwner);
            }
        }
        if (reqOn)
            L().Info("songrequest: enabled (max=%d, per_user=%d, cooldown=%ds, owner=%s)", reqMax,
                     reqPerUser, reqCool, app.OwnerText().c_str());

        bool dmuOn = featDm && atoi(ini.Get("danmaku", "enabled", "0").c_str()) != 0;
        if (dmuOn) {
            App* ap = &app;
            auto dmCb = [ap](const chat::Message& e) {
                L().Debug("danmaku [%s] <%s> %s", chat::Name(e.plat), e.user.c_str(), e.text.c_str());
                const unsigned euid = chat::UidKey(e.uid);
                auto isOwner = [&]() { return ap->IsOwner(chat::Name(e.plat), e.uid, e.user); };
                std::string t = trim(e.text);

                // 房主可运行时开关点歌（关闭后仍允许再开启）
                static const char* kOff[] = {"关闭点歌", "关点歌", "点歌关闭", "停止点歌"};
                static const char* kOn[] = {"开启点歌", "开点歌", "点歌开启", "恢复点歌"};
                bool isOff = false, isOn = false;
                for (const char* c : kOff) if (t == c) isOff = true;
                for (const char* c : kOn) if (t == c) isOn = true;
                if (isOff || isOn) {
                    if (isOwner()) {
                        ap->SetRequestsEnabled(isOn);
                    } else {
                        ap->SetNotice("denied", "只有房主可以开关点歌");
                    }
                    return;
                }

                if (!ap->request_enabled.load()) return;
                ap->AddDanmaku(chat::Name(e.plat), e.user, e.text);

                // 待选择状态：点歌人回复 1-4
                if (t.size() == 1 && t[0] >= '1' && t[0] <= '9') {
                    if (ap->HandleSelection(euid, t[0] - '0')) return;
                }

                // 观众取消自己点的歌
                static const char* kCancel[] = {"取消点歌", "撤销点歌", "取消歌曲"};
                for (const char* c : kCancel) {
                    if (t == c) {
                        ap->CancelRequestsByUser(euid, e.user);
                        return;
                    }
                }

                // 只有房主可以清空 / 删歌
                static const char* kClear[] = {"清空点歌", "清空歌曲", "清空队列"};
                for (const char* c : kClear) {
                    if (t != c) continue;
                    if (isOwner()) {
                        ap->ClearRequests();
                        L().Info("owner cleared queue: %s", e.user.c_str());
                    } else {
                        ap->SetNotice("denied", "只有房主可以清空队列");
                        L().Info("owner command denied: %s:%s owner=%s \"%s\"",
                                 chat::Name(e.plat), e.uid.c_str(), ap->OwnerText().c_str(),
                                 t.c_str());
                    }
                    return;
                }

                // 删歌 / 删除歌曲 / 删除点歌 / 删歌曲（长前缀优先）
                static const char* kDel[] = {"删除歌曲", "删除点歌", "删歌曲", "删歌"};
                for (const char* d : kDel) {
                    size_t dn = strlen(d);
                    if (t.compare(0, dn, d) != 0) continue;
                    if (!isOwner()) {
                        ap->SetNotice("denied", "只有房主可以删歌");
                        L().Info("owner command denied: %s:%s owner=%s \"%s\"",
                                 chat::Name(e.plat), e.uid.c_str(), ap->OwnerText().c_str(),
                                 t.c_str());
                        return;
                    }
                    ap->OwnerRemoveRequest(trim(t.substr(dn)));
                    return;
                }

                // 随机点歌：随机点歌 [条件] / 点歌 随机 [条件]
                static const char* kRandPrefix[] = {"随机点歌", "!随机点歌", "/随机点歌",
                                                    "！随机点歌"};
                for (const char* p : kRandPrefix) {
                    size_t plen = strlen(p);
                    if (t.compare(0, plen, p) != 0) continue;
                    ap->AddRandomRequest(e.user, euid, trim(t.substr(plen)));
                    return;
                }

                static const char* kPrefix[] = {"点歌", "!点歌", "/点歌", "！点歌"};
                for (const char* p : kPrefix) {
                    size_t plen = strlen(p);
                    if (t.compare(0, plen, p) != 0) continue;
                    std::string q = trim(t.substr(plen));
                    if (q.compare(0, 6, "随机") == 0) {
                        ap->AddRandomRequest(e.user, euid, trim(q.substr(6)));
                    } else if (!q.empty()) {
                        ap->AddSongRequest(e.user, euid, q);
                    }
                    break;
                }
            };
            L().Info("danmaku: starting sources (platform=%s)",
                     ini.Get("danmaku", "platform", "bili").c_str());
            // 弹幕连接与点歌板解耦：只由 [danmaku] enabled 控制
            chat::StartFromIni(ini, dmCb);
        }
        if (reqOn && !dmuOn)
            L().Info("songrequest: enabled but danmaku disabled, no requests will arrive");
    }

    // —— 主采样循环 ——
    uint32_t lastResolve = 0;
    uint32_t resolveBackoff = 2000;   // 解析失败时指数退避，避免每 2 秒扫一次堆
    uint32_t lastSongScan = 0;
    uint32_t lastFlBase = 0;
    uint32_t lastFlSeq = 0;
    uint32_t lastSelectCheck = 0;
    bool prevInGame = false;
    // 本局记录（用于写入 plays.json）
    uint32_t playMusicId = 0, playMaxScore = 0;
    int playDiff = -1;
    // 结算时写进 plays_log.jsonl 的那份快照
    plays::Entry playEntry;
    bool playResultDone = false;   // 本局已按结算分记过账（退出时不再重复记）
    uint32_t lastResultScore = 0;   // 上一次看到的结算分（0 = 还没到结算）
    uint32_t prevMusicId = 0;
    Snapshot local;
    while (!g_stop.load()) {
        if (wantJudgeProbe) hook::DrainJudgeProbe();
        if (!demo) {
            if (app.request_enabled) {
                uint32_t now = now_ms();
                if (now - lastSelectCheck >= 1000) {
                    lastSelectCheck = now;
                    app.ExpireSelection();
                }
            }
            // 字符串签名扫描只扫私有堆（约 300MB），解析成功后地址在整个会话内稳定。
            // 失败时指数退避到 60 秒，避免反复扫描拖慢游戏。
            if (!profile.JudgesOk()) {
                uint32_t now = now_ms();
                if (now - lastResolve >= resolveBackoff) {
                    lastResolve = now;
                    profile.Resolve(scanner);
                    app.snap.profile_ok = profile.AnyOk();
                    if (profile.JudgesOk()) resolveBackoff = 2000;
                    else resolveBackoff = resolveBackoff >= 60000 ? 60000 : resolveBackoff * 2;
                    L().Info("profile resolve: %s (next retry in %ums)",
                             profile.JudgesOk() ? "ok" : "incomplete", resolveBackoff);
                }
            }
            // 曲目结构（换歌后地址会变）：每 10 秒重扫一次
            {
                uint32_t now = now_ms();
                if (now - lastSongScan >= 30000) {
                    lastSongScan = now;
                    profile.RescanSong(local.in_game);
                }
            }
            // FAST/LATE：hook 内部自动维护主对象，离开对局时清零
            if (hook::FastLateInstalled()) {
                if (prevInGame && !local.in_game) hook::ResetFastLate();
            }

            app.MaybeReloadQueueFromFile();   // 点歌队列和计分板无关，先看文件有没有被外部改过
            local = Snapshot{};
            local.note_total = 0;
            if (!app.scoreboard.load()) {
                // 计分板关闭：完全不读游戏内存，只保留心跳；同时把对外状态清空，
                // 避免叠加层继续显示上一局的旧数字。
                local = Snapshot{};
                local.profile_ok = false;
                local.status = "idle";
                local.profile_name = profileName;
                local.plugin_version = app.version;
                local.db_size = (uint32_t)app.db.size();
                local.hint = "计分板已关闭";
                {
                    std::lock_guard<std::mutex> g(app.mtx);
                    app.snap = local;
                }
                prevInGame = false;
                Sleep(pollMs);
                continue;
            }
            LARGE_INTEGER t0, t1, freq;
            QueryPerformanceFrequency(&freq);
            QueryPerformanceCounter(&t0);
            profile.Sample(local);
            if (flow) {
                // 对局中流程对象不存在：停止扫描，只做读取
                flow->SetPaused(local.in_game);
                flow->Sample(local);
            }
            local.profile_name = profileName;
            local.plugin_version = app.version;
            local.db_size = (uint32_t)app.db.size();
            local.demo = false;
            // 音符数：内存里读不到就用曲库补（c2s 里的 T_JUDGE_ALL），对局中也能拿到
            if (!local.note_total && local.music_id) {
                if (const SongInfo* si = app.db.FindById(local.music_id)) {
                    int d = local.difficulty;
                    if (d >= 0 && d < 6 && si->notes[d]) local.note_total = si->notes[d];
                }
            }
            // 进入游玩：标记对应点歌为「正在游玩」；回到选歌：移除该点歌
            if (app.request_enabled) {
                if (local.in_game) {
                    if (!prevInGame ||
                        (local.music_id != 0 && local.music_id != prevMusicId)) {
                        prevMusicId = local.music_id;
                        app.OnSongStarted(local.music_id);
                    }
                } else {
                    if (prevInGame) app.OnSongEnded();
                    prevMusicId = 0;
                }
            }
            // 本局成绩跟踪：进入对局后取分数最大值，结束时落盘
    // playResultDone：结算分已经写进聚合表/明细，退出时不要再记一遍（否则会出现 score=0 的脏行）
            if (local.in_game) {
                if (!prevInGame) { playMusicId = 0; playMaxScore = 0; playDiff = -1; playEntry = plays::Entry(); playResultDone = false; }
                if (local.music_id) playMusicId = local.music_id;
                if (local.difficulty >= 0) playDiff = local.difficulty;
                if (local.score > playMaxScore) playMaxScore = local.score;
                // 全程记录最后一次快照（结算时局内数据会被清零，所以边打边存）
                playEntry.music_id = playMusicId;
                playEntry.difficulty = playDiff;
                playEntry.score = playMaxScore;
                playEntry.jc = local.jc;
                playEntry.ju = local.ju;
                playEntry.at = local.at;
                playEntry.mi = local.mi;
                if (local.max_combo > playEntry.max_combo) playEntry.max_combo = local.max_combo;
                if (local.note_total) playEntry.note_total = local.note_total;
                else {
                    // 内存里的总音符数读不到（profile 偏移不对）：
                    // 已判定数之和在结算时正好等于总音符数，白捡
                    uint32_t judged = local.jc + local.ju + local.at + local.mi;
                    if (judged > playEntry.note_total) playEntry.note_total = judged;
                }
            } else if (prevInGame && playMusicId && playDiff >= 0) {
                // 内存里读不到总音符数时，用曲库里的（从 c2s 数的）补
                if (!playEntry.note_total && playMusicId && playDiff >= 0) {
                    if (const SongInfo* si = app.db.FindById(playMusicId))
                        if (playDiff < 6) playEntry.note_total = si->notes[playDiff];
                }
                if (PlaysAccount().empty() && !g_acctWarned) {
                    g_acctWarned = true;
                    L().Info("plays: account.txt 缺失或为空 -> 按本机记录（换卡玩会混账号）");
                }
                // 结算分已经记过，就别用局内最高分（score hook 失效时它是 0）再记一次
                if (!playResultDone) {
                    plays::Record(PlaysFile(), playMusicId, playDiff, playMaxScore);
                    L().Info("plays: record %u/%d -> %u", playMusicId, playDiff, playMaxScore);
                } else {
                    // 结算时已经记过账，这里只是退出，别打"record -> 0"误导人
                    L().Info("plays: exit %u/%d (already recorded by result)", playMusicId, playDiff);
                }
                // 明细在结算那一刻写（见 result_score 分支）；这里只在没抓到结算值时补一条。
                // 必须看 playResultDone：局内跟踪每 tick 都会把 music_id 填回来，
                // 只判 music_id 会在退出时再写一条 score=0 的重复明细。
                if (!playResultDone && playEntry.music_id) {
                    playEntry.ts = (uint64_t)std::chrono::duration_cast<std::chrono::milliseconds>(
                                       std::chrono::system_clock::now().time_since_epoch()).count();
                    plays::AppendEntry(PlaysLogFile(), playEntry);
                }
            }
            // 结算分：平时 0，进结算界面才被写成这一局的最终分（每首一次）
            {
                uint32_t rs = hook::ResultScoreInstalled() ? hook::ResultScore() : 0;
                if (rs == 0) lastResultScore = 0;
                else if (rs != lastResultScore) {
                    lastResultScore = rs;
                    if (playEntry.music_id && rs <= 1010000) {
                        playEntry.score = rs;
                        playEntry.ts = (uint64_t)std::chrono::duration_cast<std::chrono::milliseconds>(
                                           std::chrono::system_clock::now().time_since_epoch()).count();
                        plays::AppendEntry(PlaysLogFile(), playEntry);
                        // 聚合表也用结算分记一次（局内最高分常常是 0：score hook 不在）
                        plays::Record(PlaysFile(), playEntry.music_id, playEntry.difficulty, rs);
                        playResultDone = true;
                        L().Info("plays: result %u/%d -> %u (recorded)", playEntry.music_id, playEntry.difficulty, rs);
                        // 验证钩子：把结算分、0x1F528 捕获值、按判定算出来的分并排打一行
                        {
                            double v = 1.01 * playEntry.jc + 1.0 * playEntry.ju + 0.5 * playEntry.at;
                            unsigned calc = playEntry.note_total ? (unsigned)(v / playEntry.note_total * 1000000.0) : 0;
                            if (calc > 1010000) calc = 1010000;
                            L().Info("score probe: result=%u hook_cur=%u calc=%u jc=%u ju=%u at=%u mi=%u nt=%u",
                                     rs, hook::ScoreCurInstalled() ? hook::ScoreCur() : 0, calc,
                                     playEntry.jc, playEntry.ju, playEntry.at, playEntry.mi, playEntry.note_total);
                        }
                        playEntry.music_id = 0;   // 已经写过明细，退出时不再补
                    }
                }
            }
            if (!profile.AnyOk()) {
                local.hint = "插件未生效：读不到判定数据。"
                             "排查顺序 ①游戏版本是否等于 profile（当前 " + profileName +
                             "）②logs\\csk_hook.log 里 hook 是否 installed "
                             "③是否被别的 ASI 抢先打了同一处补丁。";
            } else if (!app.hook_score && !app.hook_combo && !app.hook_song &&
                       !app.hook_diff && !app.hook_maxscore) {
                local.hint = "判定数正常，但分数 / 曲目接口全部没装上："
                             "游戏更新后 RVA 变了，叠层里的分数会一直是 0。详见 logs\\csk_hook.log。";
            } else if (!dbHint.empty()) {
                local.hint = dbHint;
            }
            {
                std::lock_guard<std::mutex> g(app.mtx);
                app.snap = local;
            }
            QueryPerformanceCounter(&t1);
            {
                static double accUs = 0, maxUs = 0;
                static int n = 0;
                static uint32_t lastReport = 0;
                double us = (double)(t1.QuadPart - t0.QuadPart) * 1e6 / (double)freq.QuadPart;
                accUs += us; if (us > maxUs) maxUs = us; ++n;
                uint32_t nowMs = now_ms();
                if (lastReport == 0) lastReport = nowMs;
                if (nowMs - lastReport >= 5000) {
                    L().Info("sample: avg %.0fus max %.0fus n=%d in_game=%d",
                             accUs / (n > 0 ? n : 1), maxUs, n, local.in_game ? 1 : 0);
                    accUs = 0; maxUs = 0; n = 0; lastReport = nowMs;
                }
            }
            prevInGame = local.in_game;
        }
        // 非对局时降低采样频率：选歌/菜单阶段没必要 30Hz 读内存
        DWORD sleepMs = prevInGame ? (DWORD)pollMs
                                   : (DWORD)(pollMs > 100 ? pollMs : 100);
        Sleep(sleepMs);
    }

    if (flow) flow->Stop();
    g_http.Stop();
    if (demoThread.joinable()) demoThread.join();
    L().Info("worker thread exit");
    if (g_workerDone) SetEvent(g_workerDone);
}

static bool EnsureStarted() {
    if (g_started.exchange(true)) return true;
    g_stop = false;
    if (!g_workerDone) g_workerDone = CreateEventA(nullptr, TRUE, FALSE, nullptr);
    g_worker = std::thread(&WorkerThread);
    return true;
}

} // namespace csk

// —— ASI 导出 ——
extern "C" __declspec(dllexport) void InitializeASI() {
    csk::EnsureStarted();
}

extern "C" __declspec(dllexport) const char* GetCSKVersion() {
    return "chunithm-streamkit 1.0.7";
}

BOOL APIENTRY DllMain(HMODULE h, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        csk::g_module = h;
        std::set_terminate(&csk::TerminateHandler);
        DisableThreadLibraryCalls(h);
        csk::BootTrace("dllmain attach");
        // 极早安装分数 hook：此时游戏主逻辑尚未运行，从根本上避开
        // 「改写指令时游戏线程正好执行到该地址」的竞态闪退。
        csk::hook::Install();
        csk::BootTrace("early score hook done");
        csk::EnsureStarted();
        csk::BootTrace("dllmain attach done");
    } else if (reason == DLL_PROCESS_DETACH) {
        // 优雅停机：停服务器、发停止信号、等待工作线程收尾。
        // （不 join std::thread —— 事件等待避免加载器锁场景下的隐患。）
        csk::g_stop = true;
        csk::g_http.Stop();
        if (csk::g_workerDone) WaitForSingleObject(csk::g_workerDone, 3000);
    }
    return TRUE;
}
