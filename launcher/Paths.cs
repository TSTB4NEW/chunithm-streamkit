using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    /// <summary>所有路径/外部状态的唯一来源。启动器不再把游戏目录写死在脚本里。</summary>
    internal static class Paths
    {
        public const string AppName = "ChunithmStreamkit";
        public static LaunchOptions Options { get; private set; }

        public static string Root { get; private set; }        // 静态根
        public static string ExeDir => AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        public static string ShellDir => Path.Combine(ExeDir, "ui-shell");

        /// <summary>--fresh 时指向临时目录，用来模拟「全新用户、什么都不保存」。</summary>
        private static string _stateOverride;
        public static bool Fresh => Options != null && Options.Fresh;

        /// 便携模式：状态在 <exe>\state，且**不猜游戏目录**（否则新解压的拷贝一开就"已经配置过"）
        public static bool Portable => Options != null && Options.Portable;

        /// 开发模式（--dev）：允许用开发机上的固定路径兜底
        public static bool Dev => Options != null && Options.Dev;

        public static string StateDir => _stateOverride ??
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), AppName);
        /// <summary>WebView2 的用户数据（localStorage / 缓存）。必须跟着 StateDir 走：
        /// --fresh 时要换成一个空档案，否则「新用户」只新了一半（开关记忆、引导卡还留着）。</summary>
        public static string WebViewDataDir => Path.Combine(StateDir, "WebView2");

        private static string StateFile => Path.Combine(StateDir, "launcher-state.json");
        /// <summary>登录凭据存启动器自己的数据目录（新分支，不再读游戏目录）</summary>
        public static string AuthFile => Path.Combine(StateDir, "auth.txt");

        public const string DefaultGameBin = @"X:\Game\Chunithm\SDHD - MATE\bin";

        public static void Init(LaunchOptions o)
        {
            Options = o;
            Root = ResolveRoot(o);
            PrepareStateDir();
            Directory.CreateDirectory(StateDir);
            Log.Write("root=" + Root + " exe=" + ExeDir);
            if (!string.IsNullOrEmpty(StateMigrateNote)) Log.Write(StateMigrateNote);
            // GameBin 找不到时所有 ini 读写都是静默 no-op，启动就吵一声
            if (!Directory.Exists(GameBin)) Log.Write("warn: 游戏目录不存在 -> " + GameBin + "（ini/曲库读写会失败，请设置 CSK_GAME_BIN 或在界面里改路径）");
        }

        /// <summary>改名前的状态目录（%LOCALAPPDATA%\ChunithmBililiveKit）。</summary>
        private const string LegacyAppName = "ChunithmBililiveKit";

        /// <summary>迁移结果一句话，留给 Init 在日志目录建好之后再写（这里写会写丢）。</summary>
        public static string StateMigrateNote { get; private set; }

        private static bool _stateReady;

        /// <summary>
        /// 建状态目录 + 搬旧品牌目录。**必须在第一次写日志之前调**：
        /// Log.LogPath 用的是 Paths.AppName 这个 const（编译期内联），读它不会触发 Paths 的
        /// 静态构造，等静态构造兜底时日志目录早被建出来了，迁移再判「新目录已存在」就永远不搬（踩过两次）。
        /// </summary>
        public static void PrepareStateDir(LaunchOptions o = null)
        {
            if (_stateReady) return;
            _stateReady = true;
            if (o != null) Options = o;      // Fresh 要在建目录之前就知道

            // 测试模式：状态目录换成临时目录，每次启动先清空。
            // 效果就是「每次都是新用户」——没有 game_bin 记忆、没有 auth.txt、没有点歌队列、
            // WebView2 的 localStorage 也跟着换（引导卡、开关记忆全是初始态）。
            if (Fresh)
            {
                _stateOverride = Path.Combine(Path.GetTempPath(), "ChunithmStreamkit-fresh");
                try { if (Directory.Exists(_stateOverride)) Directory.Delete(_stateOverride, true); }
                catch { }
                try { Directory.CreateDirectory(_stateOverride); } catch { }
                StateMigrateNote = "state: fresh 模式（临时目录，不读也不写 " +
                                   Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), AppName) + "）";
                return;   // 测试模式绝不搬旧配置
            }

            // 便携模式：装到哪就用哪的状态（<exe>\state），不碰 %LOCALAPPDATA%。
            // 判据：exe 同级放一个 portable.txt，或者启动参数 --portable。
            if (o != null && o.Portable)
            {
                _stateOverride = Path.Combine(ExeDir, "state");
                try { Directory.CreateDirectory(_stateOverride); } catch { }
                StateMigrateNote = "state: 便携模式（" + _stateOverride + "，不读 %LOCALAPPDATA%）";
                return;
            }

            // 不再自动搬旧配置：那是用户的数据，得他自己点一下。
            // 这里只把「发现有旧目录」记下来，界面上给一个「迁移」按钮（POST /api/state/migrate）。
            try { Directory.CreateDirectory(StateDir); } catch { }
            if (LegacyStateFound)
                StateMigrateNote = "state: 发现改名前的旧配置目录（未自动搬）：" + LegacyStateDir;
        }

        /// <summary>改名前的状态目录。</summary>
        public static string LegacyStateDir =>
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), LegacyAppName);

        /// <summary>旧目录在、而新目录还没有自己的状态文件 → 值得问一次要不要搬。</summary>
        public static bool LegacyStateFound =>
            !Fresh && _stateOverride == null
            && Directory.Exists(LegacyStateDir)
            && !File.Exists(StateFile);

        /// <summary>把旧状态目录整体搬到新目录（用户点了「迁移」才走这里）。</summary>
        public static string MigrateLegacyState()
        {
            try
            {
                if (!LegacyStateFound) return "没有可迁移的旧配置（可能已经搬过）";
                if (Directory.Exists(StateDir) && Directory.EnumerateFileSystemEntries(StateDir).Any())
                    return "新目录已经有内容，先自己确认要不要合并（未搬迁）";
                Directory.Move(LegacyStateDir, StateDir);
                Log.Write("state: migrated (user confirmed) " + LegacyStateDir + " -> " + StateDir);
                return null;
            }
            catch (Exception e) { return "迁移失败：" + e.Message; }
        }

        /// <summary>
        /// 旧品牌目录 → 新目录的迁移：新目录不存在、旧目录在，就整个搬过去一次。
        /// 里面是 game_bin / chusan_path / auth.txt / launcher-state.json，
        /// 不搬等于让老用户重新选一遍目录、重新扫一次码。
        /// </summary>
        private static void MigrateLegacyStateDir_Unused()
        {
            try
            {
                var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                var legacy = Path.Combine(local, LegacyAppName);
                if (!Directory.Exists(legacy) || Directory.Exists(StateDir)) return;
                Directory.Move(legacy, StateDir);
                StateMigrateNote = "state: migrated " + legacy + " -> " + StateDir;
            }
            catch (Exception e)
            {
                // 搬不动（文件被占用之类）不算致命：下次启动还会再试
                StateMigrateNote = "state: migrate failed: " + e.Message;
            }
        }

        private static string ResolveRoot(LaunchOptions o)
        {
            var fromArgs = o.Root;
            if (!string.IsNullOrWhiteSpace(fromArgs) && Directory.Exists(fromArgs))
                return Path.GetFullPath(fromArgs);

            // 1) --dev：先往上找仓库，保证 ../web/* 和 design/ 原样可用
            if (o.Dev)
            {
                var dev = FindRepoRoot();
                if (dev != null) return dev;
            }

            // 2) exe 旁边就有 ui/（发布形态）
            if (File.Exists(Path.Combine(ExeDir, "ui", "launcher.html")))
                return ExeDir;

            // 3) 从 exe 往上找仓库（开发形态：launcher/bin/Debug/net6.0-windows → 仓库根）
            var repo = FindRepoRoot();
            if (repo != null) return repo;

            // 3) 当前目录兜底
            var cwd = Directory.GetCurrentDirectory();
            if (File.Exists(Path.Combine(cwd, "design", "launcher.html"))) return cwd;
            return ExeDir;
        }

        private static string FindRepoRoot()
        {
            var dir = new DirectoryInfo(ExeDir);
            for (int i = 0; i < 8 && dir != null; i++, dir = dir.Parent)
            {
                if (File.Exists(Path.Combine(dir.FullName, "design", "launcher.html")))
                    return dir.FullName;
            }
            return null;
        }

        /// <summary>launcher.html 在静态根下的相对路径（不带前导 /）。</summary>
        public static string LauncherRelPath =>
            File.Exists(Path.Combine(Root, "design", "launcher.html"))
                ? "design/launcher.html"
                : "ui/launcher.html";

        // ---------------- 外部状态 ----------------

        private static JsonObject LoadState()
        {
            try
            {
                if (File.Exists(StateFile))
                {
                    var node = JsonNode.Parse(File.ReadAllText(StateFile));
                    if (node is JsonObject obj) return obj;
                }
            }
            catch (Exception e) { Log.Write("state read failed: " + e.Message); }
            return new JsonObject();
        }

        private static void SaveState(JsonObject obj)
        {
            try
            {
                Directory.CreateDirectory(StateDir);
                File.WriteAllText(StateFile, obj.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            }
            catch (Exception e) { Log.Write("state write failed: " + e.Message); }
        }

        // 状态文件是整文件读改写：/api/status 一次轮询读三次、TrackRun 结束时连写三次，
        // 不加锁就会互相覆盖（session_token 最容易丢）
        private static readonly object StateLock = new object();

        public static string StateGet(string key, string fallback = null)
        {
            lock (StateLock)
            {
                var v = LoadState()[key];
                return v == null ? fallback : v.ToString();
            }
        }

        public static void StateSet(string key, string value)
        {
            lock (StateLock)
            {
                var obj = LoadState();
                obj[key] = value;
                SaveState(obj);
            }
        }

        // ---------------- 游戏路径 ----------------

        public static string GameBin
        {
            get
            {
                var fromState = StateGet("game_bin");
                if (!string.IsNullOrEmpty(fromState) && Directory.Exists(fromState)) return fromState;

                // 测试模式（--fresh）就是「全新用户」：不读环境变量、不猜默认路径、不扫盘。
                // 没见过用户选目录之前，就是没有目录 —— 否则第一步「选游戏目录」永远不会出现。
                if (Fresh) return Path.Combine(Path.GetTempPath(), "ChunithmStreamkit-fresh", "(未选择游戏目录)");

                // 便携 = 全新的一份安装：没选过就是没选过，别去猜。
                if (Portable) return Path.Combine(StateDir, "(未选择游戏目录)");

                var env = Environment.GetEnvironmentVariable("CSK_GAME_BIN");
                if (!string.IsNullOrEmpty(env) && Directory.Exists(env)) return env;
                // 开发机上的固定路径只在 --dev 时兜底，发布的包不该替用户假设目录
                if (Dev && Directory.Exists(DefaultGameBin)) return DefaultGameBin;
                var exe = FindChusan();
                if (exe != null) return Path.GetDirectoryName(exe);
                return DefaultGameBin;
            }
            set { StateSet("game_bin", value); }
        }

        /// <summary>
        /// 插件配置目录：**启动器自己的 data\plugin-cfg**，不再往游戏目录放目录联接。
        /// 插件启动时按 %CSK_INI% → %LOCALAPPDATA% → 老布局 的顺序找 ini。
        /// </summary>
        public static string PluginConfigDir => Path.Combine(ExeDir, "data", "plugin-cfg");

        /// <summary>插件 ini 的唯一出处，别再各处硬拼路径（拼错一处就会出现"两套 ini"）。</summary>
        public static string PluginIni => Path.Combine(PluginConfigDir, "chunithm_streamkit.ini");

        /// <summary>
        /// chunithm-datasync 工具目录（取分脚本所在）。
        /// 启动器和 datasync 是同级项目，从 exe 目录往上找，找到带 toolsetch_scores.py 的那层就用它。
        /// 找不到返回空串，界面上会显示"没找到 datasync 工具"。
        /// </summary>
        public static string ScoreToolDir
        {
            get
            {
                var cands = new List<string>
                {
                    Path.Combine(ExeDir, "..", "..", "..", "chunithm-datasync"),
                    Path.Combine(ExeDir, "..", "..", "chunithm-datasync"),
                    Path.Combine(ExeDir, "chunithm-datasync"),
                };
                foreach (var c in cands)
                {
                    try
                    {
                        var full = Path.GetFullPath(c);
                        if (File.Exists(Path.Combine(full, "tools", "fetch_scores.py"))) return full;
                    }
                    catch { }
                }
                return "";
            }
        }

        /// <summary>游戏 bin 是否真的存在：不存在时所有 ini 读写都会静默失败，状态页要能看见。</summary>
        public static bool GameBinExists => Directory.Exists(GameBin);

        /// <summary>
        /// 插件数据目录（日志 / 封面缓存 / 登录态 / 点歌队列 / music_db / web）。
        /// 以 ini 的 [general] data_dir 为准（安装时写成本地 data\），
        /// 留空或读不到就回退到游戏目录，和插件的解析规则保持一致。
        /// </summary>
        public static string PluginDataDir
        {
            get
            {
                try
                {
                    var ini = Path.Combine(PluginConfigDir, "chunithm_streamkit.ini");
                    if (File.Exists(ini))
                    {
                        var all = IniFile.AllValues(ini);
                        if (all.TryGetValue("general.data_dir", out var d) && !string.IsNullOrWhiteSpace(d))
                        {
                            // 相对路径按「游戏 bin」解析（插件就是这么算的），不能按启动器的工作目录
                            var raw = d.Trim();
                            return Path.GetFullPath(Path.IsPathRooted(raw) ? raw : Path.Combine(GameBin, raw));
                        }
                    }
                }
                catch { }
                // 没有配置（或配置里没写 data_dir）时：只要本机自己的 data\web 已经铺好，就用它。
                // 这样 dist.new / 刚解压的目录也能独立跑起来看预览，不会去指一个不存在的游戏数据目录。
                try
                {
                    var local = Path.Combine(ExeDir, "data");
                    if (File.Exists(Path.Combine(local, "web", "index.html"))) return local;
                }
                catch { }
                return PluginConfigDir;
            }
        }

        /// <summary>chusanApp.exe 定位：状态文件 → 老的设计稿 .chusan-path → 游戏目录。</summary>
        public static string FindChusan()
        {
            var p = StateGet("chusan_path");
            if (!string.IsNullOrEmpty(p) && File.Exists(p)) return p;

            foreach (var legacy in LegacyMarkers(".chusan-path"))
            {
                try
                {
                    var q = File.ReadAllText(legacy).Trim().Trim('"');
                    if (q.Length > 0 && File.Exists(q)) return q;
                }
                catch { }
            }

            var bin = StateGet("game_bin");
            if (string.IsNullOrEmpty(bin) || !Directory.Exists(bin))
            {
                var env = Environment.GetEnvironmentVariable("CSK_GAME_BIN");
                bin = !string.IsNullOrEmpty(env) ? env : DefaultGameBin;
            }
            foreach (var cand in new[]
                     {
                         Path.Combine(bin, "chusanApp.exe"),
                         Path.Combine(bin, "..", "chusanApp.exe")
                     })
            {
                var full = Path.GetFullPath(cand);
                if (File.Exists(full)) return full;
            }
            return null;
        }

        public static string FindSegatools()
        {
            var p = StateGet("segatools_path");
            if (!string.IsNullOrEmpty(p) && File.Exists(p)) return p;

            foreach (var legacy in LegacyMarkers(".segatools-path"))
            {
                try
                {
                    var q = File.ReadAllText(legacy).Trim().Trim('"');
                    if (q.Length > 0 && File.Exists(q)) return q;
                }
                catch { }
            }

            var bin = GameBin;
            foreach (var cand in new[]
                     {
                         Path.Combine(bin, "segatools.ini"),
                         Path.Combine(bin, "..", "segatools.ini")
                     })
            {
                var full = Path.GetFullPath(cand);
                if (File.Exists(full)) return full;
            }
            return null;
        }

        private static IEnumerable<string> LegacyMarkers(string name)
        {
            yield return Path.Combine(Root, "design", name);
            yield return Path.Combine(ExeDir, name);
        }

        public static bool GameRunning =>
            Process.GetProcessesByName("chusanApp").Length > 0;

        /// <summary>amdaemon 是 start.bat 起的网络/服务进程，它不在的话游戏会连不上网。</summary>
        public static bool AmdaemonRunning =>
            Process.GetProcessesByName("amdaemon").Length > 0;

    }

    internal static class Log
    {
        public static readonly System.Diagnostics.Stopwatch Clock = System.Diagnostics.Stopwatch.StartNew();
        private static readonly object Gate = new object();

        /// <summary>带毫秒偏移的启动计时，用来量"为什么开得慢"。</summary>
        public static void T(string marker)
        {
            Write("t=" + Clock.ElapsedMilliseconds.ToString().PadLeft(5) + "ms  " + marker);
        }
        public static string LogPath => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            Paths.AppName, "launcher.log");

        public static void Write(string line)
        {
            try
            {
                lock (Gate)
                {
                    Directory.CreateDirectory(Path.GetDirectoryName(LogPath));
                    var info = new FileInfo(LogPath);
                    if (info.Exists && info.Length > 512 * 1024)
                    {
                        // 轮转一份再新建：直接删会把出事前那段历史一起扔掉，
                        // 结果是"日志里只剩重启后的几分钟"。
                        var prev = LogPath + ".1";
                        try
                        {
                            if (File.Exists(prev)) File.Delete(prev);
                            File.Move(LogPath, prev);
                        }
                        catch { try { File.Delete(LogPath); } catch { } }
                    }
                    File.AppendAllText(LogPath,
                        DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + "  " + line + Environment.NewLine);
                }
            }
            catch { }
        }
    }
}
