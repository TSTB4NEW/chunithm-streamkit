// chunithm-streamkit — jpnorm.h
// 日文文本归一化，供点歌模糊匹配使用。纯头文件，只依赖 STL，不碰 Win32。
//
//   ToHans(s)        片假名→平假名 + 日文新字体→简体
//                    「千本桜」→「千本樱」：观众用中文输入法打「千本樱」即可命中
//   KanaToRomaji(s)  假名→罗马音（拗音/促音/长音），汉字原样保留
//                    「エピクロス」→「epikurosu」；纯汉字标题没有假名可转，调用方不必生成
//   HasKana(s)       是否含 >=2 个假名（决定要不要生成罗马音索引）
//
// 表内容取自公开的日文新字体 / 简繁对应关系，码点写成数值，避免源文件编码影响。
// 曲库变更后可用 tools/verify_songdb.py 复验命中率。
#pragma once
#include <cstdint>
#include <cstddef>
#include <string>
#include <vector>
#include <unordered_map>

namespace csk {
namespace jp {

// UTF-8 单码点解码；非法字节按 1 字节原样输出，保证不丢字符
inline bool DecodeOne(const std::string& s, size_t i, char32_t& out, size_t& len) {
    const unsigned char c = (unsigned char)s[i];
    if (c < 0x80) { out = c; len = 1; return true; }
    if ((c >> 5) == 0x6 && i + 1 < s.size()) {
        out = (char32_t)(((c & 0x1F) << 6) | ((unsigned char)s[i + 1] & 0x3F));
        len = 2;
        return true;
    }
    if ((c >> 4) == 0xE && i + 2 < s.size()) {
        out = (char32_t)(((c & 0x0F) << 12) | (((unsigned char)s[i + 1] & 0x3F) << 6) |
                        ((unsigned char)s[i + 2] & 0x3F));
        len = 3;
        return true;
    }
    if ((c >> 3) == 0x1E && i + 3 < s.size()) {
        out = (char32_t)(((c & 0x07) << 18) | (((unsigned char)s[i + 1] & 0x3F) << 12) |
                        (((unsigned char)s[i + 2] & 0x3F) << 6) | ((unsigned char)s[i + 3] & 0x3F));
        len = 4;
        return true;
    }
    out = c;
    len = 1;
    return false;
}

inline void AppendUtf8(std::string& out, char32_t c) {
    if (c < 0x80) {
        out += (char)c;
    } else if (c < 0x800) {
        out += (char)(0xC0 | (c >> 6));
        out += (char)(0x80 | (c & 0x3F));
    } else if (c < 0x10000) {
        out += (char)(0xE0 | (c >> 12));
        out += (char)(0x80 | ((c >> 6) & 0x3F));
        out += (char)(0x80 | (c & 0x3F));
    } else {
        out += (char)(0xF0 | (c >> 18));
        out += (char)(0x80 | ((c >> 12) & 0x3F));
        out += (char)(0x80 | ((c >> 6) & 0x3F));
        out += (char)(0x80 | (c & 0x3F));
    }
}

// 片假名 U+30A1..U+30F6 → 平假名（减 0x60）
inline char32_t KataToHira(char32_t c) {
    if (c >= 0x30A1u && c <= 0x30F6u) return c - 0x60u;
    return c;
}

// 日文新字体 / 异体字 → 简体中文（218 项）
inline const std::unordered_map<char32_t, char32_t>& HansMap() {
    static const std::unordered_map<char32_t, char32_t> m = {
        {0x6771u, 0x4E1Cu}, {0x697Du, 0x4E50u}, {0x97FFu, 0x54CDu}, {0x685Cu, 0x6A31u},
        {0x7ADCu, 0x9F99u}, {0x9F8Du, 0x9F99u}, {0x60AAu, 0x6076u}, {0x696Du, 0x4E1Au},
        {0x5263u, 0x5251u}, {0x9ED2u, 0x9ED1u}, {0x84BCu, 0x82CDu}, {0x7D05u, 0x7EA2u},
        {0x9280u, 0x94F6u}, {0x9244u, 0x94C1u}, {0x92FCu, 0x94A2u}, {0x98A8u, 0x98CEu},
        {0x96F2u, 0x4E91u}, {0x96FBu, 0x7535u}, {0x8ECAu, 0x8F66u}, {0x98DBu, 0x98DEu},
        {0x9CE5u, 0x9E1Fu}, {0x9B5Au, 0x9C7Cu}, {0x7363u, 0x517Du}, {0x5922u, 0x68A6u},
        {0x611Bu, 0x7231u}, {0x6D99u, 0x6CEAu}, {0x7D42u, 0x7EC8u}, {0x7D76u, 0x7EDDu},
        {0x7121u, 0x65E0u}, {0x8ABFu, 0x8C03u}, {0x8CDBu, 0x8D5Eu}, {0x9023u, 0x8FDEu},
        {0x6483u, 0x51FBu}, {0x8FBAu, 0x8FB9u}, {0x8EE2u, 0x8F6Cu}, {0x5909u, 0x53D8u},
        {0x8AADu, 0x8BFBu}, {0x5199u, 0x5199u}, {0x4F53u, 0x4F53u}, {0x56FDu, 0x56FDu},
        {0x5B66u, 0x5B66u}, {0x4F1Au, 0x4F1Au}, {0x4E07u, 0x4E07u}, {0x70BAu, 0x4E3Au},
        {0x5F93u, 0x4ECEu}, {0x6642u, 0x65F6u}, {0x9593u, 0x95F4u}, {0x95A2u, 0x5173u},
        {0x958Bu, 0x5F00u}, {0x9580u, 0x95E8u}, {0x554Fu, 0x95EEu}, {0x984Cu, 0x9898u},
        {0x96E3u, 0x96BEu}, {0x7DDAu, 0x7EBFu}, {0x7DD1u, 0x7EFFu}, {0x85CDu, 0x84DDu},
        {0x8F1Du, 0x8F89u}, {0x9583u, 0x95EAu}, {0x93E1u, 0x955Cu}, {0x9396u, 0x9501u},
        {0x9283u, 0x67AAu}, {0x5F3Eu, 0x5F39u}, {0x58CAu, 0x574Fu}, {0x6EC5u, 0x706Du},
        {0x9060u, 0x8FDCu}, {0x8A18u, 0x8BB0u}, {0x61B6u, 0x5FC6u}, {0x7D04u, 0x7EA6u},
        {0x904Bu, 0x8FD0u}, {0x8DE1u, 0x8FF9u}, {0x73FEu, 0x73B0u}, {0x5B9Fu, 0x5B9Eu},
        {0x4EEEu, 0x5047u}, {0x904Eu, 0x8FC7u}, {0x9CF4u, 0x9E23u}, {0x8F2Au, 0x8F6Eu},
        {0x899Au, 0x89C9u}, {0x91C8u, 0x91CAu}, {0x559Au, 0x5524u}, {0x9858u, 0x613Fu},
        {0x58F0u, 0x58F0u}, {0x8449u, 0x53F6u}, {0x8A9Eu, 0x8BEDu}, {0x4F1Du, 0x4F20u},
        {0x8AACu, 0x8BF4u}, {0x8A71u, 0x8BDDu}, {0x6B74u, 0x5386u}, {0x59EBu, 0x59ECu},
        {0x8056u, 0x5723u}, {0x970Au, 0x7075u}, {0x83EFu, 0x534Eu}, {0x5D50u, 0x5C9Au},
        {0x5712u, 0x56EDu}, {0x9375u, 0x952Eu}, {0x713Cu, 0x70E7u}, {0x8133u, 0x8111u},
        {0x6F3Fu, 0x6D46u}, {0x5F37u, 0x5F3Au}, {0x52DDu, 0x80DCu}, {0x8CA0u, 0x8D1Fu},
        {0x6226u, 0x6218u}, {0x95D8u, 0x6597u}, {0x52D5u, 0x52A8u}, {0x50CDu, 0x52A8u},
        {0x6C17u, 0x6C14u}, {0x967Du, 0x9633u}, {0x9670u, 0x9634u}, {0x6681u, 0x6653u},
        {0x9727u, 0x96FEu}, {0x6C37u, 0x51B0u}, {0x7114u, 0x7130u}, {0x84EEu, 0x83B2u},
        {0x5BFEu, 0x5BF9u}, {0x5E7Eu, 0x51E0u}, {0x96A3u, 0x90BBu}, {0x5275u, 0x521Bu},
        {0x5FA9u, 0x590Du}, {0x5E30u, 0x5F52u}, {0x7F70u, 0x7F5Au}, {0x5BE9u, 0x5BA1u},
        {0x7D46u, 0x7ECAu}, {0x7E4Bu, 0x7CFBu}, {0x7D99u, 0x7EE7u}, {0x7D9Au, 0x7EEDu},
        {0x6975u, 0x6781u}, {0x9CF3u, 0x51E4u}, {0x7345u, 0x72EEu}, {0x9DB4u, 0x9E64u},
        {0x4E80u, 0x9F9Fu}, {0x9BE8u, 0x9CB8u}, {0x69D8u, 0x6837u}, {0x9054u, 0x8FBEu},
        {0x50D5u, 0x4EC6u}, {0x8AB0u, 0x8C01u}, {0x507Du, 0x4F2Au}, {0x7D75u, 0x7ED8u},
        {0x95C7u, 0x6697u}, {0x767Au, 0x53D1u}, {0x9AEAu, 0x53D1u}, {0x6B6Fu, 0x9F7Fu},
        {0x50B7u, 0x4F24u}, {0x81D3u, 0x810Fu}, {0x4ECFu, 0x4F5Bu}, {0x8C9Du, 0x8D1Du},
        {0x7A40u, 0x8C37u}, {0x9EA6u, 0x9EA6u}, {0x6E6Fu, 0x6C64u}, {0x9577u, 0x957Fu},
        {0x5E83u, 0x5E7Fu}, {0x8EFDu, 0x8F7Bu}, {0x9045u, 0x8FDFu}, {0x6E80u, 0x6EE1u},
        {0x500Bu, 0x4E2Au}, {0x7D44u, 0x7EC4u}, {0x6570u, 0x6570u}, {0x8A08u, 0x8BA1u},
        {0x5897u, 0x589Eu}, {0x6E1Bu, 0x51CFu}, {0x4E26u, 0x5E76u}, {0x63C3u, 0x9F50u},
        {0x96E2u, 0x79BBu}, {0x7D50u, 0x7ED3u}, {0x65ADu, 0x65ADu}, {0x6F70u, 0x6E83u},
        {0x589Cu, 0x5760u}, {0x99C6u, 0x9A71u}, {0x9032u, 0x8FDBu}, {0x65ACu, 0x65A9u},
        {0x51CDu, 0x51BBu}, {0x9589u, 0x95EDu}, {0x96A0u, 0x9690u}, {0x898Bu, 0x89C1u},
        {0x89B3u, 0x89C2u}, {0x8996u, 0x89C6u}, {0x8074u, 0x542Cu}, {0x805Eu, 0x95FBu},
        {0x8B58u, 0x8BC6u}, {0x7FD2u, 0x4E60u}, {0x60A9u, 0x607Cu}, {0x9A5Au, 0x60CAu},
        {0x904Au, 0x6E38u}, {0x622Fu, 0x620Fu}, {0x7AF6u, 0x7ADEu}, {0x6557u, 0x8D25u},
        {0x88C5u, 0x88C5u}, {0x98FEu, 0x9970u}, {0x6383u, 0x626Bu}, {0x7BC9u, 0x7B51u},
        {0x8A2Du, 0x8BBEu}, {0x66F8u, 0x4E66u}, {0x9332u, 0x5F55u}, {0x8A33u, 0x8BD1u},
        {0x8A3Cu, 0x8BC1u}, {0x9928u, 0x9986u}, {0x90F7u, 0x4E61u}, {0x5834u, 0x573Au},
        {0x51E6u, 0x5904u}, {0x6A4Bu, 0x6865u}, {0x99C5u, 0x7AD9u}, {0x8266u, 0x8230u},
        {0x6A5Fu, 0x673Au}, {0x7832u, 0x70AEu}, {0x69CDu, 0x67AAu}, {0x93A7u, 0x94E0u},
        {0x7D0Bu, 0x7EB9u}, {0x5E2Fu, 0x5E26u}, {0x91DDu, 0x9488u}, {0x7CF8u, 0x4E1Du},
        {0x7E04u, 0x7EF3u}, {0x9418u, 0x949Fu}, {0x9234u, 0x94C3u}, {0x7D19u, 0x7EB8u},
        {0x518Au, 0x518Cu}, {0x5DFBu, 0x5377u}, {0x9801u, 0x9875u}, {0x8A69u, 0x8BD7u},
        {0x8A5Eu, 0x8BCDu}, {0x7BC0u, 0x8282u},
        // 日文曲名里偶见的繁体/异体（日文新字体表未覆盖的写法）
        {0x570Bu, 0x56FDu}, {0x6A02u, 0x4E50u}, {0x5B78u, 0x5B66u}, {0x6703u, 0x4F1Au}, {0x9AD4u, 0x4F53u}, {0x6230u, 0x6218u}, {0x9B25u, 0x6597u}, {0x88CFu, 0x91CCu}, {0x7570u, 0x5F02u}, {0x5F8Cu, 0x540Eu}, {0x56E3u, 0x56E2u}, {0x5EFBu, 0x56DEu}, {0x6E07u, 0x6E34u}, {0x4E57u, 0x4E58u}, {0x5504u, 0x5457u},
        {0x985Eu, 0x7C7Bu}, {0x865Fu, 0x53F7u}, {0x9078u, 0x9009u}, {0x969Bu, 0x9645u},
        {0x9E97u, 0x4E3Du},
    };
    return m;
}

inline std::string ToHans(const std::string& s) {
    const std::unordered_map<char32_t, char32_t>& tab = HansMap();
    std::string out;
    out.reserve(s.size());
    for (size_t i = 0; i < s.size();) {
        char32_t c = 0;
        size_t n = 1;
        if (!DecodeOne(s, i, c, n)) {
            out += s[i];
            ++i;
            continue;
        }
        c = KataToHira(c);
        auto it = tab.find(c);
        AppendUtf8(out, it == tab.end() ? c : it->second);
        i += n;
    }
    return out;
}

inline bool HasKana(const std::string& s) {
    int n = 0;
    for (size_t i = 0; i < s.size();) {
        char32_t c = 0;
        size_t len = 1;
        if (!DecodeOne(s, i, c, len)) {
            ++i;
            continue;
        }
        if ((c >= 0x3041u && c <= 0x309Fu) || (c >= 0x30A1u && c <= 0x30FAu)) ++n;
        i += len;
    }
    return n >= 2;
}

// 拗音两码点表（key = 前码点 << 32 | 后码点）
inline const std::unordered_map<uint64_t, const char*>& RomajiPair() {
    static const std::unordered_map<uint64_t, const char*> m = {
        {0x304Dull << 32 | 0x3083ull, "kya"}, {0x304Dull << 32 | 0x3085ull, "kyu"}, {0x304Dull << 32 | 0x3087ull, "kyo"},
        {0x3057ull << 32 | 0x3083ull, "sha"}, {0x3057ull << 32 | 0x3085ull, "shu"}, {0x3057ull << 32 | 0x3087ull, "sho"},
        {0x3061ull << 32 | 0x3083ull, "cha"}, {0x3061ull << 32 | 0x3085ull, "chu"}, {0x3061ull << 32 | 0x3087ull, "cho"},
        {0x306Bull << 32 | 0x3083ull, "nya"}, {0x306Bull << 32 | 0x3085ull, "nyu"}, {0x306Bull << 32 | 0x3087ull, "nyo"},
        {0x3072ull << 32 | 0x3083ull, "hya"}, {0x3072ull << 32 | 0x3085ull, "hyu"}, {0x3072ull << 32 | 0x3087ull, "hyo"},
        {0x307Full << 32 | 0x3083ull, "mya"}, {0x307Full << 32 | 0x3085ull, "myu"}, {0x307Full << 32 | 0x3087ull, "myo"},
        {0x308Aull << 32 | 0x3083ull, "rya"}, {0x308Aull << 32 | 0x3085ull, "ryu"}, {0x308Aull << 32 | 0x3087ull, "ryo"},
        {0x304Eull << 32 | 0x3083ull, "gya"}, {0x304Eull << 32 | 0x3085ull, "gyu"}, {0x304Eull << 32 | 0x3087ull, "gyo"},
        {0x3058ull << 32 | 0x3083ull, "ja"}, {0x3058ull << 32 | 0x3085ull, "ju"}, {0x3058ull << 32 | 0x3087ull, "jo"},
        {0x3073ull << 32 | 0x3083ull, "bya"}, {0x3073ull << 32 | 0x3085ull, "byu"}, {0x3073ull << 32 | 0x3087ull, "byo"},
        {0x3074ull << 32 | 0x3083ull, "pya"}, {0x3074ull << 32 | 0x3085ull, "pyu"}, {0x3074ull << 32 | 0x3087ull, "pyo"},
    };
    return m;
}

inline const std::unordered_map<char32_t, const char*>& RomajiSingle() {
    static const std::unordered_map<char32_t, const char*> m = {
        {0x3042u, "a"}, {0x3041u, "a"}, {0x3044u, "i"}, {0x3043u, "i"}, {0x3046u, "u"}, {0x3045u, "u"},
        {0x3048u, "e"}, {0x3047u, "e"}, {0x304Au, "o"}, {0x3049u, "o"}, {0x304Bu, "ka"}, {0x304Du, "ki"},
        {0x304Fu, "ku"}, {0x3051u, "ke"}, {0x3053u, "ko"}, {0x3055u, "sa"}, {0x3057u, "shi"}, {0x3059u, "su"},
        {0x305Bu, "se"}, {0x305Du, "so"}, {0x305Fu, "ta"}, {0x3061u, "chi"}, {0x3064u, "tsu"}, {0x3066u, "te"},
        {0x3068u, "to"}, {0x306Au, "na"}, {0x306Bu, "ni"}, {0x306Cu, "nu"}, {0x306Du, "ne"}, {0x306Eu, "no"},
        {0x306Fu, "ha"}, {0x3072u, "hi"}, {0x3075u, "fu"}, {0x3078u, "he"}, {0x307Bu, "ho"}, {0x307Eu, "ma"},
        {0x307Fu, "mi"}, {0x3080u, "mu"}, {0x3081u, "me"}, {0x3082u, "mo"}, {0x3084u, "ya"}, {0x3083u, "ya"},
        {0x3086u, "yu"}, {0x3085u, "yu"}, {0x3088u, "yo"}, {0x3087u, "yo"}, {0x3089u, "ra"}, {0x308Au, "ri"},
        {0x308Bu, "ru"}, {0x308Cu, "re"}, {0x308Du, "ro"}, {0x308Fu, "wa"}, {0x3092u, "wo"}, {0x3093u, "n"},
        {0x304Cu, "ga"}, {0x304Eu, "gi"}, {0x3050u, "gu"}, {0x3052u, "ge"}, {0x3054u, "go"}, {0x3056u, "za"},
        {0x3058u, "ji"}, {0x3062u, "ji"}, {0x305Au, "zu"}, {0x3065u, "zu"}, {0x305Cu, "ze"}, {0x305Eu, "zo"},
        {0x3060u, "da"}, {0x3067u, "de"}, {0x3069u, "do"}, {0x3070u, "ba"}, {0x3073u, "bi"}, {0x3076u, "bu"},
        {0x3079u, "be"}, {0x307Cu, "bo"}, {0x3071u, "pa"}, {0x3074u, "pi"}, {0x3077u, "pu"}, {0x307Au, "pe"},
        {0x307Du, "po"}, {0x3094u, "vu"},
    };
    return m;
}

// 假名 → 罗马音。促音复制下一音节首字母，长音符丢弃，非假名原样保留。
inline std::string KanaToRomaji(const std::string& s) {
    std::vector<char32_t> cs;
    cs.reserve(s.size());
    for (size_t i = 0; i < s.size();) {
        char32_t c = 0;
        size_t n = 1;
        if (!DecodeOne(s, i, c, n)) {
            cs.push_back(0x3Fu);
            ++i;
            continue;
        }
        cs.push_back(KataToHira(c));
        i += n;
    }
    const std::unordered_map<uint64_t, const char*>& pr = RomajiPair();
    const std::unordered_map<char32_t, const char*>& sg = RomajiSingle();
    std::string out;
    out.reserve(cs.size() * 2);
    for (size_t i = 0; i < cs.size();) {
        const char32_t c = cs[i];
        if (c == 0x3063u && i + 1 < cs.size()) {   // っ：复制下一音节首字母
            const uint64_t k2 = ((uint64_t)cs[i + 1] << 32) |
                                (i + 2 < cs.size() ? (uint64_t)cs[i + 2] : 0ull);
            auto p2 = pr.find(k2);
            auto s2 = sg.find(cs[i + 1]);
            const char* r = p2 != pr.end() ? p2->second : (s2 != sg.end() ? s2->second : nullptr);
            if (r && r[0]) out += r[0];
            ++i;
            continue;
        }
        if (c == 0x30FCu) {   // ー 长音符不代表音节
            ++i;
            continue;
        }
        if (i + 1 < cs.size()) {
            auto p = pr.find(((uint64_t)c << 32) | (uint64_t)cs[i + 1]);
            if (p != pr.end()) {
                out += p->second;
                i += 2;
                continue;
            }
        }
        auto st = sg.find(c);
        if (st != sg.end()) {
            out += st->second;
            ++i;
            continue;
        }
        AppendUtf8(out, c);
        ++i;
    }
    return out;
}

} // namespace jp
} // namespace csk
