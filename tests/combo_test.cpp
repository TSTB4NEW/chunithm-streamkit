// 用本进程的四个判定计数回放 Profile::Sample，不启动游戏。
#include <cstdio>
#include "profile.h"

static bool replay(bool ring) {
    unsigned jc = 0, ju = 0, at = 0, mi = 0, head = 0, active = 0;
    char path[MAX_PATH];
    if (!GetTempFileNameA(".", "csk", 0, path)) return false;
    FILE* f = std::fopen(path, "w");
    if (!f) { std::remove(path); return false; }
    std::fprintf(f, "[test]\n");
    auto field = [&](const char* name, unsigned& counter) {
        std::fprintf(f, "%s.chain=!%llu\n", name, (unsigned long long)(uintptr_t)&counter);
    };
    field("justice_crit", jc);
    field("justice", ju);
    field("attack", at);
    field("miss", mi);
    field("play_state", active);
    if (ring) {
        std::fprintf(f, "[test.ring]\nenabled=1\ncount=4\nrecord_size=4\n");
        field("base", head);  // 空 ring：不产生事件，但仍应统计连击
    }
    std::fclose(f);
    csk::Ini ini;
    bool loaded = ini.Load(path);
    std::remove(path);
    csk::Profile profile;
    csk::ModuleScanner scanner;
    if (!loaded || !profile.Load(ini, "test") || profile.Resolve(scanner) != 5) return false;

    auto check = [&](unsigned current, unsigned peak, bool events) {
        csk::Snapshot snap{};
        profile.Sample(snap);
        if (!snap.raw_combo_valid && snap.chart_active == (active != 0) &&
            snap.combo == current && snap.max_combo == peak &&
            (snap.last_seq != 0) == (events && !ring)) return true;
        std::printf("ring=%d JC/J/AT/MI=%u/%u/%u/%u: got %u/%u, expected %u/%u, events=%d\n",
                    ring, jc, ju, at, mi, snap.combo, snap.max_combo, current, peak, snap.last_seq != 0);
        return false;
    };
    // 仅验证计数器兜底。谱面活动期间，新版插件没有原生读数就不输出估值。
    jc = 2;
    if (!check(2, 2, false)) return false;  // 首批双押计入连击，但不回放事件
    jc = 2372; ju = 8;
    if (!check(2380, 2380, true) || !check(2380, 2380, false)) return false;
    jc = ju = 0;
    if (!check(0, 0, false)) return false;
    jc = 1;
    if (!check(1, 1, false)) return false;
    jc = 1405; ju = 7; at = 1;
    if (!check(1413, 1413, true)) return false;
    mi = 1;
    if (!check(0, 1413, true)) return false;
    jc += 67;
    if (!check(67, 1413, true)) return false;  // 事件条数有上限，连击不能跟着截断

    jc = ju = at = mi = 0;
    if (!check(0, 0, false)) return false;
    active = 1; jc = 2;
    if (!check(0, 0, false)) return false;
    mi = 1;
    if (!check(0, 0, true)) return false;
    jc += 3;
    if (!check(0, 0, true)) return false;
    jc += 2;
    if (!check(0, 0, true)) return false;
    active = 0;  // 谱面结束且从未取得原生读数，此时才会输出计数器兜底值。
    return check(5, 5, false);
}

int main() {
    if (!replay(false) || !replay(true)) return 1;
    std::puts("combo_test passed");
    return 0;
}
