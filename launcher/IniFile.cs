using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    internal sealed class IniKey
    {
        public string Key;
        public string Value;
        public int Line;
        public string Comment;
    }

    internal sealed class IniSection
    {
        public string Name;
        public string Comment;
        public List<IniKey> Keys = new List<IniKey>();
    }

    /// <summary>
    /// segatools.ini / 插件 ini 的读写：按行保留注释、顺序与空行，只改 value。
    /// 与 design/serve.py 的 parse_ini / save_ini 行为一致。
    /// </summary>
    internal static class IniFile
    {
        public static List<IniSection> Parse(string path, out List<string> lines)
        {
            var text = ReadAllText(path);
            lines = new List<string>(text.Replace("\r\n", "\n").Split('\n'));
            if (lines.Count > 0 && lines[lines.Count - 1].Length == 0) lines.RemoveAt(lines.Count - 1);

            var sections = new List<IniSection>();
            IniSection cur = null;
            var pending = new List<string>();

            for (int i = 0; i < lines.Count; i++)
            {
                var raw = lines[i];
                var line = raw.Trim();
                if (line.Length == 0) { pending.Clear(); continue; }
                if (line[0] == ';' || line[0] == '#')
                {
                    pending.Add(line.TrimStart(';', '#', ' ').TrimEnd());
                    continue;
                }
                if (line.Length > 2 && line[0] == '[')
                {
                    int end = line.IndexOf(']');
                    if (end > 0)
                    {
                        cur = new IniSection
                        {
                            Name = line.Substring(1, end - 1),
                            Comment = string.Join(" ", pending)
                        };
                        sections.Add(cur);
                        pending.Clear();
                        continue;
                    }
                }
                if (cur == null || raw.IndexOf('=') < 0) { pending.Clear(); continue; }

                int eq = raw.IndexOf('=');
                cur.Keys.Add(new IniKey
                {
                    Key = raw.Substring(0, eq).Trim(),
                    Value = raw.Substring(eq + 1).Trim(),
                    Line = i,
                    Comment = string.Join(" ", pending)
                });
                pending.Clear();
            }
            return sections;
        }

        public static string ReadAllText(string path)
        {
            var bytes = File.ReadAllBytes(path);
            // UTF-8 BOM 友好；不是合法 UTF-8 就按 GBK 再试一次
            try
            {
                var s = new UTF8Encoding(false, true).GetString(bytes);
                return s.TrimStart('\uFEFF');
            }
            catch
            {
                Encoding gbk;
                try { gbk = Encoding.GetEncoding(936); } catch { gbk = Encoding.Latin1; }
                return gbk.GetString(bytes).TrimStart('\uFEFF');
            }
        }

        public static JsonObject ToJson(string path)
        {
            List<string> lines;
            var sections = Parse(path, out lines);
            var arr = new JsonArray();
            foreach (var s in sections)
            {
                var keys = new JsonArray();
                foreach (var k in s.Keys)
                {
                    keys.Add(new JsonObject
                    {
                        ["key"] = k.Key,
                        ["value"] = k.Value,
                        ["line"] = k.Line,
                        ["comment"] = k.Comment ?? ""
                    });
                }
                arr.Add(new JsonObject
                {
                    ["name"] = s.Name,
                    ["comment"] = s.Comment ?? "",
                    ["keys"] = keys
                });
            }
            return new JsonObject
            {
                ["ok"] = true,
                ["path"] = path,
                ["sections"] = arr,
                ["game_bin"] = Paths.GameBin
            };
        }

        public static Dictionary<string, string> AllValues(string path)
        {
            List<string> lines;
            var sections = Parse(path, out lines);
            var map = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var s in sections)
                foreach (var k in s.Keys)
                    map[s.Name + "." + k.Key] = k.Value;
            return map;
        }

        /// <summary>
        /// 只替换指定键的 value，保留注释与顺序；写前留 .bak。
        /// 键不存在时补到它那个 section 的末尾（section 也没有就新建）——
        /// 插件对缺失的键一律走默认值，所以补写不会改变它原本的行为。
        /// </summary>
        public static List<string> Save(string path, IDictionary<string, string> changes, out List<string> added)
        {
            var applied = new List<string>();
            added = new List<string>();
            List<string> lines;
            var sections = Parse(path, out lines);

            var index = new Dictionary<string, int>(StringComparer.Ordinal);
            foreach (var s in sections)
                foreach (var k in s.Keys)
                    index[s.Name + "." + k.Key] = k.Line;

            // 1) 已存在的键：原地改值
            var missing = new List<KeyValuePair<string, string>>();
            foreach (var kv in changes)
            {
                int lineNo;
                if (!index.TryGetValue(kv.Key, out lineNo))
                {
                    missing.Add(kv);
                    continue;
                }
                if (lineNo < 0 || lineNo >= lines.Count) continue;
                var raw = lines[lineNo];
                int eq = raw.IndexOf('=');
                if (eq < 0) continue;
                lines[lineNo] = raw.Substring(0, eq) + "=" + kv.Value;
                applied.Add(kv.Key);
            }

            // 2) 不存在的键：按 section 归组后插到该段末尾
            var lastLineOfSection = new Dictionary<string, int>(StringComparer.Ordinal);
            foreach (var s in sections)
                if (s.Keys.Count > 0) lastLineOfSection[s.Name] = s.Keys[s.Keys.Count - 1].Line;

            var bySection = new Dictionary<string, List<KeyValuePair<string, string>>>(StringComparer.Ordinal);
            foreach (var kv in missing)
            {
                // 段名本身带点（mate-2.50），不能按第一个点切：
                // 取「已存在段名里最长的那个前缀」，都没有才退回最后一个点。
                int dot = -1;
                foreach (var s in sections)
                {
                    if (s.Name.Length <= (dot < 0 ? 0 : dot)) continue;
                    if (kv.Key.StartsWith(s.Name + ".", StringComparison.Ordinal)) dot = s.Name.Length;
                }
                if (dot < 0) dot = kv.Key.LastIndexOf('.');
                if (dot <= 0 || dot >= kv.Key.Length - 1)
                {
                    Log.Write("ini save: skip bad key " + kv.Key);
                    continue;
                }
                var sec = kv.Key.Substring(0, dot);
                var key = kv.Key.Substring(dot + 1);
                if (!bySection.ContainsKey(sec)) bySection[sec] = new List<KeyValuePair<string, string>>();
                bySection[sec].Add(new KeyValuePair<string, string>(key, kv.Value));
            }

            var tailSections = new List<string>();
            foreach (var sec in bySection.Keys)
            {
                var rows = bySection[sec];
                int at;
                if (lastLineOfSection.TryGetValue(sec, out at))
                {
                    for (int i = 0; i < rows.Count; i++) lines.Insert(at + 1 + i, rows[i].Key + "=" + rows[i].Value);
                    applied.Add(sec + "." + rows[0].Key);
                    for (int r = 1; r < rows.Count; r++) applied.Add(sec + "." + rows[r].Key);
                }
                else
                {
                    tailSections.Add(sec);
                }
                foreach (var r in rows) added.Add(sec + "." + r.Key);
            }

            // section 整段都不存在：补在文件末尾
            foreach (var sec in tailSections)
            {
                lines.Add("");
                lines.Add("[" + sec + "]");
                foreach (var r in bySection[sec])
                {
                    lines.Add(r.Key + "=" + r.Value);
                    applied.Add(sec + "." + r.Key);   // 以前漏了这句：新建 section 的键永远不落盘
                }
            }

            if (applied.Count > 0)
            {
                var bak = BackupStore.Make(path, ".bak");   // 备份进 <data>\backups\，游戏目录里不留
                if (bak == null) Log.Write("ini bak failed: " + path);
                WriteAtomic(path, string.Join("\n", lines) + "\n");
            }
            return applied;
        }

        public static void WriteAtomic(string path, string text)
        {
            var tmp = path + ".tmp";
            File.WriteAllText(tmp, text, new UTF8Encoding(false));
            if (File.Exists(path)) File.Replace(tmp, path, null);
            else File.Move(tmp, path);
        }
    }
}
