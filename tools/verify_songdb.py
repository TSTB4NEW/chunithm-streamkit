# -*- coding: utf-8 -*-
"""点歌匹配层的回归校验（不依赖编译器）。

复刻 src/jpnorm.h + songdb.h 的归一化与打分，拿真实曲库验算：
  [A] 含日文新字体/繁体的标题，用「简体化标题」查 → 应命中自己
  [B] 纯假名标题，用「罗马音」查 → 应命中自己
  [C] 含假名的标题，用「去假名串」查 → 应命中自己
另外报告归一化后为空 / 撞名的条目数。

用法：
    python tools/verify_songdb.py [--db bin/chunithm_streamkit/music_db.tsv]
退出码 0 = 三组命中率都 >= 95%。
"""
import os, re, sys, argparse

# Windows 控制台默认 GBK，打印中文会抛 UnicodeEncodeError
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_tables(path):
    H = open(path, encoding="utf-8").read()
    HANS = {int(a, 16): int(b, 16) for a, b in
            re.findall(r"\{(0x[0-9A-F]{4})u, (0x[0-9A-F]{4})u\}",
                       H.split("HansMap")[1].split("RomajiPair")[0])}
    seg_pair = H.split("RomajiPair()")[1].split("    };")[0]
    seg_sing = H.split("RomajiSingle()")[1].split("    };")[0]
    PAIR = {(int(a, 16), int(b, 16)): v for a, b, v in
            re.findall(r"\{(0x[0-9A-F]+)ull << 32 \| (0x[0-9A-F]+)ull, \"(\w+)\"\}", seg_pair)}
    SING = {int(a, 16): v for a, v in re.findall(r"\{(0x[0-9A-F]{4})u, \"(\w+)\"\}", seg_sing)}
    return HANS, PAIR, SING


def make_helpers(HANS, PAIR, SING):
    def norm_text(s):
        out, i, n = [], 0, len(s)
        while i < n:
            c = s[i]; o = ord(c)
            if o < 0x80:
                if c in " \t\r\n": i += 1; continue
                if c == "'" and i + 2 < n and s[i + 1] in "rR" and s[i + 2] in "eE":
                    out.append("are"); i += 3; continue
                if c in "-_.,:;'\"()[]{}!?/\\&+": i += 1; continue
                out.append(c.lower()); i += 1
            elif o == 0x3000:
                i += 1
            else:
                out.append(c); i += 1
        return "".join(out)

    def k2h(o):
        return o - 0x60 if 0x30A1 <= o <= 0x30F6 else o

    def to_hans(s):
        return "".join(chr(HANS.get(k2h(ord(c)), k2h(ord(c)))) for c in s)

    def is_kana(o):
        return (0x3041 <= o <= 0x309F) or o == 0x30FC or (0x30FD <= o <= 0x30FE) or (0x3099 <= o <= 0x309C)

    def norm_query(s):
        t = to_hans(norm_text(s))
        stripped = "".join(c for c in t if not is_kana(ord(c)))
        if stripped != t and (len(stripped) < 2 or len(stripped) * 2 < len(t)):
            return t
        return stripped

    def has_kana(s):
        return sum(1 for c in s if 0x3041 <= ord(c) <= 0x309F or 0x30A1 <= ord(c) <= 0x30FA) >= 2

    def kana_romaji(s):
        cs = [k2h(ord(c)) for c in s]; out = []; i = 0; L = len(cs)
        while i < L:
            c = cs[i]
            if c == 0x3063 and i + 1 < L:
                r = PAIR.get((cs[i + 1], cs[i + 2] if i + 2 < L else 0)) or SING.get(cs[i + 1])
                if r: out.append(r[0])
                i += 1; continue
            if c == 0x30FC: i += 1; continue
            if i + 1 < L and (c, cs[i + 1]) in PAIR:
                out.append(PAIR[(c, cs[i + 1])]); i += 2; continue
            if c in SING:
                out.append(SING[c]); i += 1; continue
            out.append(chr(c)); i += 1
        return "".join(out)

    def romaji_key(t):
        if not has_kana(t): return ""
        b = []
        for ch in kana_romaji(t):
            o = ord(ch)
            if o >= 0x80: b.append(ch); continue
            c = ch.lower()
            b.append(c if c.isalnum() else " ")
        return "".join(b).replace(" ", "")

    return norm_text, to_hans, norm_query, is_kana, has_kana, romaji_key


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(ROOT, "bin", "chunithm_streamkit", "music_db.tsv"))
    ap.add_argument("--jp", default=os.path.join(ROOT, "src", "jpnorm.h"))
    ap.add_argument("--min-rate", type=float, default=0.95)
    a = ap.parse_args()
    if not os.path.isfile(a.db):
        print("找不到曲库：%s（用 --db 指定）" % a.db); return 2

    HANS, PAIR, SING = load_tables(a.jp)
    norm_text, to_hans, norm_query, is_kana, has_kana, romaji_key = make_helpers(HANS, PAIR, SING)
    print("tables: hans=%d pair=%d single=%d" % (len(HANS), len(PAIR), len(SING)))

    songs = []
    with open(a.db, encoding="utf-8-sig") as f:
        for line in f:
            c = line.rstrip("\n").split("\t")
            if len(c) < 3: continue
            try: sid = int(c[0])
            except ValueError: continue
            songs.append((sid, c[1], c[2]))
    idx = [{"id": i, "title": t, "artist": ar, "norm": norm_query(t), "romaji": romaji_key(t)}
           for i, t, ar in songs]
    print("songs %d" % len(idx))

    def score(e, q, asciiQ):
        t = e["norm"]; sc = 0
        if t == q: sc = 1000
        elif q and t.startswith(q): sc = 800 - min(199, len(t) - len(q))
        else:
            p = t.find(q) if q else -1
            if p >= 0: sc = 600 - min(199, p)
        if sc == 0:
            ar = norm_query(e["artist"])
            if ar and q and q in ar: sc = 300
        if asciiQ and e["romaji"]:
            r = e["romaji"]
            if r == q: sc = max(sc, 900)
            elif r.startswith(q): sc = max(sc, 720 - min(199, len(r) - len(q)))
            elif q in r: sc = max(sc, 520)
        if sc == 0 and len(q) >= 3:
            it = iter(t)
            if all(ch in it for ch in q): sc = 360
        return sc

    def best(raw):
        q = norm_query(raw)
        if not q: return None, 0
        asciiQ = all(ord(c) < 0x80 for c in q)
        b = None; bs = 0
        for e in idx:
            s = score(e, q, asciiQ)
            if s > bs: b, bs = e, s
        return b, bs

    A = [e for e in idx if any(ord(c) in HANS for c in e["title"])]
    okA = [e for e in A if (lambda r: r[0] and r[0]["title"] == e["title"])(best(to_hans(e["title"])))]
    B = [e for e in idx if e["romaji"] and all(ord(c) < 0x80 for c in e["romaji"])]
    okB = [e for e in B if (lambda r: r[0] and r[0]["title"] == e["title"])(best(e["romaji"]))]
    C = [e for e in idx if any(is_kana(ord(c)) for c in norm_text(e["title"])) and norm_query(e["title"])]
    okC = [e for e in C if (lambda r: r[0] and r[0]["title"] == e["title"])(best(e["norm"]))]

    def rate(name, tot, okn):
        p = 100.0 * okn / tot if tot else 100.0
        print("[%s] %d 首 → 命中自身 %d (%.1f%%)" % (name, tot, okn, p))
        return p / 100.0

    rA = rate("A 简体化标题", len(A), len(okA))
    rB = rate("B 罗马音    ", len(B), len(okB))
    rC = rate("C 去假名串  ", len(C), len(okC))

    empty = [e for e in idx if len(e["norm"]) < 2]
    dup = {}
    for e in idx: dup.setdefault(e["norm"], []).append(e["title"])
    collide = [(k, v) for k, v in dup.items() if len(v) > 1 and k]
    print("归一化后为空 %d 首；撞名组 %d（多数是同曲不同版本）" % (len(empty), len(collide)))

    fail = min(rA, rB, rC) < a.min_rate
    print("FAIL（命中率低于 %.0f%%）" % (a.min_rate * 100) if fail else "PASS")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
