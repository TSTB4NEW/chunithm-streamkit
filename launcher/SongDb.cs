using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Xml.Linq;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 曲库（music_db.tsv）的离线生成与查询。
    ///
    /// 关键事实：游戏的歌曲信息**不是一个大文件**，而是「一首歌一个 Music.xml」：
    ///   bin\option\&lt;版本&gt;\music\music&lt;id&gt;\Music.xml
    ///   bin\data\&lt;A000&gt;\music\music&lt;id&gt;\Music.xml
    /// 插件是进游戏时在内存里读一遍；启动器这边要做同一件事但离线，产物落成 music_db.tsv。
    /// </summary>
    internal static class SongDb
    {
        internal sealed class Song
        {
            public int Id;
            public string Title = "";
            public string Artist = "";
            public string Genre = "";
            public string Version = "";      // 版本名（CHUNITHM / AIR / … / MATE）
            public int VersionId = -1;       // 内部 releaseTag id，用来排序
            public string WeTag = "";
            public double Bpm;
            public readonly double[] Diff = new double[6];
            // 每个难度的音符总数（从 <id>_0X.c2s 数出来；0 = 没有这个难度/没谱面）
            public readonly int[] Notes = new int[6];
        }

        /// <summary>
        /// 定数 → 玩家看到的等级。规则：小数 .0~.5 就是整数，.6~.9 才带「+」。
        ///   13.0 → 13   13.5 → 13   13.6 → 13+   13.9 → 13+
        /// </summary>
        internal static string LevelLabel(double v)
        {
            if (v <= 0) return "";
            int i = (int)Math.Floor(v);
            return (v - i >= 0.6 - 1e-9 ? i + "+" : i.ToString());
        }

        /// <summary>
        /// releaseTagName.id → 玩家认得的版本名。
        /// 这张表不是猜的：拿 archive\re-tooling\music_db.local.tsv 里已有的版本名，
        /// 按歌曲 id 跟新版 Music.xml 里的 id 对了一遍，0~21 每个 id 都只对应一个名字，没有歧义。
        /// </summary>
        private static readonly string[] VersionNames =
        {
            "CHUNITHM", "CHUNITHM PLUS", "AIR", "AIR PLUS", "STAR", "STAR PLUS",
            "AMAZON", "AMAZON PLUS", "CRYSTAL", "CRYSTAL PLUS",
            "PARADISE", "PARADISE LOST", "NEW", "NEW PLUS",
            "SUN", "SUN PLUS", "LUMINOUS", "LUMINOUS PLUS",
            "VERSE", "X-VERSE", "X-VERSE-X", "MATE"
        };

        internal static string VersionName(int id)
        {
            return (id >= 0 && id < VersionNames.Length) ? VersionNames[id] : "";
        }

        internal static int VersionIndex(string name)
        {
            if (string.IsNullOrEmpty(name)) return 999;
            for (int i = 0; i < VersionNames.Length; i++)
                if (string.Equals(VersionNames[i], name, StringComparison.OrdinalIgnoreCase)) return i;
            return 999;
        }

        internal static readonly string[] DiffOrder =
            { "BASIC", "ADVANCED", "EXPERT", "MASTER", "ULTIMA", "WORLD'S END" };

        /// <summary>游戏里所有可能放 music\musicNNNN\Music.xml 的目录。</summary>
        internal static List<string> MusicRoots(string gameBin)
        {
            var roots = new List<string>();
            if (string.IsNullOrEmpty(gameBin) || !Directory.Exists(gameBin)) return roots;

            // 三个地方都可能放歌：
            //   <bin>option<版本>musicmusicNNNNMusic.xml     ← 更新包（每个版本一个目录）
            //   <游戏根>data<包>musicmusicNNNNMusic.xml      ← 基础包（A000），**在 bin 外面**
            //   <bin>data<包>music...                        ← 有的布局把 data 放在 bin 里
            var parents = new List<string> { Path.Combine(gameBin, "option"), Path.Combine(gameBin, "data") };
            var gameRoot = Path.GetDirectoryName(gameBin.TrimEnd(Path.DirectorySeparatorChar));
            if (!string.IsNullOrEmpty(gameRoot))
                parents.Add(Path.Combine(gameRoot, "data"));

            foreach (var p in parents)
            {
                if (!Directory.Exists(p)) continue;
                string[] subs;
                try { subs = Directory.GetDirectories(p); } catch { continue; }
                foreach (var d in subs.OrderBy(x => x, StringComparer.OrdinalIgnoreCase))
                {
                    var m = Path.Combine(d, "music");
                    if (Directory.Exists(m) && !roots.Contains(m)) roots.Add(m);
                }
            }
            return roots;
        }

        /// <summary>
        /// 数游戏目录里到底有多少首歌：按 musicNNNN 目录名去重，不读文件内容。
        /// 用去重后的"首数"跟曲库比，而不是比文件个数 —— 同一首歌在 option\ 和 data\ 各有一份，
        /// 比文件数会得出"少 1 首"这种假差异。
        /// </summary>
        internal static int CountSongs(string gameBin)
        {
            var ids = new HashSet<int>();
            int unnamed = 0;
            foreach (var root in MusicRoots(gameBin))
            {
                string[] dirs;
                try { dirs = Directory.GetDirectories(root, "music*"); } catch { continue; }
                foreach (var d in dirs)
                {
                    if (!File.Exists(Path.Combine(d, "Music.xml")) && !File.Exists(Path.Combine(d, "music.xml")))
                        continue;
                    var digits = new string(System.IO.Path.GetFileName(d).Where(char.IsDigit).ToArray());
                    if (int.TryParse(digits, out var id) && id > 0) ids.Add(id);
                    else ids.Add(-1 - unnamed++);
                }
            }
            return ids.Count;
        }

        /// <summary>
        /// 数一张谱面的音符数：c2s 是文本 TSV，可打音符的行首是
        /// TAP / HLD / SLD / AIR / FLK（SLC/SXC 是属性行，不算音符）。
        /// </summary>
        internal static int CountNotes(string c2sPath)
        {
            try
            {
                if (!File.Exists(c2sPath)) return 0;
                // 权威值在谱面末尾：T_JUDGE_ALL = 该难度总音符数
                // （TAP/HLD/SLD/AIR/FLK 的 T_JUDGE_* 也在，但只用合计）
                int fallback = 0;
                foreach (var raw in File.ReadLines(c2sPath, Encoding.UTF8))
                {
                    int tab = raw.IndexOf('\t');
                    if (tab <= 0) continue;
                    var k = raw.Substring(0, tab);
                    if (k == "T_JUDGE_ALL")
                    {
                        if (int.TryParse(raw.Substring(tab + 1).Trim(), out var v) && v > 0) return v;
                    }
                    // 兜底：真没有 T_JUDGE_ALL 的老谱面，按可打音符行数一遍
                    else if (k == "TAP" || k == "HLD" || k == "SLD" || k == "AIR" || k == "FLK") fallback++;
                }
                return fallback;
            }
            catch { return 0; }
        }

        internal static Song ParseFile(string path)
        {
            try
            {
                var root = XDocument.Load(path).Root;
                if (root == null) return null;

                string Str(string tag)
                {
                    var el = root.Element(tag);
                    if (el == null) return "";
                    var s = el.Element("str");
                    return (s != null ? s.Value : el.Value).Trim();
                }

                int id = 0;
                var nameEl = root.Element("name");
                if (nameEl != null)
                {
                    var idEl = nameEl.Element("id");
                    if (idEl != null) int.TryParse(idEl.Value.Trim(), out id);
                }
                if (id <= 0) return null;

                var song = new Song { Id = id, Title = Str("name"), Artist = Str("artistName") };

                // 同一目录下的 <编号>_0X.c2s 就是各难度谱面，数一数音符行
                {
                    var dir = System.IO.Path.GetDirectoryName(path);
                    var folder = System.IO.Path.GetFileName(dir) ?? "";
                    var digits2 = new string(folder.Where(char.IsDigit).ToArray());
                    if (digits2.Length > 0)
                        for (int di = 0; di < 6; di++)
                            song.Notes[di] = CountNotes(System.IO.Path.Combine(dir, digits2 + "_0" + di + ".c2s"));
                }

                var genre = root.Element("genreNames");
                if (genre != null)
                {
                    var sid = genre.Descendants("StringID").FirstOrDefault();
                    var st = sid != null ? sid.Element("str") : null;
                    if (st != null) song.Genre = st.Value.Trim();
                }
                var ver = root.Element("releaseTagName");
                if (ver != null)
                {
                    var vid = ver.Element("id");
                    if (vid != null && int.TryParse(vid.Value.Trim(), out var vId))
                    {
                        song.VersionId = vId;
                        song.Version = VersionName(vId);
                    }
                    // 映射不到的 id（例如 WORLD'S END 用的 99）不硬塞字符串进去：
                    // 那些 str 在不同版本里是乱码，写进曲库只会变成「？？？」这种筛选项。
                    if (song.Version == null) song.Version = "";
                }
                var we = root.Element("worldsEndTagName");
                if (we != null)
                {
                    var st = we.Element("str");
                    var tag = st != null ? st.Value.Trim() : "";
                    if (!string.Equals(tag, "Invalid", StringComparison.OrdinalIgnoreCase)) song.WeTag = tag;
                }
                var bpmEl = root.Element("bpm");
                if (bpmEl != null)
                {
                    var st = bpmEl.Element("str");
                    double.TryParse((st != null ? st.Value : bpmEl.Value).Trim(),
                        NumberStyles.Float, CultureInfo.InvariantCulture, out song.Bpm);
                }

                var fumens = root.Element("fumens");
                if (fumens != null)
                {
                    foreach (var f in fumens.Elements("MusicFumenData"))
                    {
                        var typeEl = f.Element("type");
                        if (typeEl == null) continue;
                        var dataEl = typeEl.Element("data") ?? typeEl.Element("str");
                        var label = dataEl != null ? dataEl.Value.Trim().ToUpperInvariant() : "";
                        int idx = Array.IndexOf(DiffOrder, label);
                        if (idx < 0 && typeEl.Element("id") != null)
                            int.TryParse(typeEl.Element("id").Value.Trim(), out idx);
                        if (idx < 0 || idx > 5) continue;

                        double lvl = 0;
                        var lv = f.Element("level");
                        if (lv != null)
                            double.TryParse(lv.Value.Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out lvl);
                        var dec = f.Element("levelDecimal");
                        if (dec != null && double.TryParse(dec.Value.Trim(), NumberStyles.Float,
                                CultureInfo.InvariantCulture, out var dv))
                            lvl += dv / 100.0;
                        if (lvl > 0) song.Diff[idx] = lvl;
                    }
                }
                return song;
            }
            catch { return null; }
        }

        internal static List<Song> Scan(string gameBin, out int files)
        {
            var map = new Dictionary<int, Song>();
            files = 0;
            foreach (var root in MusicRoots(gameBin))
            {
                string[] dirs;
                try { dirs = Directory.GetDirectories(root, "music*"); } catch { continue; }
                foreach (var d in dirs)
                {
                    var f = Path.Combine(d, "Music.xml");
                    if (!File.Exists(f)) f = Path.Combine(d, "music.xml");
                    if (!File.Exists(f)) continue;
                    files++;
                    var s = ParseFile(f);
                    if (s != null) map[s.Id] = s;
                }
            }
            return map.Values.OrderBy(x => x.Id).ToList();
        }

        /// <summary>写成插件认的 TSV：id title artist bpm 6×定数 weTag genre version，UTF-8 带 BOM。</summary>
        internal static int WriteTsv(IEnumerable<Song> songs, string path)
        {
            var sb = new StringBuilder();
            int n = 0;
            foreach (var s in songs)
            {
                sb.Append(s.Id).Append('\t').Append(s.Title).Append('\t').Append(s.Artist).Append('\t')
                  .Append(s.Bpm.ToString("0.##", CultureInfo.InvariantCulture));
                for (int i = 0; i < 6; i++)
                    sb.Append('\t').Append(s.Diff[i] > 0 ? s.Diff[i].ToString("0.00", CultureInfo.InvariantCulture) : "");
                sb.Append('\t').Append(s.WeTag).Append('\t').Append(s.Genre).Append('\t').Append(s.Version);
            // 13..18：各难度音符数（0 = 没有该难度）
            for (int i = 0; i < 6; i++) sb.Append('\t').Append(s.Notes[i]);
                sb.Append("\r\n");
                n++;
            }
            File.WriteAllText(path, "\uFEFF" + sb, new UTF8Encoding(false));
            return n;
        }

        internal static List<Song> LoadTsv(string path)
        {
            var list = new List<Song>();
            if (string.IsNullOrEmpty(path) || !File.Exists(path)) return list;
            try
            {
                foreach (var raw in File.ReadLines(path))
                {
                    var line = raw.TrimEnd('\r');
                    if (line.Length == 0) continue;
                    if (line[0] == '\uFEFF') line = line.Substring(1);
                    if (line.StartsWith("#", StringComparison.Ordinal)) continue;
                    var c = line.Split('\t');
                    if (c.Length < 3) continue;
                    if (!int.TryParse(c[0].Trim(), out var id) || id <= 0) continue;
                    var s = new Song { Id = id, Title = c[1], Artist = c[2] };
                    if (c.Length > 3)
                        double.TryParse(c[3].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out s.Bpm);
                    for (int i = 0; i < 6; i++)
                        if (c.Length > 4 + i)
                            double.TryParse(c[4 + i].Trim(), NumberStyles.Float, CultureInfo.InvariantCulture, out s.Diff[i]);
                    if (c.Length > 10) s.WeTag = c[10];
                    if (c.Length > 11) s.Genre = c[11];
                    if (c.Length > 12) { s.Version = c[12]; s.VersionId = VersionIndex(c[12]); }
                    list.Add(s);
                }
            }
            catch { }
            return list;
        }
    }
}
