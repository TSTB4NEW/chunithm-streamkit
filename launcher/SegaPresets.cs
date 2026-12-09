using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    /// <summary>
    /// segatools 预设：一个预设 = 保存那一刻整份 segatools.ini 的快照（按段分组）。
    ///
    /// 生命周期在接口层是分开的四件事，别再把它们混成一个按钮：
    ///   create / snapshot  采集当前 ini → 存成预设
    ///   update             改预设内容（只动预设，不动游戏文件）
    ///   diff / apply       看差异 / 写回 ini（写回前一定先给差异）
    ///   activate           只记住"现在用哪个预设"，不写文件
    ///
    /// 存储 schema v2：
    /// { "version":2, "active":"Rin",
    ///   "presets": { "Rin": { "name","note","createdAt","updatedAt",
    ///                         "sections": { "vfs": { "amfs":"amfs" }, ... } } } }
    /// 旧版是"预设名 → 扁平 sec.key 表"，读取时自动迁移。
    /// </summary>
    internal static class SegaPresets
    {
        private const int SchemaVersion = 2;
        private const int MaxNameLength = 24;
        private const int MaxSections = 400;
        private const int MaxKeysPerSection = 400;

        private static readonly object Gate = new object();
        private static readonly string[] BadNameChars = { "\\", "/", ":", "*", "?", "\"", "<", ">", "|" };

        /// <summary>预设放启动器自己的数据目录：游戏目录只放 ini 和它的备份，游戏更新/换目录都不丢预设。</summary>
        public static string StoreFile => Path.Combine(Paths.StateDir, "segatools.presets.json");

        private static string Now() { return DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"); }

        private static JsonObject NewDb()
        {
            return new JsonObject
            {
                ["version"] = SchemaVersion,
                ["active"] = "",
                ["presets"] = new JsonObject()
            };
        }

        private static string LegacyFile()
        {
            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini)) return null;
            var dir = Path.GetDirectoryName(ini);
            return string.IsNullOrEmpty(dir) ? null : Path.Combine(dir, "segatools.presets.json");
        }

        // ---------------- 读 / 写 ----------------

        private static JsonObject Load()
        {
            var candidates = new List<string>();
            if (File.Exists(StoreFile)) candidates.Add(StoreFile);
            var legacy = LegacyFile();
            if (legacy != null && File.Exists(legacy) && !string.Equals(legacy, StoreFile, StringComparison.OrdinalIgnoreCase))
                candidates.Add(legacy);

            foreach (var f in candidates)
            {
                try
                {
                    var node = JsonNode.Parse(File.ReadAllText(f));
                    if (node is JsonObject root)
                    {
                        if (root["presets"] is JsonObject)
                        {
                            Normalize(root);
                            return root;
                        }
                        // 旧版：顶层就是 name → { "sec.key": "value" }
                        var migrated = MigrateFlat(root);
                        if (string.Equals(f, StoreFile, StringComparison.OrdinalIgnoreCase) == false) SaveRaw(migrated);
                        Log.Write("presets migrated from " + f);
                        return migrated;
                    }
                }
                catch (Exception e) { Log.Write("presets read failed (" + f + "): " + e.Message); }
            }
            return NewDb();
        }

        private static void Normalize(JsonObject root)
        {
            if (root["version"] == null) root["version"] = SchemaVersion;
            if (!(root["presets"] is JsonObject)) root["presets"] = new JsonObject();
            if (root["active"] == null) root["active"] = "";
        }

        private static void SaveRaw(JsonObject db)
        {
            try
            {
                Directory.CreateDirectory(Paths.StateDir);
                if (File.Exists(StoreFile)) File.Copy(StoreFile, StoreFile + ".bak", true);
                IniFile.WriteAtomic(StoreFile, db.ToJsonString(new System.Text.Json.JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception e) { Log.Write("presets write failed: " + e.Message); }
        }

        private static void Save(JsonObject db) { SaveRaw(db); }

        // ---------------- 快照 / 展平 / 差异 ----------------

        private static JsonObject Snapshot(string ini)
        {
            var root = new JsonObject();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) return root;
            foreach (var s in IniFile.Parse(ini, out _))
            {
                var keys = new JsonObject();
                foreach (var k in s.Keys) keys[k.Key] = k.Value;
                root[s.Name] = keys;
            }
            return root;
        }

        private static Dictionary<string, string> Flatten(JsonObject sections)
        {
            var map = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var sec in sections)
            {
                if (!(sec.Value is JsonObject keys)) continue;
                foreach (var k in keys) map[sec.Key + "." + k.Key] = k.Value?.ToString() ?? "";
            }
            return map;
        }

        private static Dictionary<string, string> FileValues()
        {
            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) return new Dictionary<string, string>(StringComparer.Ordinal);
            try { return IniFile.AllValues(ini); }
            catch (Exception e) { Log.Write("presets: read ini failed: " + e.Message); return new Dictionary<string, string>(StringComparer.Ordinal); }
        }

        private static JsonObject BuildDiff(JsonObject sections, Dictionary<string, string> fileVals)
        {
            var flat = Flatten(sections);
            var items = new JsonArray();
            int changed = 0, added = 0, same = 0;
            foreach (var kv in flat)
            {
                string from;
                bool has = fileVals.TryGetValue(kv.Key, out from);
                if (!has) from = "";
                string type = !has ? "add" : (string.Equals(from, kv.Value, StringComparison.Ordinal) ? "same" : "change");
                if (type == "add") added++;
                else if (type == "same") same++;
                else changed++;
                if (type != "same")
                    items.Add(new JsonObject { ["key"] = kv.Key, ["from"] = from, ["to"] = kv.Value, ["type"] = type });
            }
            int extra = fileVals.Keys.Count(k => !flat.ContainsKey(k));
            return new JsonObject
            {
                ["changed"] = changed,
                ["added"] = added,
                ["same"] = same,
                ["extra"] = extra,
                ["items"] = items
            };
        }

        /// <summary>JsonNode 只能有一个父节点，.NET 6 又没有 DeepClone：统一走 JSON 往返。</summary>
        private static JsonNode Clone(JsonNode node)
        {
            return node == null ? null : JsonNode.Parse(node.ToJsonString());
        }

        private static int CountKeys(JsonObject sections)
        {
            int n = 0;
            foreach (var sec in sections) if (sec.Value is JsonObject keys) n += keys.Count;
            return n;
        }

        // ---------------- 名字校验 ----------------

        private static string CleanName(JsonObject body, string field)
        {
            var raw = (body[field]?.ToString() ?? "").Trim();
            if (raw.Length == 0) return null;
            if (raw.Length > MaxNameLength) return null;
            foreach (var ch in BadNameChars) if (raw.Contains(ch)) return null;
            if (raw.StartsWith(".")) return null;
            return raw;
        }

        // ---------------- 列表 / 详情 ----------------

        public static JsonObject List()
        {
            lock (Gate)
            {
                var db = Load();
                var presets = db["presets"] as JsonObject ?? new JsonObject();
                var active = db["active"]?.ToString() ?? "";
                var items = new JsonArray();
                var counts = new JsonObject();

                foreach (var kv in presets.OrderBy(k => k.Key, StringComparer.Ordinal))
                {
                    if (!(kv.Value is JsonObject p)) continue;
                    var sections = p["sections"] as JsonObject ?? new JsonObject();
                    int keys = CountKeys(sections);
                    items.Add(new JsonObject
                    {
                        ["name"] = kv.Key,
                        ["note"] = p["note"]?.ToString() ?? "",
                        ["created_at"] = p["createdAt"]?.ToString() ?? "",
                        ["updated_at"] = p["updatedAt"]?.ToString() ?? "",
                        ["sections"] = sections.Count,
                        ["keys"] = keys,
                        ["active"] = string.Equals(kv.Key, active, StringComparison.Ordinal)
                    });
                    counts[kv.Key] = keys;
                }

                // active 是"上次点过应用"的指针，可能早就失效；再按内容找一次，
                // 让界面在 ini 正好等于某个预设时说得出是谁，而不是笼统的"没有已应用"。
                var ini = Paths.FindSegatools();
                var matched = "";
                if (active.Length == 0 && !string.IsNullOrEmpty(ini) && File.Exists(ini))
                {
                    var fileVals = FileValues();
                    foreach (var kv in presets)
                    {
                        if (!(kv.Value is JsonObject mp)) continue;
                        // 只比预设里有的键：ini 里多出来的段（ir / slider 之类）不算不一致，
                        // 因为应用这份预设本来就不会动它们。
                        var flat = Flatten(mp["sections"] as JsonObject ?? new JsonObject());
                        if (flat.Count == 0) continue;
                        bool eq = true;
                        foreach (var f in flat)
                        {
                            string v;
                            if (!fileVals.TryGetValue(f.Key, out v) || !string.Equals(v, f.Value, StringComparison.Ordinal)) { eq = false; break; }
                        }
                        if (eq) { matched = kv.Key; break; }
                    }
                }

                return new JsonObject
                {
                    ["ok"] = true,
                    ["file"] = ini ?? "",
                    ["store"] = StoreFile,
                    ["active"] = active,
                    ["matched"] = matched,
                    ["items"] = items,
                    ["presets"] = counts,
                    ["has_ini"] = !string.IsNullOrEmpty(ini) && File.Exists(ini)
                };
            }
        }

        public static JsonObject Get(string name)
        {
            lock (Gate)
            {
                var db = Load();
                var p = (db["presets"] as JsonObject)?[name] as JsonObject;
                if (p == null) return new JsonObject { ["ok"] = false, ["code"] = 404, ["error"] = "预设不存在：" + name };
                var sections = p["sections"] as JsonObject ?? new JsonObject();
                var diff = BuildDiff(sections, FileValues());
                return new JsonObject
                {
                    ["ok"] = true,
                    ["name"] = name,
                    ["note"] = p["note"]?.ToString() ?? "",
                    ["created_at"] = p["createdAt"]?.ToString() ?? "",
                    ["updated_at"] = p["updatedAt"]?.ToString() ?? "",
                    ["active"] = string.Equals(db["active"]?.ToString() ?? "", name, StringComparison.Ordinal),
                    ["sections"] = Clone(sections),
                    ["diff"] = diff,
                    ["file"] = Paths.FindSegatools() ?? ""
                };
            }
        }

        // ---------------- 动作 ----------------

        public static JsonObject Action(string act, JsonObject body)
        {
            lock (Gate)
            {
                if (string.IsNullOrEmpty(act)) return Fail(400, "缺少 action");
                var db = Load();
                var presets = db["presets"] as JsonObject ?? new JsonObject();
                if (!(db["presets"] is JsonObject)) db["presets"] = presets;

                switch (act)
                {
                    case "create":
                    case "save":
                        return Create(db, presets, body, act == "save");

                    case "update":
                    case "edit":
                        return Update(db, presets, body);

                    case "snapshot":
                    case "recapture":
                        return SnapshotAction(db, presets, body);

                    case "rename":
                        return Rename(db, presets, body);

                    case "duplicate":
                        return Duplicate(db, presets, body);

                    case "delete":
                        return Delete(db, presets, body);

                    case "activate":
                    case "switch":
                        return Activate(db, presets, body);

                    case "diff":
                        return DiffAction(presets, body);

                    case "apply":
                        return Apply(db, presets, body);

                    default:
                        return Fail(400, "未知动作：" + act);
                }
            }
        }

        private static JsonObject Fail(int code, string msg)
        {
            return new JsonObject { ["ok"] = false, ["code"] = code, ["error"] = msg };
        }

        private static JsonObject Create(JsonObject db, JsonObject presets, JsonObject body, bool overwriteAllowed)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法（1~" + MaxNameLength + " 个字，不能带 \\ / : * ? \" < > |）");

            bool exists = presets[name] is JsonObject;
            bool overwrite = false;
            try { if (body["overwrite"] != null) overwrite = body["overwrite"].GetValue<bool>(); } catch { }
            if (exists && !(overwrite || overwriteAllowed))
                return Fail(409, "预设「" + name + "」已存在");

            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini))
                return Fail(404, "找不到 segatools.ini，先指定游戏目录");

            var sections = body["sections"] is JsonObject given ? SanitizeSections(given) : Snapshot(ini);
            if (CountKeys(sections) == 0) return Fail(400, "这份 ini 里没有可保存的键");

            var now = Now();
            var created = exists ? (presets[name]?["createdAt"]?.ToString() ?? now) : now;
            presets[name] = new JsonObject
            {
                ["name"] = name,
                ["note"] = (body["note"]?.ToString() ?? "").Trim(),
                ["createdAt"] = created,
                ["updatedAt"] = now,
                ["sections"] = sections
            };
            db["active"] = name;
            Save(db);
            return new JsonObject
            {
                ["ok"] = true,
                ["name"] = name,
                ["created"] = !exists,
                ["overwritten"] = exists,
                ["active"] = name,
                ["keys"] = CountKeys(sections),
                ["sections"] = sections.Count,
                ["store"] = StoreFile
            };
        }

        private static JsonObject Update(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法");
            var p = presets[name] as JsonObject;
            if (p == null) return Fail(404, "预设不存在：" + name);

            if (body["sections"] is JsonObject given)
            {
                var sections = SanitizeSections(given);
                p["sections"] = sections;
            }
            else if (string.Equals(body["from"]?.ToString(), "ini", StringComparison.OrdinalIgnoreCase))
            {
                var ini = Paths.FindSegatools();
                if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) return Fail(404, "找不到 segatools.ini");
                p["sections"] = Snapshot(ini);
            }

            if (body["note"] != null) p["note"] = (body["note"]?.ToString() ?? "").Trim();
            p["name"] = name;
            p["updatedAt"] = Now();
            Save(db);
            return new JsonObject
            {
                ["ok"] = true,
                ["name"] = name,
                ["keys"] = CountKeys(p["sections"] as JsonObject ?? new JsonObject()),
                ["updated_at"] = p["updatedAt"]?.ToString() ?? ""
            };
        }

        private static JsonObject SnapshotAction(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法");
            if (!(presets[name] is JsonObject p)) return Fail(404, "预设不存在：" + name);
            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) return Fail(404, "找不到 segatools.ini");
            var sections = Snapshot(ini);
            p["sections"] = sections;
            p["updatedAt"] = Now();
            Save(db);
            return new JsonObject { ["ok"] = true, ["name"] = name, ["keys"] = CountKeys(sections), ["recaptured"] = true };
        }

        private static JsonObject Rename(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            var nn = CleanName(body, "new");
            if (name == null || nn == null) return Fail(400, "预设名不合法");
            if (!(presets[name] is JsonObject p)) return Fail(404, "预设不存在：" + name);
            if (string.Equals(name, nn, StringComparison.Ordinal))
                return new JsonObject { ["ok"] = true, ["name"] = nn, ["unchanged"] = true };
            if (presets[nn] is JsonObject) return Fail(409, "已经有一个叫「" + nn + "」的预设");

            // JsonNode 只能有一个父节点：拿下来改完再挂回去
            presets.Remove(name);
            p["name"] = nn;
            p["updatedAt"] = Now();
            presets[nn] = p;
            if (string.Equals(db["active"]?.ToString() ?? "", name, StringComparison.Ordinal)) db["active"] = nn;
            Save(db);
            return new JsonObject { ["ok"] = true, ["name"] = nn, ["renamed_from"] = name };
        }

        private static JsonObject Duplicate(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            var nn = CleanName(body, "new");
            if (name == null) return Fail(400, "预设名不合法");
            if (nn == null) return Fail(400, "新预设名不合法");
            if (!(presets[name] is JsonObject p)) return Fail(404, "预设不存在：" + name);
            if (presets[nn] is JsonObject) return Fail(409, "已经有一个叫「" + nn + "」的预设");
            var now = Now();
            var copy = new JsonObject
            {
                ["name"] = nn,
                ["note"] = p["note"]?.ToString() ?? "",
                ["createdAt"] = now,
                ["updatedAt"] = now,
                ["sections"] = Clone(p["sections"] as JsonObject ?? new JsonObject())
            };
            presets[nn] = copy;
            Save(db);
            return new JsonObject { ["ok"] = true, ["name"] = nn, ["copied_from"] = name };
        }

        private static JsonObject Delete(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法");
            if (!(presets[name] is JsonObject)) return Fail(404, "预设不存在：" + name);
            presets.Remove(name);
            if (string.Equals(db["active"]?.ToString() ?? "", name, StringComparison.Ordinal)) db["active"] = "";
            Save(db);
            return new JsonObject { ["ok"] = true, ["name"] = name, ["deleted"] = true };
        }

        private static JsonObject Activate(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = (body["name"]?.ToString() ?? "").Trim();
            if (name.Length > 0)
            {
                if (!(presets[name] is JsonObject)) return Fail(404, "预设不存在：" + name);
                db["active"] = name;
            }
            else db["active"] = "";
            Save(db);
            return new JsonObject { ["ok"] = true, ["active"] = db["active"]?.ToString() ?? "" };
        }

        private static JsonObject DiffAction(JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法");
            if (!(presets[name] is JsonObject p)) return Fail(404, "预设不存在：" + name);

            JsonObject sections;
            if (body["sections"] is JsonObject given) sections = SanitizeSections(given);   // 用未保存的草稿比
            else sections = p["sections"] as JsonObject ?? new JsonObject();

            var diff = BuildDiff(sections, FileValues());
            diff["ok"] = true;
            diff["name"] = name;
            diff["file"] = Paths.FindSegatools() ?? "";
            diff["backup"] = (Paths.FindSegatools() ?? "") + ".bak";
            return diff;
        }

        private static JsonObject Apply(JsonObject db, JsonObject presets, JsonObject body)
        {
            var name = CleanName(body, "name");
            if (name == null) return Fail(400, "预设名不合法");
            var p = presets[name] as JsonObject;
            if (p == null) return Fail(404, "预设不存在：" + name);

            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) return Fail(404, "找不到 segatools.ini");

            var sections = body["sections"] is JsonObject given ? SanitizeSections(given) : (p["sections"] as JsonObject ?? new JsonObject());
            var flat = Flatten(sections);
            if (flat.Count == 0) return Fail(400, "这个预设是空的");

            var diff = BuildDiff(sections, FileValues());
            bool confirm = false;
            try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }

            if (!confirm)
            {
                var preview = new JsonObject
                {
                    ["ok"] = false,
                    ["code"] = 409,
                    ["needs_confirm"] = true,
                    ["name"] = name,
                    ["file"] = ini,
                    ["backup"] = ini + ".bak",
                    ["diff"] = diff,
                    ["error"] = "这会改写游戏目录里的 segatools.ini（" + diff["changed"] + " 项改动 / " + diff["added"] + " 项新增）"
                };
                return preview;
            }

            List<string> added;
            var applied = IniFile.Save(ini, flat, out added);
            GameDir.Note(ini, "segatools：应用预设「" + name + "」(" + applied.Count + " 项)");
            db["active"] = name;
            p["updatedAt"] = Now();
            Save(db);

            var arr = new JsonArray();
            foreach (var a in applied) arr.Add(a);
            var addArr = new JsonArray();
            foreach (var a in added) addArr.Add(a);
            return new JsonObject
            {
                ["ok"] = true,
                ["name"] = name,
                ["active"] = name,
                ["applied"] = arr,
                ["added"] = addArr,
                ["count"] = applied.Count,
                ["backup"] = ini + ".bak",
                ["at"] = Now(),
                ["file"] = ini
            };
        }

        private static JsonObject SanitizeSections(JsonObject given)
        {
            var outObj = new JsonObject();
            int secCount = 0;
            foreach (var sec in given)
            {
                if (++secCount > MaxSections) break;
                if (!(sec.Value is JsonObject keys)) continue;
                var bucket = new JsonObject();
                int keyCount = 0;
                foreach (var k in keys)
                {
                    if (++keyCount > MaxKeysPerSection) break;
                    var key = (k.Key ?? "").Trim();
                    if (key.Length == 0) continue;
                    bucket[key] = k.Value?.ToString() ?? "";
                }
                outObj[(sec.Key ?? "").Trim()] = bucket;
            }
            return outObj;
        }

        // ---------------- 旧格式迁移 ----------------

        private static IEnumerable<string> IniSectionNames()
        {
            var ini = Paths.FindSegatools();
            if (string.IsNullOrEmpty(ini) || !File.Exists(ini)) yield break;
            foreach (var s in IniFile.Parse(ini, out _)) yield return s.Name;
        }

        private static JsonObject MigrateFlat(JsonObject flat)
        {
            var db = NewDb();
            var presets = (JsonObject)db["presets"];
            var known = IniSectionNames().ToList();
            var now = Now();
            foreach (var kv in flat)
            {
                if (!(kv.Value is JsonObject rows)) continue;
                var sections = new JsonObject();
                foreach (var r in rows)
                {
                    string sec, key;
                    SplitKey(r.Key, known, out sec, out key);
                    if (sec.Length == 0 || key.Length == 0) continue;
                    var bucket = sections[sec] as JsonObject;
                    if (bucket == null) { bucket = new JsonObject(); sections[sec] = bucket; }
                    bucket[key] = r.Value?.ToString() ?? "";
                }
                presets[kv.Key] = new JsonObject
                {
                    ["name"] = kv.Key,
                    ["note"] = "",
                    ["createdAt"] = now,
                    ["updatedAt"] = now,
                    ["sections"] = sections
                };
            }
            return db;
        }

        private static void SplitKey(string flat, List<string> known, out string section, out string key)
        {
            section = "";
            key = flat ?? "";
            if (string.IsNullOrEmpty(flat)) return;
            int best = -1;
            foreach (var s in known)
            {
                if (s.Length <= best) continue;
                if (flat.StartsWith(s + ".", StringComparison.Ordinal)) best = s.Length;
            }
            if (best > 0 && best < flat.Length - 1)
            {
                section = flat.Substring(0, best);
                key = flat.Substring(best + 1);
                return;
            }
            int dot = flat.LastIndexOf('.');
            if (dot <= 0 || dot >= flat.Length - 1) { section = ""; key = flat; return; }
            section = flat.Substring(0, dot);
            key = flat.Substring(dot + 1);
        }
    }
}
