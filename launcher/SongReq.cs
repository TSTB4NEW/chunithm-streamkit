using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

namespace StreamKit.Launcher
{
    /// <summary>一首曲目（music_db.tsv 一行）+ 归一化检索文本 + 别名</summary>
    public sealed class SongInfo
    {
        public int Id;
        public string Title = "";
        public string Artist = "";
        public double Bpm;
        public double[] Consts = new double[6];
        public string WeTag = "";
        public string Genre = "";
        public string Version = "";
        public string NormTitle = "";
        public string NormArtist = "";
        public string Romaji = "";        // 假名标题的罗马音（汉字标题为空）
        public List<string> Aliases = new List<string>();
    }

    /// <summary>队列里的一条点歌</summary>
    public sealed class ReqItem
    {
        public int Id;
        public int SongId;
        public uint Uid;
        public string Title = "";
        public string Artist = "";
        public string User = "";
        public string Query = "";
        public string Genre = "";      // 分类（游戏标签：ORIGINAL / VARIETY …）
        public string Version = "";    // 版本（曲库第 13 列）
        public int Difficulty;
        public double Cst = 0;
        public long TMs;
        public bool Playing;
        public string Plat = "bili";
    }

    public sealed class ReqCandidate
    {
        public SongInfo Song;
        public int Score;
    }

    /// <summary>
    /// 点歌：曲库 + 别名 + 模糊匹配 + 队列规则。
    /// 规则照搬插件 src/songdb.h + src/app.cpp，别再另发明一套：
    ///   标题精确 1000 &gt; 别名精确 950 &gt; 标题前缀 800 &gt; 别名前缀 780 &gt; 标题包含 600
    ///   &gt; 别名包含 560 &gt; 编辑距离 470 &gt; 曲师包含 300；纯数字按 ID。
    /// </summary>
    public sealed class SongReq
    {
        public static readonly string[] DiffNames = { "BASIC", "ADVANCED", "EXPERT", "MASTER", "ULTIMA", "WORLD'S END" };

        private readonly object _lock = new object();
        private readonly Dictionary<int, SongInfo> _songs = new Dictionary<int, SongInfo>();
        private readonly List<ReqItem> _items = new List<ReqItem>();
        private readonly Dictionary<uint, long> _lastAt = new Dictionary<uint, long>();

        private int _seq;
        private bool _loaded;

        public bool Enabled = true;
        public int Max = 12;
        public int MaxPerUser = 0;      // 0 = 不限（与启动器的 ini 默认值保持一致）
        public int CooldownSecs = 0;    // 0 = 不限（与 ini 默认一致）

        public string NoticeStatus = "";
        public string NoticeText = "";
        public long NoticeAt;

        public bool PendingActive;
        public long PendingAt;   // 候选创建时刻；序列化必须复用这个值
        public uint PendingUid;
        public string PendingUser = "";
        public string PendingQuery = "";
        public int PendingDiff = -1;
        public List<ReqCandidate> PendingList = new List<ReqCandidate>();


        // ---------------- 归一化 ----------------

        private static bool IsJunk(char c)
        {
            if (char.IsWhiteSpace(c)) return true;
            if (c < 0x80)
                return !(char.IsLetterOrDigit(c));
            // 中日文标点：一般标点区、CJK 标点、全角符号
            if (c >= 0x2010 && c <= 0x206F) return true;
            if (c >= 0x3000 && c <= 0x303F) return true;
            if (c >= 0xFF01 && c <= 0xFF20) return true;
            if (c >= 0xFF3B && c <= 0xFF40) return true;
            if (c >= 0xFF5B && c <= 0xFF65) return true;
            return false;
        }

        /// <summary>
        /// 检索归一化：日文新字体/片假名先转成简体（千本桜→千本樱、センチ→せんち），
        /// 再去空白与标点、全角转半角、转小写。
        /// </summary>
        public static string Norm(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var sb = new StringBuilder(s.Length);
            foreach (var ch in JpNorm.ToHans(s))
            {
                var c = ch;
                if (c >= '\uFF01' && c <= '\uFF5E') c = (char)(c - 0xFEE0);
                if (c == '\u3000' || IsJunk(c)) continue;
                sb.Append(char.ToLowerInvariant(c));
            }
            return sb.ToString();
        }

        private static int EditDistance(string a, string b, int maxD)
        {
            int la = a.Length, lb = b.Length;
            if (Math.Abs(la - lb) > maxD) return maxD + 1;
            if (la == 0) return lb;
            if (lb == 0) return la;
            var prev = new int[lb + 1];
            var cur = new int[lb + 1];
            for (int j = 0; j <= lb; ++j) prev[j] = j;
            for (int i = 1; i <= la; ++i)
            {
                cur[0] = i;
                int rowMin = cur[0];
                for (int j = 1; j <= lb; ++j)
                {
                    int cost = a[i - 1] == b[j - 1] ? 0 : 1;
                    int v = Math.Min(Math.Min(prev[j] + 1, cur[j - 1] + 1), prev[j - 1] + cost);
                    cur[j] = v;
                    if (v < rowMin) rowMin = v;
                }
                if (rowMin > maxD) return maxD + 1;
                var t = prev; prev = cur; cur = t;
            }
            return prev[lb];
        }

        // ---------------- 曲库 ----------------

        public void EnsureLoaded()
        {
            lock (_lock)
            {
                if (_loaded) return;
                _loaded = true;
                // 曲库/别名跟插件的 data_dir 走（Paths.PluginDataDir），游戏目录那份只作兜底：
                // 以前这里写死 GameBin\chunithm_streamkit，安装脚本把 data_dir 指到别处后
                // 成绩页正常、点歌全「没找到」—— 曲库 0 条。
                var dataDir = Paths.PluginDataDir;
                var legacyDir = Paths.PluginConfigDir;
                LoadSongs(Path.Combine(dataDir, "music_db.tsv"));
                if (_songs.Count == 0 && !string.Equals(dataDir, legacyDir, StringComparison.OrdinalIgnoreCase))
                    LoadSongs(Path.Combine(legacyDir, "music_db.tsv"));
                LoadAliases(Path.Combine(Paths.StateDir, "music_alias.tsv"));
                LoadAliases(Path.Combine(dataDir, "music_alias.tsv"));
                LoadAliases(Path.Combine(legacyDir, "music_alias.tsv"));
                LoadAliases(Path.Combine(Paths.Root, "config", "music_alias.tsv"));
                LoadAliases(Path.Combine(dataDir, "music_alias_cache.tsv"));   // 插件那份缓存
                LoadAliases(Path.Combine(Paths.StateDir, "music_alias_cache.tsv"));
                LoadAliases(AliasCachePath);     // 上次从落雪拉到的别名，先垫上用
                MigrateLegacyQueue();
                LoadQueueLocked();
                _queueMtime = MtimeOf(QueuePath);
                Log.Write("songreq: songs=" + _songs.Count + " queue=" + _items.Count + " file=" + QueuePath);
            }
        }

        private void LoadSongs(string path)
        {
            try
            {
                if (!File.Exists(path)) { Log.Write("songreq: no music_db at " + path); return; }
                foreach (var raw in File.ReadLines(path, Encoding.UTF8))
                {
                    var s = raw.Trim('\uFEFF', '\r', '\n');
                    if (s.Length == 0 || s[0] == '#') continue;
                    var c = s.Split('\t');
                    if (c.Length < 3) continue;
                    int id;
                    if (!int.TryParse(c[0], out id)) continue;
                    var si = new SongInfo { Id = id, Title = c[1], Artist = c[2] };
                    for (int i = 0; i < 6; ++i)
                    {
                        int col = 4 + i;
                        double v;
                        if (c.Length > col && double.TryParse(c[col], NumberStyles.Float, CultureInfo.InvariantCulture, out v))
                            si.Consts[i] = v;
                    }
                    if (c.Length > 10) si.WeTag = c[10];
                    if (c.Length > 11) si.Genre = c[11];
                    if (c.Length > 12) si.Version = c[12];
                    si.NormTitle = Norm(si.Title);
                    si.NormArtist = Norm(si.Artist);
                    // 假名标题额外生成罗马音索引：英文输入法打 epikurosu 也能命中
                    si.Romaji = JpNorm.HasKana(si.Title) ? Norm(JpNorm.KanaToRomaji(si.Title)) : "";
                    _songs[id] = si;
                }
            }
            catch (Exception e) { Log.Write("songreq: load db failed " + e.Message); }
        }

        private void LoadAliases(string path)
        {
            try
            {
                if (!File.Exists(path)) return;
                int n = 0;
                foreach (var raw in File.ReadLines(path, Encoding.UTF8))
                {
                    var s = raw.Trim('\uFEFF', '\r', '\n');
                    if (s.Length == 0 || s[0] == '#') continue;
                    var c = s.Split('\t');
                    if (c.Length < 2) continue;
                    int id;
                    if (!int.TryParse(c[0], out id)) continue;
                    SongInfo si;
                    if (!_songs.TryGetValue(id, out si)) continue;
                    for (int i = 1; i < c.Length; ++i)
                    {
                        var a = Norm(c[i]);
                        if (a.Length == 0 || si.Aliases.Contains(a)) continue;
                        si.Aliases.Add(a);
                        ++n;
                    }
                }
                if (n > 0) Log.Write("songreq: aliases +" + n + " from " + Path.GetFileName(path));
            }
            catch (Exception e) { Log.Write("songreq: load aliases failed " + e.Message); }
        }

        public bool HasDifficulty(SongInfo si, int d)
        {
            if (d < 0 || d > 5) return false;
            if (d == 5) return si.Consts[5] > 0 || !string.IsNullOrEmpty(si.WeTag);
            return si.Consts[d] > 0;
        }

        // 缓存写进数据目录：和插件共用一份，谁拉到了另一边都能直接用
        private string AliasCachePath { get { return Path.Combine(Paths.PluginDataDir, "music_alias_cache.tsv"); } }

        /// <summary>拉落雪 /api/v0/chunithm/alias/list（插件用的同一个接口），合并进曲库并缓存</summary>
        public void FetchOnlineAliases()
        {
            Task.Run(() =>
            {
                try
                {
                    using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(10) };
                    http.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "ChunithmStreamKit/1.0");
                    var json = http.GetStringAsync("https://maimai.lxns.net/api/v0/chunithm/alias/list")
                                   .GetAwaiter().GetResult();
                    int n = MergeAliasesJson(json);
                    Log.Write("songreq: online aliases +" + n);
                    if (n > 0) SaveAliasCache();
                }
                catch (Exception e)
                {
                    Log.Write("songreq: online alias failed " + e.Message);
                }
            });
        }

        /// <summary>落雪别名 JSON：{"aliases":[{"song_id":3,"aliases":["bbkkbkk"]}]}</summary>
        public int MergeAliasesJson(string json)
        {
            int added = 0;
            try
            {
                using var doc = JsonDocument.Parse(json);
                JsonElement arr;
                if (!doc.RootElement.TryGetProperty("aliases", out arr) || arr.ValueKind != JsonValueKind.Array) return 0;
                lock (_lock)
                {
                    foreach (var item in arr.EnumerateArray())
                    {
                        int id;
                        if (!item.TryGetProperty("song_id", out var idEl) || !idEl.TryGetInt32(out id)) continue;
                        SongInfo si;
                        if (!_songs.TryGetValue(id, out si)) continue;
                        JsonElement list;
                        if (!item.TryGetProperty("aliases", out list) || list.ValueKind != JsonValueKind.Array) continue;
                        foreach (var a in list.EnumerateArray())
                        {
                            var norm = Norm(a.GetString() ?? "");
                            if (norm.Length == 0 || si.Aliases.Contains(norm)) continue;
                            si.Aliases.Add(norm);
                            ++added;
                        }
                    }
                }
            }
            catch (Exception e) { Log.Write("songreq: parse aliases failed " + e.Message); }
            return added;
        }

        private void SaveAliasCache()
        {
            try
            {
                var sb = new StringBuilder();
                sb.Append("# 落雪别名缓存（每次启动会重新拉，拉不到就用这份）\n");
                lock (_lock)
                {
                    foreach (var si in _songs.Values)
                    {
                        if (si.Aliases.Count == 0) continue;
                        sb.Append(si.Id);
                        foreach (var a in si.Aliases) sb.Append('	').Append(a);
                        sb.Append('\n');
                    }
                }
                File.WriteAllText(AliasCachePath, sb.ToString(), new UTF8Encoding(false));
            }
            catch (Exception e) { Log.Write("songreq: save alias cache failed " + e.Message); }
        }

        // ---------------- 匹配 ----------------

        public List<ReqCandidate> FindCandidates(string query, int maxN)
        {
            var outList = new List<ReqCandidate>();
            var q = Norm(query);
            if (q.Length == 0) return outList;

            lock (_lock)
            {
                if (q.All(char.IsDigit))
                {
                    int id;
                    if (int.TryParse(q, out id))
                    {
                        SongInfo byId;
                        if (_songs.TryGetValue(id, out byId)) outList.Add(new ReqCandidate { Song = byId, Score = 2000 });
                    }
                    return outList;
                }

                bool fuzzy = q.Length >= 3;
                int fuzzyMax = q.Length <= 6 ? 1 : 2;

                foreach (var si in _songs.Values)
                {
                    int sc = 0;
                    var t = si.NormTitle;
                    if (t == q) sc = 1000;
                    else if (t.Length > q.Length && t.StartsWith(q, StringComparison.Ordinal))
                        sc = 800 - Math.Min(199, t.Length - q.Length);
                    else
                    {
                        int p = t.IndexOf(q, StringComparison.Ordinal);
                        if (p >= 0) sc = 600 - Math.Min(199, p);
                    }
                    if (sc == 0 && si.NormArtist.IndexOf(q, StringComparison.Ordinal) >= 0) sc = 300;

                    foreach (var a in si.Aliases)
                    {
                        int asc = 0;
                        if (a == q) asc = 950;
                        else if (a.Length > q.Length && a.StartsWith(q, StringComparison.Ordinal))
                            asc = 780 - Math.Min(199, a.Length - q.Length);
                        else
                        {
                            int p = a.IndexOf(q, StringComparison.Ordinal);
                            if (p >= 0) asc = 560 - Math.Min(199, p);
                        }
                        if (asc == 0 && fuzzy)
                        {
                            int d = EditDistance(a, q, fuzzyMax);
                            if (d <= fuzzyMax) asc = 450 - d * 50;
                        }
                        if (asc > sc) sc = asc;
                        if (sc >= 950) break;
                    }

                    if (fuzzy && sc < 450)
                    {
                        int d = EditDistance(t, q, fuzzyMax);
                        if (d <= fuzzyMax) sc = Math.Max(sc, 470 - d * 60);
                    }
                    // 罗马音：纯 ASCII 查询对假名标题生效（汉字标题没有假名可转，这里自然跳过）
                    if (sc < 900 && !string.IsNullOrEmpty(si.Romaji) && q.All(c => c < 0x80))
                    {
                        var r = si.Romaji;
                        if (r == q) sc = Math.Max(sc, 900);
                        else if (r.Length > q.Length && r.StartsWith(q, StringComparison.Ordinal))
                            sc = Math.Max(sc, 720 - Math.Min(199, r.Length - q.Length));
                        else
                        {
                            int rp = r.IndexOf(q, StringComparison.Ordinal);
                            if (rp >= 0) sc = Math.Max(sc, 560 - Math.Min(199, rp));
                        }
                    }
                    if (sc > 0) outList.Add(new ReqCandidate { Song = si, Score = sc });
                }
            }
            return outList.OrderByDescending(x => x.Score).ThenBy(x => x.Song.NormTitle.Length).Take(maxN).ToList();
        }

        /// <summary>没找到时给几个"你是不是想点"：先放宽到距离 3，再退回单字重合</summary>
        public List<string> Suggest(string query, int n)
        {
            var q = Norm(query);
            var res = new List<string>();
            if (q.Length == 0) return res;
            lock (_lock)
            {
                var scored = new List<KeyValuePair<int, string>>();
                foreach (var si in _songs.Values)
                {
                    int d = EditDistance(si.NormTitle, q, 3);
                    int sc = d <= 3 ? 300 - d * 50 : 0;
                    if (sc == 0 && q.Length >= 2)
                    {
                        int hit = 0;
                        foreach (var ch in q) if (si.NormTitle.IndexOf(ch) >= 0) ++hit;
                        if (hit >= 2) sc = 100 + hit * 20;
                    }
                    if (sc > 0) scored.Add(new KeyValuePair<int, string>(sc, si.Title));
                }
                scored.Sort((a, b) => b.Key.CompareTo(a.Key));
                for (int i = 0; i < scored.Count && res.Count < n; ++i)
                    if (!res.Contains(scored[i].Value)) res.Add(scored[i].Value);
            }
            return res;
        }

        // ---------------- 难度解析 ----------------

        private static int DifficultyFromToken(string tok)
        {
            var t = Norm(tok);
            if (t.Length == 0) return -1;
            switch (t)
            {
                case "绿": case "basic": case "bas": case "bsc": return 0;
                case "黄": case "advanced": case "adv": return 1;
                case "红": case "expert": case "exp": return 2;
                case "紫": case "master": case "mas": case "mst": return 3;
                case "黑": case "ultima": case "ult": case "ultm": return 4;
                case "彩": case "we": case "worldsend": return 5;
            }
            return -1;
        }

        /// <summary>行尾难度：「xxx 紫」/「xxx MASTER」</summary>
        private static int TakeDifficulty(ref string query)
        {
            var q = (query ?? "").Trim();
            if (q.Length == 0) return -1;
            var parts = q.Split(new[] { ' ', '\t', '\u3000' }, StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 2)
            {
                int d = DifficultyFromToken(parts[parts.Length - 1]);
                if (d >= 0)
                {
                    var keep = new List<string>();
                    for (int i = 0; i < parts.Length - 1; ++i) keep.Add(parts[i]);
                    query = string.Join(" ", keep.ToArray()).Trim();
                    return d;
                }
            }
            if (q.Length > 1)
            {
                int tail = DifficultyFromToken(q.Substring(q.Length - 1));
                if (tail >= 0)
                {
                    query = q.Substring(0, q.Length - 1).Trim();
                    return tail;
                }
            }
            return -1;
        }

        /// <summary>前置难度：「紫larva」/「[MASTER] larva」</summary>
        private static int TakeLeadingDifficulty(ref string query)
        {
            var q = (query ?? "").Trim();
            if (q.Length == 0) return -1;
            if (q[0] == '[' || q[0] == '(')
            {
                char close = q[0] == '[' ? ']' : ')';
                int e = q.IndexOf(close);
                if (e > 1)
                {
                    int d = DifficultyFromToken(q.Substring(1, e - 1));
                    var rest = q.Substring(e + 1).Trim();
                    if (d >= 0 && rest.Length > 0) { query = rest; return d; }
                }
            }
            int sp = q.IndexOfAny(new[] { ' ', '\t' });
            if (sp > 0)
            {
                int d = DifficultyFromToken(q.Substring(0, sp));
                var rest = q.Substring(sp + 1).Trim();
                if (d >= 0 && rest.Length > 0) { query = rest; return d; }
            }
            string[] colors = { "绿", "黄", "红", "紫", "黑", "彩" };
            foreach (var color in colors)
            {
                if (!q.StartsWith(color, StringComparison.Ordinal) || q.Length <= 1) continue;
                var rest = q.Substring(1).Trim();
                if (rest.Length == 0) continue;
                query = rest;
                return DifficultyFromToken(color);
            }
            return -1;
        }

        // ---------------- 队列 ----------------

        public List<ReqItem> Snapshot()
        {
            ReloadQueueIfChanged();
            lock (_lock)
            {
                var list = new List<ReqItem>();
                foreach (var x in _items)
                    list.Add(new ReqItem
                    {
                        Id = x.Id, SongId = x.SongId, Uid = x.Uid, Title = x.Title, Artist = x.Artist,
                        User = x.User, Query = x.Query, Difficulty = x.Difficulty, Cst = x.Cst,
                        Genre = x.Genre, Version = x.Version,
                        TMs = x.TMs, Playing = x.Playing, Plat = x.Plat
                    });
                return list;
            }
        }

        private void Notice(string status, string text)
        {
            NoticeStatus = status;
            NoticeText = text;
            NoticeAt = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            Log.Write("songreq: " + status + " " + text);
        }

        private static double CstOf(SongInfo si, int diff)
        {
            int d = diff < 0 ? 3 : diff;
            if (d >= 0 && d < 6 && si.Consts[d] > 0) return si.Consts[d];
            for (int i = 5; i >= 0; --i) if (si.Consts[i] > 0) return si.Consts[i];
            return 0;
        }

        public string Add(string user, uint uid, string rawQuery, string plat)
        {
            lock (_lock)
            {
                ReloadQueueIfChanged();     // 插件可能刚改过队列
                if (!Enabled) { Notice("disabled", "点歌功能未开启"); return "disabled"; }
                if (PendingActive) { Notice("busy", "有人正在选歌，请稍后再点"); return "busy"; }

                var raw = (rawQuery ?? "").Trim();
                var q = raw;
                int diff = TakeDifficulty(ref q);
                bool leading = false;
                if (diff < 0) { diff = TakeLeadingDifficulty(ref q); leading = diff >= 0; }
                if (q.Length == 0) { Notice("not_found", "请输入曲名"); return "not_found"; }

                // 「紫苑」这类整段就是曲名的，优先按整段匹配
                if (leading && q != raw)
                {
                    var whole = FindCandidates(raw, 8);
                    if (whole.Count > 0 && whole[0].Score >= 950) { q = raw; diff = -1; }
                }

                var matches = FindCandidates(q, 8);
                if (matches.Count == 0 && diff >= 0 && q != raw)
                {
                    var alt = FindCandidates(raw, 8);
                    if (alt.Count > 0) { matches = alt; q = raw; diff = -1; }
                }

                string diffNote = "";
                if (diff >= 0)
                {
                    var filtered = new List<ReqCandidate>();
                    foreach (var m in matches) if (HasDifficulty(m.Song, diff)) filtered.Add(m);
                    if (filtered.Count == 0)
                    {
                        if (matches.Count == 0) { Miss(q); return "not_found"; }
                        int want = diff;
                        int fallback = -1;
                        for (int d5 = 5; d5 >= 0; --d5)
                            if (HasDifficulty(matches[0].Song, d5)) { fallback = d5; break; }
                        if (fallback < 0)
                        {
                            Notice("diff_missing", "该曲没有 " + DiffNames[want] + " 难度");
                            return "diff_missing";
                        }
                        diff = fallback;
                        diffNote = "（没有 " + DiffNames[want] + "，已选 " + DiffNames[fallback] + "）";
                    }
                    else matches = filtered;
                }

                if (matches.Count == 0) { Miss(q); return "not_found"; }
                if (_items.Count >= Max) { Notice("full", "队列已满：" + matches[0].Song.Title); return "full"; }

                bool ambiguous = matches.Count >= 2 &&
                                 (matches[1].Score >= matches[0].Score - 200 ||
                                  (matches[0].Score < 1000 && matches[1].Score >= 380));
                if (!ambiguous)
                {
                    var st = Enqueue(user, uid, matches[0].Song, q, diff, plat);
                    if (st == "added" && diffNote.Length > 0)
                        Notice("added", "已加入：" + matches[0].Song.Title + diffNote);
                    return st;
                }

                PendingActive = true;
                PendingUid = uid;
                PendingUser = user ?? "";
                PendingQuery = q;
                PendingDiff = diff;
                PendingList = matches.GetRange(0, Math.Min(6, matches.Count));
                PendingAt = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                Notice("select", "找到 " + PendingList.Count + " 个结果，请回复 1-" + PendingList.Count + " 选择");
                return "select";
            }
        }

        private void Miss(string q)
        {
            var hint = Suggest(q, 3);
            if (hint.Count > 0)
                Notice("not_found", "没找到「" + q + "」，相近的有：" + string.Join(" / ", hint.ToArray()));
            else
                Notice("not_found", "没找到「" + q + "」，换个关键字试试");
        }

        private string Enqueue(string user, uint uid, SongInfo si, string query, int diff, string plat)
        {
            foreach (var r in _items)
            {
                if (r.SongId == si.Id && r.Difficulty == diff)
                {
                    Notice("duplicate", "已在队列：" + si.Title);
                    return "duplicate";
                }
            }
            if (uid != 0 && MaxPerUser > 0)
            {
                int mine = 0;
                foreach (var x in _items) if (x.Uid == uid) ++mine;
                if (mine >= MaxPerUser)
                {
                    Notice("quota", "每人最多同时排队 " + MaxPerUser + " 首");
                    return "quota";
                }
            }
            if (uid != 0 && CooldownSecs > 0)
            {
                long last;
                if (_lastAt.TryGetValue(uid, out last))
                {
                    long need = CooldownSecs * 1000L;
                    long elapsed = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() - last;
                    if (elapsed < need)
                    {
                        long remain = (need - elapsed + 999) / 1000;
                        Notice("cooldown", "点歌冷却中，请 " + remain + " 秒后再试");
                        return "cooldown";
                    }
                }
            }

            var item = new ReqItem
            {
                Id = ++_seq,
                SongId = si.Id,
                Uid = uid,
                Title = si.Title,
                Artist = si.Artist,
                User = user ?? "",
                Query = query,
                Genre = si.Genre,
                Version = si.Version,
                Difficulty = diff,
                Cst = CstOf(si, diff),
                TMs = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                Plat = string.IsNullOrEmpty(plat) ? "bili" : plat
            };
            _items.Add(item);
            if (uid != 0) _lastAt[uid] = item.TMs;
            SaveLocked();
            Notice("added", "已加入：" + si.Title);
            return "added";
        }

        /// <summary>点歌人回复 1-6 选歌</summary>
        public bool TakeSelection(uint uid, int index)
        {
            lock (_lock)
            {
                if (!PendingActive) return false;
                if (PendingUid != 0 && uid != 0 && uid != PendingUid) return false;
                if (index < 1 || index > PendingList.Count) return false;
                var pick = PendingList[index - 1];
                var st = Enqueue(PendingUser, uid != 0 ? uid : PendingUid, pick.Song, PendingQuery, PendingDiff, "bili");
                PendingActive = false;
                PendingList.Clear();
                return st == "added";
            }
        }

        /// <summary>
        /// 随机点歌：条件支持难度词（紫/MASTER…）+ 等级（14 / 14+ / 14.5 / 13-15 / &gt;=14），
        /// 都为空就从全库随机（跳过已在队列里的）。
        /// </summary>
        public string RandomRequest(string user, uint uid, string cond, string plat)
        {
            var tokens = (cond ?? "").Split(new[] { ' ', '	', '　' }, StringSplitOptions.RemoveEmptyEntries);
            int diff = -1;
            double lo = 0, hi = 99;
            string ver = null, genre = null;
            foreach (var tk in tokens)
            {
                var d = DifficultyFromToken(tk);
                if (d >= 0) { diff = d; continue; }
                double a, b;
                if (ParseLevel(tk, out a, out b)) { lo = a; hi = b; continue; }
                // 版本词（MATE / NEW / X-VERSE-X …）：以前被直接丢掉，
                // 所以「随机点歌 MATE」是拿全库在随机，会给出 NEW 版本的曲子
                var vn = MatchVersionName(tk);
                if (vn != null) { ver = vn; continue; }
                var g = (tk ?? "").Trim();
                if (g.Length > 0) genre = g;
            }

            lock (_lock)
            {
                var picked = new List<SongInfo>();
                var pickedDiff = new List<int>();
                foreach (var si in _songs.Values)
                {
                    if (ver != null && VersionKey(si.Version) != VersionKey(ver)) continue;
                    if (genre != null && (si.Genre ?? "").IndexOf(genre, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    int useDiff = diff;
                    if (diff >= 0)
                    {
                        if (!HasDifficulty(si, diff)) continue;
                        double cst = CstOf(si, diff);
                        if (cst < lo - 0.001 || cst > hi + 0.001) continue;
                    }
                    else
                    {
                        // 没指定难度：只要**任一档**落在区间里就算命中，取区间里最高的那一档
                        // （以前从 BASIC 往上找，随机点歌会给出 BASIC 3 这种离谱结果）
                        useDiff = -1;
                        for (int i = 5; i >= 0; i--)
                        {
                            double c = (i < si.Consts.Length) ? si.Consts[i] : 0;
                            if (c > 0 && c >= lo - 0.001 && c <= hi + 0.001) { useDiff = i; break; }
                        }
                        if (useDiff < 0) continue;
                        // 区间是 [0,99]（没写等级）：默认给最高档，优先 MASTER
                        if (lo <= 0 && hi >= 99)
                        {
                            int best = -1;
                            for (int i = 5; i >= 0; i--)
                            {
                                double c = (i < si.Consts.Length) ? si.Consts[i] : 0;
                                if (c > 0) { best = i; break; }
                            }
                            if (best >= 0) useDiff = HasDifficulty(si, 3) ? 3 : best;
                        }
                    }
                    bool inQueue = false;
                    foreach (var it in _items) if (it.SongId == si.Id) { inQueue = true; break; }
                    if (inQueue) continue;
                    picked.Add(si);
                    pickedDiff.Add(useDiff);
                }
                if (picked.Count == 0) { Notice("not_found", "没有符合条件的歌"); return "not_found"; }
                int k = new Random().Next(picked.Count);
                return Enqueue(user, uid, picked[k], "随机", pickedDiff[k], plat);
            }
        }

        // 版本名：长的在前，避免 "X-VERSE" 抢先于 "X-VERSE-X"
        private static readonly string[] kVersionNames =
        {
            "PARADISE LOST", "LUMINOUS PLUS", "AMAZON PLUS", "CRYSTAL PLUS", "STAR PLUS",
            "SUN PLUS", "NEW PLUS", "AIR PLUS", "X-VERSE-X", "X-VERSE",
            "MATE", "CHUNITHM", "AIR", "STAR", "AMAZON", "CRYSTAL", "PARADISE",
            "NEW", "SUN", "LUMINOUS", "VERSE", "PLUS",
        };

        /// <summary>忽略空格/连字符/大小写比较版本名（XVERSE == X-VERSE）</summary>
        internal static string VersionKey(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var sb = new System.Text.StringBuilder(s.Length);
            foreach (var c in s)
            {
                if (c == ' ' || c == '-' || c == '_' || c == '\t') continue;
                sb.Append(char.ToUpperInvariant(c));
            }
            return sb.ToString();
        }

        /// <summary>把用户写的词对到标准版本名；不是版本词返回 null</summary>
        private static string MatchVersionName(string tk)
        {
            var key = VersionKey((tk ?? "").Trim());
            if (key.Length == 0) return null;
            foreach (var v in kVersionNames)
                if (VersionKey(v) == key) return v;
            return null;
        }

        /// <summary>等级条件：14 / 14+ / 14.5 / 13-15 / &gt;=14</summary>
        private static bool ParseLevel(string tk, out double lo, out double hi)
        {
            lo = 0; hi = 99;
            var t = (tk ?? "").Trim();
            if (t.Length == 0) return false;
            if (t.StartsWith(">=", StringComparison.Ordinal))
            {
                double v;
                if (!double.TryParse(t.Substring(2), NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return false;
                lo = v; return true;
            }
            if (t.StartsWith(">", StringComparison.Ordinal))
            {
                double v;
                if (!double.TryParse(t.Substring(1), NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return false;
                lo = v + 0.001; return true;
            }
            int dash = t.IndexOfAny(new[] { '-' });
            if (dash > 0)
            {
                double a, b;
                if (double.TryParse(t.Substring(0, dash), NumberStyles.Float, CultureInfo.InvariantCulture, out a) &&
                    double.TryParse(t.Substring(dash + 1), NumberStyles.Float, CultureInfo.InvariantCulture, out b))
                { lo = a; hi = b; return true; }
                return false;
            }
            if (t.EndsWith("+", StringComparison.Ordinal))
            {
                // 「14+」= 后半档（14.5–15.0），和插件里的 ParseLevelToken 保持一致；
                // 以前 TrimEnd('+') 后当 14 处理，所以 14+ 会随机到 14.0
                double v;
                if (!double.TryParse(t.Substring(0, t.Length - 1), NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return false;
                lo = v + 0.5; hi = v + 1.0;
                return true;
            }
            double one;
            if (!double.TryParse(t, NumberStyles.Float, CultureInfo.InvariantCulture, out one)) return false;
            lo = one; hi = (Math.Floor(one) == one) ? one + 0.999 : one + 0.001;
            return true;
        }

        /// <summary>候选面板拖动排序（0 基）</summary>
        public bool MovePending(int from, int to)
        {
            lock (_lock)
            {
                if (!PendingActive) return false;
                if (from < 0 || to < 0 || from >= PendingList.Count || to >= PendingList.Count || from == to) return false;
                var it = PendingList[from];
                PendingList.RemoveAt(from);
                PendingList.Insert(Math.Min(to, PendingList.Count), it);
                return true;
            }
        }

        public int RemoveByUid(uint uid)
        {
            lock (_lock)
            {
                if (uid == 0) return 0;
                int n = _items.RemoveAll(x => x.Uid == uid);
                if (n > 0) { SaveLocked(); Notice("cancel", "已取消你的点歌（" + n + " 首）"); }
                return n;
            }
        }

        public bool RemoveById(int id)
        {
            lock (_lock)
            {
                int n = _items.RemoveAll(x => x.Id == id);
                if (n > 0) SaveLocked();
                return n > 0;
            }
        }

        /// <summary>标记「正在打的这首」：同曲目 + 同难度才算命中。
        /// 同一首歌的不同难度是两条独立点歌，互不影响。</summary>
        public void MarkPlaying(int songId, int diff)
        {
            lock (_lock)
            {
                foreach (var it in _items)
                    it.Playing = songId > 0 && it.SongId == songId && it.Difficulty == diff;
            }
        }

        /// <summary>打完了：把「同曲 + 同难度」那条从队列里删掉，别的难度不动。</summary>
        public int RemovePlayed(int songId, int diff)
        {
            lock (_lock)
            {
                if (songId <= 0) return 0;
                int n = _items.RemoveAll(x => x.SongId == songId && x.Difficulty == diff);
                if (n > 0) SaveLocked();
                return n;
            }
        }

        public int Clear()
        {
            lock (_lock)
            {
                int n = _items.Count;
                _items.Clear();
                PendingActive = false;
                PendingList.Clear();
                SaveLocked();
                if (n > 0) Notice("cleared", "队列已清空");
                return n;
            }
        }

        public bool Move(int id, int to)
        {
            lock (_lock)
            {
                int from = _items.FindIndex(x => x.Id == id);
                if (from < 0 || to < 0 || to >= _items.Count || to == from) return false;
                var it = _items[from];
                _items.RemoveAt(from);
                _items.Insert(Math.Min(to, _items.Count), it);
                SaveLocked();
                return true;
            }
        }

        // ---------------- 持久化 ----------------

        // 队列文件只有一份：跟插件同一个位置（data_dir\songrequest.tsv）。
        // 以前写在 StateDir，导致"启动器里改的队列，游戏里/OBS 那边看不到"。
        private string QueuePath { get { return Path.Combine(Paths.PluginDataDir, "songrequest.tsv"); } }

        private DateTime _queueMtime = DateTime.MinValue;

        private static DateTime MtimeOf(string p)
        {
            try
            {
                var fi = new FileInfo(p);
                return fi.Exists ? fi.LastWriteTimeUtc : DateTime.MinValue;
            }
            catch { return DateTime.MinValue; }
        }

        /// <summary>队列文件被外部（插件）改过就整份重载。</summary>
        private void ReloadQueueIfChanged()
        {
            var mt = MtimeOf(QueuePath);
            if (mt == DateTime.MinValue || mt == _queueMtime) return;
            _queueMtime = mt;
            LoadQueueLocked();
            Log.Write("songreq: reloaded from file (plugin change)");
        }

        /// <summary>老版本队列写在 StateDir，第一次升级时搬一份过来（不覆盖已有的）。</summary>
        private void MigrateLegacyQueue()
        {
            try
            {
                var legacy = Path.Combine(Paths.StateDir, "songrequest.tsv");
                if (File.Exists(QueuePath) || !File.Exists(legacy)) return;
                var dir = Path.GetDirectoryName(QueuePath);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                File.Copy(legacy, QueuePath, false);
                Log.Write("songreq: migrated queue from state dir -> data dir");
            }
            catch (Exception e) { Log.Write("songreq: migrate failed " + e.Message); }
        }

        private void SaveLocked()
        {
            try
            {
                var sb = new StringBuilder();
                sb.Append("# csk-songrequest-v1\n");
                foreach (var r in _items)
                    sb.Append(r.Id).Append('\t').Append(r.SongId).Append('\t').Append(r.Uid).Append('\t')
                      .Append(Clean(r.Title)).Append('\t').Append(Clean(r.Artist)).Append('\t')
                      .Append(Clean(r.User)).Append('\t').Append(Clean(r.Query)).Append('\t')
                      .Append(r.Difficulty).Append('\t').Append(r.TMs).Append('\t')
                      .Append(Clean(r.Plat)).Append('\n');
                var dir2 = Path.GetDirectoryName(QueuePath);
                if (!string.IsNullOrEmpty(dir2)) Directory.CreateDirectory(dir2);
                var tmp = QueuePath + ".tmp";
                File.WriteAllText(tmp, sb.ToString(), new UTF8Encoding(false));
                if (File.Exists(QueuePath)) File.Delete(QueuePath);
                File.Move(tmp, QueuePath);
                _queueMtime = MtimeOf(QueuePath);
            }
            catch (Exception e) { Log.Write("songreq: save failed " + e.Message); }
        }

        private static string Clean(string s)
        {
            return (s ?? "").Replace('\t', ' ').Replace('\r', ' ').Replace('\n', ' ');
        }

        private void LoadQueueLocked()
        {
            try
            {
                if (!File.Exists(QueuePath)) return;
                _items.Clear();
                _seq = 0;
                foreach (var raw in File.ReadLines(QueuePath, Encoding.UTF8))
                {
                    var s = raw.Trim();
                    if (s.Length == 0 || s[0] == '#') continue;
                    var c = s.Split('\t');
                    if (c.Length < 9) continue;
                    int id, songId, diff;
                    uint uid;
                    long t;
                    if (!int.TryParse(c[0], out id) || !int.TryParse(c[1], out songId)) continue;
                    if (!uint.TryParse(c[2], out uid)) uid = 0;
                    if (!int.TryParse(c[7], out diff)) diff = -1;
                    if (!long.TryParse(c[8], out t)) t = 0;
                    var r = new ReqItem
                    {
                        Id = id, SongId = songId, Uid = uid, Title = c[3], Artist = c[4],
                        User = c[5], Query = c[6], Difficulty = diff, TMs = t, Playing = false,
                        Plat = c.Length > 9 && c[9].Length > 0 ? c[9] : "bili"   // 老队列没有第 10 列
                    };
                    SongInfo si;
                    if (_songs.TryGetValue(r.SongId, out si))
                    {
                        r.Cst = CstOf(si, r.Difficulty);
                        // 老队列文件没存分类/版本，按 song_id 从曲库补回来
                        r.Genre = si.Genre;
                        r.Version = si.Version;
                    }
                    if (r.Id > _seq) _seq = r.Id;
                    _items.Add(r);
                    if (_items.Count >= Max) break;
                }
            }
            catch (Exception e) { Log.Write("songreq: load queue failed " + e.Message); }
        }

        /// <summary>给 /state 用：request 对象的内部字段（不带外层大括号）</summary>
        public void AppendJson(StringBuilder sb)
        {
            lock (_lock)
            {
                sb.Append("\"enabled\":").Append(Enabled ? "true" : "false");
                sb.Append(",\"max\":").Append(Max).Append(",\"items\":[");
                for (int i = 0; i < _items.Count; ++i)
                {
                    var r = _items[i];
                    if (i > 0) sb.Append(',');
                    string gen = r.Genre, ver = r.Version;
                    if (gen.Length == 0 || ver.Length == 0)
                    {
                        SongInfo s2;
                        if (_songs.TryGetValue(r.SongId, out s2))
                        {
                            if (gen.Length == 0) gen = s2.Genre;
                            if (ver.Length == 0) ver = s2.Version;
                        }
                    }
                    sb.Append("{\"id\":").Append(r.Id)
                      .Append(",\"song_id\":").Append(r.SongId)
                      .Append(",\"title\":\"").Append(Esc(r.Title)).Append('"')
                      .Append(",\"artist\":\"").Append(Esc(r.Artist)).Append('"')
                      .Append(",\"genre\":\"").Append(Esc(gen)).Append('"')
                      .Append(",\"version\":\"").Append(Esc(ver)).Append('"')
                      .Append(",\"difficulty\":").Append(r.Difficulty)
                      .Append(",\"const\":").Append(r.Cst.ToString("0.0", CultureInfo.InvariantCulture))
                      .Append(",\"user\":\"").Append(Esc(r.User)).Append('"')
                      .Append(",\"plat\":\"").Append(Esc(r.Plat)).Append('"')
                      .Append(",\"playing\":").Append(r.Playing ? "true" : "false")
                      .Append('}');
                }
                sb.Append("],");   // 只关 items 数组；request 对象由调用方补 }
                sb.Append("\"notice\":{\"status\":\"").Append(Esc(NoticeStatus))
                  .Append("\",\"text\":\"").Append(Esc(NoticeText))
                  .Append("\",\"t\":").Append(NoticeAt).Append('}');
            }
        }

        /// <summary>顶层 pending 字段（叠层的候选面板读这里）</summary>
        public void AppendPending(StringBuilder sb)
        {
            lock (_lock)
            {
                if (!PendingActive) { sb.Append("null"); return; }
                sb.Append("{\"active\":true,\"t\":").Append(PendingAt)
                      .Append(",\"difficulty\":").Append(PendingDiff).Append(",\"candidates\":[");
                    for (int i = 0; i < PendingList.Count; ++i)
                    {
                        var c = PendingList[i];
                        if (i > 0) sb.Append(',');
                        sb.Append("{\"song_id\":").Append(c.Song.Id)
                          .Append(",\"title\":\"").Append(Esc(c.Song.Title)).Append('"')
                          .Append(",\"artist\":\"").Append(Esc(c.Song.Artist)).Append('"')
                          .Append(",\"genre\":\"").Append(Esc(c.Song.Genre)).Append('"')
                          .Append(",\"version\":\"").Append(Esc(c.Song.Version)).Append('"')
                          .Append(",\"consts\":[");
                        for (int d = 0; d < 6; ++d)
                        {
                            if (d > 0) sb.Append(',');
                            sb.Append(c.Song.Consts[d].ToString("0.0", CultureInfo.InvariantCulture));
                        }
                        sb.Append("]}");
                    }
                    sb.Append("]}");
            }
        }

        public static string Esc(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var sb = new StringBuilder(s.Length + 8);
            foreach (var c in s)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);
                        break;
                }
            }
            return sb.ToString();
        }
    }
}
