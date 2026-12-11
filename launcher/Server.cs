using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using System.Threading.Tasks;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 启动器内建的本机服务。接口契约与 design/serve.py 完全一致，
    /// 所以 design/launcher.html 一行不改也能跑在真后端上。
    /// 新增：/api/status、/api/launch。
    /// </summary>
    internal sealed class Server
    {
        /// <summary>启动器版本：从程序集元数据读，别再手写一遍（csproj 的 &lt;Version&gt; 是真源）。</summary>
        internal static readonly string AppVersion =
            (typeof(Server).Assembly.GetName().Version ?? new Version(0, 0, 0)).ToString(3);

        private readonly LaunchOptions _opt;
        private HttpListener _listener;
        private CancellationTokenSource _cts;
        private int _port;
        private string _prefix;

        public Server(LaunchOptions opt) { _opt = opt; }

        public string Url => "http://127.0.0.1:" + _port + "/";
        public string EntryUrl => Url + Paths.LauncherRelPath + "?app";

        // 别让本机请求走系统代理：127.0.0.1:8770 插件没起时，
        // 走代理会一路等到超时（实测 /api/status 要 1.3 秒），关掉代理就是立刻 ECONNREFUSED。
        private static readonly HttpClient Http = new HttpClient(new HttpClientHandler
        {
            UseProxy = false,
            Proxy = null,
            AllowAutoRedirect = false
        })
        { Timeout = TimeSpan.FromMilliseconds(700) };

        private bool _dmWired;

        /// <summary>事件只挂一次。以前挂在 StartDanmaku 里，而保存房间/扫码登录/清理登录都会再调一次，
        /// 于是同一条弹幕被追加 N 次，列表里成对出现（看着像 B 站重复发）。</summary>
        private void WireDanmaku()
        {
            if (_dmWired) return;
            _dmWired = true;
            _bili.OnState += st => Log.Write("dm state: " + st);
            _bili.OnMessage += (user, text) =>
            {
                lock (_chatLog)
                {
                    _chatLog.Add(user + "\t" + text + "\t" + "bili" + "\t" + Ms());
                    while (_chatLog.Count > 20) _chatLog.RemoveAt(0);
                }
                Log.Write("dm: " + user + ": " + text);
                SongRequestFromChat(text, user, "bili");
            };
            _tw.OnState += st => Log.Write("tw state: " + st);
            _tw.OnMessage += (user, text) =>
            {
                lock (_chatLog)
                {
                    _chatLog.Add(user + "\t" + text + "\t" + "twitch" + "\t" + Ms());
                    while (_chatLog.Count > 20) _chatLog.RemoveAt(0);
                }
                Log.Write("tw: " + user + ": " + text);
                SongRequestFromChat(text, user, "twitch");
            };
        }

        private void StartDanmaku()
        {
            WireDanmaku();
            // 重连前先关旧连接：否则旧 socket 还在收，新 socket 也收，同一条会进来两遍
            try { _bili.Stop(); } catch { }
            try { _tw.Stop(); } catch { }
            try
            {
                var ini = Paths.PluginIni;
                if (!File.Exists(ini)) { Log.Write("dm: no ini, skip"); return; }
                var vals = IniFile.AllValues(ini);
                string Get(string k) => vals.TryGetValue(k, out var v) ? v : "";
                var plat = Get("danmaku.platform");
                // platform 只决定"要不要连 B 站"，不能因为它不含 bili 就把 Twitch 一起掐掉
                bool biliWanted = plat.Length == 0 || plat.IndexOf("bili", StringComparison.OrdinalIgnoreCase) >= 0;
                _dmOffReason = "";
                if (Get("feature.danmaku") == "0") { _dmOffReason = "feature.danmaku=0（弹幕总闸关闭）"; Log.Write("dm: feature.danmaku=0 (总闸关闭)"); return; }
                if (Get("danmaku.enabled") == "0") { _dmOffReason = "danmaku.enabled=0（收弹幕关着）"; Log.Write("dm: disabled"); return; }
                if (!biliWanted) Log.Write("dm: bili skipped (platform=" + plat + ")");
                // 示例 ini 写明「两处都填时 [bili] 优先」，这里照着来
                var room = Get("bili.room_id");
                if (string.IsNullOrWhiteSpace(room)) room = Get("danmaku.room_id");
                uint rid = 0;
                uint.TryParse(room, out rid);
                if (biliWanted)
                {
                    if (rid == 0) { _bili.RoomId = 0; Log.Write("dm: room_id empty"); }
                    else _bili.RoomId = rid;
                }
                else _bili.RoomId = 0;
                if (biliWanted && rid > 0)
                {
                    var ck = Danmaku.BiliSender.LoadCookie();
                    if (!string.IsNullOrEmpty(ck))
                    {
                        _bili.Cookie = ck;
                        foreach (var part in ck.Split(';'))
                        {
                            var kv = part.Trim();
                            if (kv.StartsWith("DedeUserID=", StringComparison.Ordinal))
                            {
                                uint u2;
                                if (uint.TryParse(kv.Substring("DedeUserID=".Length), out u2)) _bili.Uid = u2;
                            }
                        }
                        Log.Write("dm: auth.txt found (uid " + _bili.Uid + ")");   // 不打 cookie 内容
                    }
                    else Log.Write("dm: no auth.txt — 匿名连接，昵称会打码");
                    _bili.Start();
                    Log.Write("dm: starting bili room " + rid);
                }

                // Twitch：同一个 chat 列表，plat=twitch
                var twCh = Get("twitch.channel");
                if (!string.IsNullOrWhiteSpace(twCh))
                {
                    _tw.Channel = twCh;
                    _tw.OAuth = Get("twitch.oauth");
                    _tw.Start();
                    Log.Write("dm: starting twitch #" + twCh);
                }
                else _tw.Channel = "";   // 清掉频道时别留着旧值骗状态
            }
            catch (Exception e) { Log.Write("dm start failed: " + e.Message); }
        }

        /// <summary>
        /// 点歌配置要在 EnsureLoaded 之前读：队列加载会按 Max 截断，
        /// 以前先加载（默认 12）再读 ini，把上限调到 20 的历史队列每次重启都被砍回 12。
        /// </summary>
        private void ApplySongReqConfig()
        {
            try
            {
                var ini = System.IO.Path.Combine(Paths.PluginConfigDir, "chunithm_streamkit.ini");
                if (!File.Exists(ini)) return;
                var vals = IniFile.AllValues(ini);
                string Get(string k) => vals.TryGetValue(k, out var v) ? v : "";
                _req.Max = Math.Max(1, Math.Min(30, ParseIntOr(Get("songrequest.max"), 12)));
                // 默认值和插件侧 main.cpp 保持一致（2），否则 ini 缺这个键时启动器显示「不限」、插件却在限流
            _req.MaxPerUser = Math.Max(0, ParseIntOr(Get("songrequest.max_per_user"), 2));
            _req.CooldownSecs = Math.Max(0, ParseIntOr(Get("songrequest.cooldown_secs"), 0));
                _req.CooldownSecs = Math.Max(0, ParseIntOr(Get("songrequest.cooldown_secs"), 20));
                // 行级开关 + [feature] 总闸，两个都得开
                _req.Enabled = Get("songrequest.enabled") != "0" && Get("feature.songrequest") != "0";
            }
            catch (Exception e) { Log.Write("songreq cfg: " + e.Message); }
        }

        /// <summary>server.host = 0.0.0.0 / :: 才打开手机入口；127.0.0.1 时连监听都不开。
        /// 开关切换、启动时都走这里，所以不用重启启动器。</summary>
        private void ApplyMobileHost()
        {
            var host = "";
            try
            {
                var ini = System.IO.Path.Combine(Paths.PluginConfigDir, "chunithm_streamkit.ini");
                if (File.Exists(ini))
                {
                    var vals = IniFile.AllValues(ini);
                    vals.TryGetValue("server.host", out host);
                }
            }
            catch { }
            host = (host ?? "").Trim();
            bool lan = host == "0.0.0.0" || host == "::";
            var mh = MobileHost.Current;
            if (mh == null) return;
            mh.Start(lan);
            Log.T("mobile: server.host=" + (host.Length == 0 ? "(空)" : host) + " lan=" + lan + " running=" + mh.Running);
        }

        public void Start()
        {
            // 这里不再自动搬数据：用户没点「搬到启动器」之前，启动器不往游戏目录写任何东西。
            // （迁移由 POST /api/data/migrate 显式触发，见 DataMigrateEndpoint。）

            ApplySongReqConfig();    // 先读 ini（含 Max），再加载队列
            _req.EnsureLoaded();     // 曲库/别名先加载，点歌不依赖游戏是否开着
            _req.FetchOnlineAliases();   // 落雪别名后台拉一次（和插件同一个接口）
            StartDanmaku();
            _port = PickPort(_opt.Port);
            _prefix = "http://127.0.0.1:" + _port + "/";
            _listener = new HttpListener();
            _listener.Prefixes.Add(_prefix);
            _listener.Start();
            _cts = new CancellationTokenSource();
            Task.Run(() => Loop(_cts.Token));
            Log.Write("http listening " + _prefix);

            // 手机页的局域网入口：游戏没开也能扫码（/pair -> /web/mobile.html，其余代理给本进程）
            // 是否真的开，按 ini 的 server.host 决定（127.0.0.1 = 只给本机，不监听手机端口）
            MobileHost.Current = new MobileHost(_port);
            ApplyMobileHost();
        }

        public void Stop()
        {
            try { _cts?.Cancel(); } catch { }
            try { _listener?.Stop(); _listener?.Close(); } catch { }
        }

        private static int PickPort(int preferred)
        {
            for (int p = preferred; p < preferred + 40; p++)
            {
                try
                {
                    var l = new TcpListener(IPAddress.Loopback, p);
                    l.Start();
                    l.Stop();
                    return p;
                }
                catch { }
            }
            var probe = new TcpListener(IPAddress.Loopback, 0);
            probe.Start();
            int free = ((IPEndPoint)probe.LocalEndpoint).Port;
            probe.Stop();
            return free;
        }

        private async Task Loop(CancellationToken ct)
        {
            while (!ct.IsCancellationRequested)
            {
                HttpListenerContext ctx;
                try { ctx = await _listener.GetContextAsync(); }
                catch { break; }

                _ = Task.Run(() =>
                {
                    try { Dispatch(ctx); }
                    catch (Exception e)
                    {
                        Log.Write("request failed: " + ctx.Request.RawUrl + " :: " + e.Message);
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                    }
                });
            }
        }

        // ---------------- 路由 ----------------

        private void Dispatch(HttpListenerContext ctx)
        {
            var req = ctx.Request;
            var path = req.Url.AbsolutePath;
            var method = req.HttpMethod.ToUpperInvariant();

            if (path.StartsWith("/api/", StringComparison.Ordinal))
            {
                Route(ctx, path.Substring("/api/".Length).TrimEnd('/'), method);
                return;
            }

            // ---------------- 演示点歌队列（游戏没开时也能真交互） ----------------
            if (path.Equals("/state", StringComparison.OrdinalIgnoreCase)) { DemoState(ctx); return; }
            if (path.Equals("/events", StringComparison.OrdinalIgnoreCase)) { Events(ctx); return; }
            if (path.Equals("/queue/remove", StringComparison.OrdinalIgnoreCase)) { DemoQueueRemove(ctx, req); return; }
            if (path.Equals("/queue/add", StringComparison.OrdinalIgnoreCase)) { DemoQueueAdd(ctx, req); return; }
            if (path.Equals("/chat/simulate", StringComparison.OrdinalIgnoreCase)) { DemoChatSimulate(ctx, req); return; }
            if (path.Equals("/chat/send", StringComparison.OrdinalIgnoreCase)) { DanmakuSend(ctx, req); return; }
            if (path.Equals("/queue/move", StringComparison.OrdinalIgnoreCase)) { DemoQueueMove(ctx, req); return; }
            // 候选面板：点卡片就选中（叠层里点的是这两个地址）
            if (path.Equals("/pending/choose", StringComparison.OrdinalIgnoreCase)) { PendingChoose(ctx, req); return; }
            if (path.Equals("/pending/move", StringComparison.OrdinalIgnoreCase)) { PendingMove(ctx, req); return; }
            if (path.Equals("/songreq/limit", StringComparison.OrdinalIgnoreCase)) { SongLimit(ctx, req); return; }
            if (path.Equals("/songrequest/toggle", StringComparison.OrdinalIgnoreCase)) { DemoQueueToggle(ctx); return; }
            // 叠层右上角那个「点歌板」开关走的是 enable/disable 两个接口
            if (path.Equals("/songrequest/enable", StringComparison.OrdinalIgnoreCase)) { DemoQueueEnabled(ctx, true); return; }
            if (path.Equals("/songrequest/disable", StringComparison.OrdinalIgnoreCase)) { DemoQueueEnabled(ctx, false); return; }

            // 预览用的是 /web/（静态根），而开关写的是游戏目录那份；这里直通过去
            if (path.Equals("/web/ui-flags.json", StringComparison.OrdinalIgnoreCase))
            {
                try
                {
                    var json = File.Exists(UiFlagsPath)
                        ? File.ReadAllText(UiFlagsPath)
                        : "{\"songinfo\":true,\"jacket\":true,\"best\":true,\"diffbar\":true,\"rank\":true,\"badge\":true,\"scorecard\":true,\"judgecard\":true,\"queue\":true," +
                          "\"judgecount\":true,\"scorevalue\":true,\"comboline\":true,\"flow\":true,\"perf\":false,\"perfauto\":false}";
                    var bytes = new UTF8Encoding(false).GetBytes(json);
                    var res0 = ctx.Response;
                    res0.StatusCode = 200;
                    res0.ContentType = "application/json; charset=utf-8";
                    res0.Headers["Cache-Control"] = "no-store";
                    res0.ContentLength64 = bytes.Length;
                    res0.OutputStream.Write(bytes, 0, bytes.Length);
                    res0.OutputStream.Close();
                }
                catch { TryText(ctx, 500, "read ui-flags failed"); }
                return;
            }

            // 叠层静态页：把 <data>\web 当根发出去，OBS 可以直接指启动器
            //   http://127.0.0.1:<port>/web/index.html?only=queue
            // 这样"不开游戏也能上墙"——插件缺席时页面还在，数据也从本进程出。
            if (path.StartsWith("/web/", StringComparison.OrdinalIgnoreCase))
            {
                ServeWebFile(ctx, path.Substring("/web/".Length));
                return;
            }

            // 曲绘：优先本地缓存，其次向插件要（8770），拿到就落盘
            if (path.StartsWith("/jacket/", StringComparison.OrdinalIgnoreCase))
            {
                ServeJacket(ctx, path.Substring("/jacket/".Length));
                return;
            }

            if (path.StartsWith("/ui-shell/", StringComparison.Ordinal))
            {
                ServeFile(ctx, Paths.ShellDir, path.Substring("/ui-shell/".Length));
                return;
            }

            if (path == "/" || path.Length == 0)
            {
                Redirect(ctx, "/" + Paths.LauncherRelPath);
                return;
            }

            // 兜底：其余路径按"仓库根"当静态目录找。必须挡住绝对路径和越界，
            // 否则 /C:/Windows/win.ini 这种会被 Combine 直接解析到仓库外。
            var rel = (path ?? "").TrimStart('/');
            // 只放行预览要用的两个目录；其余（源码、配置、日志）一律 404。
            // 允许的静态根：ui / ui-shell / design / web。
            // launcher.html 本身走 ui/（打包后）或 design/（开发目录），两个都得放行。
            var seg = rel.Split('/')[0].ToLowerInvariant();
            if (seg != "web" && seg != "design" && seg != "ui" && seg != "ui-shell")
            {
                TryText(ctx, 404, "not found");
                return;
            }
            var rootFull = System.IO.Path.GetFullPath(Paths.Root);
            string full = null;
            try { full = System.IO.Path.GetFullPath(System.IO.Path.Combine(rootFull, rel)); }
            catch { }
            if (string.IsNullOrEmpty(full) || !full.StartsWith(rootFull, StringComparison.OrdinalIgnoreCase)
                || !File.Exists(full))
            {
                TryText(ctx, 404, "not found");
                return;
            }
            ServeFile(ctx, Paths.Root, rel);
        }

        // ---------------- 演示点歌队列 ----------------
        // 游戏/插件没开时，点歌卡预览里的「删除 / 拖动排序 / 折叠」也要真的生效：
        // 这里维护一份内存队列，形状和插件的 /state 一致；预览页读它、点它。
        private static readonly object DemoLock = new object();

        // 直播弹幕（第一步：先把 B 站的接进来，以后 /state 的 chat 就从这里来）
        /// <summary>点歌：曲库 + 别名 + 插件同款匹配/队列规则</summary>
        /// <summary>弹幕为什么没连（空串 = 没被配置挡住）。界面要显示这个，别让人对着"连接中"干等。</summary>
        private string _dmOffReason = "";
        private readonly SongReq _req = new SongReq();
        private readonly Danmaku.BiliChat _bili = new Danmaku.BiliChat();
        private readonly Danmaku.TwitchChat _tw = new Danmaku.TwitchChat();
        private readonly List<string> _chatLog = new List<string>();

        /// <summary>点歌相关的反馈写进聊天列表（sys = 不带平台角标的系统行）</summary>
        private void NoteSystem(string text)
        {
            lock (_chatLog)
            {
                _chatLog.Add("系统	" + text + "	" + "sys" + "	" + Ms());
                while (_chatLog.Count > 20) _chatLog.RemoveAt(0);
            }
            Log.Write("songreq: " + text);
        }

        /// <summary>弹幕里所有人可见的「点歌」指令（规则照搬插件 main.cpp）</summary>
        private void SongRequestFromChat(string text, string user, string plat)
        {
            if (string.IsNullOrEmpty(text)) return;
            try { HandleDanmaku(text.Trim(), user ?? "", plat ?? "bili"); }
            catch (Exception e) { Log.Write("songreq failed: " + e.Message); }
        }

        private void SongRequestFromChat(string text, string user)
        {
            SongRequestFromChat(text, user, "bili");
        }

        /// <summary>
        /// 匿名连接拿不到真实 uid，只能用昵称做代理。
        /// 但匿名时 B 站把昵称打成 <c>时***</c> —— 全房间的人都是同一个名字，
        /// 用它对 hash 会让「每人最多 2 首」变成「全房间一共 2 首」，第二个人点歌直接被拒。
        /// 所以昵称里带打码星号（或为空）时返回 0，表示"不计入个人限流"。
        /// </summary>
        private static uint DanmakuUid(string user)
        {
            if (string.IsNullOrEmpty(user)) return 0;
            if (user.IndexOf('*') >= 0 || user.IndexOf('＊') >= 0) return 0;   // 打码昵称 → 不限流
            uint h = 2166136261;
            foreach (var c in user) { h ^= c; h *= 16777619; }
            return h == 0 ? 1 : h;
        }

        private void HandleDanmaku(string t, string user, string plat)
        {
            uint uid = DanmakuUid(user);
            bool owner = IsQueueOwner(user, uid, plat);

            // 房主开关点歌
            string[] kOff = { "关闭点歌", "关点歌", "点歌关闭", "停止点歌" };
            string[] kOn = { "开启点歌", "开点歌", "点歌开启", "恢复点歌" };
            if (Array.IndexOf(kOff, t) >= 0 || Array.IndexOf(kOn, t) >= 0)
            {
                if (!owner) { Log.Write("songreq: denied switch by " + user); return; }
                _req.Enabled = Array.IndexOf(kOn, t) >= 0;
                Log.Write("songreq: owner switched to " + _req.Enabled);
                return;
            }
            if (!_req.Enabled) return;

            // 待选择：点歌人回复 1-6
            if (t.Length == 1 && t[0] >= '1' && t[0] <= '9')
            {
                if (_req.TakeSelection(uid, t[0] - '0')) return;
            }

            // 观众取消自己的点歌
            string[] kCancel = { "取消点歌", "撤销点歌", "取消歌曲" };
            if (Array.IndexOf(kCancel, t) >= 0)
            {
                _req.RemoveByUid(uid);
                return;
            }

            // 房主清空 / 删歌
            string[] kClear = { "清空点歌", "清空歌曲", "清空队列" };
            if (Array.IndexOf(kClear, t) >= 0)
            {
                if (owner) _req.Clear();
                else Log.Write("songreq: denied clear by " + user);
                return;
            }
            string[] kDel = { "删除歌曲", "删除点歌", "删歌曲", "删歌" };
            foreach (var d in kDel)
            {
                if (!t.StartsWith(d, StringComparison.Ordinal)) continue;
                if (!owner) { Log.Write("songreq: denied delete by " + user); return; }
                var arg = t.Substring(d.Length).Trim();
                int idx;
                if (int.TryParse(arg, out idx))
                {
                    var snap = _req.Snapshot();
                    if (idx >= 1 && idx <= snap.Count) _req.RemoveById(snap[idx - 1].Id);
                }
                else
                {
                    var hits = _req.FindCandidates(arg, 1);
                    if (hits.Count > 0)
                        foreach (var it in _req.Snapshot())
                            if (it.SongId == hits[0].Song.Id) { _req.RemoveById(it.Id); break; }
                }
                return;
            }

            // 点歌 / !点歌 / 随机点歌
            string[] kRand = { "随机点歌", "!随机点歌", "/随机点歌", "！随机点歌" };
            foreach (var p in kRand)
            {
                if (!t.StartsWith(p, StringComparison.Ordinal)) continue;
                var cond = t.Substring(p.Length).Trim();
                _req.RandomRequest(user, uid, cond, plat);
                if (!string.IsNullOrEmpty(_req.NoticeText)) NoteSystem(_req.NoticeText);
                return;
            }

            string[] kPrefix = { "点歌", "!点歌", "/点歌", "！点歌" };
            foreach (var p in kPrefix)
            {
                if (!t.StartsWith(p, StringComparison.Ordinal)) continue;
                var q = t.Substring(p.Length).Trim();
                if (q.StartsWith("随机", StringComparison.Ordinal))
                {
                    _req.RandomRequest(user, uid, q.Substring(2).Trim(), plat);   // 「点歌 随机 紫」
                    if (!string.IsNullOrEmpty(_req.NoticeText)) NoteSystem(_req.NoticeText);
                    return;
                }
                if (q.Length > 0)
                {
                    _req.Add(user, uid, q, plat);
                    // 启动器没有叠层那条 notice 提示，就把结果写进弹幕栏，别让人对着没反应发呆
                    if (!string.IsNullOrEmpty(_req.NoticeText)) NoteSystem(_req.NoticeText);
                }
                return;
            }
        }

        /// <summary>房主：B站 uid 或 Twitch 频道名（对应 ini 的 owner_uid / twitch.owner）</summary>
        private bool IsQueueOwner(string user, uint uid, string plat)
        {
            try
            {
                var ini = System.IO.Path.Combine(Paths.PluginConfigDir, "chunithm_streamkit.ini");
                if (!File.Exists(ini)) return false;
                var vals = IniFile.AllValues(ini);
                string twOwner, biliOwner;
                vals.TryGetValue("twitch.owner", out twOwner);
                vals.TryGetValue("songrequest.owner_uid", out biliOwner);
                // B 站房主：ini 里是 uid，这里拿得到的是 uid，直接比；以前只比 twitch，B 站房主永远没权限
                if (!string.IsNullOrEmpty(biliOwner) && uid != 0 &&
                    string.Equals(biliOwner.Trim(), uid.ToString(System.Globalization.CultureInfo.InvariantCulture), StringComparison.Ordinal))
                    return true;
                if (!string.IsNullOrEmpty(twOwner) &&
                    string.Equals(twOwner.Trim(), (user ?? "").Trim(), StringComparison.OrdinalIgnoreCase))
                    return true;
                return false;
            }
            catch { return false; }
        }

        /// <summary>「点歌 曲名 [难度]」→ 单匹配就入队，多匹配就出候选（和插件流程一致）</summary>
        private void SimulateSongRequest(string text, string user)
        {
            var m = System.Text.RegularExpressions.Regex.Match(text.Trim(),
                @"^(?:点歌|點歌|request)\s+(.+)$", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (!m.Success) return;
            var rest = m.Groups[1].Value.Trim();
            if (rest.Length == 0) return;

            // 走 SongReq 的真实匹配 / 难度解析 / 候选面板 / 队列规则。
            // 以前这里另有一套曲库匹配 + DemoItems + DemoPendingJson，两边长期不同步：
            // 模拟点歌入的是没人读的队列，候选也进不了叠层。
            // uid=0 在 Add 里天然跳过冷却与每人上限，正好适合本地/演示。
            var st = _req.Add(string.IsNullOrEmpty(user) ? "本地" : user, 0, rest, "local");
            if (!string.IsNullOrEmpty(_req.NoticeText)) NoteSystem(_req.NoticeText);
            Log.T("simulate song: " + rest + " -> " + st);
        }
        // ---------------- 曲绘：本地 DDS -> PNG（插件没开也能显示） ----------------
        private static Dictionary<int, string> _jacketIndex;
        private static readonly object JacketLock = new object();

        private static Dictionary<int, string> JacketIndex()
        {
            lock (JacketLock)
            {
                if (_jacketIndex != null) return _jacketIndex;
                // 清掉 v1 的旧解码结果（红蓝互换那批），避免继续被读到
                try
                {
                    var legacy = System.IO.Path.Combine(Paths.PluginDataDir, "cache", "jacket");
                    if (Directory.Exists(legacy))
                    {
                        int n = 0;
                        foreach (var f in Directory.GetFiles(legacy, "*.png")) { try { File.Delete(f); n++; } catch { } }
                        if (n > 0) Log.T("jacket cache: removed legacy v1 files=" + n);
                    }
                }
                catch { }
                var map = new Dictionary<int, string>();
                try
                {
                    var bin = Paths.GameBin;
                    var roots = new List<string>();
                    var opt = System.IO.Path.Combine(bin, "option");
                    if (Directory.Exists(opt))
                        foreach (var d in Directory.GetDirectories(opt)) roots.Add(d);
                    var gameRoot = System.IO.Path.GetDirectoryName(bin);
                    if (gameRoot != null) roots.Add(System.IO.Path.Combine(gameRoot, "data", "A000"));
                    foreach (var root in roots)
                    {
                        var music = System.IO.Path.Combine(root, "music");
                        if (!Directory.Exists(music)) continue;
                        string[] files;
                        try { files = Directory.GetFiles(music, "CHU_UI_Jacket_*.dds", SearchOption.AllDirectories); }
                        catch { continue; }
                        foreach (var f in files)
                        {
                            var name = System.IO.Path.GetFileNameWithoutExtension(f);   // CHU_UI_Jacket_3056
                            var digits = name.Substring(name.LastIndexOf('_') + 1);
                            int id;
                            if (int.TryParse(digits, out id) && !map.ContainsKey(id)) map[id] = f;
                        }
                    }
                    Log.T("jacket index: " + map.Count);
                }
                catch (Exception ex) { Log.T("jacket index failed: " + ex.Message); }
                _jacketIndex = map;
                return map;
            }
        }

        /// <summary>DXT1(DDS) -> PNG。封面都是 300x300 DXT1，够用。</summary>
        private static byte[] DdsToPng(byte[] dds, int w, int h, int dataOffset, bool dxt1)
        {
            var rgba = new byte[w * h * 4];
            int bw = (w + 3) / 4, bh = (h + 3) / 4;
            int p = dataOffset;
            for (int by = 0; by < bh; by++)
            {
                for (int bx = 0; bx < bw; bx++)
                {
                    if (p + 8 > dds.Length) break;
                    ushort c0 = (ushort)(dds[p] | (dds[p + 1] << 8));
                    ushort c1 = (ushort)(dds[p + 2] | (dds[p + 3] << 8));
                    uint bits = (uint)(dds[p + 4] | (dds[p + 5] << 8) | (dds[p + 6] << 16) | (dds[p + 7] << 24));
                    p += 8;
                    byte[] col = new byte[16];
                    Rgb565(c0, col, 0);
                    Rgb565(c1, col, 4);
                    if (dxt1 && c0 <= c1)
                    {
                        for (int i = 0; i < 4; i++) { col[8 + i] = (byte)((col[i] + col[4 + i]) / 2); }
                        col[15] = 0; col[11] = 0; col[7] = 0; col[3] = 0;
                    }
                    else
                    {
                        for (int i = 0; i < 4; i++)
                        {
                            col[8 + i] = (byte)((2 * col[i] + col[4 + i]) / 3);
                            col[12 + i] = (byte)((col[i] + 2 * col[4 + i]) / 3);
                        }
                    }
                    for (int py = 0; py < 4; py++)
                    {
                        for (int px = 0; px < 4; px++)
                        {
                            int idx = (int)((bits >> (2 * (py * 4 + px))) & 3);
                            int x = bx * 4 + px, y = by * 4 + py;
                            if (x >= w || y >= h) continue;
                            int o = (y * w + x) * 4;
                            // Format32bppArgb 在内存里是 B,G,R,A —— 直接按 RGB 写会红蓝互换（看起来像反色）
                            rgba[o] = col[idx * 4 + 2];
                            rgba[o + 1] = col[idx * 4 + 1];
                            rgba[o + 2] = col[idx * 4];
                            rgba[o + 3] = 255;
                        }
                    }
                }
            }
            using (var bmp = new System.Drawing.Bitmap(w, h, System.Drawing.Imaging.PixelFormat.Format32bppArgb))
            {
                var rect = new System.Drawing.Rectangle(0, 0, w, h);
                var data = bmp.LockBits(rect, System.Drawing.Imaging.ImageLockMode.WriteOnly,
                                        System.Drawing.Imaging.PixelFormat.Format32bppArgb);
                try { System.Runtime.InteropServices.Marshal.Copy(rgba, 0, data.Scan0, rgba.Length); }
                finally { bmp.UnlockBits(data); }
                using (var ms = new MemoryStream())
                {
                    bmp.Save(ms, System.Drawing.Imaging.ImageFormat.Png);
                    return ms.ToArray();
                }
            }
        }

        private static void Rgb565(ushort c, byte[] dst, int o)
        {
            int r = ((c >> 11) & 0x1F) * 255 / 31;
            int g = ((c >> 5) & 0x3F) * 255 / 63;
            int b = (c & 0x1F) * 255 / 31;
            dst[o] = (byte)r; dst[o + 1] = (byte)g; dst[o + 2] = (byte)b; dst[o + 3] = 255;
        }

        private static byte[] JacketPng(int id)
        {
            string ddsPath;
            if (!JacketIndex().TryGetValue(id, out ddsPath) || !File.Exists(ddsPath)) return null;
            try
            {
                var raw = File.ReadAllBytes(ddsPath);
                if (raw.Length < 128 || raw[0] != 'D' || raw[1] != 'D' || raw[2] != 'S') return null;
                int h = BitConverter.ToInt32(raw, 12), w = BitConverter.ToInt32(raw, 16);
                bool dxt1 = raw[84] == 'D' && raw[85] == 'X' && raw[86] == 'T' && raw[87] == '1';
                if (w <= 0 || h <= 0 || w > 1024 || h > 1024) return null;
                return DdsToPng(raw, w, h, 128, dxt1);
            }
            catch (Exception ex) { Log.T("jacket decode failed " + id + ": " + ex.Message); return null; }
        }
        private void ServeJacket(HttpListenerContext ctx, string name)
        {
            name = name.Replace("..", "").Replace("/", "").Replace(@"\", "");
            int id;
            var digits = System.IO.Path.GetFileNameWithoutExtension(name);
            if (!int.TryParse(digits, out id)) { TryText(ctx, 404, "bad jacket id"); return; }

            // v2：旧的解码结果（红蓝互换）不能再用，换目录隔离
            var cached = System.IO.Path.Combine(Paths.PluginDataDir, "cache", "jacket", "v2", name);
            try
            {
                if (File.Exists(cached)) { ServeBytes(ctx, File.ReadAllBytes(cached)); return; }
                var png = JacketPng(id);                     // 本机 DDS 解码（游戏没开也行）
                // 插件掉线时别再撞 3 秒：预览一次要点好几张曲绘，全占满同源连接会把整页饿死
                if (png == null && !PluginDown()) png = FetchPng("http://127.0.0.1:8770/jacket/" + name);  // 再问插件
                if (png != null)
                {
                    try { Directory.CreateDirectory(System.IO.Path.GetDirectoryName(cached)); File.WriteAllBytes(cached, png); } catch { }
                    ServeBytes(ctx, png);
                    return;
                }
            }
            catch (Exception ex) { Log.T("jacket failed " + name + ": " + ex.Message); }
            TryText(ctx, 404, "no jacket");
        }

        private static byte[] FetchPng(string url)
        {
            try
            {
                using (var http = new HttpClient { Timeout = TimeSpan.FromSeconds(3) })
                {
                    var data = http.GetByteArrayAsync(url).GetAwaiter().GetResult();
                    return (data != null && data.Length > 0) ? data : null;
                }
            }
            catch { return null; }
        }

        private static void ServeBytes(HttpListenerContext ctx, byte[] bytes)
        {
            var res = ctx.Response;
            res.StatusCode = 200;
            res.ContentType = "image/png";
            res.Headers["Cache-Control"] = "no-store, max-age=0";   // 解错的图别被 WebView2 缓存
            res.ContentLength64 = bytes.Length;
            res.OutputStream.Write(bytes, 0, bytes.Length);
            res.OutputStream.Close();
        }

        // 空对象 / 缺字段会让叠层渲染成 "Music #undefined"，所以给一份全字段的兜底
        private const string DefaultGameJson =
            "{\"in_game\":false,\"music_id\":0,\"difficulty\":-1,\"score\":0,\"best_score\":0,\"max_score\":0," +
            "\"combo\":0,\"max_combo\":0,\"justice_crit\":0,\"justice\":0,\"attack\":0,\"miss\":0," +
            "\"fast\":0,\"late\":0,\"note_total\":0}";
        private const string DefaultSongJson =
            "{\"known\":false,\"title\":\"\",\"artist\":\"\",\"bpm\":0,\"difficulty_name\":\"\"," +
            "\"consts\":[0,0,0,0,0,0],\"we_tag\":\"\"}";
        private const string DefaultFlowJson = "{\"ok\":false,\"index\":-1}";

        private static string _asiGame = "", _asiSong = "", _asiFlow = "", _asiHint = "";
        private static long _asiAt;
        private static readonly object AsiLock = new object();

        // 插件掉线退避（毫秒时间戳）。8770 没监听时连接是纯超时，任何同步探测都是一次 700ms 的墙，
        // 调用方（/state、/events、/jacket）都不该在插件离线时反复撞它。
        private static long _asiDownUntil;
        private static int _asiDownBackoff = 500;
        private static volatile bool _asiKnownDown;    // 最近一次探测有没有连上（插件离线标记）
        private static bool PluginDown() => _asiKnownDown;
        private static void _asiBackoffReset()
        {
            _asiKnownDown = false;
            _asiDownBackoff = 500;
            Interlocked.Exchange(ref _asiDownUntil, 0);
        }

        /// <summary>
        /// 游戏数据只有插件（ASI，8770）有。叠层由启动器提供时必须把 game/song/flow 一起带上，
        /// 否则永远停在待机牌（这里以前写死 in_game:false + 全 0）。
        ///
        /// 缓存 TTL 曾经是 800ms（"避免每个叠层轮询都打一趟"），但 /events 的 SSE 是 150ms 推一次，
        /// 这个 800ms 缓存把分数/连击压成了 1.25Hz —— 观感就是"固定刷新"。现在压到 120ms：
        /// 本机 127.0.0.1 的一次 /state 是微秒级，8 次/秒完全无压力，比分屏更值得。 
        /// </summary>
        private static bool RefreshAsi()
        {
            long now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (now - Interlocked.Read(ref _asiAt) < 120) return _asiGame.Length > 0;

            // 不能在这里排队等锁：8770 没监听时不是 ECONNREFUSED 而是纯超时，一次探测要等满 700ms。
            // 叠层 150ms 一轮询，串行排队后 /state 实测拖到 7~9 秒，WebView2 对同一个源只有 6 条连接，
            // 全被 /state 占死以后预览里的 logo.json / jacket / best.json 直接饿死
            // —— 表现就是「字体退回系统字体 + 色带错位 + 占位曲绘」。
            // 所以：抢不到锁的这一帧直接用现有缓存，绝不排队。
            if (!Monitor.TryEnter(AsiLock)) return _asiGame.Length > 0;
            try
            {
                now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                if (now - _asiAt < 120) return _asiGame.Length > 0;
                _asiAt = now;
                // 掉线退避：500ms 起、翻倍、封顶 3 秒。插件一上线最多 3 秒内回到 120ms / 7Hz。
                if (now < Interlocked.Read(ref _asiDownUntil)) return _asiGame.Length > 0;

                var st = FetchJson("http://127.0.0.1:8770/state");
                if (st == null)
                {
                    _asiGame = _asiSong = _asiFlow = _asiHint = "";
                    _asiKnownDown = true;                        // 曲绘/其它探测看到它就别再撞墙
                    Interlocked.Exchange(ref _asiDownUntil, now + _asiDownBackoff);
                    _asiDownBackoff = Math.Min(3000, _asiDownBackoff * 2);
                    return false;
                }
                _asiBackoffReset();
                _asiGame = st["game"] != null ? st["game"].ToJsonString() : "";
                _asiSong = st["song"] != null ? st["song"].ToJsonString() : "";
                _asiFlow = st["flow"] != null ? st["flow"].ToJsonString() : "";
                // 插件把提示放在 plugin.hint（也有版本放顶层），两处都认
                var hintNode = st["hint"] ?? (st["plugin"] != null ? st["plugin"]["hint"] : null);
                _asiHint = hintNode != null ? hintNode.ToString() : "";
                return true;
            }
            finally { Monitor.Exit(AsiLock); }
        }

        // 跟着游戏里正在打的那首走：开打 → 给队列里同曲同难度那条打 Playing；
        // 打完（切歌 / 回选曲 / 插件掉线）→ 把它从队列删掉。
        private int _playSongId;
        private int _playDiff = -1;
        private readonly object _playLock = new object();

        private void TrackPlayedSong()
        {
            int songId = 0, diff = -1;
            try
            {
                if (_asiGame.Length > 0)
                {
                    var gj = JsonNode.Parse(_asiGame) as JsonObject;
                    if (gj != null)
                    {
                        var ig = gj["in_game"];
                        if (ig != null && ig.GetValue<bool>())
                        {
                            var mid = gj["music_id"];
                            var dd = gj["difficulty"];
                            if (mid != null) songId = mid.GetValue<int>();
                            if (dd != null) diff = dd.GetValue<int>();
                        }
                    }
                }
            }
            catch { songId = 0; diff = -1; }

            lock (_playLock)
            {
                if (songId == _playSongId && diff == _playDiff) return;
                if (_playSongId > 0) _req.RemovePlayed(_playSongId, _playDiff);   // 上一首结束
                _playSongId = songId;
                _playDiff = diff;
                _req.MarkPlaying(songId, diff);
            }
        }

        /// <summary>/state 与 /events 共用的 JSON 构造。</summary>
        private string BuildStateJson()
        {
            bool asi = RefreshAsi();
            TrackPlayedSong();
            var gameJson = asi && _asiGame.Length > 0 ? _asiGame : DefaultGameJson;
            var songJson = asi && _asiSong.Length > 0 ? _asiSong : DefaultSongJson;
            var flowJson = asi && _asiFlow.Length > 0 ? _asiFlow : DefaultFlowJson;
            lock (DemoLock)
            {
                var sb = new StringBuilder();
                // asi 连通时 demo=false：前端会走 flow/in_game 判断，不再当成离线演示
                sb.Append("{\"ok\":true,\"demo\":").Append(asi ? "false" : "true").Append(',');
                sb.Append("\"game\":").Append(gameJson).Append(',');
                sb.Append("\"song\":").Append(songJson).Append(',');
                sb.Append("\"flow\":").Append(flowJson).Append(',');
                // 叠层的 #pluginHint 读这个字段（插件未生效时的提示条）
                sb.Append("\"hint\":\"").Append(JsonEscape(asi ? _asiHint : "")).Append("\",");
                sb.Append("\"request\":{"); _req.AppendJson(sb); sb.Append("},");
                // chat 直接用启动器自己收到的 B 站弹幕（不再回放演示数据）
                var chatLines = new List<string>();
                lock (_chatLog) { chatLines.AddRange(_chatLog); }
                sb.Append("\"chat\":{\"items\":[");
                for (int ci = 0; ci < chatLines.Count; ci++)
                {
                    var line = chatLines[ci];
                    var parts = line.Split('\t');
                    var u = parts.Length > 0 ? parts[0] : "";
                    var txt = parts.Length > 1 ? parts[1] : "";
                    var plat = parts.Length > 2 ? parts[2] : "bili";
                    var ts = parts.Length > 3 ? parts[3] : "0";
                    if (ci > 0) sb.Append(',');
                    // t 用时间戳：插件那边就是这个语义，而且位置一变（队列滚动）序号全变，
                    // 聊天页拿 t 当去重键，会整屏重建、动画乱闪
                    long tMs = 0;
                    long.TryParse(ts, out tMs);
                    var tStr = tMs > 0 ? ts : (ci + 1).ToString(System.Globalization.CultureInfo.InvariantCulture);
                    sb.Append("{\"t\":").Append(tStr)
                      .Append(",\"ts\":").Append(ts)
                      .Append(",\"plat\":\"").Append(JsonEscape(plat)).Append('"')
                      .Append(",\"user\":\"").Append(JsonEscape(u)).Append('"')
                      .Append(",\"text\":\"").Append(JsonEscape(txt)).Append("\"}");
                }
                sb.Append("]},");
                // 前端用 ts 算「流程胶囊」停留秒数（插件那边也有这个字段）
                sb.Append("\"ts\":").Append(DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()).Append(',');
                sb.Append("\"pending\":"); _req.AppendPending(sb); sb.Append("}");
                return sb.ToString();
            }
        }

        private void DemoState(HttpListenerContext ctx)
        {
            TryRawJson(ctx, BuildStateJson());
        }

        /// <summary>
        /// SSE：叠层页面用 EventSource('/events') 拿推送，插件时代就有这个口子，
        /// 启动器这边一直没实现 —— 页面每 2 秒重连一次 404，纯噪音。
        /// 这里按 700ms 推一帧，连接断开（写失败）就退出，客户端会自己重连。
        /// </summary>
        private void Events(HttpListenerContext ctx)
        {
            var res = ctx.Response;
            res.StatusCode = 200;
            res.ContentType = "text/event-stream; charset=utf-8";
            res.Headers["Cache-Control"] = "no-cache";
            res.SendChunked = true;
            var enc = new UTF8Encoding(false);
            try
            {
                while (true)
                {
                    var payload = enc.GetBytes("data: " + BuildStateJson() + "\n\n");
                    res.OutputStream.Write(payload, 0, payload.Length);
                    res.OutputStream.Flush();
                    Thread.Sleep(150);   // 选歌界面换歌要跟手：700ms 会明显滞后
                }
            }
            catch { }
            finally { try { res.OutputStream.Close(); } catch { } }
        }

        /// <summary>清理登录：type=bili 删启动器 auth.txt；type=twitch 清 ini 里的 oauth；all 两边都清</summary>
        private void DmLogout(HttpListenerContext ctx)
        {
            var type = (ctx.Request.QueryString["type"] ?? "all").ToLowerInvariant();
            var done = new JsonObject { ["ok"] = true, ["bili"] = false, ["twitch"] = false };
            try
            {
                if (type == "bili" || type == "all")
                {
                    if (File.Exists(Paths.AuthFile)) { File.Delete(Paths.AuthFile); done["bili"] = true; }
                    Log.Write("logout: bili cookie removed");
                }
                if (type == "twitch" || type == "all")
                {
                    var ini = Paths.PluginIni;
                    if (File.Exists(ini))
                    {
                        var ch = new Dictionary<string, string>(StringComparer.Ordinal) { ["twitch.oauth"] = "" };
                        List<string> added;
                        IniFile.Save(ini, ch, out added);
                        done["twitch"] = true;
                    }
                    Log.Write("logout: twitch oauth cleared");
                }
            }
            catch (Exception e) { Log.Write("logout failed: " + e.Message); }
            try { _bili.Stop(); } catch { }
            _bili.ResetSession();
            Task.Delay(200).Wait();
            StartDanmaku();
            TryJson(ctx, 200, done);
        }

        /// <summary>登录成功后重新读凭据连接（不用重开启动器）</summary>
        private void DmReload(HttpListenerContext ctx)
        {
            try { _bili.Stop(); } catch { }
            _bili.ResetSession();      // token 跟 Cookie 绑，登录态变了就得重拿
            Task.Delay(300).Wait();
            StartDanmaku();
            TryJson(ctx, 200, new JsonObject { ["ok"] = true });
        }

        private void DmLoginGenerate(HttpListenerContext ctx)
        {
            var r = Danmaku.BiliLogin.GenerateAsync(CancellationToken.None).GetAwaiter().GetResult();
            TryJson(ctx, r.ok ? 200 : 502, new JsonObject
            {
                ["ok"] = r.ok,
                ["url"] = r.url,
                ["key"] = r.key,
                ["error"] = r.err
            });
        }

        private void DmLoginPoll(HttpListenerContext ctx)
        {
            var key = ctx.Request.QueryString["key"] ?? "";
            if (string.IsNullOrEmpty(key)) { TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "missing key" }); return; }
            var r = Danmaku.BiliLogin.PollAsync(key, CancellationToken.None).GetAwaiter().GetResult();
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["code"] = r.code,
                ["msg"] = r.msg,
                ["logged_in"] = r.loggedIn
            });
        }

        /// <summary>自己发出去的弹幕补一条到本地列表：台上的接口不会把自己的回传回来</summary>
        private static string Ms()
        {
            return DateTimeOffset.UtcNow.ToUnixTimeMilliseconds().ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        private void EchoChat(string user, string text, string plat)
        {
            lock (_chatLog)
            {
                _chatLog.Add(user + "\t" + text + "\t" + plat + "\t" + Ms());
                while (_chatLog.Count > 20) _chatLog.RemoveAt(0);
            }
        }

        /// <summary>弹幕两个平台的真实状态（启动器自己的，不问插件）</summary>
        private void DmStatus(HttpListenerContext ctx)
        {
            var cookie = Danmaku.BiliSender.LoadCookie();
            // 测试模式（--fresh）：哪怕磁盘上真有凭据，也当没登录 —— 否则「新用户」是假的
            if (Paths.Fresh) cookie = "";
            string uid = "";
            foreach (var part in cookie.Split(';'))
            {
                var kv = part.Trim();
                if (kv.StartsWith("DedeUserID=", StringComparison.Ordinal)) uid = kv.Substring("DedeUserID=".Length);
            }
            var roomSet = IniGet("danmaku.room_id");
            var twChSet = IniGet("twitch.channel");
            var oauthLen = IniGet("twitch.oauth").Length;   // 只回长度，绝不回内容
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["enabled"] = IniGet("feature.danmaku") != "0" && IniGet("danmaku.enabled") != "0",
                ["off_reason"] = _dmOffReason,
                ["bili"] = new JsonObject
                {
                    ["logged_in"] = cookie.Length > 0,
                    ["uid"] = uid,
                    ["room"] = _bili.RoomId,
                    ["room_set"] = roomSet,
                    ["online"] = _bili.Online,
                    ["state"] = _bili.LastState,
                    // 发弹幕走 HTTP 接口，跟 WS 连没连上没有关系，只要有登录 cookie 就能发
                    ["can_send"] = cookie.Length > 0
                },
                ["songreq"] = new JsonObject
                {
                    ["enabled"] = _req.Enabled,
                    ["max"] = _req.Max,
                    ["max_per_user"] = _req.MaxPerUser,
                    ["cooldown_secs"] = _req.CooldownSecs
                },
                ["twitch"] = new JsonObject
                {
                    ["channel"] = _tw.JoinedChannel,
                    ["channel_set"] = twChSet,
                    ["joined"] = _tw.Ready,
                    ["authed"] = _tw.Authed,
                    ["oauth_set"] = oauthLen > 0,
                    ["oauth_len"] = oauthLen,
                    ["can_send"] = oauthLen > 0 && _tw.Authed
                }
            });
        }

        // ---- 直播间 / 频道 / 令牌：统一写 ini，留空 = 清除，写完立刻按新配置重连 ----
        private static string IniPath
        {
            get { return Paths.PluginIni; }
        }

        private static string IniGet(string key)
        {
            try
            {
                if (!File.Exists(IniPath)) return "";
                var all = IniFile.AllValues(IniPath);
                string v;
                return all.TryGetValue(key, out v) ? (v ?? "").Trim() : "";
            }
            catch { return ""; }
        }

        private static bool IniSet(Dictionary<string, string> changes)
        {
            try
            {
                if (!File.Exists(IniPath)) return false;
                List<string> added;
                IniFile.Save(IniPath, changes, out added);
                return true;
            }
            catch (Exception e) { Log.Write("ini save failed: " + e.Message); return false; }
        }

        /// <summary>保存卡上的三项：room / channel / token。空字符串 = 清掉。日志只记字段名，不记值。</summary>
        private void DmSave(HttpListenerContext ctx, HttpListenerRequest req)
        {
            ReadBody(ctx, body =>
            {
                var ch = new Dictionary<string, string>(StringComparer.Ordinal);
                var touched = new List<string>();

                if (body.ContainsKey("room"))
                {
                    var room = (body["room"] == null ? "" : body["room"].ToString()).Trim();
                    ulong probe;
                    if (room.Length > 0 && !ulong.TryParse(room, out probe))
                    {
                        TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "直播间号只能是数字" });
                        return;
                    }
                    ch["danmaku.room_id"] = room;
                    touched.Add("room");
                }
                if (body.ContainsKey("channel"))
                {
                    var c = (body["channel"] == null ? "" : body["channel"].ToString()).Trim().TrimStart('#', '@').ToLowerInvariant();
                    ch["twitch.channel"] = c;
                    ch["twitch.owner"] = c;                     // 房主默认就是频道本人
                    touched.Add("channel");
                }
                if (body.ContainsKey("token"))
                {
                    var t = (body["token"] == null ? "" : body["token"].ToString()).Trim();
                    if (t.Length > 0 && !t.StartsWith("oauth:", StringComparison.Ordinal)) t = "oauth:" + t;
                    ch["twitch.oauth"] = t;
                    touched.Add("token");
                }
                if (ch.Count == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "没有要保存的项" });
                    return;
                }

                var ok = IniSet(ch);
                Log.Write("dm save: " + string.Join(",", touched.ToArray()) + " ok=" + ok);
                try { _bili.Stop(); } catch { }
                try { _tw.Stop(); } catch { }
                Task.Delay(250).Wait();
                StartDanmaku();
                Task.Delay(300).Wait();
                TryJson(ctx, 200, new JsonObject { ["ok"] = ok, ["error"] = ok ? "" : "ini 写不进去" });
            });
        }

        private void DemoQueueRemove(HttpListenerContext ctx, HttpListenerRequest req)
        {
            int id = ParseInt(req.QueryString["id"]);
            bool removed = _req.RemoveById(id);
            Log.T("demo queue: remove id=" + id + " ok=" + removed);
            TryRawJson(ctx, removed ? "{\"ok\":true}" : "{\"ok\":false}");
        }

        private void DemoQueueMove(HttpListenerContext ctx, HttpListenerRequest req)
        {
            int id = ParseInt(req.QueryString["id"]);
            int to = ParseInt(req.QueryString["to"]);
            bool moved = _req.Move(id, to);
            Log.T("demo queue: move id=" + id + " to=" + to + " ok=" + moved);
            TryRawJson(ctx, moved ? "{\"ok\":true}" : "{\"ok\":false}");
        }

        /// <summary>候选面板点选：index 从 0 开始（叠层传的是 dataset.idx）</summary>
        private void PendingChoose(HttpListenerContext ctx, HttpListenerRequest req)
        {
            int idx = ParseInt(req.QueryString["index"]);
            bool okChoose = _req.TakeSelection(0, idx + 1);   // 内部按 1..N 计
            Log.Write("pending choose: index=" + idx + " ok=" + okChoose);
            if (!string.IsNullOrEmpty(_req.NoticeText) && okChoose) NoteSystem(_req.NoticeText);
            TryRawJson(ctx, okChoose ? "{\"ok\":true}" : "{\"ok\":false}");
        }

        /// <summary>候选面板拖动排序（只是给人看得舒服，不影响最终选择）</summary>
        private void PendingMove(HttpListenerContext ctx, HttpListenerRequest req)
        {
            int from = ParseInt(req.QueryString["from"]);
            int to = ParseInt(req.QueryString["to"]);
            bool moved = _req.MovePending(from, to);
            TryRawJson(ctx, moved ? "{\"ok\":true}" : "{\"ok\":false}");
        }

        /// <summary>每人点歌上限：0 = 不限。改完立刻写回 ini 并生效</summary>
        private void SongLimit(HttpListenerContext ctx, HttpListenerRequest req)
        {
            ReadBody(ctx, body =>
            {
                int n;
                if (!int.TryParse((body?["max_per_user"]?.ToString() ?? "0").Trim(), out n)) n = 0;
                if (n < 0) n = 0;
                if (n > 9) n = 9;
                var changes = new Dictionary<string, string>(StringComparer.Ordinal)
                {
                    ["songrequest.max_per_user"] = n.ToString()
                };
                int cool = -1;
                if (body?["cooldown_secs"] != null)
                {
                    if (!int.TryParse(body["cooldown_secs"].ToString().Trim(), out cool)) cool = 0;
                    if (cool < 0) cool = 0;
                    if (cool > 600) cool = 600;
                    changes["songrequest.cooldown_secs"] = cool.ToString();
                }
                var ok = IniSet(changes);
                _req.MaxPerUser = n;
                if (cool >= 0) _req.CooldownSecs = cool;
                Log.Write("songreq: max_per_user=" + n + (cool >= 0 ? " cooldown=" + cool : "") + " ini=" + ok);
                TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["max_per_user"] = n, ["cooldown_secs"] = cool >= 0 ? cool : _req.CooldownSecs });
            });
        }

        private void DemoQueueEnabled(HttpListenerContext ctx, bool on)
        {
            _req.Enabled = on;
            // 反向：叠层里点开关，把 ini 也改掉，启动器界面上的开关跟着走
            try
            {
                var ini = Paths.PluginIni;
                if (File.Exists(ini))
                {
                    var ch = new Dictionary<string, string>(StringComparer.Ordinal);
                    ch["songrequest.enabled"] = on ? "1" : "0";
                    List<string> added;
                    IniFile.Save(ini, ch, out added);
                }
            }
            catch { }
            Log.T("demo queue: enabled=" + on);
            TryRawJson(ctx, "{\"ok\":true}");
        }

        private void DemoQueueToggle(HttpListenerContext ctx)
        {
            // 走和 enable/disable 同一条路：翻转的同时写 ini，不然重启后自己又开回来了
            DemoQueueEnabled(ctx, !_req.Enabled);
        }

        private void DemoQueueAdd(HttpListenerContext ctx, HttpListenerRequest req)
        {
            ReadBody(ctx, body =>
            {
                // 文档写的是 GET /queue/add?title=&user=，这里两种都给
                var title = body?["title"]?.ToString() ?? req.QueryString["title"] ?? "";
                var user = body?["user"]?.ToString() ?? req.QueryString["user"] ?? "";
                int added = 0;
                if (!string.IsNullOrWhiteSpace(title))
                {
                    var st = _req.Add(string.IsNullOrEmpty(user) ? "本地" : user, 0, title, "local");
                    added = _req.Snapshot().Count;
                    Log.T("queue: add " + title + " -> " + st);
                }
                Log.T("demo queue: add ok=" + (added > 0) + " count=" + added);
                TryRawJson(ctx, added > 0 ? "{\"ok\":true,\"count\":" + added + "}" : "{\"ok\":false}");
            });
        }

        private void DemoChatSimulate(HttpListenerContext ctx, HttpListenerRequest req)
        {
            ReadBody(ctx, body =>
            {
                var text = body?["text"]?.ToString() ?? "";
                var user = body?["user"]?.ToString() ?? "";
                var plat = body?["plat"]?.ToString() ?? "bili";
                if (string.IsNullOrWhiteSpace(text)) { TryRawJson(ctx, "{\"ok\":false}"); return; }
                // 以前写进 DemoChats，但 /state 的 chat 是从 _chatLog 出的，
                // 于是"模拟发一条"在叠层里永远看不到 —— 直接写真正的聊天日志
                lock (_chatLog)
                {
                    _chatLog.Add((string.IsNullOrEmpty(user) ? "我" : user) + "\t" + text + "\t" + plat + "\t" + Ms());
                    while (_chatLog.Count > 20) _chatLog.RemoveAt(0);
                }
                var wantSong = true;
                try { if (body != null && body["song"] != null) wantSong = body["song"].GetValue<bool>(); }
                catch { wantSong = true; }
                if (wantSong) SimulateSongRequest(text, user);
                Log.T("demo chat: simulate " + plat + ": " + text);
                TryRawJson(ctx, "{\"ok\":true}");
            });
        }

        /// <summary>发弹幕：转给插件的 /chat/send（插件没开就报错，不会静默失败）</summary>
        private void DanmakuSend(HttpListenerContext ctx, HttpListenerRequest req)
        {
            var msg = req.QueryString["msg"] ?? "";
            var plat = (req.QueryString["plat"] ?? "bili").ToLowerInvariant();   // bili / twitch / all
            if (string.IsNullOrWhiteSpace(msg))
            {
                TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "没有内容" });
                return;
            }
            try
            {
                if (plat == "twitch" || plat == "all")
                {
                    var tw = _tw.SendAsync(msg).GetAwaiter().GetResult();
                    Log.Write("tw send: " + (tw.ok ? "ok" : tw.msg) + " | " + msg);
                    if (tw.ok)
                    {
                        var who = string.IsNullOrEmpty(_tw.JoinedChannel) ? "我" : _tw.JoinedChannel;
                        EchoChat(who, msg, "twitch");
                        SongRequestFromChat(msg, who);   // Twitch 不回传自己的发言，本地自己入队
                    }
                    if (!tw.ok && plat == "twitch")
                    {
                        TryJson(ctx, 502, new JsonObject { ["ok"] = false, ["error"] = tw.msg });
                        return;
                    }
                    if (tw.ok && plat == "twitch")
                    {
                        TryJson(ctx, 200, new JsonObject { ["ok"] = true });
                        return;
                    }
                }
                var res = Danmaku.BiliSender.SendAsync(_bili.RoomId, msg, CancellationToken.None)
                                          .GetAwaiter().GetResult();
                if (res.ok)
                {
                    Log.Write("dm send: ok " + msg);
                    // B 站会通过 WS 把自己发的弹幕回传回来（昵称是打码的），所以只有 WS 断着
                    // 的时候才需要本地补一条，否则同一句会出现两次。
                    if (!_bili.Online) { EchoChat("我", msg, "bili"); SongRequestFromChat(msg, "我"); }
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true });
                    return;
                }
                Log.Write("dm send failed: " + res.msg);
                if (res.msg.IndexOf("未登录", StringComparison.Ordinal) < 0)
                {
                    TryJson(ctx, 502, new JsonObject { ["ok"] = false, ["error"] = res.msg });
                    return;
                }
            }
            catch (Exception e) { Log.Write("dm send exception: " + e.Message); }
            try
            {
                using (var http = new System.Net.Http.HttpClient { Timeout = TimeSpan.FromSeconds(3) })
                {
                    var r = http.PostAsync("http://127.0.0.1:8770/chat/send?msg=" + Uri.EscapeDataString(msg),
                                            new System.Net.Http.StringContent("", System.Text.Encoding.UTF8, "application/json"))
                                .GetAwaiter().GetResult();
                    var text = r.Content.ReadAsStringAsync().GetAwaiter().GetResult();
                    TryRawJson(ctx, string.IsNullOrEmpty(text) ? "{\"ok\":true}" : text);
                }
            }
            catch (Exception e)
            {
                TryJson(ctx, 503, new JsonObject { ["ok"] = false, ["error"] = "插件没开：" + e.Message });
            }
        }

        private static int ParseInt(string s)
        {
            int v;
            return int.TryParse(s, out v) ? v : -1;
        }

        private static int ParseIntOr(string s, int fallback)
        {
            int v;
            return int.TryParse((s ?? "").Trim(), out v) ? v : fallback;
        }

        private static string JsonEscape(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return s.Replace("\\", "\\\\").Replace("\"", "\\\"");
        }

        private static void TryRawJson(HttpListenerContext ctx, string json)
        {
            var bytes = new UTF8Encoding(false).GetBytes(json);
            var res = ctx.Response;
            res.StatusCode = 200;
            res.ContentType = "application/json; charset=utf-8";
            res.Headers["Cache-Control"] = "no-store";
            res.ContentLength64 = bytes.Length;
            res.OutputStream.Write(bytes, 0, bytes.Length);
            res.OutputStream.Close();
        }

        /// <summary>
        /// 本地 API 的防伪令牌：页面加载时注入，前端每个变更请求都带。
        /// 没有它，本机任何进程、以及浏览器里任意网页的 fetch，都能直接打 /api/score/*。
        /// </summary>
        private static readonly string ApiToken = NewToken();

        private static string MaskId(string id)
        {
            if (string.IsNullOrEmpty(id)) return "";
            if (id.Length <= 4) return new string('*', id.Length);
            return id.Substring(0, 2) + new string('*', Math.Max(2, id.Length - 4)) + id.Substring(id.Length - 2);
        }

        private void Route(HttpListenerContext ctx, string route, string method)
        {
            // 会联网/写盘的接口必须带令牌：挡住本机其它程序和网页的跨站请求
            if (route.StartsWith("score/", StringComparison.Ordinal))
            {
                var tok = ctx.Request.Headers["X-CSK-Token"];
                if (!string.Equals(tok, ApiToken, StringComparison.Ordinal))
                {
                    TryJson(ctx, 403, new JsonObject { ["ok"] = false, ["error"] = "缺少或错误的 X-CSK-Token" });
                    return;
                }
            }
            switch (route)
            {
                case "status": Status(ctx); return;
                case "settings": Settings(ctx); return;
                case "songdb/sync": SongdbSync(ctx, method); return;
                case "songdb/search": SongdbSearch(ctx); return;
                case "songdb/meta": SongdbMeta(ctx); return;
                case "launch": Launch(ctx, method); return;
                case "session": Session(ctx); return;
                case "open": Open(ctx, method); return;
                case "display": Display(ctx, method); return;
                case "patch": Patch(ctx, method); return;
                case "segatools": Segatools(ctx, method); return;
                case "segatools/presets": SegatoolsPresets(ctx, method); return;
                case "segatools/locate": SegatoolsLocate(ctx, method); return;
                case "plugin/health": PluginHealth(ctx); return;
                case "plugin/doctor": PluginDoctor(ctx); return;
                case "plugin/install": PluginInstallEndpoint(ctx, method); return;
                case "plugin/uninstall": PluginUninstallEndpoint(ctx, method); return;
                case "state/migrate": StateMigrateEndpoint(ctx); return;
                case "gamebin": GameBinEndpoint(ctx); return;
                case "pick-folder": PickFolderEndpoint(ctx); return;
                case "card": CardEndpoint(ctx); return;
                case "pick-file": PickFileEndpoint(ctx); return;
                case "data/purge": DataPurgeEndpoint(ctx); return;
                case "cache/limit": CacheLimitEndpoint(ctx); return;
                case "data/reset": ResetFileEndpoint(ctx); return;
                case "best/import": BestImportEndpoint(ctx); return;
                case "best/merge-local": BestMergeLocal(ctx); return;
                case "card/save": CardSaveEndpoint(ctx); return;
                case "card/delete": CardDeleteEndpoint(ctx); return;
                case "card/switch": CardSwitchEndpoint(ctx); return;
                case "data/migrate": DataMigrateEndpoint(ctx); return;
                case "plugin/config": PluginConfig(ctx, method); return;
                case "plugin/profiles": PluginProfiles(ctx, method); return;
                case "best": BestScores(ctx); return;
                case "state": PluginState(ctx); return;
                case "chat/status": ChatStatus(ctx); return;
                case "ui/flags": UiFlags(ctx, method); return;
                case "dm/status": DmStatus(ctx); return;
                case "dm/save": DmSave(ctx, ctx.Request); return;
                case "songreq/limit": SongLimit(ctx, ctx.Request); return;
                case "dm/login/generate": DmLoginGenerate(ctx); return;
                case "dm/login/poll": DmLoginPoll(ctx); return;
                case "dm/reload": DmReload(ctx); return;
                case "dm/logout": DmLogout(ctx); return;
                case "display/boot": DisplayBoot(ctx, method); return;
                case "score/scan": ScoreScan(ctx, method); return;
                case "score/fetch": ScoreFetch(ctx, method); return;
                case "score/apply": ScoreApply(ctx, method); return;
                case "score/cleanup": ScoreCleanup(ctx, method); return;
                case "score/account": ScoreAccount(ctx); return;
                case "plays/recent": PlaysRecent(ctx); return;
                case "alias/sync": AliasSyncEndpoint(ctx, method); return;
            }
            TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "未知接口 /api/" + route });
        }

        // ---------------- 各自的分支 ----------------

        // ---- 在线别名（落雪 lxns）→ data\music_alias_cache.tsv ----
        // 插件自己在游戏里每 6 小时同步一次；这里是给「插件设置 → 别名表 → 更新」用的手动入口。
        private void AliasSyncEndpoint(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            Task.Run(() =>
            {
                try
                {
                    string json;
                    using (var hc = new System.Net.Http.HttpClient { Timeout = TimeSpan.FromSeconds(25) })
                    {
                        hc.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "chunithm-streamkit");
                        json = hc.GetStringAsync("https://maimai.lxns.net/api/v0/chunithm/alias/list")
                                 .GetAwaiter().GetResult();
                    }
                    var arr = System.Text.Json.Nodes.JsonNode.Parse(json)?["aliases"] as JsonArray;
                    if (arr == null) throw new Exception("接口返回格式不认识");

                    var dir = Paths.PluginDataDir;
                    Directory.CreateDirectory(dir);
                    var cache = System.IO.Path.Combine(dir, "music_alias_cache.tsv");
                    var seed = System.IO.Path.Combine(dir, "music_alias.tsv");

                    var lines = new List<string>();
                    var seen = new HashSet<string>(StringComparer.Ordinal);
                    string src = File.Exists(cache) ? cache : (File.Exists(seed) ? seed : null);
                    if (src != null)
                    {
                        foreach (var line in File.ReadAllLines(src))
                        {
                            lines.Add(line);
                            var t = line.Trim();
                            if (t.Length > 0 && !t.StartsWith("#")) seen.Add(t);
                        }
                    }
                    if (lines.Count == 0)
                    {
                        lines.Add("# 在线别名缓存（「插件设置 → 别名表 → 更新」写入）");
                        lines.Add("# 格式：song_id <TAB> 别名");
                    }

                    int added = 0, total = 0;
                    foreach (var node in arr)
                    {
                        var id = node?["song_id"]?.ToString();
                        var list = node?["aliases"] as JsonArray;
                        if (string.IsNullOrEmpty(id) || list == null) continue;
                        foreach (var a in list)
                        {
                            var alias = a?.ToString();
                            if (string.IsNullOrWhiteSpace(alias)) continue;
                            var row = id + "\t" + alias.Trim();
                            total++;
                            if (seen.Add(row)) { lines.Add(row); added++; }
                        }
                    }

                    File.WriteAllLines(cache, lines, new System.Text.UTF8Encoding(false));
                    Log.Write("alias sync: +" + added + " / " + total + " -> " + cache);
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["added"] = added,
                        ["total"] = total,
                        ["file"] = cache
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        // ---- 真实运行数据：游戏进程起止 + 内存 ----
        private static bool _wasRunning;
        private static DateTime _runStart;
        private static int _memPeak;
        private static long _lastStartMs, _lastEndMs, _lastReadyMs;

        private static long MTimeMs(string path)
        {
            try { return File.Exists(path) ? new DateTimeOffset(File.GetLastWriteTime(path)).ToUnixTimeMilliseconds() : 0; }
            catch { return 0; }
        }

        private static int MemMbOf(string procName)
        {
            try
            {
                int total = 0;
                foreach (var p in Process.GetProcessesByName(procName))
                {
                    try { total += (int)(p.WorkingSet64 / (1024 * 1024)); } catch { }
                    p.Dispose();
                }
                return total;
            }
            catch { return 0; }
        }

        private void TrackRun()
        {
            bool running = Paths.GameRunning;
            if (running && !_wasRunning)
            {
                _runStart = DateTime.Now;
                _memPeak = 0;
                _lastReadyMs = 0;
            }
            if (!running && _wasRunning)
            {
                _lastStartMs = new DateTimeOffset(_runStart).ToUnixTimeMilliseconds();
                _lastEndMs = DateTimeOffset.Now.ToUnixTimeMilliseconds();
                Paths.StateSet("last_run_start", _lastStartMs.ToString());
                Paths.StateSet("last_run_end", _lastEndMs.ToString());
                Paths.StateSet("last_ready_ms", _lastReadyMs.ToString());
                Log.T("run: ended, span=" + (_lastEndMs - _lastStartMs) / 1000 + "s");
                // 兜底还原分辨率：start.bat 尾部本来会 restore，但闪退/被中断时不执行，
                // 结果桌面停在游戏分辨率。这里看 display-state.json 还在不在，在就替它收尾。
                try
                {
                    var stFile = System.IO.Path.Combine(Paths.GameBin, "display-state.json");
                    if (File.Exists(stFile))
                    {
                        var ps1 = System.IO.Path.Combine(Paths.GameBin, "display_mode.ps1");
                        if (File.Exists(ps1))
                        {
                            var psi = new System.Diagnostics.ProcessStartInfo("powershell",
                                "-NoProfile -ExecutionPolicy Bypass -File \"" + ps1 + "\" -Action restore -State \"" + stFile + "\"")
                            {
                                UseShellExecute = false,
                                CreateNoWindow = true,
                                RedirectStandardOutput = true,
                                RedirectStandardError = true
                            };
                            using (var p = System.Diagnostics.Process.Start(psi))
                            {
                                if (p != null) p.WaitForExit(8000);
                            }
                        }
                        try { File.Delete(stFile); } catch { }
                        Log.T("display: restored after run");
                    }
                }
                catch (Exception e) { Log.Write("display restore failed: " + e.Message); }
            }
            if (running)
            {
                int mb = MemMbOf("chusanApp");
                if (mb > _memPeak) _memPeak = mb;
                // 到就绪：进程起来后第一次能读到 amdaemon 算就绪
                if (_lastReadyMs == 0 && Paths.AmdaemonRunning)
                {
                    _lastReadyMs = (long)(DateTime.Now - _runStart).TotalMilliseconds;
                    Log.T("run: ready in " + _lastReadyMs + "ms");
                }
            }
            _wasRunning = running;
        }

        private void Status(HttpListenerContext ctx)
        {
            lock (StatusJsonLock)
            {
                if (_statusJson != null && Environment.TickCount64 - _statusJsonAt < 500)
                {
                    TryJsonRaw(ctx, _statusJson);
                    return;
                }
            }
            TrackRun();
            // 进程扫描一次就够，别在对象里反复 GetProcessesByName
            bool running = Paths.GameRunning;
            long lastStart, lastEnd, lastReady;
            long.TryParse(Paths.StateGet("last_run_start"), out lastStart);
            long.TryParse(Paths.StateGet("last_run_end"), out lastEnd);
            long.TryParse(Paths.StateGet("last_ready_ms"), out lastReady);

            var obj = new JsonObject
            {
                ["ok"] = true,
                ["game_running"] = running,
                ["amdaemon_running"] = Paths.AmdaemonRunning,
                ["plugin_up"] = false,
                // 内存：当前 chusanApp 工作集（MB）+ 本次运行峰值
                ["queue_enabled"] = _req.Enabled,
                ["mem_mb"] = running ? MemMbOf("chusanApp") : 0,
                ["mem_peak_mb"] = _memPeak,
                // 运行区间：本次（进行中）或上次（已结束）
                ["run"] = new JsonObject
                {
                    ["running"] = running,
                    ["start"] = _wasRunning ? new DateTimeOffset(_runStart).ToUnixTimeMilliseconds() : lastStart,
                    ["end"] = running ? 0 : lastEnd,
                    ["ready_ms"] = _lastReadyMs > 0 ? _lastReadyMs : lastReady
                },
                // 目录还不存在（测试模式 / 老用户没设）就别回一条假路径，前端据此显示「未选择」
                ["game_bin"] = Paths.GameBinExists ? Paths.GameBin : "",
                ["exe"] = Paths.FindChusan(),
                ["launch_target"] = LaunchCommand().file,
                ["launch_note"] = LaunchCommand().note,
                ["port"] = _port,
                ["version"] = AppVersion,
                // 版本对账：启动器版本 + 发布包里的插件版本（运行中那份从 /health 拿，见下面）
                ["launcher_version"] = AppVersion,
                ["fresh"] = Paths.Fresh,
                // 旧品牌状态目录还在、新目录还没状态文件 → 界面上问一句要不要搬（不再自动搬）
                ["legacy_state"] = Paths.LegacyStateFound ? Paths.LegacyStateDir : null,
                ["game_bin_ok"] = Paths.GameBinExists,
                ["ini_mtime"] = MTimeMs(Paths.PluginIni),
                // 曲库 / 别名缓存的时间：卡上写「曲库上次更新」必须看这两个文件。
                // best.json 是成绩数据（可能是几个月前的），拿它当曲库时间会显示成一个旧的日期。
                ["music_db_mtime"] = MTimeMs(System.IO.Path.Combine(Paths.PluginDataDir, "music_db.tsv")),
                ["alias_mtime"] = MTimeMs(System.IO.Path.Combine(Paths.PluginDataDir, "music_alias_cache.tsv")),
                // 真正读的是数据目录下的 web\best.json（见 BestScores），以前取的是游戏目录那份，永远是 0
                ["best_mtime"] = MTimeMs(System.IO.Path.Combine(Paths.PluginDataDir, "web", "best.json"))
            };

            var health = ProbePlugin();
            if (health != null)
            {
                obj["plugin_up"] = true;
                // health 是 4 秒缓存里的同一个节点，直接塞进新对象会抛
                // "The node already has a parent."（/api/status 每 2 秒一次，第 2 次就炸）
                obj["health"] = CloneNode(health);
            }
            // 版本对账：插件活着才有 plugin_version；和发布包里的 VERSION 不一致时前端出红条
            var pv = health != null ? health["version"]?.ToString() : null;
            var pe = PluginExpectedVersion();
            obj["plugin_version"] = pv;
            obj["plugin_expected"] = pe;
            obj["version_mismatch"] = !string.IsNullOrEmpty(pv) && !string.IsNullOrEmpty(pe)
                && !string.Equals(pv.Trim(), pe.Trim(), StringComparison.OrdinalIgnoreCase);

            // 500ms 内重复问就直接回上次序列化的结果：面板 + 手机页可能同一秒都要一份
            var json = obj.ToJsonString(new JsonSerializerOptions
            {
                Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
            });
            lock (StatusJsonLock) { _statusJson = json; _statusJsonAt = Environment.TickCount64; }
            TryJsonRaw(ctx, json);
        }

        private static string _statusJson;
        private static long _statusJsonAt;
        private static readonly object StatusJsonLock = new object();

        /// <summary>
        /// 安装体检。新用户「装完没反应」时先看这个，不用翻日志。
        /// verdict: not_installed / not_loaded / hooks_missing / ok
        /// </summary>
        private void PluginDoctor(HttpListenerContext ctx)
        {
            var bin = Paths.GameBin;
            var cfgDir = Paths.PluginConfigDir;
            var dataDir = Paths.PluginDataDir;

            var obj = new JsonObject
            {
                ["ok"] = true,
                ["game_bin"] = Paths.GameBinExists ? bin : "",
                ["config_dir"] = cfgDir,
                // 没有游戏目录时别回一条拼出来的假路径（测试模式会显示成 (未选择游戏目录)chunithm_streamkit）
                // 曲库/别名：只认文件本身在不在。发布包只带 example，真正的 music_db.tsv 是游戏跑一次写出来的
                ["music_db"] = System.IO.File.Exists(System.IO.Path.Combine(dataDir, "music_db.tsv")),
                ["music_db_path"] = System.IO.Path.Combine(dataDir, "music_db.tsv"),
                ["music_alias"] = System.IO.File.Exists(System.IO.Path.Combine(dataDir, "music_alias.tsv")),
                ["data_dir"] = Paths.GameBinExists ? dataDir : "",
                ["data_in_game_dir"] = Paths.GameBinExists && dataDir.StartsWith(bin, StringComparison.OrdinalIgnoreCase),
            };

            // 1) 插件本体：必须在 bin\ 根，loader 只扫 bin\*.asi
            var asi = System.IO.Path.Combine(bin, "chunithm_streamkit.asi");
            bool asiOk = File.Exists(asi);
            obj["asi"] = asiOk;
            obj["asi_path"] = asi;
            // asi 是另一份启动器装的 → 界面弹「接管并定位到当前启动器」的确认
            obj["asi_foreign"] = AsiForeign();
            // 放进 chunithm_streamkit\ 子目录是典型误装，这里单独点出来
            obj["asi_stray"] = File.Exists(System.IO.Path.Combine(cfgDir, "chunithm_streamkit.asi"));

            // 2) ASI loader：插件不会自己加载自己，必须有外部 loader
            var hints = new List<string>();
            foreach (var f in new[] { "chusanhook.dll", "segatools.ini", "inject.exe", "chusanApp.exe" })
                if (File.Exists(System.IO.Path.Combine(bin, f))) hints.Add(f);
            var hintsArr = new JsonArray();
            foreach (var h in hints) hintsArr.Add(h);
            obj["loader_hints"] = hintsArr;
            bool loaderOk = hints.Contains("chusanhook.dll") || hints.Contains("segatools.ini");
            obj["loader"] = loaderOk;

            // 3) 插件是否真的活着：能在游戏进程里应答 /diag，说明 loader 已生效
            var diag = ProbeDiag();
            obj["plugin_up"] = diag != null;
            if (diag != null) obj["diag"] = CloneNode(diag);   // 同上：缓存节点不能二次挂载
            obj["verdict"] = VerdictOf(diag, asiOk);
            // 发布包在不在、能装什么，和 verdict 一起给，前端一张卡就能说清「点哪个按钮」
            obj["package_dir"] = PluginInstall.PackageDir;
            obj["package_ok"] = Directory.Exists(PluginInstall.PackageDir);
            obj["launcher_data"] = PluginInstall.LauncherDataDir;
            // 安装台账：装的是哪一份 asi、什么时候装的；对不上发布包就是有新版本
            var ledgerObj = PluginInstall.ReadLedger();
            obj["installed"] = CloneNode(ledgerObj);
            obj["update_available"] = PluginInstall.UpdateAvailable();
            obj["installed_source"] = ledgerObj != null ? "ledger" : (asiOk ? "hash" : null);
            TryJson(ctx, 200, obj);
        }

        /// <summary>
        /// 「装好了没」的唯一判定。doctor 和 settings 都调这里，别再各算各的
        /// （历史上 .tsv 出现过「计划说 skip / 卡片说就位 / 实际没文件」就是因为三处口径不同）。
        /// </summary>
        private static string VerdictOf(JsonObject diag, bool asiOk)
        {
            if (diag == null) return asiOk ? "not_loaded" : "not_installed";
            return diag["hooks_ok"] is JsonNode hn && hn.GetValue<bool>() ? "ok" : "hooks_missing";
        }

        /// <summary>
        /// 设置页的单一只读状态源（重构 S1）。
        /// 页面只渲染这一个对象；本接口不写任何文件、不改任何状态。
        /// 补丁明细要读整个 chusanApp.exe，不进这里 —— 补丁面板打开时自己取。
        /// </summary>
        private void Settings(HttpListenerContext ctx)
        {
            var bin = Paths.GameBinExists ? Paths.GameBin : "";
            var dataDir = string.IsNullOrEmpty(bin) ? "" : Paths.PluginDataDir;
            var webDir = string.IsNullOrEmpty(dataDir) ? "" : System.IO.Path.Combine(dataDir, "web");
            var bat = string.IsNullOrEmpty(bin) ? "" : System.IO.Path.Combine(bin, "start.bat");
            var segatools = Paths.FindSegatools();

            var asi = string.IsNullOrEmpty(bin) ? "" : System.IO.Path.Combine(bin, "chunithm_streamkit.asi");
            bool asiOk = !string.IsNullOrEmpty(asi) && File.Exists(asi);
            var hints = new List<string>();
            if (!string.IsNullOrEmpty(bin))
                foreach (var f in new[] { "chusanhook.dll", "segatools.ini", "inject.exe", "chusanApp.exe" })
                    if (File.Exists(System.IO.Path.Combine(bin, f))) hints.Add(f);
            bool loaderOk = hints.Contains("chusanhook.dll") || hints.Contains("segatools.ini");
            var hintsArr = new JsonArray();
            foreach (var h in hints) hintsArr.Add(h);

            var diag = ProbeDiag();

            // 数据目录里逐项：存在与否 / 大小 / 修改时间。三组（歌曲信息 / 个人成绩 / 直播与点歌）由 group 区分。
            var files = new JsonArray();
            var dirs = new JsonArray();
            if (!string.IsNullOrEmpty(dataDir))
            {
                AddFileRow(files, "music_db.tsv", dataDir, "music_db.tsv", "song");
                AddFileRow(files, "music_alias.tsv", dataDir, "music_alias.tsv", "song");
                AddFileRow(files, "music_alias_cache.tsv", dataDir, "music_alias_cache.tsv", "song");
                AddFileRow(files, "best.json", dataDir, System.IO.Path.Combine("web", "best.json"), "score");
                AddFileRow(files, "plays.json", dataDir, System.IO.Path.Combine("web", "plays.json"), "score");
                AddFileRow(files, "auth.txt", dataDir, "auth.txt", "live");
                AddFileRow(files, "songrequest.tsv", dataDir, "songrequest.tsv", "live");
                AddFileRow(files, "layout.json", dataDir, "layout.json", "live");
                AddFileRow(files, "ui-flags.json", dataDir, System.IO.Path.Combine("web", "ui-flags.json"), "live");
                // 光有"文件多大"没用："曲库有几首""成绩有几条"才是用户要的状态。只数条数，不解析内容。
                foreach (var row in files)
                {
                    var p = row["path"]?.ToString();
                    var nm = row["name"]?.ToString() ?? "";
                    if (string.IsNullOrEmpty(p) || !File.Exists(p)) continue;
                    if (nm.EndsWith(".tsv", StringComparison.OrdinalIgnoreCase)) row["entries"] = CountLines(p);
                    else if (nm.EndsWith(".json", StringComparison.OrdinalIgnoreCase)) row["entries"] = CountJsonEntries(p);
                }
                AddDirRow(dirs, "cache", System.IO.Path.Combine(dataDir, "cache"));
                Task.Run(() => EnsureCacheTrimmed());
                AddDirRow(dirs, "web", webDir);
                AddDirRow(dirs, "logs", System.IO.Path.Combine(dataDir, "logs"));
            }

            var seg = new JsonObject
            {
                ["path"] = segatools ?? "",
                ["exists"] = !string.IsNullOrEmpty(segatools)
            };
            int sections = 0;
            if (!string.IsNullOrEmpty(segatools))
            {
                try { sections = IniFile.Parse(segatools, out _).Count; } catch { }
            }
            seg["sections"] = sections;

            var boot = new JsonObject { ["path"] = bat, ["ok"] = !string.IsNullOrEmpty(bat) && File.Exists(bat) };
            var bootModes = new JsonArray();
            if (boot["ok"] != null && boot["ok"].GetValue<bool>())
            {
                try
                {
                    var text = IniFile.ReadAllText(bat);
                    int bw = BootValue(text, "W"), bh = BootValue(text, "H"), bhz = BootValue(text, "HZ");
                    boot["w"] = bw;
                    boot["h"] = bh;
                    boot["hz"] = bhz;
                    foreach (var m in DisplayModes.ModesFor(bw, bh)) bootModes.Add(m);
                }
                catch { }
            }
            boot["modes"] = bootModes;

            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["fresh"] = Paths.Fresh,
                ["version"] = AppVersion,
                ["capabilities"] = new JsonObject
                {
                    ["gameDir"] = Paths.GameBinExists,
                    ["segatools"] = !string.IsNullOrEmpty(segatools),
                    ["boot"] = !string.IsNullOrEmpty(bat) && File.Exists(bat),
                    // 明细不在这里（要读整个 exe），只声明"有没有可打的目标"
                    ["patch"] = Paths.FindChusan() != null
                },
                ["paths"] = new JsonObject
                {
                    ["game_bin"] = bin,
                    ["ini"] = Paths.PluginIni,
                    ["config_dir"] = Paths.PluginConfigDir,
                    ["data"] = dataDir,
                    ["web"] = webDir,
                    ["logs"] = string.IsNullOrEmpty(dataDir) ? "" : System.IO.Path.Combine(dataDir, "logs"),
                    // 数据还在游戏目录里时，界面要提示"安装会把它搬到启动器"
                    ["data_in_game_dir"] = Paths.GameBinExists &&
                        Paths.PluginDataDir.StartsWith(Paths.GameBin, StringComparison.OrdinalIgnoreCase)
                },
                ["plugin"] = new JsonObject
                {
                    ["asi"] = asiOk,
                    ["asi_path"] = asi,
                    ["asi_stray"] = File.Exists(System.IO.Path.Combine(Paths.PluginConfigDir, "chunithm_streamkit.asi")),
                    ["loader"] = loaderOk,
                    ["loader_hints"] = hintsArr,
                    ["plugin_up"] = diag != null,
                    // 装的是哪一份 asi：时间 + 哈希前 12 位，用来确认"点了安装到底装没装新的"
                    ["asi_installed"] = AsiInstalledInfo(),
                    // asi 在、但台账记的不是它（或台账里是另一份启动器）→ 界面提示「覆盖并定位到当前启动器」
                    ["asi_foreign"] = AsiForeign(),
                    ["version"] = diag?["version"]?.ToString() ?? null,   // 插件自报的版本（游戏在跑时才有）
                    // 插件自己报的钩子安装情况（/diag 的 hooks + hooks_ok），界面据此说"用的是 hook 还是推算"
                    ["hooks"] = CloneNode(diag?["hooks"]),
                    ["hooks_ok"] = CloneNode(diag?["hooks_ok"]),
                    ["verdict"] = VerdictOf(diag, asiOk),
                    ["package_ok"] = Directory.Exists(PluginInstall.PackageDir),
                    ["ledger"] = PluginInstall.ReadLedger(),
                    ["update_available"] = PluginInstall.UpdateAvailable()
                },
                ["files"] = files,
                ["dirs"] = dirs,
                // 完整度：游戏目录里有多少首 vs 本地曲库有多少首。只数不解析。
                ["songdb"] = SongdbBlock(),
                // 「显示 xx」那排开关的现状：总共几个、关掉了哪几个
                ["uiflags"] = UiFlagsSummary(dataDir),
                ["segatools"] = seg,
                ["display"] = new JsonObject
                {
                    ["current"] = DisplayModes.Current(),
                    ["boot"] = boot
                },
                ["legacy_state"] = Paths.LegacyStateFound ? Paths.LegacyStateDir : null
            });
        }

        /// <summary>把 &lt;data&gt;\web 当静态根发出去（只读，防目录穿越）。</summary>
        private void ServeWebFile(HttpListenerContext ctx, string rel)
        {
            try
            {
                rel = (rel ?? "").Replace('/', System.IO.Path.DirectorySeparatorChar);
                var root = System.IO.Path.GetFullPath(System.IO.Path.Combine(Paths.PluginDataDir, "web"));
                var full = System.IO.Path.GetFullPath(System.IO.Path.Combine(root, rel));
                if (!full.StartsWith(root, StringComparison.OrdinalIgnoreCase) || !File.Exists(full))
                {
                    TryText(ctx, 404, "not found");
                    return;
                }
                var bytes = File.ReadAllBytes(full);
                var ext = System.IO.Path.GetExtension(full).ToLowerInvariant();
                // 用同一张 Mime 表：以前这里是手写链，.webp 落到了 application/octet-stream，
                // WebView2 下缩略图会直接不画（Chrome 能嗅探，WebView2 不一定）。
                if (!Mime.TryGetValue(ext, out var ct)) ct = "application/octet-stream";
                ctx.Response.StatusCode = 200;
                ctx.Response.ContentType = ct;
                ctx.Response.Headers["Cache-Control"] = "no-store";
                ctx.Response.ContentLength64 = bytes.Length;
                ctx.Response.OutputStream.Write(bytes, 0, bytes.Length);
                ctx.Response.OutputStream.Close();
            }
            catch (Exception e) { TryText(ctx, 500, e.Message); }
        }

        /// <summary>叠层「显示 xx」开关的摘要：一共几个、关掉的是哪几个。只读 JSON，不写。</summary>
        private static JsonObject UiFlagsSummary(string dataDir)
        {
            var total = new JsonArray();
            var off = new JsonArray();
            try
            {
                if (string.IsNullOrEmpty(dataDir)) return new JsonObject { ["total"] = total, ["off"] = off };
                var path = System.IO.Path.Combine(dataDir, "web", "ui-flags.json");
                JsonObject obj = null;
                if (File.Exists(path)) obj = JsonNode.Parse(File.ReadAllText(path)) as JsonObject;
                foreach (var kv in new[]
                {
                    "songinfo", "jacket", "best", "diffbar", "rank", "badge",
                    "scorecard", "judgecard", "queue", "flow"
                })
                {
                    total.Add(kv);
                    bool on = true;
                    if (obj != null && obj[kv] != null)
                    {
                        try { on = obj[kv].GetValue<bool>(); } catch { }
                    }
                    if (!on) off.Add(kv);
                }
            }
            catch { }
            return new JsonObject { ["total"] = total, ["off"] = off };
        }

        /// <summary>JsonNode 不能同时挂在两棵树上，跨对象复用要重新解析一份。</summary>
        /// <summary>游戏目录里那份 asi 的时间与哈希前 12 位（没装过就是 null）。</summary>
        private static JsonObject AsiInstalledInfo()
        {
            try
            {
                var p = System.IO.Path.Combine(Paths.GameBin, "chunithm_streamkit.asi");
                if (!File.Exists(p)) return null;
                var fi = new FileInfo(p);
                return new JsonObject
                {
                    ["path"] = p,
                    ["bytes"] = fi.Length,
                    ["mtime"] = new DateTimeOffset(fi.LastWriteTimeUtc).ToUnixTimeMilliseconds(),
                    ["sha12"] = PluginInstall.Sha256Cached(p).Substring(0, 12)
                };
            }
            catch { return null; }
        }

        private static JsonNode CloneNode(JsonNode n)
        {
            if (n == null) return null;
            try { return JsonNode.Parse(n.ToJsonString()); } catch { return null; }
        }

        private static JsonObject SongdbBlock()
        {
            EnsureSongCheck();
            int xml = _songXmlFiles;
            int mine = _songTsvSongs;
            return new JsonObject
            {
                ["game_songs"] = xml,         // 游戏目录里有多少首歌（按 musicNNNN 目录去重，不解析）
                ["tsv_songs"] = mine,         // 本地 music_db.tsv 里的首数
                ["in_sync"] = (xml >= 0 && mine >= 0 && xml == mine),
                ["diff"] = (xml >= 0 && mine >= 0) ? xml - mine : 0,
                ["checked_ms"] = _songCheckAt == long.MinValue ? 0 : _songCheckAt
            };
        }

        /// <summary>数据目录里的单个文件：存在 / 大小 / 修改时间。不存在时 size 与 mtime 都是 0，别当成"空文件"。</summary>
        private static void AddFileRow(JsonArray into, string name, string root, string rel, string group)
        {
            var full = System.IO.Path.Combine(root, rel);
            bool exists = File.Exists(full);
            long bytes = 0, mtime = 0;
            if (exists)
            {
                try
                {
                    var fi = new FileInfo(full);
                    bytes = fi.Length;
                    mtime = new DateTimeOffset(fi.LastWriteTimeUtc).ToUnixTimeMilliseconds();
                }
                catch { }
            }
            into.Add(new JsonObject
            {
                ["name"] = name,
                ["path"] = full,
                ["group"] = group,
                ["exists"] = exists,
                ["bytes"] = bytes,
                ["mtime"] = mtime
            });
        }

        /// <summary>数非空行（tsv 一行的就是一首歌 / 一条别名）。读不动就回 -1，别报 0 冒充"空的"。</summary>
        private static int CountLines(string path)
        {
            try
            {
                int n = 0;
                foreach (var line in File.ReadLines(path))
                    if (!string.IsNullOrWhiteSpace(line)) n++;
                return n;
            }
            catch { return -1; }
        }

        /// <summary>数 JSON 顶层条目：对象数成员、数组数长度。best.json / plays.json 都是 "曲id_难度" 为键的对象。</summary>
        private static int CountJsonEntries(string path)
        {
            try
            {
                var node = JsonNode.Parse(File.ReadAllText(path));
                if (node is JsonObject jo) return jo.Count;
                if (node is JsonArray ja) return ja.Count;
                return -1;
            }
            catch { return -1; }
        }

        // 目录体积要遍历所有文件时才算得出来。启动器每 15 秒问一次设置，不能每次都去数
        // （封面缓存可能上万）。同一个目录 30 秒内复用上次结果。
        private static readonly Dictionary<string, (long at, long bytes, int count, bool capped)> DirCache =
            new Dictionary<string, (long, long, int, bool)>();
        private static readonly object DirGate = new object();

        /// <summary>目录：占用大小 + 文件数。扫到 4000 个就停（封面缓存可能上万），停下时 capped=true，别把数字当准数。</summary>
        private static void AddDirRow(JsonArray into, string name, string path)
        {
            bool exists = !string.IsNullOrEmpty(path) && Directory.Exists(path);
            long bytes = 0;
            int count = 0;
            bool capped = false;
            if (exists)
            {
                long now = Environment.TickCount64;
                bool cached = false;
                lock (DirGate)
                {
                    if (DirCache.TryGetValue(path, out var hit) && now - hit.at < 30000)
                    {
                        bytes = hit.bytes;
                        count = hit.count;
                        capped = hit.capped;
                        cached = true;
                    }
                }
                if (!cached)
                {
                    try
                    {
                        foreach (var f in Directory.EnumerateFiles(path, "*", SearchOption.AllDirectories))
                        {
                            if (count >= 4000) { capped = true; break; }
                            try { bytes += new FileInfo(f).Length; count++; } catch { }
                        }
                    }
                    catch { }
                    lock (DirGate) DirCache[path] = (now, bytes, count, capped);
                }
            }
            var rowObj = new JsonObject
            {
                ["name"] = name,
                ["path"] = path ?? "",
                ["exists"] = exists,
                ["bytes"] = bytes,
                ["count"] = count,
                ["capped"] = capped
            };
            if (name == "cache") rowObj["limit_mb"] = CacheLimitMb;
            into.Add(rowObj);
        }

        /// <summary>
        /// 弹系统「选择文件夹」对话框，回 { ok, path }。粘贴路径太麻烦，① 卡上的「浏览…」用它。
        /// 对话框必须在 UI 线程开，所以借主窗口的 Invoke 回到 WinForms 线程。
        /// </summary>
        // ---------------- 账号卡号（bin\\DEVICE\\aime.txt） ----------------
        // 这是游戏目录里的文件：切换卡号 = 改它，必须确认 + 留痕 + 游戏没在跑。

        private static string AimePath => System.IO.Path.Combine(Paths.GameBin, "DEVICE", "aime.txt");

        private static string CardsDir => System.IO.Path.Combine(Paths.PluginDataDir, "cards");

        private static string CardsIndexPath => System.IO.Path.Combine(CardsDir, "index.json");

        /// <summary>中间 12 位打码，只露前 4 后 4。界面上任何时候都不显示完整卡号。</summary>
        private static string MaskCard(string s)
        {
            s = (s ?? "").Trim();
            if (s.Length <= 8) return s;
            return s.Substring(0, 4) + " •••• •••• •••• " + s.Substring(s.Length - 4);
        }

        private static bool IsValidCard(string s)
        {
            s = (s ?? "").Trim();
            if (s.Length != 20) return false;
            foreach (var c in s)
                if (!((c >= '0' && c <= '9') || (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z')))
                    return false;
            return true;
        }

        private static string ReadCurrentCard()
        {
            try
            {
                if (!File.Exists(AimePath)) return "";
                return File.ReadAllText(AimePath).Trim();
            }
            catch { return ""; }
        }

        private static JsonArray ReadCardPresets()
        {
            var arr = new JsonArray();
            try
            {
                if (!File.Exists(CardsIndexPath)) return arr;
                if (JsonNode.Parse(File.ReadAllText(CardsIndexPath)) is JsonObject root &&
                    root["items"] is JsonArray items)
                {
                    foreach (var it in items)
                    {
                        if (!(it is JsonObject o)) continue;
                        arr.Add(new JsonObject
                        {
                            ["id"] = o["id"]?.ToString() ?? "",
                            ["name"] = o["name"]?.ToString() ?? "",
                            ["card"] = o["card"]?.ToString() ?? ""
                        });
                    }
                }
            }
            catch { }
            return arr;
        }

        private static void WriteCardPresets(JsonArray items)
        {
            Directory.CreateDirectory(CardsDir);
            File.WriteAllText(CardsIndexPath, new JsonObject { ["items"] = items }.ToJsonString());
        }

        /// <summary>卡号现状 + 预设清单。只读；完整卡号只留在服务端，出厂一律打码。</summary>
        private void CardEndpoint(HttpListenerContext ctx)
        {
            var cur = ReadCurrentCard();
            var list = new JsonArray();
            foreach (var node in ReadCardPresets())
            {
                if (!(node is JsonObject o)) continue;
                var card = o["card"]?.ToString() ?? "";
                list.Add(new JsonObject
                {
                    ["id"] = o["id"]?.ToString() ?? "",
                    ["name"] = o["name"]?.ToString() ?? "",
                    ["masked"] = MaskCard(card),
                    ["is_current"] = card.Length > 0 && card == cur,
                    ["valid"] = IsValidCard(card),
                    // 这张卡在本地有没有自己的成绩文件
                    ["has_scores"] = IsValidCard(card) &&
                        File.Exists(System.IO.Path.Combine(CardsDir, card, "best.json"))
                });
            }
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["path"] = AimePath,
                ["exists"] = File.Exists(AimePath),
                ["game_bin"] = Paths.GameBinExists ? Paths.GameBin : "",
                ["current_masked"] = cur.Length > 0 ? MaskCard(cur) : "",
                ["current_valid"] = IsValidCard(cur),
                ["game_running"] = Paths.GameRunning,
                ["presets"] = list,
                ["cards_dir"] = CardsDir
            });
        }

        /// <summary>保存/更新一条卡号预设。写启动器自己的 data\\cards\\index.json，不碰游戏目录。</summary>
        private void CardSaveEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var name = (body["name"]?.ToString() ?? "").Trim();
                var card = (body["card"]?.ToString() ?? "").Trim();
                var id = (body["id"]?.ToString() ?? "").Trim();
                if (!IsValidCard(card))
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "卡号必须是 20 位（数字/字母）" });
                    return;
                }
                if (name.Length == 0) name = card.Substring(card.Length - 4);
                var items = ReadCardPresets();
                bool updated = false;
                for (int i = 0; i < items.Count; i++)
                {
                    if (items[i] is JsonObject o && id.Length > 0 && (o["id"]?.ToString() ?? "") == id)
                    {
                        o["name"] = name;
                        o["card"] = card;
                        updated = true;
                        break;
                    }
                }
                if (!updated)
                {
                    items.Add(new JsonObject
                    {
                        ["id"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds().ToString(),
                        ["name"] = name,
                        ["card"] = card
                    });
                }
                try
                {
                    WriteCardPresets(items);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["updated"] = updated, ["masked"] = MaskCard(card) });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        private void CardDeleteEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var id = (body["id"]?.ToString() ?? "").Trim();
                var items = ReadCardPresets();
                var keep = new JsonArray();
                int removed = 0;
                foreach (var node in items)
                {
                    if (node is JsonObject o && id.Length > 0 && (o["id"]?.ToString() ?? "") == id)
                    {
                        removed++;
                        continue;
                    }
                    if (node is JsonObject k)
                        keep.Add(new JsonObject
                        {
                            ["id"] = k["id"]?.ToString() ?? "",
                            ["name"] = k["name"]?.ToString() ?? "",
                            ["card"] = k["card"]?.ToString() ?? ""
                        });
                }
                try
                {
                    WriteCardPresets(keep);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["removed"] = removed });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        /// <summary>
        /// 切换卡号 = 写游戏目录里的 bin\\DEVICE\\aime.txt。
        /// 规则：游戏没在跑；不确认不动盘；第一次改先留 .bak；改完记 GameDir 日志。
        /// </summary>
        private void CardSwitchEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var id = (body["id"]?.ToString() ?? "").Trim();
                var card = (body["card"]?.ToString() ?? "").Trim();

                if (card.Length == 0 && id.Length > 0)
                {
                    foreach (var node in ReadCardPresets())
                        if (node is JsonObject o && (o["id"]?.ToString() ?? "") == id)
                            card = o["card"]?.ToString() ?? "";
                }
                if (!IsValidCard(card))
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "卡号必须是 20 位（数字/字母）" });
                    return;
                }
                if (!Paths.GameBinExists)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "还没选游戏目录" });
                    return;
                }
                if (Paths.GameRunning)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["error"] = "游戏正在运行，先关掉游戏再换卡号",
                        ["game_running"] = true
                    });
                    return;
                }

                bool confirm = false;
                try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }
                var from = ReadCurrentCard();
                if (!confirm)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["path"] = AimePath,
                        ["from_masked"] = from.Length > 0 ? MaskCard(from) : "（没有）",
                        ["to_masked"] = MaskCard(card)
                    });
                    return;
                }

                try
                {
                    Directory.CreateDirectory(System.IO.Path.GetDirectoryName(AimePath));
                    string backup = null;
                    if (File.Exists(AimePath))
                    {
                        backup = BackupStore.Make(AimePath, ".bak-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
                    }
                    File.WriteAllText(AimePath, card);
                    GameDir.Note(AimePath, "card switch " + MaskCard(from) + " -> " + MaskCard(card));

                    // 成绩跟着卡号走：先把当前激活的成绩收进上一张卡的目录，
                    // 再把目标卡的成绩激活出来。全程只复制，不删任何东西。
                    var scoreMove = new JsonObject();
                    try
                    {
                        var web = System.IO.Path.Combine(Paths.PluginDataDir, "web");
                        foreach (var name in new[] { "best.json", "plays.json" })
                        {
                            var active = System.IO.Path.Combine(web, name);
                            if (!File.Exists(active)) continue;
                            if (from.Length == 20)
                            {
                                var oldDir = System.IO.Path.Combine(CardsDir, from);
                                Directory.CreateDirectory(oldDir);
                                File.Copy(active, System.IO.Path.Combine(oldDir, name), true);
                            }
                            var newSrc = System.IO.Path.Combine(CardsDir, card, name);
                            if (File.Exists(newSrc))
                            {
                                File.Copy(newSrc, active, true);
                                scoreMove[name] = "activated";
                            }
                            else
                            {
                                scoreMove[name] = "missing";
                            }
                        }
                    }
                    catch (Exception se) { scoreMove["error"] = se.Message; }

                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["masked"] = MaskCard(card),
                        ["backup"] = backup,
                        ["scores"] = scoreMove,
                        ["restart"] = "下次启动游戏生效"
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        /// <summary>
        /// 复位单个数据文件（点歌队列 / 叠层布局 / 显示开关）。
        /// 删之前先留 .bak-时间戳；游戏在跑时改了会被插件重新写回，界面会提示。
        /// </summary>
        private void ResetFileEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var target = (body["target"]?.ToString() ?? "").Trim().ToLowerInvariant();
                string path;
                switch (target)
                {
                    case "songrequest":
                        path = System.IO.Path.Combine(Paths.PluginDataDir, "songrequest.tsv");
                        break;
                    case "layout":
                        path = System.IO.Path.Combine(Paths.PluginDataDir, "layout.json");
                        break;
                    case "uiflags":
                        path = System.IO.Path.Combine(Paths.PluginDataDir, "web", "ui-flags.json");
                        break;
                    default:
                        TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "只认识 songrequest / layout / uiflags" });
                        return;
                }
                if (!File.Exists(path))
                {
                    TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "本来就没有这个文件", ["path"] = path });
                    return;
                }

                long bytes = 0;
                try { bytes = new FileInfo(path).Length; } catch { }

                bool confirm = false;
                try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }
                if (!confirm)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["target"] = target,
                        ["path"] = path,
                        ["bytes"] = bytes,
                        ["game_running"] = Paths.GameRunning
                    });
                    return;
                }

                try
                {
                    var backup = path + ".bak-" + DateTime.Now.ToString("yyyyMMdd-HHmmss");
                    File.Copy(path, backup, true);
                    File.Delete(path);
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["target"] = target,
                        ["backup"] = backup,
                        ["path"] = path
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        /// <summary>弹系统「选择文件」对话框（导入成绩用）。</summary>
        private void PickFileEndpoint(HttpListenerContext ctx)
        {
            string picked = null;
            try
            {
                var form = System.Windows.Forms.Application.OpenForms.Count > 0
                    ? System.Windows.Forms.Application.OpenForms[0] : null;
                if (form == null)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "窗口还没建好，稍后再试" });
                    return;
                }
                form.Invoke((Action)(() =>
                {
                    using (var dlg = new System.Windows.Forms.OpenFileDialog())
                    {
                        dlg.Title = "选成绩文件（best.json）";
                        dlg.Filter = "成绩文件 (*.json)|*.json|所有文件 (*.*)|*.*";
                        dlg.CheckFileExists = true;
                        if (dlg.ShowDialog(form) == System.Windows.Forms.DialogResult.OK)
                            picked = dlg.FileName;
                    }
                }));
            }
            catch (Exception e)
            {
                TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                return;
            }
            if (string.IsNullOrEmpty(picked))
            {
                TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["canceled"] = true });
                return;
            }
            TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["path"] = picked });
        }

        /// <summary>
        /// 导入成绩。文件是整份的，没有"挑几首"这回事：
        /// 不带 path 就弹选择框；带 path 没 confirm 只回计划；confirm 才备份并覆盖。
        /// 落地两处：当前激活的 web\\best.json（插件读它）+ data\\cards\\&lt;当前卡号&gt;\\best.json。
        /// </summary>
        /// <summary>
        /// 把本机记录（plays*.json：曲_难度 → [最高分, 次数]）合并进 best.json。
        /// 只抬高已有条目的分数（不动 level/notes/rank），没收录的条目跳过。
        /// 叠层本身自动取 best.json / plays.json / harvest.json 的最大值，
        /// 这里是为了「推分表」这类只读 best.json 的地方也能看到本机新高。
        /// </summary>
        private void BestMergeLocal(HttpListenerContext ctx)
        {
            var web = System.IO.Path.Combine(Paths.PluginDataDir, "web");
            var bestPath = System.IO.Path.Combine(web, "best.json");
            var playsPath = PlaysTablePath();
            if (!File.Exists(bestPath))
            {
                TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "还没有 best.json，先导入成绩" });
                return;
            }
            if (!File.Exists(playsPath))
            {
                TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "还没有本机记录（打完一局才有）" });
                return;
            }

            int raised = 0, same = 0, missing = 0;
            var detail = new JsonArray();
            try
            {
                var best = JsonNode.Parse(File.ReadAllText(bestPath)) as JsonObject;
                var plays = JsonNode.Parse(File.ReadAllText(playsPath)) as JsonObject;
                if (best == null || plays == null) throw new InvalidOperationException("文件顶层不是对象");

                foreach (var kv in plays)
                {
                    var key = kv.Key ?? "";
                    if (key.Length == 0) continue;
                    if (!(kv.Value is JsonArray parr) || parr.Count == 0) continue;
                    long pscore = (long)Num(parr[0]);
                    if (pscore <= 0) continue;

                    if (!best.TryGetPropertyValue(key, out var node) || !(node is JsonArray barr) || barr.Count < 4)
                    {
                        missing++;
                        continue;
                    }
                    long bscore = (long)Num(barr[0]);
                    if (pscore <= bscore) { same++; continue; }
                    barr[0] = pscore;
                    raised++;
                    if (detail.Count < 20)
                        detail.Add(new JsonObject { ["key"] = key, ["from"] = bscore, ["to"] = pscore });
                }

                if (raised > 0)
                {
                    File.Copy(bestPath, bestPath + ".bak", true);
                    File.WriteAllText(bestPath, best.ToJsonString());
                    var card = ReadCurrentCard();
                    if (IsValidCard(card))
                    {
                        try
                        {
                            var cf = System.IO.Path.Combine(CardsDir, card, "best.json");
                            Directory.CreateDirectory(System.IO.Path.GetDirectoryName(cf));
                            File.Copy(bestPath, cf, true);
                        }
                        catch { }
                    }
                }
            }
            catch (Exception e)
            {
                TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                return;
            }

            Log.Write("best merge-local: raised=" + raised + " same=" + same + " missing=" + missing);
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["raised"] = raised,
                ["same"] = same,
                ["missing"] = missing,
                ["detail"] = detail
            });
        }

        private void BestImportEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var src = (body["path"]?.ToString() ?? "").Trim().Trim('"');
                bool confirm = false;
                try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }

                if (src.Length == 0)
                {
                    string picked = null;
                    try
                    {
                        var form = System.Windows.Forms.Application.OpenForms.Count > 0
                            ? System.Windows.Forms.Application.OpenForms[0] : null;
                        if (form == null)
                        {
                            TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "窗口还没建好，稍后再试" });
                            return;
                        }
                        form.Invoke((Action)(() =>
                        {
                            using (var dlg = new System.Windows.Forms.OpenFileDialog())
                            {
                                dlg.Title = "选成绩文件（best.json）";
                                dlg.Filter = "成绩文件 (*.json)|*.json|所有文件 (*.*)|*.*";
                                dlg.CheckFileExists = true;
                                if (dlg.ShowDialog(form) == System.Windows.Forms.DialogResult.OK)
                                    picked = dlg.FileName;
                            }
                        }));
                    }
                    catch (Exception e)
                    {
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                        return;
                    }
                    if (string.IsNullOrEmpty(picked))
                    {
                        TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["canceled"] = true });
                        return;
                    }
                    src = picked;
                }

                if (!File.Exists(src))
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "找不到这个文件" });
                    return;
                }

                int items = 0;
                var songIds = new HashSet<string>();
                try
                {
                    if (!(JsonNode.Parse(File.ReadAllText(src)) is JsonObject jo))
                    {
                        TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "这不是 best.json 的格式（顶层应是对象）" });
                        return;
                    }
                    items = jo.Count;
                    foreach (var kv in jo)
                    {
                        var k = kv.Key ?? "";
                        var bar = k.IndexOf('_');
                        songIds.Add(bar > 0 ? k.Substring(0, bar) : k);
                    }
                }
                catch (Exception e)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "解析失败：" + e.Message });
                    return;
                }
                if (items == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "文件里没有成绩条目" });
                    return;
                }

                var web = System.IO.Path.Combine(Paths.PluginDataDir, "web");
                var active = System.IO.Path.Combine(web, "best.json");
                var card = ReadCurrentCard();
                var cardFile = IsValidCard(card) ? System.IO.Path.Combine(CardsDir, card, "best.json") : null;

                int current = 0;
                if (File.Exists(active))
                {
                    try
                    {
                        if (JsonNode.Parse(File.ReadAllText(active)) is JsonObject cur) current = cur.Count;
                    }
                    catch { }
                }

                if (!confirm)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["file"] = src,
                        ["items"] = items,
                        ["songs"] = songIds.Count,
                        ["current_items"] = current,
                        ["target"] = active,
                        ["card_target"] = cardFile ?? "",
                        ["card_masked"] = card.Length > 0 ? MaskCard(card) : ""
                    });
                    return;
                }

                string backup = null;
                try
                {
                    Directory.CreateDirectory(web);
                    if (File.Exists(active))
                    {
                        backup = active + ".bak-" + DateTime.Now.ToString("yyyyMMdd-HHmmss");
                        File.Copy(active, backup, true);
                    }
                    // 导入也走「账号」这条路：先并进 accounts/<账号>.json（同键取高分），
                    // 再把合并结果写成 best.json。以前是直接 File.Copy 覆盖，
                    // 一份旧快照就能把整张表打回去（2026-12-07 实测 1668 → 1589）。
                    var acct = "";
                    try
                    {
                        var acctFile = Path.Combine(Paths.PluginDataDir, "account.txt");
                        if (File.Exists(acctFile)) acct = File.ReadAllText(acctFile).Trim();
                    }
                    catch { }
                    var imported = JsonNode.Parse(File.ReadAllText(src)) as JsonObject;
                    if (acct.Length > 0 && imported != null)
                    {
                        var acctDir = Path.Combine(web, "accounts");
                        Directory.CreateDirectory(acctDir);
                        var acctPath = Path.Combine(acctDir, acct + ".json");
                        var merged = new JsonObject();
                        try
                        {
                            if (File.Exists(acctPath) && JsonNode.Parse(File.ReadAllText(acctPath)) is JsonObject old)
                                foreach (var kv in old) merged[kv.Key] = JsonNode.Parse(kv.Value!.ToJsonString());
                        }
                        catch { }
                        foreach (var kv in imported)
                        {
                            var key = kv.Key ?? "";
                            long nv = 0, ov = -1;
                            try { nv = long.Parse((kv.Value as JsonArray)?[0]?.ToString() ?? "0"); } catch { }
                            if (merged[key] is JsonArray arr && arr.Count > 0)
                                try { ov = long.Parse(arr[0]?.ToString() ?? "-1"); } catch { }
                            if (nv > ov) merged[key] = JsonNode.Parse(kv.Value!.ToJsonString());
                        }
                        File.WriteAllText(acctPath, merged.ToJsonString());
                        File.WriteAllText(active, merged.ToJsonString());
                        // 更新索引里的条数
                        try
                        {
                            var idxPath = Path.Combine(acctDir, "index.json");
                            var idx = File.Exists(idxPath) && JsonNode.Parse(File.ReadAllText(idxPath)) is JsonObject io ? io : new JsonObject();
                            idx["active"] = acct;
                            if (!(idx["accounts"] is JsonObject list)) { list = new JsonObject(); idx["accounts"] = list; }
                            ((JsonObject)list)[acct] = merged.Count;
                            File.WriteAllText(idxPath, idx.ToJsonString());
                        }
                        catch { }
                        items = merged.Count;
                    }
                    else
                    {
                        File.Copy(src, active, true);
                    }
                    if (!string.IsNullOrEmpty(cardFile))
                    {
                        Directory.CreateDirectory(System.IO.Path.GetDirectoryName(cardFile));
                        File.Copy(src, cardFile, true);
                    }
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["items"] = items,
                        ["songs"] = songIds.Count,
                        ["path"] = active,
                        ["card_target"] = cardFile ?? "",
                        ["backup"] = backup
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        // ---------------- 封面缓存上限 ----------------
        private static long _cacheTrimAt = long.MinValue;

        internal static int CacheLimitMb
        {
            get
            {
                var raw = Paths.StateGet("cache_limit_mb");
                int mb;
                if (!int.TryParse(raw, out mb)) mb = 200;      // 默认 200 MB
                if (mb < 0) mb = 0;
                if (mb > 100000) mb = 100000;
                return mb;
            }
        }

        /// <summary>
        /// 超过上限就按"最久没动过"的顺序删到 90%。只在后台跑，30 分钟最多一次。
        /// 上限设 0 表示不自动清。删的是可再生的封面缓存，不碰别的。
        /// </summary>
        private static void EnsureCacheTrimmed(bool force = false)
        {
            long now = Environment.TickCount64;
            if (!force && _cacheTrimAt != long.MinValue && now - _cacheTrimAt < 30L * 60 * 1000) return;
            _cacheTrimAt = now;
            try
            {
                var limit = CacheLimitMb;
                if (limit <= 0) return;
                var dir = System.IO.Path.Combine(Paths.PluginDataDir, "cache");
                if (!Directory.Exists(dir)) return;
                long cap = (long)limit * 1024 * 1024;
                long target = (long)(cap * 0.9);

                var files = new List<FileInfo>();
                long total = 0;
                foreach (var f in new DirectoryInfo(dir).GetFiles("*", SearchOption.AllDirectories))
                {
                    files.Add(f);
                    total += f.Length;
                }
                if (total <= cap) return;

                files.Sort((a, b) => a.LastWriteTimeUtc.CompareTo(b.LastWriteTimeUtc));
                int deleted = 0;
                foreach (var f in files)
                {
                    if (total <= target) break;
                    try { total -= f.Length; f.Delete(); deleted++; } catch { }
                }
                lock (DirGate) DirCache.Remove(dir);
                Log.T("cache trimmed: limit=" + limit + "MB deleted=" + deleted + " leftKB=" + (total / 1024));
            }
            catch { }
        }

        /// <summary>设置上限（MB）。只写启动器状态，不碰文件；0 = 不自动清。</summary>
        private void CacheLimitEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                int mb;
                if (!int.TryParse(body["mb"]?.ToString() ?? "", out mb) || mb < 0 || mb > 100000)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "上限要是 0~100000 之间的整数（MB）" });
                    return;
                }
                Paths.StateSet("cache_limit_mb", mb.ToString());
                _cacheTrimAt = long.MinValue;
                Task.Run(() => EnsureCacheTrimmed(true));
                TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["limit_mb"] = mb });
            });
        }

        /// <summary>
        /// 清理可再生数据（目前只允许 cache / logs）。只删目录里的文件，不删目录本身。
        /// 不确认先回"要删多少、在哪"；确认后才动手。
        /// </summary>
        private void DataPurgeEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var target = (body["target"]?.ToString() ?? "").Trim().ToLowerInvariant();
                if (target != "cache" && target != "logs")
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "只能清理 cache / logs" });
                    return;
                }
                var root = System.IO.Path.Combine(Paths.PluginDataDir, target);
                if (!Directory.Exists(root))
                {
                    TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "这个目录不存在", ["path"] = root });
                    return;
                }

                long bytes = 0;
                int files = 0;
                var list = new List<string>();
                try
                {
                    foreach (var f in Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories))
                    {
                        files++;
                        try { bytes += new FileInfo(f).Length; } catch { }
                        if (list.Count < 5000) list.Add(f);
                    }
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                    return;
                }

                bool confirm = false;
                try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }
                if (!confirm)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["target"] = target,
                        ["path"] = root,
                        ["files"] = files,
                        ["bytes"] = bytes
                    });
                    return;
                }

                int deleted = 0;
                var errors = new JsonArray();
                foreach (var f in list)
                {
                    try { File.Delete(f); deleted++; }
                    catch (Exception e) { if (errors.Count < 5) errors.Add(e.Message); }
                }
                // 删完把目录自己补回来，插件下次直接写
                try { Directory.CreateDirectory(root); } catch { }
                if (target == "cache") { lock (DirGate) DirCache.Remove(root); }
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = errors.Count == 0,
                    ["deleted"] = deleted,
                    ["files"] = files,
                    ["bytes"] = bytes,
                    ["errors"] = errors,
                    ["path"] = root
                });
            });
        }

        private void PickFolderEndpoint(HttpListenerContext ctx)
        {
            string picked = null;
            try
            {
                var form = System.Windows.Forms.Application.OpenForms.Count > 0
                    ? System.Windows.Forms.Application.OpenForms[0] : null;
                if (form == null)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "窗口还没建好，稍后再试" });
                    return;
                }
                form.Invoke((Action)(() =>
                {
                    using (var dlg = new System.Windows.Forms.FolderBrowserDialog())
                    {
                        dlg.Description = "选 CHUNITHM 的 bin 目录（里面有 chusanApp.exe）";
                        dlg.UseDescriptionForTitle = true;
                        dlg.ShowNewFolderButton = false;
                        var start = Paths.GameBinExists ? Paths.GameBin : null;
                        if (!string.IsNullOrEmpty(start) && Directory.Exists(start)) dlg.SelectedPath = start;
                        if (dlg.ShowDialog(form) == System.Windows.Forms.DialogResult.OK)
                            picked = dlg.SelectedPath;
                    }
                }));
            }
            catch (Exception e)
            {
                TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                return;
            }
            if (string.IsNullOrEmpty(picked))
            {
                TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["canceled"] = true });
                return;
            }
            TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["path"] = picked });
        }

        /// <summary>
        /// 把插件数据从游戏目录搬到 &lt;启动器&gt;\data（写 ini 的 data_dir）。
        /// 只在用户点按钮时调 —— 启动器自己不会往游戏目录写东西。
        /// </summary>
        private void DataMigrateEndpoint(HttpListenerContext ctx)
        {
            var res = PluginInstall.MigrateDataDirOnce(force: true);
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = res != null,
                ["result"] = res ?? "",
                ["data_dir"] = Paths.PluginDataDir,
                ["error"] = res == null ? "没有可搬的东西（缺 ini 或 asi）" : null
            });
        }

        /// <summary>
        /// 改游戏目录：body { path }。必须含 chusanApp.exe，改完立刻生效（Paths.GameBin 落 state）。
        /// 界面上「① 游戏目录」那张卡用它，省得让人去找状态文件。
        /// </summary>
        private void GameBinEndpoint(HttpListenerContext ctx)
        {
            ReadBody(ctx, body =>
            {
                var raw = (body["path"]?.ToString() ?? "").Trim().Trim('"');
                if (string.IsNullOrEmpty(raw) || !Directory.Exists(raw))
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "目录不存在：" + raw });
                    return;
                }
                if (!File.Exists(System.IO.Path.Combine(raw, "chusanApp.exe")))
                {
                    TryJson(ctx, 400, new JsonObject
                    {
                        ["ok"] = false,
                        ["error"] = "这个目录里没有 chusanApp.exe，选到游戏的 bin 目录"
                    });
                    return;
                }
                Paths.GameBin = raw;
                Log.Write("gamebin: " + raw);
                TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["game_bin"] = Paths.GameBin });
            });
        }

        /// <summary>
        /// 把改名前的旧状态目录（%LOCALAPPDATA%\ChunithmBililiveKit）搬到新目录。
        /// 只在用户点「迁移」时调 —— 用户数据不该被启动器擅自搬动。
        /// </summary>
        private void StateMigrateEndpoint(HttpListenerContext ctx)
        {
            var err = Paths.MigrateLegacyState();
            TryJson(ctx, err == null ? 200 : 400, new JsonObject
            {
                ["ok"] = err == null,
                ["error"] = err,
                ["from"] = Paths.LegacyStateDir,
                ["to"] = Paths.StateDir
            });
        }

        /// <summary>
        /// 卸载插件。GET = 只出计划，POST 才删。默认只删 bin\ 根和 cfg 子目录里的 asi，
        /// ini 与 data\（登录凭据 / 曲库 / 点歌队列）保留，要一起删得显式传参。
        /// body: { dry_run?, game_bin?, remove_ini?, remove_data? }
        /// </summary>
        private void PluginUninstallEndpoint(HttpListenerContext ctx, string method)
        {
            if (method == "GET")
            {
                TryJson(ctx, 200, PluginInstall.RunUninstall(null, true, false, false));
                return;
            }
            ReadBody(ctx, body =>
            {
                bool dryRun = false, removeIni = false, removeData = false;
                try { if (body["dry_run"] != null) dryRun = body["dry_run"].GetValue<bool>(); } catch { }
                try { if (body["remove_ini"] != null) removeIni = body["remove_ini"].GetValue<bool>(); } catch { }
                try { if (body["remove_data"] != null) removeData = body["remove_data"].GetValue<bool>(); } catch { }
                var res = PluginInstall.RunUninstall(body["game_bin"]?.ToString(), dryRun, removeIni, removeData);
                bool okRun = res["ok"] != null && res["ok"].GetValue<bool>();
                Log.Write("uninstall: dry_run=" + dryRun + " ok=" + okRun + " deleted=" + res["deleted"]?.ToString());
                TryJson(ctx, okRun || dryRun ? 200 : 400, res);
            });
        }

        /// <summary>
        /// 安装 / 更新插件。GET = 只出计划（dry run），POST = 真装。
        /// body: { dry_run?, game_bin?, overwrite?, force? }
        /// overwrite 只影响曲库/别名这类会被更新覆盖的数据；ini 与用户数据永远不覆盖。
        /// </summary>
        private void PluginInstallEndpoint(HttpListenerContext ctx, string method)
        {
            if (method == "GET")
            {
                TryJson(ctx, 200, PluginInstall.Run(null, true, false, false));
                return;
            }
            ReadBody(ctx, body =>
            {
                bool dryRun = false, overwrite = false, force = false;
                try { if (body["dry_run"] != null) dryRun = body["dry_run"].GetValue<bool>(); } catch { }
                try { if (body["overwrite"] != null) overwrite = body["overwrite"].GetValue<bool>(); } catch { }
                try { if (body["force"] != null) force = body["force"].GetValue<bool>(); } catch { }
                var bin = body["game_bin"]?.ToString();
                var res = PluginInstall.Run(bin, dryRun, overwrite, force);
                bool okRun = res["ok"] != null && res["ok"].GetValue<bool>();
                var counts = res["counts"] as JsonObject;
                Log.Write("install: dry_run=" + dryRun + " ok=" + okRun +
                          " create=" + (counts?["create"]?.ToString() ?? "?") +
                          " replace=" + (counts?["replace"]?.ToString() ?? "?"));
                TryJson(ctx, okRun || dryRun ? 200 : 400, res);
            });
        }

        /// <summary>
        /// 叠层「显示哪些卡片」的开关。原来只是预览 URL 参数，OBS 源地址固定，
        /// 所以关掉也不影响实际画面。这里落成 web\ui-flags.json（插件静态目录里），
        /// index.html 每 5 秒读一次 —— OBS 里也就跟着变了。
        /// </summary>
        private static readonly string[] UiFlagKeys =
        {
            "songinfo", "jacket", "best", "diffbar", "rank", "badge",
            "scorecard", "judgecard", "queue", "judgecount", "scorevalue", "comboline",
            "flow",         // 右下角流程胶囊
            "perf",         // 流畅优先（缺省 false）
            "perfauto"      // 对局中自动流畅（缺省 false）
        };

        // 性能类开关缺省关：观感优先，想要顺滑的人自己开。
        // 其余显示开关缺省开（没写过配置时页面不该是空白的）。
        private static bool DefaultUiFlag(string key) => key != "perf" && key != "perfauto";

        /// <summary>计分方式：plus = 累计分数，minus = 距满分。默认 plus。</summary>
        private static string ReadScoreMode()
        {
            try
            {
                if (!File.Exists(UiFlagsPath)) return "plus";
                if (JsonNode.Parse(File.ReadAllText(UiFlagsPath)) is JsonObject o && o["scoremode"] != null)
                    return o["scoremode"]!.ToString() == "minus" ? "minus" : "plus";
            }
            catch { }
            return "plus";
        }

        private static string UiFlagsPath =>
            System.IO.Path.Combine(Paths.PluginDataDir, "web", "ui-flags.json");

        private void UiFlags(HttpListenerContext ctx, string method)
        {
            var flags = new JsonObject();
            if (method == "GET")
            {
                try
                {
                    if (File.Exists(UiFlagsPath))
                    {
                        var node = JsonNode.Parse(File.ReadAllText(UiFlagsPath)) as JsonObject;
                        if (node != null)
                            foreach (var kv in node)
                            {
                                if (kv.Key == "scoremode") continue;   // 字符串键，不当布尔处理
                                flags[kv.Key] = kv.Value != null && Bool(kv.Value);
                            }
                    }
                }
                catch (Exception e) { Log.Write("ui-flags read failed: " + e.Message); }

                foreach (var k in UiFlagKeys)
                    if (flags[k] == null) flags[k] = DefaultUiFlag(k);   // 没写过配置时按缺省值补

                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["flags"] = flags,
                    ["scoremode"] = ReadScoreMode(),
                    ["path"] = UiFlagsPath
                });
                return;
            }

            ReadBody(ctx, body =>
            {
                // 先读旧值，再合并这次传上来的
                var cur = new JsonObject();
                try
                {
                    if (File.Exists(UiFlagsPath))
                    {
                        var node = JsonNode.Parse(File.ReadAllText(UiFlagsPath)) as JsonObject;
                        if (node != null)
                            foreach (var kv in node)
                            {
                                if (kv.Key == "scoremode") continue;
                                cur[kv.Key] = kv.Value != null && Bool(kv.Value);
                            }
                    }
                }
                catch { }

                var patch = body["flags"] as JsonObject;
                if (patch != null)
                    foreach (var kv in patch)
                        if (Array.IndexOf(UiFlagKeys, kv.Key) >= 0)
                            cur[kv.Key] = kv.Value != null && Bool(kv.Value);

                foreach (var k in UiFlagKeys) if (cur[k] == null) cur[k] = DefaultUiFlag(k);

                // 计分方式（累计 + / 极限 −）：字符串键，只认这两个值
                var scoreMode = ReadScoreMode();
                var modeRaw = body["scoremode"]?.ToString();
                if (modeRaw == "minus" || modeRaw == "plus") scoreMode = modeRaw;

                try
                {
                    var dir = System.IO.Path.GetDirectoryName(UiFlagsPath);
                    if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                    var outObj = new JsonObject();
                    foreach (var kv in cur) outObj[kv.Key] = kv.Value != null && Bool(kv.Value);
                    outObj["scoremode"] = scoreMode;
                    File.WriteAllText(UiFlagsPath, outObj.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "写 ui-flags.json 失败：" + e.Message });
                    return;
                }

                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["flags"] = cur,
                    ["scoremode"] = scoreMode,
                    ["path"] = UiFlagsPath
                });
            });
        }

        /// <summary>
        /// 各弹幕平台到底连上没有：插件把这件事写在自己的日志里，这里只读日志尾部。
        /// （/state 里只有 chat.items，没有"连接状态"，"已连接"曾经误导过）
        /// </summary>
        private void ChatStatus(HttpListenerContext ctx)
        {
            var log = System.IO.Path.Combine(Paths.PluginDataDir, "logs", "chunithm_streamkit.log");
            if (!File.Exists(log))
            {
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = false,
                    ["bili"] = new JsonObject { ["state"] = "unknown" },
                    ["twitch"] = new JsonObject { ["state"] = "unknown" },
                    ["error"] = "还没有插件日志"
                });
                return;
            }

            string tail;
            try
            {
                using (var fs = new FileStream(log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                {
                    long start = Math.Max(0, fs.Length - 300 * 1024);
                    fs.Seek(start, SeekOrigin.Begin);
                    using (var sr = new StreamReader(fs, System.Text.Encoding.UTF8))
                        tail = sr.ReadToEnd();
                }
            }
            catch (Exception e)
            {
                TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                return;
            }

            var lines = tail.Split('\n');
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["bili"] = MatchState(lines, new[]
                {
                    ("ok", "source bili up"), ("ok", "reconnect room"),
                    ("fail", "bili enabled but room_id empty"), ("fail", "bili: ")
                }),
                ["twitch"] = MatchState(lines, new[]
                {
                    ("ok", "twitch: joined #"), ("ok", "twitch: login sent"),
                    ("fail", "twitch: connect failed"), ("fail", "twitch: login failed"),
                    ("fail", "twitch: connection closed"), ("fail", "twitch: server requested reconnect")
                })
            });
        }

        /// <summary>取最后一条命中的日志行，判断该平台当前是 ok 还是 fail。</summary>
        private static JsonNode MatchState(string[] lines, (string state, string needle)[] patterns)
        {
            string bestState = null, bestLine = null;
            int bestIdx = -1;
            for (int i = lines.Length - 1; i >= 0 && bestIdx < 0; i--)
            {
                var line = lines[i];
                if (line.Length == 0) continue;
                foreach (var p in patterns)
                {
                    if (line.IndexOf(p.needle, StringComparison.OrdinalIgnoreCase) < 0) continue;
                    bestState = p.state;
                    bestLine = line.Trim();
                    bestIdx = i;
                    break;
                }
            }
            return new JsonObject
            {
                ["state"] = bestState ?? "unknown",
                ["line"] = bestLine ?? ""
            };
        }

        /// <summary>代理插件的 /state（预览是 8770 的跨源 iframe，父页面读不到，只能自己取一份）。</summary>
        private void PluginState(HttpListenerContext ctx)
        {
            var st = FetchJson("http://127.0.0.1:8770/state");
            if (st == null)
            {
                TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = "插件没在监听 8770" });
                return;
            }
            TryJson(ctx, 200, st);
        }

        private void PluginHealth(HttpListenerContext ctx)
        {
            var health = FetchJson("http://127.0.0.1:8770/health");
            TryJson(ctx, 200, health ?? new JsonObject { ["ok"] = false, ["error"] = "插件没在监听 8770" });
        }

        /// <summary>
        /// 本地成绩表：bin\chunithm_streamkit\web\best.json（1589 条）+ plays.json（游玩次数）
        /// 用 music_db.tsv 补曲名/曲师。给仪表盘「本地成绩推分」用，不需要游戏在跑。
        /// key = "musicId_difficulty"，值 = [score, ?, 定数, 音符数, ?, is_new, is_all_jc]
        /// </summary>
        /// <summary>当前账号的 plays 表路径（account.txt 有值就用 plays_<账号>.json）。</summary>
        private static string PlaysTablePath()
        {
            var dataDir = Paths.PluginDataDir;
            var acct = "";
            try
            {
                var f = Path.Combine(dataDir, "account.txt");
                if (File.Exists(f)) acct = File.ReadAllText(f).Trim();
            }
            catch { }
            var web = Path.Combine(dataDir, "web");
            if (acct.Length > 0)
            {
                var scoped = Path.Combine(web, "plays_" + acct + ".json");
                if (File.Exists(scoped)) return scoped;
            }
            return Path.Combine(web, "plays.json");
        }

        // 定数显示成 14.4 而不是 14.40（music_db 里是两位小数）
        private static string FormatConst(Dictionary<int, string[]> map, int id, int diff)
        {
            if (diff < 0 || diff >= 6 || map == null || !map.TryGetValue(id, out var cs)) return "";
            var raw = diff < cs.Length ? cs[diff] : "";
            if (string.IsNullOrEmpty(raw)) return "";
            double v;
            if (double.TryParse(raw, System.Globalization.NumberStyles.Float,
                    System.Globalization.CultureInfo.InvariantCulture, out v))
                return v.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture);
            return raw;
        }

        /// <summary>最近几局：读 plays_log*.jsonl 的尾巴，带上曲名。</summary>
        private void PlaysRecent(HttpListenerContext ctx)
        {
            var dataDir = Paths.PluginDataDir;
            var acct = "";
            try
            {
                var f = Path.Combine(dataDir, "account.txt");
                if (File.Exists(f)) acct = File.ReadAllText(f).Trim();
            }
            catch { }
            var web = Path.Combine(dataDir, "web");
            var logPath = Path.Combine(web, acct.Length > 0 ? "plays_log_" + acct + ".jsonl" : "plays_log.jsonl");

            var titles = new Dictionary<int, string>(2048);
            // 定数在 music_db.tsv 的第 4..9 列（BASIC/ADV/EXP/MASTER/ULTIMA/WE），空列表示没这难度
            var consts = new Dictionary<int, string[]>(2048);
            try
            {
                var dbPath = Path.Combine(dataDir, "music_db.tsv");
                if (File.Exists(dbPath))
                    foreach (var line in File.ReadLines(dbPath))
                    {
                        var p = line.Split('\t');
                        if (p.Length < 3) continue;
                        int id;
                        if (!int.TryParse(p[0], out id)) continue;
                        titles[id] = p[1];
                        var c = new string[6];
                        for (int k = 0; k < 6; k++)
                            c[k] = (4 + k) < p.Length ? p[4 + k].Trim() : "";
                        consts[id] = c;
                    }
            }
            catch { }

            var arr = new JsonArray();
            try
            {
                if (File.Exists(logPath))
                {
                    var lines = File.ReadAllLines(logPath);
                    int from = Math.Max(0, lines.Length - 12);
                    var picked = new List<string>();
                    for (int i = lines.Length - 1; i >= from; i--)
                        if (!string.IsNullOrWhiteSpace(lines[i])) picked.Add(lines[i]);
                    foreach (var raw in picked)
                    {
                        JsonNode n;
                        try { n = JsonNode.Parse(raw); } catch { continue; }
                        if (n == null) continue;
                        int mid = 0; int diff = -1;
                        int.TryParse(n["music_id"]?.ToString(), out mid);
                        int.TryParse(n["difficulty"]?.ToString(), out diff);
                        long ts = 0; long.TryParse(n["ts"]?.ToString(), out ts);
                        // 判定：jc=justice critical, ju=justice, at=attack, mi=miss
                        int jc = 0, ju = 0, at = 0, mi = 0;
                        int.TryParse(n["jc"]?.ToString(), out jc);
                        int.TryParse(n["ju"]?.ToString(), out ju);
                        int.TryParse(n["at"]?.ToString(), out at);
                        int.TryParse(n["mi"]?.ToString(), out mi);
                        bool fc = (jc + ju + at) > 0 && mi == 0;          // 全连：没有 MISS
                        bool aj = fc && at == 0;                          // 全 JUSTICE：连 ATTACK 都没有
                        arr.Add(new JsonObject
                        {
                            ["music_id"] = mid,
                            ["title"] = titles.TryGetValue(mid, out var t) ? t : ("#" + mid),
                            ["difficulty"] = diff,
                            ["score"] = n["score"]?.ToString() ?? "0",
                            ["ts"] = ts,
                            ["miss"] = mi.ToString(),
                            ["fc"] = fc,
                            ["aj"] = aj,
                            ["const"] = FormatConst(consts, mid, diff),
                        });
                    }
                }
            }
            catch (Exception e) { Log.Write("plays/recent failed: " + e.Message); }

            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["account"] = acct,
                ["log"] = logPath,
                ["items"] = arr
            });
        }

        private void BestScores(HttpListenerContext ctx)
        {
            var dataDir = Paths.PluginDataDir;
            var bestPath = System.IO.Path.Combine(dataDir, "web", "best.json");
            var playsPath = PlaysTablePath();   // 有账号就用 plays_<账号>.json
            var dbPath = System.IO.Path.Combine(dataDir, "music_db.tsv");

            if (!File.Exists(bestPath))
            {
                TryJson(ctx, 404, new JsonObject
                {
                    ["ok"] = false,
                    ["error"] = "还没有本地成绩表",
                    ["expect"] = bestPath
                });
                return;
            }

            var titles = new Dictionary<int, string[]>(2048);
            try
            {
                if (File.Exists(dbPath))
                {
                    foreach (var line in File.ReadLines(dbPath))
                    {
                        var p = line.Split('\t');
                        if (p.Length < 3) continue;
                        int id;
                        if (!int.TryParse(p[0], out id)) continue;
                        titles[id] = new[] { p[1], p[2] };
                    }
                }
            }
            catch (Exception e) { Log.Write("music_db read failed: " + e.Message); }

            var plays = new Dictionary<string, int>(2056);
            try
            {
                if (File.Exists(playsPath))
                {
                    var node = JsonNode.Parse(File.ReadAllText(playsPath)) as JsonObject;
                    if (node != null)
                        foreach (var kv in node)
                        {
                            var arr = kv.Value as JsonArray;
                            if (arr != null && arr.Count > 1 && arr[1] != null)
                                plays[kv.Key] = int.TryParse(arr[1].ToString(), out var n) ? n : 0;
                        }
                }
            }
            catch (Exception e) { Log.Write("plays.json read failed: " + e.Message); }

            var rows = new List<(int id, int diff, long score, int level, int notes, bool isNew, bool aj, int play)>();
            try
            {
                var obj = JsonNode.Parse(File.ReadAllText(bestPath)) as JsonObject;
                if (obj == null) throw new InvalidOperationException("best.json 不是对象");
                foreach (var kv in obj)
                {
                    var arr = kv.Value as JsonArray;
                    if (arr == null || arr.Count < 4) continue;
                    var parts = kv.Key.Split('_');
                    if (parts.Length != 2) continue;
                    int id, diff;
                    if (!int.TryParse(parts[0], out id) || !int.TryParse(parts[1], out diff)) continue;

                    long score = (long)Num(arr[0]);
                    if (score <= 0) continue;
                    int level = (int)Num(arr[2]);
                    int notes = (int)Num(arr[3]);
                    bool isNew = arr.Count > 5 && Bool(arr[5]);
                    bool aj = arr.Count > 6 && Bool(arr[6]);
                    int play;
                    plays.TryGetValue(kv.Key, out play);
                    rows.Add((id, diff, score, level, notes, isNew, aj, play));
                }
            }
            catch (Exception e)
            {
                TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "解析 best.json 失败：" + e.Message });
                return;
            }

            // 推分视角：先按定数从高到低，同定数里分数低的排前面（离满分越远越该推）
            rows.Sort((a, b) =>
            {
                int c = b.level.CompareTo(a.level);
                return c != 0 ? c : a.score.CompareTo(b.score);
            });

            var names = new[] { "BASIC", "ADVANCED", "EXPERT", "MASTER", "ULTIMA" };
            var items = new JsonArray();
            int limit = 60;
            foreach (var r in rows)
            {
                if (items.Count >= limit) break;
                string[] t;
                titles.TryGetValue(r.id, out t);
                items.Add(new JsonObject
                {
                    ["id"] = r.id,
                    ["diff"] = r.diff,
                    ["diff_name"] = r.diff >= 0 && r.diff < names.Length ? names[r.diff] : ("D" + r.diff),
                    ["title"] = t != null ? t[0] : ("Music #" + r.id),
                    ["artist"] = t != null ? t[1] : "",
                    ["level"] = r.level > 0 ? r.level.ToString("0.#") : "",
                    ["score"] = r.score,
                    ["notes"] = r.notes,
                    ["plays"] = r.play,
                    ["is_new"] = r.isNew,
                    ["all_justice"] = r.aj
                });
            }

            JsonNode updated = null;
            try
            {
                var fi = new FileInfo(bestPath);
                updated = fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm");
            }
            catch { }

            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["source"] = "best.json",
                ["path"] = bestPath,
                ["total"] = rows.Count,
                ["updated"] = updated,
                ["items"] = items
            });
        }

        private static double Num(JsonNode n)
        {
            if (n == null) return 0;
            double v;
            return double.TryParse(n.ToString(), out v) ? v : 0;
        }

        private static bool Bool(JsonNode n)
        {
            if (n == null) return false;
            var s = n.ToString().ToLowerInvariant();
            return s == "true" || s == "1";
        }

        /// <summary>插件自己的 ini（bin\chunithm_streamkit\chunithm_streamkit.ini）。</summary>
        private void PluginConfig(HttpListenerContext ctx, string method)
        {
            var path = Paths.PluginIni;
            if (!File.Exists(path))
            {
                TryJson(ctx, 404, new JsonObject
                {
                    ["ok"] = false,
                    ["need_init"] = true,
                    ["hint"] = "还没有插件配置，先部署一次或复制 ini 模板",
                    ["expect"] = path
                });
                return;
            }

            if (method == "GET")
            {
                var obj = IniFile.ToJson(path);
                var values = new JsonObject();
                foreach (var kv in IniFile.AllValues(path)) values[kv.Key] = kv.Value;
                obj["values"] = values;
                obj["dir"] = Path.GetDirectoryName(path);
                obj["bak"] = FileMeta(path + ".bak");
                obj["backups"] = BackupList(path);
                obj["log"] = FileMeta(Path.Combine(Path.GetDirectoryName(path), "logs", "chunithm_streamkit.log"));
                obj["profiles"] = ProfilesDir();
                TryJson(ctx, 200, obj);
                return;
            }

            ReadBody(ctx, body =>
            {
                bool wantRestore = false;
                try { wantRestore = body["restore"] != null && body["restore"].GetValue<bool>(); }
                catch { wantRestore = false; }
                var wantFile = body["file"]?.ToString();

                // 手动备份一份（游戏设置页的「备份 ini」）——就是 ini 旁边再存一个 .bak-时间戳
                bool wantBackup = false;
                try { wantBackup = body["backup"] != null && body["backup"].GetValue<bool>(); }
                catch { wantBackup = false; }
                if (wantBackup)
                {
                    try
                    {
                        var stamp = BackupStore.Make(path, ".bak-" + DateTime.Now.ToString("yyyyMMdd-HHmmss"));
                        TryJson(ctx, 200, new JsonObject
                        {
                            ["ok"] = true,
                            ["file"] = System.IO.Path.GetFileName(stamp),
                            ["backups"] = BackupList(path)
                        });
                    }
                    catch (Exception e)
                    {
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                    }
                    return;
                }

                if (wantRestore || !string.IsNullOrEmpty(wantFile))
                {
                    string bak;
                    if (!string.IsNullOrEmpty(wantFile))
                    {
                        // 只允许 ini 同目录下、名字以 <ini>.bak 开头的文件
                        bak = null;
                        foreach (var f in BackupStore.List(path, ".bak"))
                            if (string.Equals(f.Name, wantFile, StringComparison.OrdinalIgnoreCase) ||
                                string.Equals(BackupStore.Friendly(f.Name), wantFile, StringComparison.OrdinalIgnoreCase)) { bak = f.FullName; break; }
                        if (bak == null)
                        {
                            TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "备份文件名不合法" });
                            return;
                        }
                    }
                    else
                    {
                        bak = BackupStore.Existing(path, ".bak");
                        if (bak == null)
                        {
                            var list = BackupList(path);
                            if (list.Count > 0) bak = list[0]["path"]?.ToString();
                        }
                    }
                    if (string.IsNullOrEmpty(bak) || !File.Exists(bak))
                    {
                        TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "没有备份文件" });
                        return;
                    }
                    try
                    {
                        File.Copy(bak, path, true);
                        TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["restored"] = true, ["from"] = bak });
                    }
                    catch (Exception e)
                    {
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "还原失败：" + e.Message });
                    }
                    return;
                }

                var changes = new Dictionary<string, string>(StringComparer.Ordinal);
                var raw = body["changes"] as JsonObject ?? body["values"] as JsonObject;
                if (raw != null)
                    foreach (var kv in raw) changes[kv.Key] = kv.Value?.ToString() ?? "";

                var reject = ValidatePluginChanges(changes);
                if (reject != null)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = reject });
                    return;
                }

                List<string> added;
                var applied = IniFile.Save(path, changes, out added);
                // 启动器这边的「点歌队列」开关也要和叠层那个「点歌板」开关联动
                if (changes.ContainsKey("server.host")) ApplyMobileHost();   // 手机入口即时开/关
                if (changes.ContainsKey("game_bin")) PluginConfigLink.Ensure();   // 换了游戏目录：配置联接跟着重指
                if (changes.ContainsKey("songrequest.enabled"))
                {
                    _req.Enabled = changes["songrequest.enabled"] == "1";
                    Log.T("queue switch (ini) -> enabled=" + _req.Enabled);
                }
                // 改了总闸/弹幕相关键：重新算门禁，必要时重连弹幕（以前这些改了要重启整只启动器）
                bool needDmRestart = false;
                foreach (var k in changes.Keys)
                {
                    if (k.StartsWith("feature.", StringComparison.Ordinal)) ApplySongReqConfig();
                    if (k.StartsWith("danmaku.", StringComparison.Ordinal) ||
                        k.StartsWith("feature.danmaku", StringComparison.Ordinal)) needDmRestart = true;
                }
                if (needDmRestart)
                {
                    try { _bili.Stop(); } catch { }
                    try { _tw.Stop(); } catch { }
                    Task.Delay(200).Wait();
                    StartDanmaku();
                    Log.T("config: danmaku restarted");
                }
                var arr = new JsonArray();
                foreach (var a in applied) arr.Add(a);
                var addArr = new JsonArray();
                foreach (var a in added) addArr.Add(a);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["applied"] = arr,
                    ["added"] = addArr,
                    ["backup"] = path + ".bak",
                    ["at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"),
                    // 只有插件启动时读一次的键才需要重启；songrequest.* 启动器自己即时生效
                    ["restart_needed"] = HasRestartKey(changes)
                });
            });
        }

        /// <summary>哪些键改了必须重启插件才生效（插件只在启动时读它们）。</summary>
        private static bool HasRestartKey(IDictionary<string, string> changes)
        {
            foreach (var k in changes.Keys)
            {
                if (k.StartsWith("danmaku.", StringComparison.Ordinal) ||
                    k.StartsWith("twitch.", StringComparison.Ordinal) ||
                    (k.StartsWith("server.", StringComparison.Ordinal) && k != "server.host") ||
                    k.StartsWith("feature.", StringComparison.Ordinal) ||
                    k.StartsWith("general.", StringComparison.Ordinal))
                    return true;
            }
            return false;
        }

        private static JsonNode FileMeta(string p)
        {
            if (!File.Exists(p)) return null;
            var fi = new FileInfo(p);
            return new JsonObject
            {
                ["path"] = fi.FullName,
                ["size"] = fi.Length,
                ["time"] = fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm")
            };
        }

        /// <summary>ini 旁边所有 .bak / .bak-时间戳 的副本，新的在前。</summary>
        private static JsonArray BackupList(string iniPath)
        {
            var arr = new JsonArray();
            try
            {
                var files = BackupStore.List(iniPath, ".bak");
                foreach (var f in files)
                    arr.Add(new JsonObject
                    {
                        ["name"] = BackupStore.Friendly(f.Name),
                        ["path"] = f.FullName,
                        ["size"] = f.Length,
                        ["time"] = f.LastWriteTime.ToString("yyyy-MM-dd HH:mm")
                    });
            }
            catch (Exception e) { Log.Write("backup list failed: " + e.Message); }
            return arr;
        }

        private static string ProfilesDir()
        {
            return System.IO.Path.Combine(Paths.PluginConfigDir, "profiles");
        }

        /// <summary>配置档案：把 ini 存成 profiles\名.ini，可应用/删除。</summary>
        private void PluginProfiles(HttpListenerContext ctx, string method)
        {
            var dir = ProfilesDir();
            var ini = Paths.PluginIni;

            if (method == "GET")
            {
                var items = new JsonArray();
                try
                {
                    if (Directory.Exists(dir))
                    {
                        var files = new DirectoryInfo(dir).GetFiles("*.ini");
                        Array.Sort(files, (a, b) => b.LastWriteTime.CompareTo(a.LastWriteTime));
                        foreach (var f in files)
                            items.Add(new JsonObject
                            {
                                ["name"] = System.IO.Path.GetFileNameWithoutExtension(f.Name),
                                ["file"] = f.Name,
                                ["size"] = f.Length,
                                ["time"] = f.LastWriteTime.ToString("yyyy-MM-dd HH:mm"),
                                ["active"] = SameBytes(f.FullName, ini)
                            });
                    }
                }
                catch (Exception e) { Log.Write("profiles list failed: " + e.Message); }

                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["dir"] = dir,
                    ["has_ini"] = File.Exists(ini),
                    ["items"] = items
                });
                return;
            }

            ReadBody(ctx, body =>
            {
                var name = Sanitize((body["name"]?.ToString() ?? "").Trim());
                var action = body["action"]?.ToString();
                if (name.Length == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "档案名不能为空" });
                    return;
                }

                var target = System.IO.Path.Combine(dir, name + ".ini");
                try
                {
                    switch (action)
                    {
                        case "save":
                            if (!File.Exists(ini))
                            {
                                TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "当前没有 ini 可存" });
                                return;
                            }
                            Directory.CreateDirectory(dir);
                            File.Copy(ini, target, true);
                            break;
                        case "apply":
                            if (!File.Exists(target))
                            {
                                TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "档案不存在" });
                                return;
                            }
                            if (File.Exists(ini)) File.Copy(ini, ini + ".bak", true);
                            File.Copy(target, ini, true);
                            break;
                        case "delete":
                            if (File.Exists(target)) File.Delete(target);
                            break;
                        default:
                            TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "未知动作" });
                            return;
                    }
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                    return;
                }

                Log.Write("profile " + action + " " + name);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["action"] = action,
                    ["name"] = name,
                    ["restart_needed"] = action == "apply"
                });
            });
        }

        private static bool SameBytes(string a, string b)
        {
            try
            {
                if (!File.Exists(a) || !File.Exists(b)) return false;
                var fa = new FileInfo(a); var fb = new FileInfo(b);
                if (fa.Length != fb.Length) return false;
                return string.Equals(File.ReadAllText(a), File.ReadAllText(b), StringComparison.Ordinal);
            }
            catch { return false; }
        }

        private static string Sanitize(string name)
        {
            var bad = System.IO.Path.GetInvalidFileNameChars();
            var sb = new StringBuilder();
            foreach (var ch in name)
                if (Array.IndexOf(bad, ch) < 0 && ch != '.' && ch != '\\' && ch != '/')
                    sb.Append(ch);
            var s = sb.ToString().Trim();
            return s.Length > 40 ? s.Substring(0, 40) : s;
        }

        /// <summary>写 ini 前的类型校验：只挡会让插件读崩的值，其余原样写入。</summary>
        private static string ValidatePluginChanges(Dictionary<string, string> changes)
        {
            foreach (var kv in changes)
            {
                var v = kv.Value ?? "";
                switch (kv.Key)
                {
                    case "server.port":
                        int p;
                        if (!int.TryParse(v, out p) || p < 1 || p > 65535) return "server.port 必须是 1-65535";
                        break;
                    case "danmaku.room_id":
                        long room;
                        if (!long.TryParse(v, out room) || room <= 0) return "danmaku.room_id 必须是正整数";
                        break;
                    case "danmaku.enabled":
                    case "danmaku.allow_send":
                    case "songrequest.enabled":
                    case "scoreboard.hook":
                        if (v != "0" && v != "1") return kv.Key + " 只能是 0 或 1";
                        break;
                }
            }
            return null;
        }

        // ---------------- 个人成绩：模拟机台登录 · 抓取成绩 ----------------
        // 真正的活儿都在 chunithm-datasync/tools 里，这里只负责起进程、收 stdout、回 JSON。
        private static (int code, string stdout, string stderr) RunPython(string workDir, string args, int timeoutMs)
        {
            var psi = new System.Diagnostics.ProcessStartInfo
            {
                FileName = "python",
                Arguments = args,
                WorkingDirectory = workDir,
                UseShellExecute = false,
                RedirectStandardOutput = true,
                RedirectStandardError = true,
                CreateNoWindow = true,
                StandardOutputEncoding = System.Text.Encoding.UTF8,
                StandardErrorEncoding = System.Text.Encoding.UTF8,
            };
            psi.Environment["PYTHONUTF8"] = "1";
            psi.Environment["PYTHONIOENCODING"] = "utf-8";
            try
            {
                using (var p = System.Diagnostics.Process.Start(psi))
                {
                    if (p == null) return (-1, "", "process start failed");
                    var so = p.StandardOutput.ReadToEnd();
                    var se = p.StandardError.ReadToEnd();
                    if (!p.WaitForExit(timeoutMs))
                    {
                        try { p.Kill(true); } catch { }
                        return (-1, so, "timeout");
                    }
                    return (p.ExitCode, so, se);
                }
            }
            catch (Exception e) { return (-1, "", e.Message); }
        }

        private static string Tail(string s, int n)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return s.Length <= n ? s : s.Substring(s.Length - n);
        }

        /// <summary>扫最新一份 pcapng，把里面出现过的 userId / 玩家名捞出来。</summary>
        private void ScoreScan(HttpListenerContext ctx, string method)
        {
            var dir = Paths.ScoreToolDir;
            if (string.IsNullOrEmpty(dir))
            {
                TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = "没找到 chunithm-datasync 工具目录" });
                return;
            }
            string pcap = null;
            var newest = DateTime.MinValue;
            try
            {
                var capDir = Path.Combine(dir, "capture");
                if (Directory.Exists(capDir))
                    foreach (var f in Directory.GetFiles(capDir, "*.pcapng"))
                    {
                        var t = File.GetLastWriteTime(f);
                        if (t > newest) { newest = t; pcap = f; }
                    }
            }
            catch { }
            if (pcap == null)
            {
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = false,
                    ["error"] = "capture 里还没有 pcapng。先跑一次 capture_login.bat，进一次游戏。"
                });
                return;
            }
            var r = RunPython(dir, "tools/find_user_pcap.py \"" + pcap + "\" --json", 60000);
            JsonNode hits = null;
            try
            {
                var s = r.stdout ?? "";
                var i = s.IndexOf('{');
                if (i >= 0) hits = JsonNode.Parse(s.Substring(i));
            }
            catch { }
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = r.code == 0,
                ["pcap"] = pcap,
                ["at"] = newest.ToString("yyyy-MM-dd HH:mm"),
                // .NET 6 的 JsonNode 没有 DeepClone，重新 parse 一份最省事
                ["hits"] = hits?["hits"] != null
                    ? JsonNode.Parse(hits["hits"]!.ToJsonString())
                    : (JsonNode)new JsonArray(),
                ["log"] = Tail(r.stdout, 400),
            });
        }

        /// <summary>按 profile 从私服拉全量成绩（只读）。</summary>
        private void ScoreFetch(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            ReadBody(ctx, body =>
            {
                var dir = Paths.ScoreToolDir;
                if (string.IsNullOrEmpty(dir))
                {
                    TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = "没找到 chunithm-datasync 工具目录" });
                    return;
                }
                // 不预置任何服务器：档案名由调用方给（对应 chunithm-datasync\servers.json 里的键）
                var profile = (body?["profile"]?.ToString() ?? "").Trim();
                var uid = body?["user_id"]?.ToString() ?? "";
                if (uid.Length == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "缺少 user_id" });
                    return;
                }
                int max = 4000;
                try { if (body?["max"] != null) max = body["max"].GetValue<int>(); } catch { }
                if (max < 1 || max > 20000) max = 4000;
                if (profile.Length == 0)
                {
                    TryJson(ctx, 400, new JsonObject
                    {
                        ["ok"] = false,
                        ["error"] = "缺少服务器档案名：先在 chunithm-datasync 的 servers.json 里配一条"
                    });
                    return;
                }

                var args = "tools/fetch_scores.py --profile " + profile + " --user " + uid + " --max " + max;
                var r = RunPython(dir, args, 300000);
                string file = "";
                foreach (var line in (r.stdout ?? "").Split('\n'))
                {
                    var t = line.Trim();
                    var k = t.IndexOf("-> ");
                    if (t.StartsWith("[OK]") && k > 0)
                    {
                        file = t.Substring(k + 3).Trim();
                        if (!file.EndsWith(".json", StringComparison.OrdinalIgnoreCase)) file += ".json";
                    }
                }
                // 日志里不留完整 userId（它就是读成绩的钥匙）
                Log.Write("score fetch: profile=" + profile + " user=" + MaskId(uid) + " code=" + r.code);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = r.code == 0,
                    ["file"] = file,
                    ["log"] = Tail(r.stdout, 800),
                    ["err"] = Tail(r.stderr, 400),
                });
            });
        }

        /// <summary>把抓到的 json 合并进 best.json（走 export_from_json.py）。</summary>
        private void ScoreApply(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            ReadBody(ctx, body =>
            {
                var dir = Paths.ScoreToolDir;
                if (string.IsNullOrEmpty(dir))
                {
                    TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = "没找到 chunithm-datasync 工具目录" });
                    return;
                }
                var file = body?["file"]?.ToString() ?? "";
                if (file.Length == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "缺少 file" });
                    return;
                }
                // 只允许 capture 目录下的文件名，挡掉路径穿越
                var name = Path.GetFileName(file);
                var full = Path.Combine(dir, "capture", name);
                if (!File.Exists(full))
                {
                    TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "找不到 " + name });
                    return;
                }
                // 成绩必须按账号存：一个「卡号/机台 + 服务器」就是一套成绩，
                // 混在一起就会出现 A 卡的分覆盖到 B 卡上。
                var profile = body?["profile"]?.ToString() ?? "";
                var uid = body?["user_id"]?.ToString() ?? "";
                string account = "";
                if (profile.Length > 0 && uid.Length > 0)
                {
                    var clean = new StringBuilder();
                    foreach (var ch in (profile + "_" + uid))
                        if (char.IsLetterOrDigit(ch) || ch == '_') clean.Append(ch);
                    account = clean.ToString();
                }
                var args = "tools/export_from_json.py \"capture/" + name + "\"";
                if (account.Length > 0)
                {
                    args += " --account " + account;
                    // 告诉插件「现在这套成绩属于哪个账号」：插件据此把 plays 写到
                    // plays_<account>.json，同一台机换卡玩也不会串。
                    try
                    {
                        var acctFile = Path.Combine(Paths.PluginDataDir, "account.txt");
                        Directory.CreateDirectory(Paths.PluginDataDir);
                        File.WriteAllText(acctFile, account + "\n");
                        // 账号键里含 userId，日志里打码，别留明文
                        Log.Write("score account -> " + account.Substring(0, Math.Min(9, account.Length)) + "…");
                    }
                    catch (Exception e) { Log.Write("account.txt 写入失败: " + e.Message); }
                }
                var r = RunPython(dir, args, 120000);
                Log.Write("score apply: " + name + " code=" + r.code);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = r.code == 0,
                    ["log"] = Tail(r.stdout, 800),
                    ["err"] = Tail(r.stderr, 400),
                });
            });
        }

        /// <summary>当前激活的账号（读 accounts/index.json），只读，给界面显示用。</summary>
        private void ScoreAccount(HttpListenerContext ctx)
        {
            var dir = Paths.ScoreToolDir;
            var result = new JsonObject { ["ok"] = true, ["active"] = "", ["count"] = 0, ["at"] = "" };
            try
            {
                var idx = Path.Combine(Paths.PluginDataDir, "web", "accounts", "index.json");
                if (!string.IsNullOrEmpty(dir))
                {
                    var alt = Path.Combine(dir, "..", "launcher", "dist", "data", "web", "accounts", "index.json");
                    if (!File.Exists(idx) && File.Exists(Path.GetFullPath(alt))) idx = Path.GetFullPath(alt);
                }
                if (File.Exists(idx))
                {
                    var node = JsonNode.Parse(File.ReadAllText(idx)) as JsonObject;
                    if (node != null)
                    {
                        result["active"] = node["active"]?.ToString() ?? "";
                        var list = node["accounts"] as JsonObject;
                        var act = result["active"]!.ToString();
                        if (list != null && list[act] != null) result["count"] = list[act]!.GetValue<int>();
                        result["at"] = File.GetLastWriteTime(idx).ToString("yyyy-MM-dd HH:mm");
                    }
                }
                var acctFile = Path.Combine(Paths.PluginDataDir, "account.txt");
                result["plugin_account"] = File.Exists(acctFile) ? File.ReadAllText(acctFile).Trim() : "";
            }
            catch (Exception e) { result["error"] = e.Message; }
            TryJson(ctx, 200, result);
        }

        /// <summary>清理抓包产物（pcapng/etl/json）。抓包里是明文成绩，用完该删。</summary>
        private void ScoreCleanup(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            ReadBody(ctx, body =>
            {
                var dir = Paths.ScoreToolDir;
                if (string.IsNullOrEmpty(dir))
                {
                    TryJson(ctx, 200, new JsonObject { ["ok"] = false, ["error"] = "没找到 chunithm-datasync 工具目录" });
                    return;
                }
                var scope = body?["scope"]?.ToString() ?? "capture";
                var capDir = Path.Combine(dir, "capture");
                int n = 0;
                long bytes = 0;
                try
                {
                    if (Directory.Exists(capDir))
                    {
                        var pats = scope == "all"
                            ? new[] { "*.pcapng", "*.etl", "*.json" }
                            : new[] { "*.pcapng", "*.etl" };
                        foreach (var pat in pats)
                            foreach (var f in Directory.GetFiles(capDir, pat))
                            {
                                try
                                {
                                    var len = new FileInfo(f).Length;
                                    File.Delete(f);
                                    n++; bytes += len;
                                }
                                catch { }
                            }
                    }
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                    return;
                }
                Log.Write("score cleanup: scope=" + scope + " files=" + n);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["deleted"] = n,
                    ["mb"] = Math.Round(bytes / 1048576.0, 2),
                    ["scope"] = scope
                });
            });
        }

        private void Launch(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            ReadBody(ctx, body =>
            {
                if (Paths.GameRunning)
                {
                    TryJson(ctx, 409, new JsonObject { ["ok"] = false, ["error"] = "游戏已经在跑了", ["running"] = true });
                    return;
                }
                // start.bat 要起 amdaemon + 注入，慢的时候 30-60s 才出画面；这期间别让人连点
                var since = DateTime.Now - _lastLaunch;
                if (since.TotalSeconds < 90)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["starting"] = true,
                        ["error"] = "正在启动中（" + (int)since.TotalSeconds + "s）",
                        ["wait"] = (int)(90 - since.TotalSeconds)
                    });
                    return;
                }
                // 真正的启动入口是 binstart.bat：它要起 amdaemon、注入 chusanhook、
                // 切 1920x1080@120、退出后还原显示模式。直接拉 chusanApp.exe 是错的。
                var plan = LaunchCommand();
                if (plan.file == null)
                {
                    TryJson(ctx, 404, new JsonObject
                    {
                        ["ok"] = false,
                        ["need_locate"] = true,
                        ["error"] = "没找到 start.bat / chusanApp.exe",
                        ["game_bin"] = Paths.GameBin
                    });
                    return;
                }
                if (body["dry"] != null)
                {
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["dry"] = true,
                        ["file"] = plan.file,
                        ["workdir"] = plan.dir,
                        ["note"] = plan.note
                    });
                    return;
                }
                try
                {
                    // UseShellExecute 必须关掉才能注入环境变量：插件靠 CSK_INI 找到启动器里的 ini
                    //（游戏目录只剩 asi，不再放目录联接）
                    var isBat = plan.file.EndsWith(".bat", StringComparison.OrdinalIgnoreCase);
                    var psi = new ProcessStartInfo
                    {
                        FileName = isBat ? "cmd.exe" : plan.file,
                        Arguments = isBat ? ("/c \"" + plan.file + "\"") : "",
                        WorkingDirectory = plan.dir,
                        UseShellExecute = false
                    };
                    try { psi.Environment["CSK_INI"] = Paths.PluginIni; } catch { }
                    var proc = Process.Start(psi);
                    _lastLaunch = DateTime.Now;
                    Log.Write("launch " + plan.file + " pid=" + (proc == null ? 0 : proc.Id) + " (" + plan.note + ")");
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["pid"] = proc == null ? 0 : proc.Id,
                        ["file"] = plan.file,
                        ["note"] = plan.note,
                        ["at"] = DateTime.Now.ToString("HH:mm:ss")
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "启动失败：" + e.Message });
                }
            });
        }

        private static DateTime _lastLaunch = DateTime.MinValue;
        private static bool _displayAppliedByUs;   // 我们在启动前切过显示模式 → 游戏退出时还原

        /// <summary>启动入口：优先 bin\start.bat（含 amdaemon/inject/显示模式），退而求其次才是 chusanApp.exe。</summary>
        private static (string file, string dir, string note) LaunchCommand()
        {
            var bin = Paths.GameBin;
            var bat = System.IO.Path.Combine(bin, "start.bat");
            if (File.Exists(bat)) return (bat, bin, "start.bat");
            var nodbg = System.IO.Path.Combine(bin, "start_nodbg.bat");
            if (File.Exists(nodbg)) return (nodbg, bin, "start_nodbg.bat");
            var exe = Paths.FindChusan();
            if (exe != null) return (exe, System.IO.Path.GetDirectoryName(exe), "chusanApp.exe（没找到 start.bat，缺 amdaemon/inject）");
            return (null, bin, "");
        }

        private void Session(HttpListenerContext ctx)
        {
            // 真 token 在插件里；插件没起就退回本地占位码
            if (ctx.Request.Headers["X-Rotate"] != null)
            {
                try
                {
                    using (var http = new HttpClient { Timeout = TimeSpan.FromMilliseconds(900) })
                        http.PostAsync("http://127.0.0.1:8770/session/rotate", null).GetAwaiter().GetResult();
                }
                catch { }
                Paths.StateSet("session_token", NewToken());
            }

            var live = FetchJson("http://127.0.0.1:8770/session");
            string token;
            int paired, max;
            if (live != null)
            {
                token = live["token"]?.ToString() ?? "";
                paired = live["paired"] == null ? 0 : (int)live["paired"];
                max = live["max"] == null ? 2 : (int)live["max"];
            }
            else
            {
                token = Paths.StateGet("session_token");
                if (string.IsNullOrEmpty(token))
                {
                    token = NewToken();
                    Paths.StateSet("session_token", token);
                }
                paired = 0;
                max = 2;
            }

            var ip = LanIp();
            var mobile = MobileHost.Current;
            var mport = (mobile != null && mobile.Running) ? mobile.Port : 8770;
            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["token"] = token,
                ["paired"] = paired,
                ["connected"] = mobile != null ? mobile.Clients : 0,
                ["max"] = max,
                ["ip"] = ip,
                ["port"] = mport,
                ["plugin_port"] = 8770,
                ["url"] = "http://" + ip + ":" + mport + "/pair?k=" + token,
                ["live"] = live != null,
                ["mobile_host"] = mobile != null && mobile.Running
            });
        }

        private void Open(HttpListenerContext ctx, string method)
        {
            ReadBody(ctx, body =>
            {
                if (method != "POST")
                {
                    TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                    return;
                }
                var target = body["path"]?.ToString();
                if (string.IsNullOrWhiteSpace(target)) target = Paths.GameBin;
                try
                {
                    Process.Start(new ProcessStartInfo
                    {
                        FileName = "explorer.exe",
                        Arguments = "\"" + target + "\"",
                        UseShellExecute = true
                    });
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["path"] = target });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }

        /// <summary>
        /// 「启动游戏时」的分辨率其实是 bin\start.bat 里写死的 DISP_W/H/HZ（它自己 save→apply→restore）。
        /// 这里读写那三行，让启动器上的选择真正生效。
        /// </summary>
        private void DisplayBoot(HttpListenerContext ctx, string method)
        {
            var bat = System.IO.Path.Combine(Paths.GameBin, "start.bat");
            if (!File.Exists(bat))
            {
                TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "找不到 start.bat", ["expect"] = bat });
                return;
            }

            var text = IniFile.ReadAllText(bat);
            if (method == "GET")
            {
                var cur = DisplayModes.Current();
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["path"] = bat,
                    ["w"] = BootValue(text, "W"),
                    ["h"] = BootValue(text, "H"),
                    ["hz"] = BootValue(text, "HZ"),
                    ["current"] = cur
                });
                return;
            }

            ReadBody(ctx, body =>
            {
                int w = IntOf(body, "w", 0), h = IntOf(body, "h", 0), hz = IntOf(body, "hz", 0);
                bool enabled = true;
                try { if (body["enabled"] != null) enabled = body["enabled"].GetValue<bool>(); } catch { }
                if (!enabled)
                {
                    var cur = DisplayModes.Current();
                    if (cur == null)
                    {
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "读不到当前显示模式" });
                        return;
                    }
                    w = (int)cur["width"]; h = (int)cur["height"]; hz = (int)cur["hz"];
                }
                if (w < 640 || w > 7680 || h < 480 || h > 4320 || hz < 24 || hz > 360)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "分辨率/刷新率不合法" });
                    return;
                }

                var modes = DisplayModes.ModesFor(w, h);
                if (modes.Count > 0 && !modes.Contains(hz))
                {
                    var sup = new JsonArray();
                    foreach (var m in modes) sup.Add(m);
                    TryJson(ctx, 400, new JsonObject
                    {
                        ["ok"] = false,
                        ["error"] = w + "×" + h + " 不支持 " + hz + "Hz",
                        ["modes"] = sup
                    });
                    return;
                }

                // start.bat 也是游戏目录里的文件（改它才能改"启动时的分辨率"），同样要确认
                bool dbc = false;
                try { if (body["confirm"] != null) dbc = body["confirm"].GetValue<bool>(); } catch { }
                if (!dbc)
                {
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["file"] = bat,
                        ["backup"] = BackupStore.PathFor(bat, ".bak-display"),
                        ["from"] = new JsonObject
                        {
                            ["w"] = BootValue(text, "W"), ["h"] = BootValue(text, "H"), ["hz"] = BootValue(text, "HZ")
                        },
                        ["to"] = new JsonObject { ["w"] = w, ["h"] = h, ["hz"] = hz },
                        ["error"] = "这会改写游戏目录里 start.bat 的分辨率设置，需要显式确认"
                    });
                    return;
                }

                var newText = SetBootValue(SetBootValue(SetBootValue(text, "W", w), "H", h), "HZ", hz);
                try
                {
                    BackupStore.Ensure(bat, ".bak-display");   // 备份进 <data>\backups\
                    IniFile.WriteAtomic(bat, newText);
                    GameDir.Note(bat, "启动分辨率：" + w + "x" + h + "@" + hz);
                    Log.Write("display boot -> " + w + "x" + h + "@" + hz + (enabled ? "" : " (auto off: 用当前模式)"));
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = "写 start.bat 失败：" + e.Message });
                    return;
                }

                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true, ["w"] = w, ["h"] = h, ["hz"] = hz, ["enabled"] = enabled, ["path"] = bat
                });
            });
        }

        private static int BootValue(string text, string key)
        {
            var m = System.Text.RegularExpressions.Regex.Match(text,
                "set\\s+\"DISP_" + key + "=(\\d+)\"", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (!m.Success) return 0;
            int v;
            return int.TryParse(m.Groups[1].Value, out v) ? v : 0;
        }

        private static string SetBootValue(string text, string key, int value)
        {
            // 注意用 ${1}：写成 "$1" + 2560 会被当成 $12560 这种组引用，把整行吃掉
            var outText = System.Text.RegularExpressions.Regex.Replace(text,
                "(set\\s+\"DISP_" + key + "=)(\\d+)",
                "${1}" + value.ToString(System.Globalization.CultureInfo.InvariantCulture),
                System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            // 兜底：改完必须还能找到这一行，否则别写
            if (outText.IndexOf("DISP_" + key + "=", StringComparison.Ordinal) < 0)
                throw new InvalidOperationException("改写 DISP_" + key + " 失败，已放弃写入");
            return outText;
        }

        private static string StartBatPath()
        {
            try
            {
                var p = System.IO.Path.Combine(Paths.GameBin, "start.bat");
                return File.Exists(p) ? p : null;
            }
            catch { return null; }
        }

        /// <summary>读 start.bat 里的 DISP_W / DISP_H / DISP_HZ。</summary>
        private static JsonObject ReadStartBatDisplay(string path)
        {
            int w = 0, h = 0, hz = 0;
            try
            {
                foreach (var raw in File.ReadAllLines(path))
                {
                    var line = raw.Trim();
                    int eq = line.LastIndexOf('=');
                    if (eq < 0) continue;
                    var val = line.Substring(eq + 1).Trim().Trim('"');
                    if (line.StartsWith("set \"DISP_W=", StringComparison.OrdinalIgnoreCase)) int.TryParse(val, out w);
                    else if (line.StartsWith("set \"DISP_H=", StringComparison.OrdinalIgnoreCase)) int.TryParse(val, out h);
                    else if (line.StartsWith("set \"DISP_HZ=", StringComparison.OrdinalIgnoreCase)) int.TryParse(val, out hz);
                }
            }
            catch { }
            return new JsonObject { ["w"] = w, ["h"] = h, ["hz"] = hz };
        }

        /// <summary>改 start.bat 的三行；先备份 .bak-display。</summary>
        private static bool WriteStartBatDisplay(string path, int w, int h, int hz, out string error)
        {
            error = "";
            try
            {
                BackupStore.Ensure(path, ".bak-display");
                var lines = new System.Collections.Generic.List<string>(File.ReadAllLines(path));
                int hitW = -1, hitH = -1, hitZ = -1;
                for (int i = 0; i < lines.Count; i++)
                {
                    var t = lines[i].Trim();
                    if (t.StartsWith("set \"DISP_W=", StringComparison.OrdinalIgnoreCase)) hitW = i;
                    else if (t.StartsWith("set \"DISP_H=", StringComparison.OrdinalIgnoreCase)) hitH = i;
                    else if (t.StartsWith("set \"DISP_HZ=", StringComparison.OrdinalIgnoreCase)) hitZ = i;
                }
                if (hitW < 0 || hitH < 0 || hitZ < 0)
                {
                    error = "start.bat 里没找到 DISP_W / DISP_H / DISP_HZ 三行";
                    return false;
                }
                lines[hitW] = "set \"DISP_W=" + w + "\"";
                lines[hitH] = "set \"DISP_H=" + h + "\"";
                lines[hitZ] = "set \"DISP_HZ=" + hz + "\"";
                File.WriteAllLines(path, lines);
                return true;
            }
            catch (Exception e) { error = e.Message; return false; }
        }

        /// <summary>启动时用的显示目标：优先读 start.bat（真值），没有再退回 state。</summary>
        private static JsonObject DisplayTargetJson()
        {
            int w, h, hz;
            int.TryParse(Paths.StateGet("display_w"), out w);
            int.TryParse(Paths.StateGet("display_h"), out h);
            int.TryParse(Paths.StateGet("display_hz"), out hz);
            if (w <= 0) w = 1920;
            if (h <= 0) h = 1080;
            if (hz <= 0) hz = 120;
            var bat = StartBatPath();
            if (bat != null)
            {
                var bd = ReadStartBatDisplay(bat);
                int bw = IntOf(bd, "w", 0), bh = IntOf(bd, "h", 0), bhz = IntOf(bd, "hz", 0);
                if (bw > 0) w = bw;
                if (bh > 0) h = bh;
                if (bhz > 0) hz = bhz;
            }
            return new JsonObject
            {
                ["w"] = w,
                ["h"] = h,
                ["hz"] = hz,
                ["auto"] = true,          // 由 start.bat 控制，恒为 true
                ["source"] = bat != null ? "start.bat" : "state"
            };
        }

        private void Display(HttpListenerContext ctx, string method)
        {
            if (method == "GET")
            {
                var cur = DisplayModes.Current();
                var q = ctx.Request.QueryString;
                int w = int.TryParse(q["w"] ?? "", out var ww) ? ww : (cur == null ? 1920 : (int)cur["width"]);
                int h = int.TryParse(q["h"] ?? "", out var hh) ? hh : (cur == null ? 1080 : (int)cur["height"]);
                var modes = new JsonArray();
                foreach (var hz in DisplayModes.ModesFor(w, h)) modes.Add(hz);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["current"] = cur,
                    ["modes"] = modes,
                    ["saved"] = DisplayModes.HasSaved,
                    ["target"] = DisplayTargetJson()
                });
                return;
            }

            ReadBody(ctx, body =>
            {
                var act = body["action"]?.ToString();
                if (act == "apply")
                {
                    DisplayModes.Save();
                    int w = IntOf(body, "w", 1920), h = IntOf(body, "h", 1080), hz = IntOf(body, "hz", 120);
                    bool ok = DisplayModes.Apply(w, h, hz, out var msg);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = ok, ["msg"] = msg });
                    return;
                }
                if (act == "restore")
                {
                    bool ok = DisplayModes.Restore(out var msg);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = ok, ["msg"] = msg });
                    return;
                }
                if (act == "target")
                {
                    // 「启动游戏时切到哪套」= 改 <bin>\start.bat 里的 DISP_W / DISP_H / DISP_HZ。
                    // 这是对游戏目录的写入，必须先预演再确认。
                    int tw = IntOf(body, "w", 1920), th = IntOf(body, "h", 1080), thz = IntOf(body, "hz", 120);
                    var bat = StartBatPath();
                    if (bat == null) { TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "找不到 start.bat" }); return; }
                    var before = ReadStartBatDisplay(bat);
                    bool confirm = body["confirm"] != null && Bool(body["confirm"]);
                    if (!confirm)
                    {
                        TryJson(ctx, 409, new JsonObject
                        {
                            ["ok"] = false,
                            ["needs_confirm"] = true,
                            ["path"] = bat,
                            ["backup"] = bat + ".bak-display",
                            ["from"] = before,
                            ["to"] = new JsonObject { ["w"] = tw, ["h"] = th, ["hz"] = thz }
                        });
                        return;
                    }
                    if (!WriteStartBatDisplay(bat, tw, th, thz, out var werr))
                    {
                        TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = werr });
                        return;
                    }
                    Paths.StateSet("display_w", tw.ToString());
                    Paths.StateSet("display_h", th.ToString());
                    Paths.StateSet("display_hz", thz.ToString());
                    Log.Write("display: start.bat -> " + tw + "x" + th + "@" + thz);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["target"] = DisplayTargetJson(), ["path"] = bat });
                    return;
                }
                if (act == "save")
                {
                    var saved = DisplayModes.Save();
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["saved"] = saved });
                    return;
                }
                TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "未知动作" });
            });
        }

        private static long _songCheckAt = long.MinValue;
        private static int _songXmlFiles = -1;
        private static int _songTsvSongs = -1;

        /// <summary>
        /// 曲库「完整度」检查：每个启动器进程只算一次，之后一直复用。
        /// 不做定时刷新 —— 曲库只在「游戏被更新过」或「用户点同步」时才会变，
        /// 后台每隔几分钟重扫 640 个 XML 纯属浪费。要重算就带 force（点同步后）。
        /// </summary>
        private static volatile bool _songCheckRunning;

        private static void EnsureSongCheck(bool force = false)
        {
            if (!force && _songXmlFiles >= 0) return;
            if (_songCheckRunning) return;
            _songCheckRunning = true;
            // 后台算：要读 600 多个小 XML（约 0.5s），不能挂在页面请求上。
            Task.Run(() =>
            {
                try
                {
                    var songs = SongDb.Scan(Paths.GameBin, out _);
                    var tsv = System.IO.Path.Combine(Paths.PluginDataDir, "music_db.tsv");
                    _songTsvSongs = File.Exists(tsv) ? SongDb.LoadTsv(tsv).Count : 0;
                    _songXmlFiles = songs.Count;
                    _songCheckAt = Environment.TickCount64;
                }
                catch { _songXmlFiles = -1; _songTsvSongs = -1; }
                finally { _songCheckRunning = false; }
            });
        }

        /// <summary>
        /// 曲库同步：把游戏目录里「一首歌一个」的 Music.xml 解析成 music_db.tsv。
        /// 只读游戏目录；只写启动器自己的数据目录；写之前把旧的留成 .bak。
        /// 不确认不动磁盘 —— 先回一份计划（有多少个 Music.xml、要写到哪）。
        /// </summary>
        private void SongdbSync(HttpListenerContext ctx, string method)
        {
            if (method != "POST")
            {
                TryJson(ctx, 405, new JsonObject { ["ok"] = false, ["error"] = "只接受 POST" });
                return;
            }
            var dataDir = Paths.PluginDataDir;
            var tsv = System.IO.Path.Combine(dataDir, "music_db.tsv");

            ReadBody(ctx, body =>
            {
                bool confirm = false;
                try { if (body["confirm"] != null) confirm = body["confirm"].GetValue<bool>(); } catch { }

                if (!confirm)
                {
                    // 这里以前会先 SongDb.Scan 一遍（只为报"读了几个文件"），
                    // 2300+ 首的目录能把 5 秒超时直接跑穿 —— 确认卡只需要知道"要扫一遍"。
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["from"] = Paths.GameBinExists ? Paths.GameBin : "",
                        ["to"] = tsv,
                        ["note"] = "确认后会遍历游戏目录里的 Music.xml"
                    });
                    return;
                }

                var songs = SongDb.Scan(Paths.GameBin, out var scanned);
                if (songs.Count == 0)
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "解析出来 0 首，没写入" });
                    return;
                }
                string backup = null;
                try
                {
                    Directory.CreateDirectory(dataDir);
                    if (File.Exists(tsv))
                    {
                        backup = tsv + ".bak-" + DateTime.Now.ToString("yyyyMMdd-HHmmss");
                        File.Copy(tsv, backup, true);
                    }
                    int n = SongDb.WriteTsv(songs, tsv);
                    EnsureSongCheck(true);
                    TryJson(ctx, 200, new JsonObject
                    {
                        ["ok"] = true,
                        ["songs"] = n,
                        ["files"] = scanned,
                        ["path"] = tsv,
                        ["backup"] = backup
                    });
                }
                catch (Exception e)
                {
                    TryJson(ctx, 500, new JsonObject { ["ok"] = false, ["error"] = e.Message });
                }
            });
        }
        /// <summary>
        /// 曲库查询：关键词（id / 曲名 / 曲师）+ 版本、分类、难度、等级区间筛选 + 排序。
        /// 只读本地 music_db.tsv，不碰游戏目录。
        /// </summary>
        private void SongdbSearch(HttpListenerContext ctx)
        {
            var qs = ctx.Request.QueryString;
            string Param(string k) => (qs[k] ?? "").Trim();

            var q = Param("q");
            var genre = Param("genre");
            var version = Param("version");
            var level = Param("level");
            var sort = Param("sort");
            int diff = -1, limit = 50, offset = 0;
            double min = 0, max = 0;
            int.TryParse(Param("diff"), out diff);
            int.TryParse(Param("limit"), out limit);
            int.TryParse(Param("offset"), out offset);
            double.TryParse(Param("min"), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out min);
            double.TryParse(Param("max"), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out max);
            if (limit < 1) limit = 50;
            if (limit > 300) limit = 300;
            if (offset < 0) offset = 0;
            if (diff < -1 || diff > 5) diff = -1;

            var tsv = System.IO.Path.Combine(Paths.PluginDataDir, "music_db.tsv");
            bool exists = File.Exists(tsv);
            var all = exists ? SongDb.LoadTsv(tsv) : new List<SongDb.Song>();

            var matched = new List<SongDb.Song>();
            foreach (var s in all)
            {
                if (genre.Length > 0 && !string.Equals(s.Genre ?? "", genre, StringComparison.OrdinalIgnoreCase)) continue;
                if (version.Length > 0 && !string.Equals(s.Version ?? "", version, StringComparison.OrdinalIgnoreCase)) continue;
                if (level.Length > 0)
                {
                    bool any = false;
                    for (int i = 0; i < 6; i++)
                        if (SongDb.LevelLabel(s.Diff[i]) == level) { any = true; break; }
                    if (!any) continue;
                }
                if (diff >= 0)
                {
                    var lv = s.Diff[diff];
                    if (lv <= 0) continue;
                    if (min > 0 && lv < min) continue;
                    if (max > 0 && lv > max) continue;
                }
                if (q.Length > 0)
                {
                    bool hit = s.Id.ToString().Contains(q)
                        || (s.Title ?? "").IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0
                        || (s.Artist ?? "").IndexOf(q, StringComparison.OrdinalIgnoreCase) >= 0;
                    if (!hit) continue;
                }
                matched.Add(s);
            }

            if (sort == "title")
                matched.Sort((a, b) => string.Compare(a.Title, b.Title, StringComparison.OrdinalIgnoreCase));
            else if (sort == "level")
            {
                // 不指定难度时按"这首歌最难的定数"排
                double MaxOf(SongDb.Song x)
                {
                    double m = 0;
                    foreach (var d in x.Diff) if (d > m) m = d;
                    return m;
                }
                matched.Sort((a, b) =>
                {
                    var va = MaxOf(a); var vb = MaxOf(b);
                    return va != vb ? vb.CompareTo(va) : a.Id.CompareTo(b.Id);
                });
            }
            else
                matched.Sort((a, b) => a.Id.CompareTo(b.Id));

            var items = new JsonArray();
            for (int i = offset; i < matched.Count && items.Count < limit; i++)
            {
                var s = matched[i];
                var diffs = new JsonArray();
                foreach (var d in s.Diff) diffs.Add(d);
                items.Add(new JsonObject
                {
                    ["id"] = s.Id,
                    ["title"] = s.Title ?? "",
                    ["artist"] = s.Artist ?? "",
                    ["genre"] = s.Genre ?? "",
                    ["version"] = s.Version ?? "",
                    ["diffs"] = diffs
                });
            }

            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["exists"] = exists,
                ["total"] = matched.Count,      // 命中多少（用于翻页/提示）
                ["all"] = all.Count,            // 曲库总共多少
                ["offset"] = offset,
                ["limit"] = limit,
                ["q"] = q,
                ["items"] = items
            });
        }

        /// <summary>"14+" → 14.5，用来给等级排序。</summary>
        private static double LabelValue(string label)
        {
            if (string.IsNullOrEmpty(label)) return 0;
            bool plus = label.EndsWith("+", StringComparison.Ordinal);
            int n;
            if (!int.TryParse(plus ? label.Substring(0, label.Length - 1) : label, out n)) return 0;
            return plus ? n + 0.5 : n;
        }

        /// <summary>曲库筛选用的可选项：有哪些版本、哪些分类、哪些等级。空库也回空数组，不报错。</summary>
        private void SongdbMeta(HttpListenerContext ctx)
        {
            var tsv = System.IO.Path.Combine(Paths.PluginDataDir, "music_db.tsv");
            bool exists = File.Exists(tsv);
            var all = exists ? SongDb.LoadTsv(tsv) : new List<SongDb.Song>();

            var genres = new SortedSet<string>(StringComparer.OrdinalIgnoreCase);
            var versionSet = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var s in all)
            {
                if (!string.IsNullOrWhiteSpace(s.Genre)) genres.Add(s.Genre.Trim());
                if (!string.IsNullOrWhiteSpace(s.Version)) versionSet.Add(s.Version.Trim());
            }
            // 按版本新旧排（CHUNITHM → MATE），不要按字母排
            var versions = new List<string>(versionSet);
            versions.Sort((a, b) =>
            {
                var ia = SongDb.VersionIndex(a);
                var ib = SongDb.VersionIndex(b);
                return ia != ib ? ia.CompareTo(ib) : string.Compare(a, b, StringComparison.OrdinalIgnoreCase);
            });

            // 等级用"玩家看得到的写法"：13 / 13+ / 14 …
            var seen = new HashSet<string>();
            var levelSet = new List<string>();
            foreach (var s in all)
                for (int i = 0; i < 6; i++)
                {
                    var lab = SongDb.LevelLabel(s.Diff[i]);
                    if (lab.Length > 0 && seen.Add(lab)) levelSet.Add(lab);
                }
            levelSet.Sort((a, b) => LabelValue(a).CompareTo(LabelValue(b)));

            var gArr = new JsonArray();
            foreach (var x in genres) gArr.Add(x);
            var vArr = new JsonArray();
            foreach (var x in versions) vArr.Add(x);
            var levelsArr = new JsonArray();
            foreach (var x in levelSet) levelsArr.Add(x);

            TryJson(ctx, 200, new JsonObject
            {
                ["ok"] = true,
                ["exists"] = exists,
                ["count"] = all.Count,
                ["genres"] = gArr,
                ["versions"] = vArr,
                ["levels"] = levelsArr
            });
        }

        private void Patch(HttpListenerContext ctx, string method)
        {
            if (method == "GET")
            {
                TryJson(ctx, 200, PatchEngine.Status());
                return;
            }
            ReadBody(ctx, body =>
            {
                var act = body["action"]?.ToString();
                if (act == "locate")
                {
                    var p = (body["path"]?.ToString() ?? "").Trim().Trim('"');
                    if (p.Length == 0 || !File.Exists(p))
                    {
                        TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "这个路径下没有文件" });
                        return;
                    }
                    Paths.StateSet("chusan_path", p);
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["path"] = p });
                    return;
                }
                // 改的是 chusanApp.exe 本体，必须先让用户看到"改哪个文件、改哪几处、怎么还原"
                var confirm = body["confirm"]?.GetValue<bool>() ?? false;
                if (!confirm)
                {
                    var st = PatchEngine.Status();
                    var exe = st["exe"]?.ToString();
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["exe"] = exe ?? "",
                        ["backup"] = (exe ?? "") + ".bak_chunipatch",
                        ["action"] = act ?? "",
                        ["sel"] = body["sel"] == null ? null : JsonNode.Parse(body["sel"].ToJsonString()),
                        ["revert"] = "点「还原备份」会用 chusanApp.exe.bak_chunipatch 覆盖回来",
                        ["error"] = "这会改写 chusanApp.exe 本体，需要显式确认"
                    });
                    return;
                }
                var sel = body["sel"] as JsonObject;
                var res = PatchEngine.Apply(sel, act == "revert");
                GameDir.Note(Paths.FindChusan() ?? "", act == "revert" ? "补丁：还原备份" : "补丁：改写 chusanApp.exe");
                TryJson(ctx, 200, res);
            });
        }

        private void Segatools(HttpListenerContext ctx, string method)
        {
            var ini = Paths.FindSegatools();
            if (method == "GET")
            {
                if (ini == null)
                {
                    TryJson(ctx, 404, new JsonObject
                    {
                        ["ok"] = false,
                        ["need_locate"] = true,
                        ["hint"] = "游戏目录里没有 segatools.ini，请手动指定",
                        ["game_bin"] = Paths.GameBin
                    });
                    return;
                }
                TryJson(ctx, 200, IniFile.ToJson(ini));
                return;
            }

            ReadBody(ctx, body =>
            {
                if (ini == null || !File.Exists(ini))
                {
                    TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "找不到 segatools.ini" });
                    return;
                }
                // segatools.ini 是游戏目录里的文件，改它必须让用户看到"改哪个文件、改哪几项、备份在哪"
                bool sgc = false;
                try { if (body["confirm"] != null) sgc = body["confirm"].GetValue<bool>(); } catch { }
                if (!sgc)
                {
                    var keys = new JsonArray();
                    if (body["changes"] is JsonObject ch0) foreach (var kv in ch0) keys.Add(kv.Key + " = " + (kv.Value?.ToString() ?? ""));
                    TryJson(ctx, 409, new JsonObject
                    {
                        ["ok"] = false,
                        ["needs_confirm"] = true,
                        ["file"] = ini,
                        ["backup"] = BackupStore.PathFor(ini, ".bak"),
                        ["changes"] = keys,
                        ["restore"] = body["restore"] != null && body["restore"].ToString() == "true",
                        ["error"] = "这会改写游戏目录里的 segatools.ini，需要显式确认"
                    });
                    return;
                }

                if (body["restore"] != null && (bool)body["restore"])
                {
                    var bak = BackupStore.Existing(ini, ".bak");
                    if (bak == null || !File.Exists(bak))
                    {
                        TryJson(ctx, 404, new JsonObject { ["ok"] = false, ["error"] = "没有备份文件" });
                        return;
                    }
                    File.Copy(bak, ini, true);
                    GameDir.Note(ini, "segatools：还原备份");
                    TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["restored"] = true, ["from"] = bak });
                    return;
                }

                var changes = new Dictionary<string, string>(StringComparer.Ordinal);
                if (body["changes"] is JsonObject ch)
                    foreach (var kv in ch) changes[kv.Key] = kv.Value?.ToString() ?? "";

                List<string> added;
                var applied = IniFile.Save(ini, changes, out added);
                GameDir.Note(ini, "segatools：写入 " + changes.Count + " 项");
                var arr = new JsonArray();
                foreach (var a in applied) arr.Add(a);
                TryJson(ctx, 200, new JsonObject
                {
                    ["ok"] = true,
                    ["applied"] = arr,
                    ["backup"] = BackupStore.PathFor(ini, ".bak"),
                    ["at"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss")
                });
            });
        }

        private void SegatoolsLocate(HttpListenerContext ctx, string method)
        {
            ReadBody(ctx, body =>
            {
                var p = (body["path"]?.ToString() ?? "").Trim().Trim('"');
                if (p.Length == 0 || !File.Exists(p))
                {
                    TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "这个路径下没有文件" });
                    return;
                }
                Paths.StateSet("segatools_path", p);
                TryJson(ctx, 200, new JsonObject { ["ok"] = true, ["path"] = p });
            });
        }

        private void SegatoolsPresets(HttpListenerContext ctx, string method)
        {
            if (method == "GET")
            {
                var want = (ctx.Request.QueryString["name"] ?? "").Trim();
                var res = want.Length > 0 ? SegaPresets.Get(want) : SegaPresets.List();
                int code = 200;
                var cnode = res["code"];
                if (cnode != null) { try { code = cnode.GetValue<int>(); } catch { } res.Remove("code"); }
                TryJson(ctx, code, res);
                return;
            }

            ReadBody(ctx, body =>
            {
                var act = (body["action"]?.ToString() ?? "").Trim();
                var res = SegaPresets.Action(act, body);
                int code = 200;
                var cnode = res["code"];
                if (cnode != null) { try { code = cnode.GetValue<int>(); } catch { } res.Remove("code"); }
                TryJson(ctx, code, res);
            });
        }

        // ---------------- 静态文件 ----------------

        private static readonly Dictionary<string, string> Mime = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            { ".html", "text/html; charset=utf-8" },
            { ".css", "text/css; charset=utf-8" },
            { ".js", "application/javascript; charset=utf-8" },
            { ".json", "application/json; charset=utf-8" },
            { ".png", "image/png" },
            { ".jpg", "image/jpeg" },
            { ".jpeg", "image/jpeg" },
            { ".webp", "image/webp" },
            { ".svg", "image/svg+xml" },
            { ".ico", "image/x-icon" },
            { ".woff2", "font/woff2" },
            { ".txt", "text/plain; charset=utf-8" }
        };

        private void ServeFile(HttpListenerContext ctx, string root, string rel)
        {
            rel = Uri.UnescapeDataString(rel).Replace('/', Path.DirectorySeparatorChar);
            var full = Path.GetFullPath(Path.Combine(root, rel));
            if (!full.StartsWith(Path.GetFullPath(root), StringComparison.OrdinalIgnoreCase))
            {
                TryText(ctx, 403, "forbidden");
                return;
            }
            if (!File.Exists(full))
            {
                TryText(ctx, 404, "not found: " + rel);
                return;
            }

            var ext = Path.GetExtension(full);
            string type;
            if (!Mime.TryGetValue(ext, out type)) type = "application/octet-stream";

            byte[] bytes;
            if (ext.Equals(".html", StringComparison.OrdinalIgnoreCase))
            {
                var html = File.ReadAllText(full);
                if (Path.GetFileName(full).Equals("launcher.html", StringComparison.OrdinalIgnoreCase))
                    html = ShellTransform(html);
                bytes = new UTF8Encoding(false).GetBytes(html);
            }
            else
            {
                bytes = File.ReadAllBytes(full);
            }

            var res = ctx.Response;
            res.StatusCode = 200;
            res.ContentType = type;
            res.Headers["Cache-Control"] = "no-store, no-cache, must-revalidate";
            res.ContentLength64 = bytes.Length;
            try { res.OutputStream.Write(bytes, 0, bytes.Length); } catch { }
            try { res.OutputStream.Close(); } catch { }
        }

        /// <summary>
        /// 只对启动器窗口做这一次注入：摘掉调试工具条，挂上 app.css / app.js。
        /// design/launcher.html 本身保持干净，浏览器预览仍然是原样。
        /// </summary>
        private static string ShellTransform(string html)
        {
            html = html.Replace("<link rel=\"stylesheet\" href=\"dev.css\">", "");
            html = html.Replace("<script src=\"dev.js\"></script>", "");
            html = html.Replace("</head>",
                "<link rel=\"stylesheet\" href=\"/ui-shell/app.css\">\n</head>");
            html = html.Replace("</body>",
                "<script>window.__CSK_TOKEN='" + ApiToken + "';</script>\n" +
                "<script src=\"/ui-shell/app.js\"></script>\n</body>");
            return html;
        }

        // ---------------- 小工具 ----------------

        private static string NewToken()
        {
            var sb = new StringBuilder();
            var rnd = new Random();
            const string hex = "0123456789abcdef";
            for (int i = 0; i < 16; i++) sb.Append(hex[rnd.Next(hex.Length)]);
            return sb.ToString();
        }

        /// <summary>
        /// 手机能连上的地址。跟插件 /net/info 用同一套跳过规则：
        /// 127/169.254/198.18-19(代理 TUN)/172.17(docker)/10.211(VMware) 以及
        /// 名字里带 tap/tun/virtual/clash/wireguard/vpn 的网卡都不算。
        /// </summary>
        public static string LanIp()
        {
            // 本机真实存在的 IPv4（用来校验插件给的地址；插件有时会报一个本机根本没有的网段）
            var localIps = new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                foreach (var ni in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
                    foreach (var ua in ni.GetIPProperties().UnicastAddresses)
                        if (ua.Address.AddressFamily == AddressFamily.InterNetwork)
                            localIps.Add(ua.Address.ToString());
            }
            catch { }

            // 插件在跑就听它的推荐值，但必须是本机真有的地址——否则手机拿到一个连不上的 IP
            var info = FetchJson("http://127.0.0.1:8770/net/info");
            if (info != null && info["lan"] is JsonArray lan && lan.Count > 0)
            {
                foreach (var item in lan)
                {
                    var ip0 = item?["ip"]?.ToString();
                    if (string.IsNullOrEmpty(ip0) || ip0 == "127.0.0.1") continue;
                    if (localIps.Contains(ip0)) return ip0;
                    Log.Write("lan ip from plugin ignored (not local): " + ip0);
                }
            }

            string best = null;
            int bestScore = int.MaxValue;
            try
            {
                foreach (var ni in System.Net.NetworkInformation.NetworkInterface.GetAllNetworkInterfaces())
                {
                    if (ni.OperationalStatus != System.Net.NetworkInformation.OperationalStatus.Up) continue;
                    if (ni.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Loopback) continue;
                    var name = (ni.Name + " " + ni.Description).ToLowerInvariant();
                    bool virtualCard = false;
                    foreach (var bad in new[] { "tap", "tun", "virtual", "clash", "wireguard", "vpn", "vmware", "loopback", "vethernet" })
                        if (name.Contains(bad)) { virtualCard = true; break; }
                    if (virtualCard) continue;

                    foreach (var ua in ni.GetIPProperties().UnicastAddresses)
                    {
                        if (ua.Address.AddressFamily != AddressFamily.InterNetwork) continue;
                        var ip = ua.Address.ToString();
                        if (ip.StartsWith("127.") || ip.StartsWith("169.254.")) continue;
                        if (ip.StartsWith("198.18.") || ip.StartsWith("198.19.")) continue;
                        if (ip.StartsWith("172.17.")) continue;
                        if (ip.StartsWith("10.211.")) continue;

                        int score = ip.StartsWith("192.168.") ? 0
                            : ip.StartsWith("10.") ? 1
                            : ip.StartsWith("172.") ? 2 : 3;
                        // 有默认网关的才是"真网卡"（Wi-Fi/以太网）；VMware/Hyper-V 的虚拟网段通常没有网关
                        bool hasGw = false;
                        try
                        {
                            foreach (var g in ni.GetIPProperties().GatewayAddresses)
                                if (g.Address != null && g.Address.AddressFamily == AddressFamily.InterNetwork &&
                                    !g.Address.Equals(IPAddress.Any)) { hasGw = true; break; }
                        }
                        catch { }
                        if (hasGw) score -= 3;
                        if (ni.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Wireless80211 ||
                            ni.NetworkInterfaceType == System.Net.NetworkInformation.NetworkInterfaceType.Ethernet) score -= 1;
                        if (score < bestScore) { bestScore = score; best = ip; }
                    }
                }
            }
            catch (Exception e) { Log.Write("lan ip enum failed: " + e.Message); }

            if (best != null) return best;

            try
            {
                using (var sk = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp))
                {
                    sk.Connect("8.8.8.8", 80);
                    return ((IPEndPoint)sk.LocalEndPoint).Address.ToString();
                }
            }
            catch { return "127.0.0.1"; }
        }

        // 插件没起时，连 127.0.0.1:8770 在这台机器上要卡 ~1 秒（没有 RST，纯超时）。
        // /api/status 每 2 秒被轮询一次，不能每次都去撞这堵墙：结果缓存 4 秒。
        private static long _pluginProbeAt = long.MinValue;
        private static JsonObject _pluginProbe;

        // 插件离线时连 127.0.0.1:8770 不是 RST 而是纯超时（要等满 HttpClient 的 700ms）。
        // /api/status 再慢也要 2~4 秒来一次，串起来就把面板拖到 0.7s；所以这里和 RefreshAsi 一样：
        // 抢不到锁直接用上次结果，掉线后 2s→4s→8s→…→30s 退避，成功立刻复位。
        private static long _pluginProbeDownUntil;
        private static int _pluginProbeBackoff = 2000;
        private static readonly object PluginProbeLock = new object();

        // 发布包自带的插件版本：pack.cmd 把 src/main.cpp 的 app.version 写进 plugin\VERSION。
        // 只用来对账，读一次就缓存。
        private static string _pluginExpected;
        private static bool _pluginExpectedRead;

        /// 游戏目录里的 asi 是不是"别的启动器装的"（哈希与本包不同，或台账记的启动器目录不是我们）
        private static bool AsiForeign()
        {
            try
            {
                var bin = Paths.GameBin;
                if (string.IsNullOrEmpty(bin)) return false;
                var asi = System.IO.Path.Combine(bin, "chunithm_streamkit.asi");
                if (!File.Exists(asi)) return false;
                var ledgerPath = System.IO.Path.Combine(Paths.ExeDir, "data", "install.json");
                string mine = "";
                try
                {
                    var pkg = System.IO.Path.Combine(Paths.ExeDir, "plugin", "chunithm_streamkit.asi");
                    if (File.Exists(pkg)) mine = Sha12(pkg);
                }
                catch { }
                string ledgerSha = null, ledgerDir = null;
                try
                {
                    if (File.Exists(ledgerPath))
                    {
                        var j = JsonNode.Parse(File.ReadAllText(ledgerPath)) as JsonObject;
                        ledgerSha = j?["asi_sha256"]?.ToString();
                        ledgerDir = j?["launcher_dir"]?.ToString();
                    }
                }
                catch { }
                // 台账记的是"哪一份启动器装的"：只有它明确指向别的目录，才算被别人装过。
                // 哈希不同只是"我们发布了新版本"，交给版本对账/更新流程，不弹接管确认。
                if (!string.IsNullOrEmpty(ledgerDir))
                    return !string.Equals(System.IO.Path.GetFullPath(ledgerDir),
                                          System.IO.Path.GetFullPath(Paths.ExeDir), StringComparison.OrdinalIgnoreCase);
                if (!string.IsNullOrEmpty(ledgerSha)) return false;   // 老台账（无目录）：当成自己装的
                var actual = Sha12(asi);
                return !string.IsNullOrEmpty(mine) && !string.Equals(mine, actual, StringComparison.OrdinalIgnoreCase);
            }
            catch { return false; }
        }

        private static string Sha12(string path)
        {
            try
            {
                using (var sha = System.Security.Cryptography.SHA256.Create())
                using (var fs = File.OpenRead(path))
                {
                    var h = sha.ComputeHash(fs);
                    var sb = new System.Text.StringBuilder();
                    for (int i = 0; i < 6; i++) sb.Append(h[i].ToString("x2"));
                    return sb.ToString();
                }
            }
            catch { return ""; }
        }

        private static string PluginExpectedVersion()
        {
            if (_pluginExpectedRead) return _pluginExpected;
            _pluginExpectedRead = true;
            try
            {
                var p = System.IO.Path.Combine(Paths.ExeDir, "plugin", "VERSION");
                if (File.Exists(p))
                    foreach (var line in File.ReadAllLines(p))
                        if (!string.IsNullOrWhiteSpace(line)) { _pluginExpected = line.Trim(); break; }
            }
            catch { }
            return _pluginExpected;
        }

        private static JsonObject ProbePlugin(bool force = false)
        {
            long now = Environment.TickCount64;
            if (!force && _pluginProbeAt != long.MinValue && now - _pluginProbeAt < 4000)
                return _pluginProbe;
            if (!Monitor.TryEnter(PluginProbeLock)) return _pluginProbe;
            try
            {
                now = Environment.TickCount64;
                if (!force && _pluginProbeAt != long.MinValue && now - _pluginProbeAt < 4000)
                    return _pluginProbe;
                if (!force && now < _pluginProbeDownUntil) return _pluginProbe;
                _pluginProbeAt = now;
                var r = FetchJson("http://127.0.0.1:8770/health");
                _pluginProbe = r;
                if (r == null)
                {
                    _pluginProbeDownUntil = now + _pluginProbeBackoff;
                    _pluginProbeBackoff = Math.Min(30000, _pluginProbeBackoff * 2);
                }
                else
                {
                    _pluginProbeBackoff = 2000;
                    _pluginProbeDownUntil = 0;
                }
                return _pluginProbe;
            }
            finally { Monitor.Exit(PluginProbeLock); }
        }

        // /diag 只在体检时问；和 /health 共用同一份 4 秒缓存，避免连续两次各卡 1 秒
        private static JsonObject ProbeDiag()
        {
            var health = ProbePlugin();
            if (health == null) return null;
            return ProbeRaw("http://127.0.0.1:8770/diag");
        }

        private static long _rawProbeAt = long.MinValue;
        private static JsonObject _rawProbe;
        private static JsonObject ProbeRaw(string url)
        {
            long now = Environment.TickCount64;
            if (_rawProbeAt != long.MinValue && now - _rawProbeAt < 4000) return _rawProbe;
            _rawProbeAt = now;
            _rawProbe = FetchJson(url);
            return _rawProbe;
        }

        private static JsonObject FetchJson(string url)
        {
            try
            {
                var text = Http.GetStringAsync(url).GetAwaiter().GetResult();
                var node = JsonNode.Parse(text);
                return node as JsonObject;
            }
            catch { return null; }
        }

        private static int IntOf(JsonObject o, string key, int fallback)
        {
            var v = o[key];
            if (v == null) return fallback;
            int n;
            return int.TryParse(v.ToString(), out n) ? n : fallback;
        }

        private static void ReadBody(HttpListenerContext ctx, Action<JsonObject> handler)
        {
            string text = "";
            try
            {
                if (ctx.Request.HasEntityBody)
                    using (var reader = new StreamReader(ctx.Request.InputStream, Encoding.UTF8))
                        text = reader.ReadToEnd();
            }
            catch { }

            JsonObject body;
            try
            {
                var node = string.IsNullOrWhiteSpace(text) ? null : JsonNode.Parse(text);
                body = node as JsonObject ?? new JsonObject();
            }
            catch (Exception e)
            {
                TryJson(ctx, 400, new JsonObject { ["ok"] = false, ["error"] = "参数解析失败: " + e.Message });
                return;
            }
            handler(body);
        }

        /// <summary>已经序列化好的 JSON 直接写出去（/api/status 的 500ms 缓存用）。</summary>
        private static void TryJsonRaw(HttpListenerContext ctx, string json)
        {
            var bytes = new UTF8Encoding(false).GetBytes(json);
            var res = ctx.Response;
            try
            {
                res.StatusCode = 200;
                res.ContentType = "application/json; charset=utf-8";
                res.Headers["Cache-Control"] = "no-store";
                res.Headers["Access-Control-Allow-Origin"] = "*";
                res.ContentLength64 = bytes.Length;
                res.OutputStream.Write(bytes, 0, bytes.Length);
                res.OutputStream.Close();
            }
            catch { }
        }

        private static void TryJson(HttpListenerContext ctx, int code, JsonNode obj)
        {
            var bytes = new UTF8Encoding(false).GetBytes(obj.ToJsonString(new JsonSerializerOptions
            {
                Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping
            }));
            var res = ctx.Response;
            try
            {
                res.StatusCode = code;
                res.ContentType = "application/json; charset=utf-8";
                res.Headers["Cache-Control"] = "no-store";
                res.Headers["Access-Control-Allow-Origin"] = "*";
                res.ContentLength64 = bytes.Length;
                res.OutputStream.Write(bytes, 0, bytes.Length);
                res.OutputStream.Close();
            }
            catch { }
        }

        private static void TryText(HttpListenerContext ctx, int code, string text)
        {
            var bytes = new UTF8Encoding(false).GetBytes(text);
            var res = ctx.Response;
            try
            {
                res.StatusCode = code;
                res.ContentType = "text/plain; charset=utf-8";
                res.ContentLength64 = bytes.Length;
                res.OutputStream.Write(bytes, 0, bytes.Length);
                res.OutputStream.Close();
            }
            catch { }
        }

        private static void Redirect(HttpListenerContext ctx, string to)
        {
            var res = ctx.Response;
            try
            {
                res.StatusCode = 302;
                res.Headers["Location"] = to;
                res.ContentLength64 = 0;
                res.OutputStream.Close();
            }
            catch { }
        }
    }
}
