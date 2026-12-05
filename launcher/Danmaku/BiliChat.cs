using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Net.Http;
using System.Net.WebSockets;
using System.Text;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace StreamKit.Launcher.Danmaku
{
    /// <summary>
    /// B 站直播弹幕客户端（对应 ASI 里的 src/bili.h）。
    /// 流程：短号/UID → get_info 解析真实 room_id → WSS 鉴权 → 心跳 → 收包解压 → 解析 DANMU_MSG。
    /// 只做"收"；发送在 ChatService 里用 Cookie 走 HTTP。
    /// </summary>
    internal sealed class BiliChat
    {
        private const string WsUrl = "wss://broadcastlv.chat.bilibili.com/sub";
        /* ---- 网络通道自适应 ----------------------------------------------------------
           这台机器会在「TUN 模式」和「系统代理」之间来回切，写死走哪种都会翻车：
             · 系统代理模式：走代理能通，直连可能被杀；代理要认证时会 407
             · TUN 模式：系统代理通常是空的，直连就是通的
           所以两个客户端都建好，第一次用时探测（先代理后直连），谁通记谁，30 秒内不再重复探测；
           出错（407/连接失败/超时）就把缓存清掉，下次重新探。 */

        private static HttpClient _httpProxy, _httpDirect;
        private static bool? _useProxy;              // null = 还没探测
        private static DateTime _netStamp = DateTime.MinValue;

        private static HttpClient Build(bool useProxy)
        {
            var handler = new HttpClientHandler
            {
                UseProxy = useProxy,
                AutomaticDecompression = System.Net.DecompressionMethods.All
            };
            var c = new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(8) };
            c.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36");
            c.DefaultRequestHeaders.TryAddWithoutValidation("Referer", "https://live.bilibili.com/");
            c.DefaultRequestHeaders.TryAddWithoutValidation("Accept", "application/json, text/plain, */*");
            return c;
        }

        private static HttpClient HttpProxy => _httpProxy ??= Build(true);
        private static HttpClient HttpDirect => _httpDirect ??= Build(false);

        private HttpClient Http => _useProxy == true ? HttpProxy : HttpDirect;

        private static async Task<bool> ProbeAsync(bool useProxy, CancellationToken ct)
        {
            try
            {
                var c = useProxy ? HttpProxy : HttpDirect;
                using var r = await c.GetAsync("https://api.bilibili.com/x/web-interface/nav", ct).ConfigureAwait(false);
                return (int)r.StatusCode == 200;
            }
            catch { return false; }
        }

        /// <summary>选一条能通的通道；失败时清缓存，下次重探</summary>
        private async Task EnsureNetAsync(CancellationToken ct)
        {
            if (_useProxy.HasValue && (DateTime.UtcNow - _netStamp).TotalSeconds < 30) return;
            var viaProxy = await ProbeAsync(true, ct).ConfigureAwait(false);
            if (viaProxy) { _useProxy = true; _netStamp = DateTime.UtcNow; Log.Write("dm: net=proxy"); return; }
            var viaDirect = await ProbeAsync(false, ct).ConfigureAwait(false);
            if (viaDirect) { _useProxy = false; _netStamp = DateTime.UtcNow; Log.Write("dm: net=direct"); return; }
            _useProxy = null;
            Log.Write("dm: net=down (proxy 和直连都不通)");
        }

        private void NetFailed(string why)
        {
            _useProxy = null;
            Log.Write("dm: net failed (" + why + "), 下次重新探测");
        }

        public string Cookie = "";
        public uint Uid;
        public uint RoomId;
        public bool Running => _run != null && !_run.IsCancellationRequested;
        /// <summary>真正鉴权通过才算 online（不是“线程还在”）</summary>
        public bool Online { get; private set; }
        /// <summary>最后一次状态（connecting / authed / error: ...），给界面说人话用</summary>
        public string LastState { get; private set; } = "";
        private void Emit(string s) { LastState = s; OnState?.Invoke(s); }

        /// <summary>收到一条弹幕：user + text（已过滤命令前缀，原文保留在 raw）。</summary>
        public event Action<string, string> OnMessage;
        public event Action<string> OnState;

        private string _buvid = "";
        private string _buvid4 = "";
        private string _mixinKey = "";
        private string _token = "";
        private int _msgLogged;
        private bool _forceAnon;          // 登录态握手失败后固定走匿名
        private string _wsHost = "broadcastlv.chat.bilibili.com";
        private int _wsPort = 443;
        private CancellationTokenSource _run;
        private Task _loop;

        public void Start()
        {
            if (Running) return;
            _run = new CancellationTokenSource();
            _loop = Task.Run(() => LoopAsync(_run.Token));
        }

        /// <summary>停连接：取消 + 等旧循环真的退出。只取消不等待的话，旧 socket 还会收几秒，
        /// 新连接同时在收 → 同一条弹幕进来两遍。</summary>
        /// <summary>登录/登出后要重新拿 token（token 是跟 Cookie 绑的）</summary>
        public void ResetSession()
        {
            _token = "";
            _forceAnon = false;
        }

        public void Stop()
        {
            var run = _run;
            var loop = _loop;
            _run = null;
            _loop = null;
            Online = false;
            try { run?.Cancel(); } catch { }
            try { if (loop != null && !loop.IsCompleted) loop.Wait(3000); } catch { }
        }

        private async Task LoopAsync(CancellationToken ct)
        {
            int backoff = 2000;
            while (!ct.IsCancellationRequested)
            {
                try
                {
                    var room = await ResolveRoomAsync(RoomId, ct).ConfigureAwait(false);
                    if (room == 0) { Emit("room-not-found"); await Task.Delay(5000, ct); continue; }
                    RoomId = room;
                    Emit("connecting");
                    await RunOnceAsync(ct).ConfigureAwait(false);
                    backoff = 2000;
                }
                catch (OperationCanceledException) { break; }
                catch (Exception e)
                {
                    Online = false;
                    Emit("error: " + e.Message);
                }
                try { await Task.Delay(backoff, ct); } catch { break; }
                backoff = Math.Min(backoff * 2, 30000);
            }
            Emit("stopped");
        }

        /// <summary>配置里可能是短房间号（= UID），WS 鉴权必须用真实 room_id</summary>
        private async Task<uint> ResolveRoomAsync(uint configured, CancellationToken ct)
        {
            if (configured == 0) return 0;
            try
            {
                var roomUrl = "https://api.live.bilibili.com/room/v1/Room/get_info?room_id=" + configured;
                using (var r = await Http.GetAsync(roomUrl, ct).ConfigureAwait(false))
                {
                    if (r.IsSuccessStatusCode)
                    {
                        using var doc = JsonDocument.Parse(await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false));
                        if (doc.RootElement.TryGetProperty("data", out var data) &&
                            data.TryGetProperty("room_id", out var rid) && rid.TryGetUInt32(out var v) && v > 0)
                            return v;
                    }
                }
                var uidUrl = "https://api.live.bilibili.com/room/v1/Room/getRoomInfoOld?mid=" + configured;
                using (var r = await Http.GetAsync(uidUrl, ct).ConfigureAwait(false))
                {
                    if (r.IsSuccessStatusCode)
                    {
                        using var doc = JsonDocument.Parse(await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false));
                        if (doc.RootElement.TryGetProperty("data", out var data) &&
                            data.TryGetProperty("roomid", out var rid) && rid.TryGetUInt32(out var v) && v > 0)
                            return v;
                    }
                }
            }
            catch { }
            return configured;   // 解析不了就按原值试
        }

        /// <summary>2022 后 B 站匿名连接必须带 buvid3，不带就鉴权后秒断</summary>
        private async Task EnsureBuvidAsync(CancellationToken ct)
        {
            if (!string.IsNullOrEmpty(_buvid)) return;
            await EnsureNetAsync(ct).ConfigureAwait(false);
            try
            {
                using var r = await Http.GetAsync("https://api.bilibili.com/x/frontend/finger/spi", ct).ConfigureAwait(false);
                if (r.IsSuccessStatusCode)
                {
                    using var doc = JsonDocument.Parse(await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false));
                    if (doc.RootElement.TryGetProperty("data", out var data))
                    {
                        if (data.TryGetProperty("b_3", out var b3)) _buvid = b3.GetString() ?? "";
                        if (data.TryGetProperty("b_4", out var b4)) _buvid4 = b4.GetString() ?? "";
                    }
                }
            }
            catch { }
            if (string.IsNullOrEmpty(_buvid))
                _buvid = "00000000-0000-0000-0000-000000000000";   // 兜底，至少格式对
            Log.Write("dm: buvid ok");   // 凭据不进日志
        }

        private static readonly int[] MixinTable = {
            46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,
            37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52 };

        /// <summary>B 站 web 接口要 w_rid 签名，不签名直接 -352 风控</summary>
        private async Task EnsureWbiAsync(CancellationToken ct)
        {
            if (!string.IsNullOrEmpty(_mixinKey)) return;
            try
            {
                await EnsureBuvidAsync(ct).ConfigureAwait(false);
                await EnsureNetAsync(ct).ConfigureAwait(false);
                using var req = new HttpRequestMessage(HttpMethod.Get, "https://api.bilibili.com/x/web-interface/nav");
                req.Headers.TryAddWithoutValidation("Cookie", "buvid3=" + _buvid);
                using var r = await Http.SendAsync(req, ct).ConfigureAwait(false);
                var body = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                using var doc = JsonDocument.Parse(body);
                if (!doc.RootElement.TryGetProperty("data", out var data) ||
                    !data.TryGetProperty("wbi_img", out var img)) { Log.Write("dm: nav has no wbi_img"); return; }
                string Stem(string url)
                {
                    var s = img.TryGetProperty(url, out var v) ? (v.GetString() ?? "") : "";
                    var i = s.LastIndexOf('/'); if (i >= 0) s = s.Substring(i + 1);
                    var dot = s.IndexOf('.'); if (dot > 0) s = s.Substring(0, dot);
                    return s;
                }
                var raw = Stem("img_url") + Stem("sub_url");
                if (raw.Length < 32) { Log.Write("dm: wbi key too short"); return; }
                var sb = new StringBuilder();
                for (int i = 0; i < 32; ++i) sb.Append(raw[MixinTable[i]]);
                _mixinKey = sb.ToString();
                Log.Write("dm: wbi key ready");
            }
            catch (Exception e) { Log.Write("dm: wbi failed: " + e.Message); NetFailed("wbi"); }
        }

        private static string Md5Hex(string s)
        {
            using var md5 = System.Security.Cryptography.MD5.Create();
            var bytes = md5.ComputeHash(Encoding.UTF8.GetBytes(s));
            var sb = new StringBuilder();
            foreach (var b in bytes) sb.Append(b.ToString("x2"));
            return sb.ToString();
        }

        /// <summary>按 wbi 规则签名：参数按 key 排序 + wts，再拼 mixinKey 取 md5 作为 w_rid</summary>
        private string SignQuery(Dictionary<string, string> parms)
        {
            parms["wts"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds().ToString();
            var keys = new List<string>(parms.Keys);
            keys.Sort(StringComparer.Ordinal);
            var sb = new StringBuilder();
            foreach (var k in keys)
            {
                var v = parms[k] ?? "";
                var clean = new StringBuilder();
                foreach (var ch in v) if ("!'()*".IndexOf(ch) < 0) clean.Append(ch);
                if (sb.Length > 0) sb.Append('&');
                sb.Append(Uri.EscapeDataString(k)).Append('=').Append(Uri.EscapeDataString(clean.ToString()));
            }
            var q = sb.ToString();
            return q + "&w_rid=" + Md5Hex(q + _mixinKey);
        }

        /// <summary>鉴权必须带 getDanmuInfo 里的 token，且要连它返回的 host，否则握手后立刻被断</summary>
        private async Task EnsureDanmuInfoAsync(CancellationToken ct)
        {
            if (!string.IsNullOrEmpty(_token)) return;
            try
            {
                await EnsureWbiAsync(ct).ConfigureAwait(false);
                var parms = new Dictionary<string, string> {
                    ["id"] = RoomId.ToString(), ["type"] = "0", ["web_location"] = "444.8" };
                var url = "https://api.live.bilibili.com/xlive/web-room/v1/index/getDanmuInfo?" + SignQuery(parms);
                await EnsureBuvidAsync(ct).ConfigureAwait(false);
                using var req = new HttpRequestMessage(HttpMethod.Get, url);
                req.Headers.Referrer = new Uri("https://live.bilibili.com/");
                // 不带 buvid3 的接口请求会被风控（-412），拿不到 token
                var cookie = "buvid3=" + _buvid + "; b_nut=" + DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                if (!string.IsNullOrEmpty(_buvid4)) cookie += "; buvid4=" + _buvid4;
                // 登录后要把 SESSDATA 一起带上：token 才会绑到这个 uid 上，
                // 否则「登录 uid + 匿名 token」握手完就被踢（服务端校验不过）
                if (!_forceAnon && !string.IsNullOrEmpty(Cookie)) cookie += "; " + Cookie;
                req.Headers.TryAddWithoutValidation("Cookie", cookie);
                using var r = await Http.SendAsync(req, ct).ConfigureAwait(false);
                if (!r.IsSuccessStatusCode) { Log.Write("dm: danmuinfo http " + (int)r.StatusCode); return; }
                var body = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                using var doc = JsonDocument.Parse(body);
                if (doc.RootElement.TryGetProperty("code", out var codeEl) && codeEl.TryGetInt32(out var code) && code != 0)
                    Log.Write("dm: danmuinfo code=" + code + " msg=" +
                              (doc.RootElement.TryGetProperty("message", out var msg) ? msg.GetString() : "") +
                              " body=" + body.Substring(0, Math.Min(160, body.Length)));
                if (doc.RootElement.TryGetProperty("data", out var data))
                {
                    if (data.TryGetProperty("token", out var tk)) _token = tk.GetString() ?? "";
                    if (data.TryGetProperty("host_list", out var hl) && hl.ValueKind == JsonValueKind.Array && hl.GetArrayLength() > 0)
                    {
                        var h0 = hl[0];
                        if (h0.TryGetProperty("host", out var hh)) _wsHost = hh.GetString() ?? _wsHost;
                        if (h0.TryGetProperty("wss_port", out var wp) && wp.TryGetInt32(out var pv)) _wsPort = pv;
                    }
                }
            }
            catch (Exception e) { Log.Write("dm: danmuinfo failed: " + e.Message); NetFailed("danmuinfo"); }
            if (string.IsNullOrEmpty(_token)) Log.Write("dm: danmuinfo no token (room=" + RoomId + ")");
            Log.Write("dm: ws " + _wsHost + ":" + _wsPort + " token " + (_token.Length > 0 ? "ok" : "missing"));
        }

        private async Task RunOnceAsync(CancellationToken ct)
        {
            await EnsureNetAsync(ct).ConfigureAwait(false);
            await EnsureBuvidAsync(ct).ConfigureAwait(false);
            await EnsureDanmuInfoAsync(ct).ConfigureAwait(false);
            using var ws = new ClientWebSocket();
            if (_useProxy == false) ws.Options.Proxy = null;   // 直连通道：别让系统代理再插一手
            ws.Options.SetRequestHeader("User-Agent", "Mozilla/5.0 ChunithmStreamKit");
            ws.Options.SetRequestHeader("Origin", "https://live.bilibili.com");
            // 有登录 Cookie 就先试登录态：能拿到完整昵称。失败会自动退回匿名（见下面 close 分支）
            bool wantAuth = !_forceAnon && !string.IsNullOrEmpty(Cookie) && Uid != 0;
            if (wantAuth)
            {
                ws.Options.SetRequestHeader("Cookie", Cookie);
            }
            await ws.ConnectAsync(new Uri("wss://" + _wsHost + ":" + _wsPort + "/sub"), ct).ConfigureAwait(false);

            // 登录态用真实 uid（token 已按 Cookie 下发）；匿名态必须用 0，
            // 否则 B 站握手后立刻断（日志表现：authed-pending → remote party closed）
            var authUid = wantAuth ? Uid : 0u;
            var auth = "{\"uid\":" + authUid + ",\"roomid\":" + RoomId +
                       ",\"protover\":3,\"platform\":\"web\",\"type\":2,\"key\":\"\"" +
                       ",\"key\":\"" + _token + "\",\"buvid\":\"" + _buvid + "\"}";
            await SendAsync(ws, 7, auth, ct).ConfigureAwait(false);
            Emit("authed-pending");

            _ = Task.Run(async () =>
            {
                while (!ct.IsCancellationRequested && ws.State == WebSocketState.Open)
                {
                    try { await SendAsync(ws, 2, "", ct).ConfigureAwait(false); }
                    catch { break; }
                    await Task.Delay(30000, ct).ConfigureAwait(false);
                }
            }, ct);

            var buf = new byte[8192];
            using var ms = new MemoryStream();
            while (!ct.IsCancellationRequested && ws.State == WebSocketState.Open)
            {
                ms.SetLength(0);
                WebSocketReceiveResult r;
                do
                {
                    r = await ws.ReceiveAsync(new ArraySegment<byte>(buf), ct).ConfigureAwait(false);
                    if (r.MessageType == WebSocketMessageType.Close)
                    {
                        // 登录态被拒：记住这次不行，下一轮用匿名，别让收弹幕跟着一起废掉
                        if (wantAuth && !Online)
                        {
                            _forceAnon = true;
                            Log.Write("dm: auth-mode rejected, fallback to anonymous");
                            Emit("auth-fallback");
                        }
                        Emit("closed");
                        return;
                    }
                    ms.Write(buf, 0, r.Count);
                } while (!r.EndOfMessage);

                HandlePackets(ms.ToArray());
            }
        }

        private static async Task SendAsync(ClientWebSocket ws, ushort op, string body, CancellationToken ct)
        {
            var payload = Encoding.UTF8.GetBytes(body ?? "");
            var pkt = new byte[16 + payload.Length];
            WriteInt(pkt, 0, 16 + payload.Length);
            WriteShort(pkt, 4, 16);
            WriteShort(pkt, 6, 1);
            WriteInt(pkt, 8, op);
            WriteInt(pkt, 12, 1);
            Array.Copy(payload, 0, pkt, 16, payload.Length);
            await ws.SendAsync(new ArraySegment<byte>(pkt), WebSocketMessageType.Binary, true, ct).ConfigureAwait(false);
        }

        private void HandlePackets(byte[] data)
        {
            int off = 0;
            while (off + 16 <= data.Length)
            {
                int total = ReadInt(data, off);
                int headLen = ReadShort(data, off + 4);
                int ver = ReadShort(data, off + 6);
                int op = ReadInt(data, off + 8);
                if (total <= 0 || off + total > data.Length) break;

                int bodyOff = off + headLen;
                int bodyLen = total - headLen;
                if (bodyLen > 0)
                {
                    if (ver == 2) HandlePackets(Inflate(data, bodyOff, bodyLen));
                    else if (ver == 3) HandlePackets(Brotli(data, bodyOff, bodyLen));
                    else if (op == 5)
                    {
                        var txt5 = Encoding.UTF8.GetString(data, bodyOff, bodyLen);
                        if (_msgLogged < 6) { _msgLogged++; Log.Write("dm raw: " + txt5.Substring(0, Math.Min(160, txt5.Length))); }
                        HandleMessage(txt5);
                    }
                    else if (op == 8)
                    {
                        var txt = Encoding.UTF8.GetString(data, bodyOff, bodyLen);
                        Log.Write("dm: auth reply " + txt);
                        var okAuth = txt.IndexOf("\"code\":0", StringComparison.Ordinal) >= 0;
                        Online = okAuth;
                        Emit(okAuth ? "authed" : "auth-rejected");
                    }
                }
                off += total;
            }
        }

        private static byte[] Inflate(byte[] d, int off, int len)
        {
            using var input = new MemoryStream(d, off, len);
            using var z = new ZLibStream(input, CompressionMode.Decompress);
            using var outMs = new MemoryStream();
            z.CopyTo(outMs);
            return outMs.ToArray();
        }

        private static byte[] Brotli(byte[] d, int off, int len)
        {
            using var input = new MemoryStream(d, off, len);
            using var b = new BrotliStream(input, CompressionMode.Decompress);
            using var outMs = new MemoryStream();
            b.CopyTo(outMs);
            return outMs.ToArray();
        }

        private void HandleMessage(string json)
        {
            try
            {
                using var doc = JsonDocument.Parse(json);
                if (!doc.RootElement.TryGetProperty("cmd", out var cmdEl)) return;
                var cmd = cmdEl.GetString() ?? "";
                if (!cmd.StartsWith("DANMU_MSG", StringComparison.Ordinal)) return;
                var info = doc.RootElement.GetProperty("info");
                if (info.ValueKind != JsonValueKind.Array || info.GetArrayLength() < 3) return;
                var text = info[1].GetString() ?? "";
                var user = "";
                var third = info[2];
                if (third.ValueKind == JsonValueKind.Array && third.GetArrayLength() > 1)
                    user = third[1].GetString() ?? "";
                if (string.IsNullOrEmpty(text)) return;
                OnMessage?.Invoke(user, text);
            }
            catch { }
        }

        private static void WriteInt(byte[] b, int o, int v)
        {
            b[o] = (byte)(v >> 24); b[o + 1] = (byte)(v >> 16); b[o + 2] = (byte)(v >> 8); b[o + 3] = (byte)v;
        }
        private static void WriteShort(byte[] b, int o, int v)
        {
            b[o] = (byte)(v >> 8); b[o + 1] = (byte)v;
        }
        private static int ReadInt(byte[] b, int o) =>
            (b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3];
        private static int ReadShort(byte[] b, int o) => (b[o] << 8) | b[o + 1];
    }
}
