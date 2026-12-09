using System;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading.Tasks;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 手机页的局域网入口：游戏没开也要能扫码打开。
    /// 做法是一个极小的 TCP HTTP 代理 —— 监听 0.0.0.0:8771..，把请求原样转给
    /// 启动器自己的 127.0.0.1:port（/web/mobile.html、/state、/queue/... 都已经有了），
    /// 只有 /pair 在本地处理（直接 302 到手机页）。
    /// 不用 HttpListener 是因为绑定 + 需要管理员加 URL ACL；TcpListener 不需要。
    /// </summary>
    internal sealed class MobileHost
    {
        public static MobileHost Current;

        private readonly int _launcherPort;
        private TcpListener _listener;

        public int Port { get; private set; }
        public bool Running { get { return _listener != null; } }

        public MobileHost(int launcherPort) { _launcherPort = launcherPort; }

        private readonly System.Collections.Concurrent.ConcurrentDictionary<string, DateTime> _seen
            = new System.Collections.Concurrent.ConcurrentDictionary<string, DateTime>();

        /// <summary>server.host 是不是允许局域网（0.0.0.0 / ::）。重启或切开关时同步。</summary>
        public bool LanAllowed { get; private set; }

        /// <summary>最近 25 秒内有请求的非本机设备数（手机开着手机页就会一直轮询 /state）。</summary>
        public int Clients
        {
            get
            {
                var cut = DateTime.UtcNow.AddSeconds(-25);
                foreach (var kv in _seen)
                    if (kv.Value < cut) _seen.TryRemove(kv.Key, out _);
                return _seen.Count;
            }
        }

        public void Stop()
        {
            try { _listener?.Stop(); } catch { }
            _listener = null;
            Port = 0;
            LanAllowed = false;
            _seen.Clear();
            Log.Write("mobile: listener stopped");
        }

        /// <summary>lan=false（server.host=127.0.0.1）时干脆不监听，手机连不上，和开关的语义一致。</summary>
        public void Start(bool lan)
        {
            if (!lan)
            {
                LanAllowed = false;
                if (_listener != null) Stop();
                Log.Write("mobile: 局域网访问关闭（server.host 不是 0.0.0.0），不监听手机端口");
                return;
            }
            LanAllowed = true;
            if (_listener != null) return;
            for (int p = 8771; p <= 8791; p++)
            {
                try
                {
                    var l = new TcpListener(IPAddress.Any, p);
                    l.Start();
                    _listener = l;
                    Port = p;
                    break;
                }
                catch { }
            }
            if (_listener == null) { Log.Write("mobile: no free port in 8771-8791"); return; }
            Log.Write("mobile: listening on 0.0.0.0:" + Port + " -> 127.0.0.1:" + _launcherPort);
            Task.Run(Loop);
        }

        private async Task Loop()
        {
            while (true)
            {
                TcpClient c;
                try { c = await _listener.AcceptTcpClientAsync(); }
                catch (Exception e) { Log.Write("mobile: accept ended: " + e.Message); break; }
                _ = Task.Run(() => Handle(c));
            }
        }

        private async Task Handle(TcpClient client)
        {
            using (client)
            {
                try
                {
                    client.NoDelay = true;
                    // 记一下是谁在连（本机自己不算，OBS 指 8771 也不该算成一台手机）
                    try
                    {
                        var ep = client.Client.RemoteEndPoint as IPEndPoint;
                        if (ep != null && !IPAddress.IsLoopback(ep.Address)) _seen[ep.Address.ToString()] = DateTime.UtcNow;
                    }
                    catch { }
                    var s = client.GetStream();
                    var head = await ReadHead(s);
                    if (head == null) return;

                    var first = head.Split(new[] { "\r\n" }, StringSplitOptions.None)[0];
                    var parts = first.Split(' ');
                    if (parts.Length < 2) return;
                    var method = parts[0];
                    var path = parts[1];

                    // 只放行手机页真正用到的东西。以前是"除 /pair 外全部原样转发"，
                    // 等于把整个启动器 API 摊在局域网上：同一 WiFi 的人能 POST /api/launch、
                    // /api/patch、/api/card，还能触发 /api/open（弹资源管理器）。
                    if (!IsAllowed(method, path))
                    {
                        var deny = Encoding.UTF8.GetBytes("403 手机端口只放行手机页用到的接口");
                        var hdr = "HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\n" +
                                  "Content-Length: " + deny.Length + "\r\nConnection: close\r\n\r\n";
                        var hb = Encoding.ASCII.GetBytes(hdr);
                        await s.WriteAsync(hb, 0, hb.Length);
                        await s.WriteAsync(deny, 0, deny.Length);
                        Log.Write("mobile: denied " + method + " " + path);
                        return;
                    }

                    if (path.StartsWith("/pair", StringComparison.OrdinalIgnoreCase))
                    {
                        var body = "<!doctype html><meta charset=\"utf-8\"><title>StreamKit</title>" +
                                   "<p style=\"font:14px sans-serif;padding:20px\">正在打开手机页…</p>" +
                                   "<script>location.replace('/web/mobile.html')</script>";
                        var bytes = Encoding.UTF8.GetBytes(body);
                        var hdr = "HTTP/1.1 302 Found\r\nLocation: /web/mobile.html?m=3\r\n" +
                                  "Content-Type: text/html; charset=utf-8\r\n" +
                                  "Content-Length: " + bytes.Length + "\r\nConnection: close\r\n\r\n";
                        var hb = Encoding.ASCII.GetBytes(hdr);
                        await s.WriteAsync(hb, 0, hb.Length);
                        await s.WriteAsync(bytes, 0, bytes.Length);
                        return;
                    }

                    using (var up = new TcpClient())
                    {
                        await up.ConnectAsync(IPAddress.Loopback, _launcherPort);
                        var us = up.GetStream();
                        var sb = new StringBuilder();
                        sb.Append(method).Append(' ').Append(path).Append(" HTTP/1.1\r\n");
                        foreach (var line in head.Split(new[] { "\r\n" }, StringSplitOptions.None))
                        {
                            if (line.Length == 0) continue;
                            if (line.StartsWith("Host:", StringComparison.OrdinalIgnoreCase)) continue;
                            if (line.StartsWith("Connection:", StringComparison.OrdinalIgnoreCase)) continue;
                            if (line.StartsWith("Accept-Encoding:", StringComparison.OrdinalIgnoreCase)) continue;
                            if (line == first) continue;
                            sb.Append(line).Append("\r\n");
                        }
                        sb.Append("Host: 127.0.0.1:").Append(_launcherPort).Append("\r\n");
                        sb.Append("Connection: close\r\n\r\n");
                        var req = Encoding.UTF8.GetBytes(sb.ToString());
                        await us.WriteAsync(req, 0, req.Length);
                        await us.CopyToAsync(s);
                    }
                }
                catch (Exception e) { Log.Write("mobile: " + e.Message); }
            }
        }

        /// <summary>手机端口白名单：只认手机页（+ OBS 指向 8771 时的叠层）需要的路径。</summary>
        private static bool IsAllowed(string method, string path)
        {
            var p = (path ?? "").Split('?')[0].ToLowerInvariant();
            // 页面与静态资源（GET，叠层 / 手机页 / 曲绘都走这里）
            if (p.StartsWith("/web/") || p.StartsWith("/ui-shell/") || p.StartsWith("/jacket/")) return true;
            if (p == "/pair" || p == "/state" || p == "/events") return true;
            // 手机页能做的事：发弹幕、点歌队列
            if (method == "POST")
            {
                switch (p)
                {
                    case "/chat/send":
                    case "/queue/add":
                    case "/queue/remove":
                    case "/queue/move":
                    case "/pending/choose":
                    case "/pending/move":
                    case "/songreq/limit":
                    case "/songrequest/enable":
                    case "/songrequest/disable":
                        return true;
                }
                return false;
            }
            return false;
        }

        private static async Task<string> ReadHead(NetworkStream s)
        {
            var buf = new byte[4096];
            var sb = new StringBuilder();
            var total = 0;
            while (total < 32768)
            {
                int n = await s.ReadAsync(buf, 0, buf.Length);
                if (n <= 0) return null;
                total += n;
                sb.Append(Encoding.UTF8.GetString(buf, 0, n));
                var idx = sb.ToString().IndexOf("\r\n\r\n", StringComparison.Ordinal);
                if (idx >= 0) return sb.ToString().Substring(0, idx);
            }
            return sb.ToString();
        }
    }
}
