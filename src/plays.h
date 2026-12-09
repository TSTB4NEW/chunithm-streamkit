// plays.h — 本机游玩记录：每局结束后累计 (歌曲, 难度) → 最高分 / 次数
// 存成 web\plays.json，覆盖层会把它和导入的 best.json 合并显示。
// 格式（故意极简，便于自己解析）：
//   {"386_2":[1008899,3,998000],"234_2":[1008433,1,1008433]}
// 值 = [历史最高分, 游玩次数, 最近一局分数]。第三项是给"刚才这局打了多少"用的，
// 叠层只读前两项，多出来的一项不影响旧解析。
#pragma once

#include <cstdio>
#include <cstring>
#include <map>
#include <string>
#include <vector>

namespace plays {

// 每局一行的详细记录（追加到 web\plays_log.jsonl）。和上面的聚合表分工：
//   plays.json      → 叠层显示用：曲+难度 → [最高分, 次数]
//   plays_log.jsonl → 每次结算一条：这一局具体打了什么、什么判定、多少分
struct Entry {
    uint64_t ts = 0;
    uint32_t music_id = 0;
    int difficulty = -1;
    uint32_t score = 0;
    uint32_t jc = 0, ju = 0, at = 0, mi = 0;
    uint32_t max_combo = 0;
    uint32_t note_total = 0;
};

inline void AppendEntry(const std::string& path, const Entry& e) {
    FILE* f = fopen(path.c_str(), "ab");
    if (!f) return;
    fprintf(f,
            "{\"ts\":%llu,\"music_id\":%u,\"difficulty\":%d,\"score\":%u,"
            "\"jc\":%u,\"ju\":%u,\"at\":%u,\"mi\":%u,\"max_combo\":%u,\"note_total\":%u}\n",
            (unsigned long long)e.ts, e.music_id, e.difficulty, e.score,
            e.jc, e.ju, e.at, e.mi, e.max_combo, e.note_total);
    fclose(f);
}

struct Rec {
    uint32_t score = 0;   // 历史最高
    uint32_t count = 0;   // 玩过几局（每局都 +1，不管打得多烂）
    uint32_t last  = 0;   // 最近一局
};

inline std::map<std::string, Rec>& Table() {
    static std::map<std::string, Rec> t;
    return t;
}

inline bool Load(const std::string& path) {
    Table().clear();
    FILE* f = fopen(path.c_str(), "rb");
    if (!f) return false;
    std::string s;
    char buf[4096];
    size_t n;
    while ((n = fread(buf, 1, sizeof(buf), f)) > 0) s.append(buf, n);
    fclose(f);

    // 逐对解析 "key":[score,count]
    size_t i = 0;
    while ((i = s.find('"', i)) != std::string::npos) {
        size_t k0 = i + 1;
        size_t k1 = s.find('"', k0);
        if (k1 == std::string::npos) break;
        std::string key = s.substr(k0, k1 - k0);
        size_t lb = s.find('[', k1);
        size_t rb = (lb == std::string::npos) ? std::string::npos : s.find(']', lb);
        if (lb == std::string::npos || rb == std::string::npos) break;
        uint32_t v0 = 0, v1 = 0, v2 = 0;
        // 旧文件只有两项，第三项缺省 0
        sscanf(s.c_str() + lb + 1, "%u,%u,%u", &v0, &v1, &v2);
        Rec r; r.score = v0; r.count = v1; r.last = v2;
        Table()[key] = r;
        i = rb + 1;
    }
    return true;
}

inline void Save(const std::string& path) {
    std::string out = "{";
    bool first = true;
    for (auto& kv : Table()) {
        char line[96];
        snprintf(line, sizeof(line), "%s\"%s\":[%u,%u,%u]", first ? "" : ",",
                 kv.first.c_str(), kv.second.score, kv.second.count, kv.second.last);
        out += line;
        first = false;
    }
    out += "}";
    FILE* f = fopen(path.c_str(), "wb");
    if (!f) return;
    fwrite(out.data(), 1, out.size(), f);
    fclose(f);
}

// 一局结束：每局都记 —— 次数 +1、最近分覆盖、最高分取大。
// 打成什么样都算一局（哪怕 auto play 挂了、分数很低），只有「没打完」才不记。
inline void Record(const std::string& path, uint32_t musicId, int diff, uint32_t score) {
    if (musicId == 0 || diff < 0) return;
    char key[32];
    snprintf(key, sizeof(key), "%u_%d", musicId, diff);
    Rec& r = Table()[key];
    if (score > r.score) r.score = score;
    r.last = score;
    r.count += 1;
    Save(path);
}

}  // namespace plays
