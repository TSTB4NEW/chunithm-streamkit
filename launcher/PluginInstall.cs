using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 「安装 · 更新插件」的落地实现。只做两件事：
    ///   1. 把发布包 plugin\ 里的文件放到位（asi 进 bin 根，其余进启动器 data\）；
    ///   2. 往 ini 里写一次 [general] data_dir 指到启动器目录。
    /// 用户数据（auth.txt / songrequest.tsv / layout.json / logs / cache）一律不覆盖，
    /// 老布局里的这些文件在目标缺失时**搬一份过去**（复制不删原件）。
    /// 所有动作都能 dry_run：只出计划，不碰磁盘（自检脚本就是这么测的）。
    /// </summary>
    internal static class PluginInstall
    {
        /// 发布包位置：<启动器>\plugin。开发时不在也能跑，逐个文件回退到仓库路径。
        public static string PackageDir => Path.Combine(Paths.ExeDir, "plugin");

        /// <summary>
        /// 首次运行把发布包里的 web\ 预铺到 data\web：解压后不点「安装」也能先看到预览；
        /// 点安装时还会按包覆盖一遍（走 ⑤ web\ 那一步，逻辑不变）。
        /// </summary>
        public static void EnsureWebSeeded()
        {
            try
            {
                var dst = Path.Combine(Paths.ExeDir, "data", "web");
                if (File.Exists(Path.Combine(dst, "index.html"))) return;      // 已经有了，不动
                var src = Path.Combine(PackageDir, "web");
                // 发布包里没有 plugin\web 时（普通 dotnet publish 的产物），退回 exe 同级自带的 web\
                if (!File.Exists(Path.Combine(src, "index.html")))
                {
                    var alt = Path.Combine(Paths.ExeDir, "web");
                    if (File.Exists(Path.Combine(alt, "index.html"))) src = alt;
                }
                if (!File.Exists(Path.Combine(src, "index.html"))) return;     // 开发目录 / 精简包：跳过
                Directory.CreateDirectory(dst);
                int n = 0;
                foreach (var f in Directory.EnumerateFiles(src, "*", SearchOption.AllDirectories))
                {
                    var rel = f.Substring(src.Length).TrimStart('\\', '/');
                    var to = Path.Combine(dst, rel);
                    Directory.CreateDirectory(Path.GetDirectoryName(to));
                    File.Copy(f, to, true);
                    n++;
                }
                Log.Write("web seeded -> data\\web (" + n + " files)");
            }
            catch (Exception e) { Log.Write("web seed failed: " + e.Message); }
        }

        /// 插件数据根：<启动器>\data（docs/data-layout.md 定的布局）
        public static string LauncherDataDir => Path.Combine(Paths.ExeDir, "data");

        /// 建目录；如果同名位置是个**悬空的目录联接**（目标被删了），先清掉再建，
        /// 否则 CreateDirectory 会抛 "Could not find a part of the path."
        private static void EnsureDir(string dir)
        {
            if (string.IsNullOrEmpty(dir)) return;
            if (Directory.Exists(dir)) return;
            try { Directory.CreateDirectory(dir); return; }
            catch { }
            try
            {
                var di = new DirectoryInfo(dir);
                if ((di.Attributes & FileAttributes.ReparsePoint) != 0) di.Delete();
            }
            catch { }
            Directory.CreateDirectory(dir);
        }

        // 备份仓里的 .bak 带 ReadOnly（防止误改），直接删会 Access denied
        private static void ClearReadOnly(string dir)
        {
            try
            {
                foreach (var f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories))
                {
                    try
                    {
                        var a = File.GetAttributes(f);
                        if ((a & FileAttributes.ReadOnly) != 0) File.SetAttributes(f, a & ~FileAttributes.ReadOnly);
                    }
                    catch { }
                }
            }
            catch { }
        }

        private static string PickFile(params string[] rels) => Pick(rels, false);
        private static string PickDir(params string[] rels) => Pick(rels, true);

        /// 候选项按顺序试两个根：启动器目录（发布包）→ 静态根（仓库预览根）。
        /// 相对路径里带 .. 的由调用方自己拼好，这里只做存在性判断。
        private static string Pick(string[] rels, bool wantDir)
        {
            foreach (var rel in rels)
            {
                if (string.IsNullOrEmpty(rel)) continue;
                foreach (var root in new[] { Paths.ExeDir, Paths.Root })
                {
                    if (string.IsNullOrEmpty(root)) continue;
                    string full;
                    try { full = Path.GetFullPath(Path.Combine(root, rel)); }
                    catch { continue; }
                    if (wantDir ? Directory.Exists(full) : File.Exists(full)) return full;
                }
            }
            return null;
        }

        private sealed class Piece
        {
            public string Name;
            public string From;
            public string To;
            public bool Always;      // true: 内容不同就更新；false: 只在目标不存在时写（用户数据/配置）
            public bool Required;    // true: 缺了就算装不成功
            public string Action = "skip";
            public long Bytes;
        }

        private static bool SameFile(string a, string b)
        {
            try
            {
                var fa = new FileInfo(a);
                var fb = new FileInfo(b);
                // 只比大小不够：重新编译出来的 asi 字节数常常一模一样，
                // 会被判成「同一个文件」→ 永远装不上，游戏目录一直留着旧的。
                // （2026-12-06 实锤：a14b1a58 和 083a9185 都是 1,112,576 字节）
                if (!fa.Exists || !fb.Exists) return false;
                if (fa.Length != fb.Length) return false;
                // 用带缓存的哈希：doctor/settings 每 15 秒会问一次「有没有更新」，别每次都读整个 asi
                var ha = Sha256Cached(a);
                var hb = Sha256Cached(b);
                if (string.IsNullOrEmpty(ha) || string.IsNullOrEmpty(hb)) return false;
                return string.Equals(ha, hb, StringComparison.OrdinalIgnoreCase);
            }
            catch { return false; }
        }

        private static string Decide(Piece p, bool overwrite)
        {
            if (string.IsNullOrEmpty(p.From)) return p.Required ? "missing" : "skip";
            bool to = File.Exists(p.To);
            if (!to) return "create";
            var same = SameFile(p.From, p.To);
            // overwrite（界面上的「安装·更新插件」）要能盖过 same，
            // 否则用户点多少次都不会真的重装
            if (same && !overwrite) return "same";
            if (p.Always || overwrite) return "replace";
            return "keep";
        }

        // ---------------- 安装台账 ----------------
        // 一次成功安装后记下 asi 的 sha256 与启动器版本，下次就能回答
        // 「装的是哪个版本 / 发布包是不是更新」——插件自己只在运行时才有 /health。

        public static string LedgerPath => Path.Combine(LauncherDataDir, "install.json");

        private static string AsiSource =>
            PickFile(@"plugin\chunithm_streamkit.asi", @"build_zig\chunithm_streamkit.asi");

        public static string Sha256(string path)
        {
            try
            {
                using (var sha = System.Security.Cryptography.SHA256.Create())
                using (var fs = File.OpenRead(path))
                    return BitConverter.ToString(sha.ComputeHash(fs)).Replace("-", "").ToLowerInvariant();
            }
            catch { return null; }
        }

        // 哈希一次要读整个 asi（几 MB），而 doctor 和 settings 每 15 秒各问一次「有没有更新」。
        // 按 (路径, 大小, 修改时间) 记住结果：文件没变就不重算。
        private static readonly Dictionary<string, (long len, DateTime mtime, string hash)> HashCache =
            new Dictionary<string, (long, DateTime, string)>();
        private static readonly object HashGate = new object();

        public static string Sha256Cached(string path)
        {
            try
            {
                var fi = new FileInfo(path);
                if (!fi.Exists) return null;
                lock (HashGate)
                {
                    if (HashCache.TryGetValue(path, out var hit) &&
                        hit.len == fi.Length && hit.mtime == fi.LastWriteTimeUtc)
                        return hit.hash;
                    var h = Sha256(path);
                    HashCache[path] = (fi.Length, fi.LastWriteTimeUtc, h);
                    return h;
                }
            }
            catch { return null; }
        }

        public static JsonObject ReadLedger()
        {
            try
            {
                if (!File.Exists(LedgerPath)) return null;
                return System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(LedgerPath)) as JsonObject;
            }
            catch { return null; }
        }

        /// <summary>
        /// 已装的 asi 和发布包是不是同一份（true = 发布包更新）。
        /// 正常走台账里的哈希；台账缺失也没关系——现场算一遍 <游戏>\bin\chunithm_streamkit.asi，
        /// 这样用 deploy.cmd 铺插件的人同样能看到「是不是最新」，而不是只看到「没有安装台账」。
        /// </summary>
        public static bool? UpdateAvailable(string gameBin = null)
        {
            var src = AsiSource;
            if (src == null) return null;
            var now = Sha256Cached(src);
            if (string.IsNullOrEmpty(now)) return null;

            var have = ReadLedger()?["asi_sha256"]?.ToString();
            if (string.IsNullOrEmpty(have))
            {
                var bin = string.IsNullOrWhiteSpace(gameBin) ? Paths.GameBin : gameBin.Trim();
                var installed = Path.Combine(bin, "chunithm_streamkit.asi");
                if (!File.Exists(installed)) return null;      // 没装过，谈不上更新
                have = Sha256Cached(installed);
            }
            if (string.IsNullOrEmpty(have)) return null;
            return have != now;
        }

        private static void WriteLedger(int files)
        {
            try
            {
                var src = AsiSource;
                var obj = new JsonObject
                {
                    ["asi_sha256"] = src == null ? "" : Sha256(src),
                    ["asi_size"] = src == null ? 0 : new FileInfo(src).Length,
                    ["launcher_version"] = Server.AppVersion,
                    // 哪一份启动器装的：多份安装共存时用来提示"这个 asi 是别人装的"
                    ["launcher_dir"] = Paths.ExeDir,
                    ["installed_at"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(),
                    ["files"] = files,
                    ["data_dir"] = LauncherDataDir
                };
                Directory.CreateDirectory(LauncherDataDir);
                File.WriteAllText(LedgerPath, obj.ToJsonString());
            }
            catch { }
        }

        /// <summary>
        /// 卸载：删 bin 根的 asi（以及历史上误放进 cfg 目录的那份），台账跟着删。
        /// ini 与 data\ 默认保留——那里面是配置、登录凭据、曲库、点歌队列，删了没法后悔。
        /// </summary>
        public static JsonObject RunUninstall(string gameBin, bool dryRun, bool removeIni, bool removeData)
        {
            var bin = string.IsNullOrWhiteSpace(gameBin) ? Paths.GameBin : gameBin.Trim();
            var cfgDir = Paths.PluginConfigDir;   // 启动器自己的 data\plugin-cfg
            var data = LauncherDataDir;
            var errors = new List<string>();
            var notes = new List<string>();
            if (!Directory.Exists(bin)) errors.Add("游戏目录不存在：" + bin);

            var items = new List<Piece>();
            foreach (var path in new[]
                     {
                         Path.Combine(bin, "chunithm_streamkit.asi"),
                         Path.Combine(cfgDir, "chunithm_streamkit.asi")   // 历史误装位置
                     })
            {
                items.Add(new Piece { Name = Path.GetFileName(path), From = path, To = path, Always = false });
            }
            var ini = Path.Combine(cfgDir, "chunithm_streamkit.ini");
            items.Add(new Piece { Name = "chunithm_streamkit.ini", From = ini, To = ini, Always = false });
            items.Add(new Piece { Name = "install.json", From = LedgerPath, To = LedgerPath, Always = false });

            foreach (var it in items)
            {
                bool exists = File.Exists(it.From);
                if (!exists) { it.Action = "missing"; continue; }
                bool doomed = it.Name.EndsWith(".asi", StringComparison.OrdinalIgnoreCase)
                              || it.Name == "install.json"
                              || (it.Name == "chunithm_streamkit.ini" && removeIni);
                it.Action = doomed ? "delete" : "keep";
                try { it.Bytes = new FileInfo(it.From).Length; } catch { }
            }
            if (!removeIni)
                notes.Add("ini 保留（传 remove_ini 才删）：" + ini);
            if (!removeData && Directory.Exists(data))
                notes.Add("数据目录保留（传 remove_data 才删）：" + data);

            var del = items.Where(i => i.Action == "delete").ToList();
            if (!dryRun && errors.Count == 0)
            {
                foreach (var it in del)
                {
                    try { File.Delete(it.To); GameDir.Deleted(it.To, "卸载插件"); }
                    catch (Exception e) { errors.Add(it.Name + " 删不掉：" + e.Message); }
                }
                if (removeIni && errors.Count == 0)
                {
                    try { if (Directory.Exists(cfgDir) && !Directory.EnumerateFileSystemEntries(cfgDir).Any()) Directory.Delete(cfgDir); }
                    catch { }
                }
                if (removeData)
                {
                    try { if (Directory.Exists(data)) { ClearReadOnly(data); Directory.Delete(data, true); } }
                    catch (Exception e) { errors.Add("数据目录删不掉：" + e.Message); }
                }
            }

            var files = new JsonArray();
            foreach (var it in items)
                files.Add(new JsonObject
                {
                    ["name"] = it.Name,
                    ["path"] = it.To,
                    ["action"] = it.Action,
                    ["bytes"] = it.Bytes
                });
            var noteArr = new JsonArray();
            foreach (var n in notes) noteArr.Add(n);
            var errArr = new JsonArray();
            foreach (var e in errors) errArr.Add(e);
            return new JsonObject
            {
                ["ok"] = errors.Count == 0,
                ["dry_run"] = dryRun,
                ["game_bin"] = bin,
                ["data_dir"] = data,
                ["files"] = files,
                ["deleted"] = del.Count,
                ["notes"] = noteArr,
                ["errors"] = errArr,
                ["restart"] = "重开游戏生效"
            };
        }

        /// <summary>
        /// 首次把插件数据从游戏目录搬到 <启动器>\data（只搬一次，之后 ini 里就有 data_dir 了）。
        /// 插件是"只读内存 + 写自己的日志/缓存"，这些东西不该堆在游戏目录里：
        /// 卸载时要能只删两处，多开时也要能各用各的数据。改造只在启动时做一次，且只复制不删原件。
        /// </summary>
        public static string MigrateDataDirOnce(bool force = false)
        {
            try
            {
                if (Paths.Fresh) return null;                     // 测试模式不碰真实数据
                var bin = Paths.GameBin;
                if (!Paths.GameBinExists) return null;            // 还不知道游戏在哪

                // 只在「插件确实装着」的前提下搬数据。
                // 用户把 asi 和 chunithm_streamkit 删掉了，就是不想装 —— 启动时不许再把它建回来。
                // （ini 的首次生成也挪进安装流程了：见 Run() 里的 ini 一项。）
                if (!force && !File.Exists(System.IO.Path.Combine(bin, "chunithm_streamkit.asi"))) return null;

                var ini = Paths.PluginIni;
                if (!File.Exists(ini) && !force) return null;     // 没有 ini 说明还没走过安装，别猜
                if (!File.Exists(ini))                            // 用户主动点了「搬到启动器」：这时才允许生成 ini
                {
                    var tpl = System.IO.Path.Combine(PackageDir, "chunithm_streamkit.ini.example");
                    if (!File.Exists(tpl)) return null;
                    Directory.CreateDirectory(Paths.PluginConfigDir);
                    File.Copy(tpl, ini);
                    GameDir.Wrote(ini, "迁移：生成 ini（用户点了搬到启动器）");
                }
                var data = LauncherDataDir;
                if (Directory.Exists(data) &&
                    Directory.EnumerateFileSystemEntries(data).Any()) return null;   // 已经搬过了

                var all = IniFile.AllValues(ini);
                string cur = null;
                all.TryGetValue("general.data_dir", out cur);
                if (!string.IsNullOrWhiteSpace(cur))
                {
                    var abs = System.IO.Path.GetFullPath(System.IO.Path.IsPathRooted(cur)
                        ? cur : System.IO.Path.Combine(bin, cur));
                    // 已经指向游戏目录外面了 → 说明用户自己配过，别动
                    if (!abs.StartsWith(bin, StringComparison.OrdinalIgnoreCase)) return null;
                }

                var cfgDir = Paths.PluginConfigDir;
                EnsureDir(data);
                foreach (var sub in new[] { "logs", "cache" }) Directory.CreateDirectory(System.IO.Path.Combine(data, sub));

                int copied = 0;
                foreach (var name in new[] { "auth.txt", "songrequest.tsv", "layout.json",
                                             "music_alias.tsv", "music_db.tsv", "best.json", "plays.json" })
                {
                    var src = System.IO.Path.Combine(cfgDir, name);
                    if (!File.Exists(src)) continue;
                    var dst = System.IO.Path.Combine(data, name);
                    if (File.Exists(dst)) continue;
                    File.Copy(src, dst);
                    ++copied;
                }
                // 别名表发布包里带了一份（曲库本体只能由游戏生成，别名可以先铺好）
                var aliasSrc = System.IO.Path.Combine(PackageDir, "music_alias.tsv");
                var aliasDst = System.IO.Path.Combine(data, "music_alias.tsv");
                if (File.Exists(aliasSrc) && !File.Exists(aliasDst)) { File.Copy(aliasSrc, aliasDst); ++copied; }

                // 别在这里建 ini：ini 只由「安装」这一步生成（见 Run 里的 ini 一项），
                // 否则用户删掉配置、重启一次就又长出来。
                var webSrc = System.IO.Path.Combine(cfgDir, "web");
                if (!Directory.Exists(webSrc))
                    webSrc = System.IO.Path.Combine(PackageDir, "web");   // 发布包里也带一份叠层页面
                if (Directory.Exists(webSrc))
                {
                    foreach (var f in Directory.GetFiles(webSrc, "*", SearchOption.AllDirectories))
                    {
                        var rel = System.IO.Path.GetRelativePath(webSrc, f);
                        var dst = System.IO.Path.Combine(data, "web", rel);
                        if (File.Exists(dst)) continue;
                        Directory.CreateDirectory(System.IO.Path.GetDirectoryName(dst) ?? data);
                        File.Copy(f, dst);
                    }
                }

                IniFile.Save(ini, new Dictionary<string, string>(StringComparer.Ordinal)
                {
                    ["general.data_dir"] = data
                }, out _);
                return "data-dir: migrated " + copied + " files -> " + data;
            }
            catch (Exception e)
            {
                return "data-dir: migrate failed: " + e.Message;
            }
        }

        /// <summary>算一遍计划：dry_run 时只读不写。</summary>
        public static JsonObject Run(string gameBin, bool dryRun, bool overwrite, bool force)
        {
            var bin = string.IsNullOrWhiteSpace(gameBin) ? Paths.GameBin : gameBin.Trim();
            var cfgDir = Paths.PluginConfigDir;   // 启动器自己的 data\plugin-cfg
            var data = LauncherDataDir;
            var ini = Path.Combine(cfgDir, "chunithm_streamkit.ini");

            var errors = new List<string>();
            var warnings = new List<string>();
            if (!Directory.Exists(bin)) errors.Add("游戏目录不存在：" + bin);
            else if (!force && !File.Exists(Path.Combine(bin, "chusanApp.exe")))
                errors.Add("这个目录里没有 chusanApp.exe，先选对游戏目录（确认要装可以传 force）");

            var pieces = new List<Piece>();

            // ① 插件本体：loader 只扫 bin\*.asi，必须放 bin 根
            pieces.Add(new Piece
            {
                Name = "chunithm_streamkit.asi",
                From = PickFile(@"plugin\chunithm_streamkit.asi", @"build_zig\chunithm_streamkit.asi"),
                To = Path.Combine(bin, "chunithm_streamkit.asi"),
                Always = true,
                Required = true
            });

            // ② ini：只在没有的时候从模板生成，绝不覆盖用户改过的
            pieces.Add(new Piece
            {
                Name = "chunithm_streamkit.ini",
                From = PickFile(@"plugin\chunithm_streamkit.ini.example", @"config\chunithm_streamkit.ini.example"),
                To = ini,
                Always = false,
                Required = true
            });

            // ③ 曲库与别名：优先发布包，其次游戏目录旧布局（首装时算迁移）
            pieces.Add(new Piece
            {
                Name = "music_db.tsv",
                From = PickFile(@"plugin\music_db.tsv") ?? (File.Exists(Path.Combine(cfgDir, "music_db.tsv")) ? Path.Combine(cfgDir, "music_db.tsv") : null),
                To = Path.Combine(data, "music_db.tsv"),
                Always = false
            });
            pieces.Add(new Piece
            {
                Name = "music_alias.tsv",
                From = PickFile(@"plugin\music_alias.tsv", @"config\music_alias.tsv")
                       ?? (File.Exists(Path.Combine(cfgDir, "music_alias.tsv")) ? Path.Combine(cfgDir, "music_alias.tsv") : null),
                To = Path.Combine(data, "music_alias.tsv"),
                Always = false
            });

            // ④ 老布局迁移：这四样是用户数据，只在目标缺失时复制，永不覆盖
            foreach (var name in new[] { "auth.txt", "songrequest.tsv", "layout.json" })
            {
                pieces.Add(new Piece
                {
                    Name = name,
                    From = File.Exists(Path.Combine(cfgDir, name)) ? Path.Combine(cfgDir, name) : null,
                    To = Path.Combine(data, name),
                    Always = false
                });
            }

            // ⑤ web\：静态资源，随包更新（不含用户数据）
            var webSrc = PickDir(@"plugin\web", @"web")
                         ?? (Directory.Exists(Path.Combine(cfgDir, "web")) ? Path.Combine(cfgDir, "web") : null);
            var webDst = Path.Combine(data, "web");
            if (webSrc != null)
            {
                foreach (var f in Directory.GetFiles(webSrc, "*", SearchOption.AllDirectories))
                {
                    var rel = Path.GetRelativePath(webSrc, f);
                    pieces.Add(new Piece
                    {
                        Name = "web/" + rel.Replace('\\', '/'),
                        From = f,
                        To = Path.Combine(webDst, rel),
                        Always = true
                    });
                }
            }

            foreach (var p in pieces)
            {
                p.Action = Decide(p, overwrite);
                try { if (!string.IsNullOrEmpty(p.From)) p.Bytes = new FileInfo(p.From).Length; } catch { }
                if (p.Action == "missing" && p.Required)
                    errors.Add("发布包里缺 " + p.Name + "（跑一次 build_zig.cmd / build-launcher.cmd）");
                else if (p.Name == "music_db.tsv" && (p.Action == "missing" || p.Action == "skip"))
                    warnings.Add("没找到曲库 music_db.tsv：发布包和游戏目录都没有，装完要在「游戏设置」里拉一次曲库");
            }

            var write = pieces.Where(p => p.Action == "create" || p.Action == "replace").ToList();
            // 事务：staged → 备份旧目标 → 就位；失败就整体回滚，不留半套
            var txn = new JsonObject
            {
                ["staged"] = 0, ["placed"] = 0, ["backed_up"] = 0, ["created"] = 0, ["rolled_back"] = false
            };
            if (!dryRun && errors.Count == 0)
            {
                var stage = Path.Combine(data, ".staging", DateTime.UtcNow.Ticks.ToString());
                var newDir = Path.Combine(stage, "new");
                var oldDir = Path.Combine(stage, "old");
                var placed = new List<KeyValuePair<string, bool>>();
                bool keepStage = false;

                try
                {
                    EnsureDir(cfgDir);
                    EnsureDir(data);
                    foreach (var sub in new[] { "logs", "cache" })
                        Directory.CreateDirectory(Path.Combine(data, sub));

                    // 1) 全部先拷进 staging：这一步失败时目标一个都没动
                    var staged = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                    Directory.CreateDirectory(newDir);
                    for (int i = 0; i < write.Count; ++i)
                    {
                        var s = Path.Combine(newDir, i.ToString("D4"));
                        File.Copy(write[i].From, s, true);
                        staged[write[i].To] = s;
                        GameDir.Wrote(write[i].To, "安装插件：" + write[i].Name);
                    }
                    txn["staged"] = staged.Count;

                    // 2) 逐个就位：先把旧目标挪进 old（同盘是改名，几乎不耗时），再挪新的进来
                    for (int i = 0; i < write.Count; ++i)
                    {
                        var p = write[i];
                        string s = staged[p.To];
                        bool wasNew = !File.Exists(p.To);
                        Directory.CreateDirectory(Path.GetDirectoryName(p.To) ?? data);
                        if (!wasNew)
                        {
                            Directory.CreateDirectory(oldDir);
                            File.Move(p.To, Path.Combine(oldDir, i.ToString("D4")), true);
                            txn["backed_up"] = (txn["backed_up"]?.GetValue<int>() ?? 0) + 1;
                        }
                        File.Move(s, p.To, true);
                        placed.Add(new KeyValuePair<string, bool>(p.To, wasNew));
                        txn["placed"] = placed.Count;
                        if (wasNew) txn["created"] = (txn["created"]?.GetValue<int>() ?? 0) + 1;
                    }

                    // 3) ini 最后写（IniFile.Save 自带 .bak）；失败就回滚文件
                    // data_dir 用绝对路径：相对路径是按游戏 bin 解析的，装到启动器目录必须绝对
                    var applied = IniFile.Save(ini, new Dictionary<string, string>(StringComparer.Ordinal)
                    {
                        ["general.data_dir"] = data
                    }, out _);
                    if (applied == null) throw new IOException("写 ini 失败：" + ini);
                    WriteLedger(write.Count);
                }
                catch (Exception e)
                {
                    errors.Add(e.Message);
                    // 回滚：新建的删掉，被覆盖的从 old 挪回去
                    foreach (var kv in placed)
                    {
                        try { if (File.Exists(kv.Key)) File.Delete(kv.Key); } catch { }
                    }
                    for (int i = 0; i < write.Count; ++i)
                    {
                        var bak = Path.Combine(oldDir, i.ToString("D4"));
                        if (!File.Exists(bak)) continue;
                        try
                        {
                            Directory.CreateDirectory(Path.GetDirectoryName(write[i].To) ?? data);
                            File.Move(bak, write[i].To, true);
                        }
                        catch (Exception re)
                        {
                            keepStage = true;
                            errors.Add("回滚失败（手工补一下）：" + write[i].Name + " · " + re.Message);
                        }
                    }
                    txn["rolled_back"] = true;
                    if (keepStage) warnings.Add("回滚没做完，旧文件留在：" + oldDir);
                }
                finally
                {
                    if (!keepStage)
                    {
                        try
                        {
                            if (Directory.Exists(stage)) Directory.Delete(stage, true);
                            // 时间戳那层删掉后，父目录 .staging 会剩个空壳，一起收掉
                            var root = Path.Combine(data, ".staging");
                            if (Directory.Exists(root) && !Directory.EnumerateFileSystemEntries(root).Any())
                                Directory.Delete(root);
                        }
                        catch { }
                    }
                }
            }

            var files = new JsonArray();
            foreach (var p in pieces)
            {
                files.Add(new JsonObject
                {
                    ["name"] = p.Name,
                    ["from"] = p.From ?? "",
                    ["to"] = p.To,
                    ["action"] = p.Action,
                    // 目标到底在不在：action 只说明"要不要动它"，
                    // skip 既可能是"已经在"，也可能是"源头没有、目标也没有" ——
                    // 界面拿 action 判就绪会报假绿灯（曲库就这么错过一次）。
                    ["exists"] = File.Exists(p.To) || Directory.Exists(p.To),
                    ["bytes"] = p.Bytes
                });
            }

            var missing = new JsonArray();
            foreach (var p in pieces.Where(p => p.Action == "missing")) missing.Add(p.Name);

            return new JsonObject
            {
                ["ok"] = errors.Count == 0,
                ["dry_run"] = dryRun,
                ["game_bin"] = bin,
                ["config_dir"] = cfgDir,
                ["data_dir"] = data,
                ["ini"] = ini,
                ["package_dir"] = PackageDir,
                ["package_ok"] = Directory.Exists(PackageDir),
                ["files"] = files,
                ["missing"] = missing,
                ["errors"] = new JsonArray(errors.Select(e => (JsonNode)e).ToArray()),
                ["warnings"] = new JsonArray(warnings.Select(w => (JsonNode)w).ToArray()),
                ["counts"] = new JsonObject
                {
                    ["create"] = write.Count(p => p.Action == "create"),
                    ["replace"] = write.Count(p => p.Action == "replace"),
                    ["same"] = pieces.Count(p => p.Action == "same"),
                    ["keep"] = pieces.Count(p => p.Action == "keep"),
                    ["skip"] = pieces.Count(p => p.Action == "skip")
                },
                ["transaction"] = txn,
                ["restart"] = "重开游戏生效"
            };
        }
    }
}
