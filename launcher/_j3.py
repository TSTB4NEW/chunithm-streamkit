# -*- coding: utf-8 -*-
p = r"X:\AI\DSH\chunithm tools\chunithm-streamkit\launcher\Danmaku\BiliChat.cs"
s = open(p, encoding="utf-8").read()

s = s.replace("        private string _buvid = \"\";",
"""        private string _buvid = "";
        private string _token = "";
        private string _wsHost = "broadcastlv.chat.bilibili.com";
        private int _wsPort = 443;""", 1)

# \u53d6 token + host_list\uff08\u4e0d\u5e26 token \u7684\u9274\u6743\u5305\u4f1a\u88ab\u76f4\u63a5\u65ad\u5f00\uff09
s = s.replace("""        private async Task RunOnceAsync(CancellationToken ct)
        {
            await EnsureBuvidAsync(ct).ConfigureAwait(false);""",
"""        private async Task EnsureDanmuInfoAsync(CancellationToken ct)
        {
            if (!string.IsNullOrEmpty(_token)) return;
            try
            {
                var url = "https://api.live.bilibili.com/xlive/web-room/v1/index/getDanmuInfo?id=" + RoomId + "&type=0";
                using var req = new HttpRequestMessage(HttpMethod.Get, url);
                req.Headers.Referrer = new Uri("https://live.bilibili.com/");
                using var r = await Http.SendAsync(req, ct).ConfigureAwait(false);
                if (!r.IsSuccessStatusCode) { Log.Write("dm: danmuinfo http " + (int)r.StatusCode); return; }
                using var doc = JsonDocument.Parse(await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false));
                if (doc.RootElement.TryGetProperty("data", out var data))
                {
                    if (data.TryGetProperty("token", out var tk)) _token = tk.GetString() ?? "";
                    if (data.TryGetProperty("host_list", out var hl) && hl.GetArrayLength() > 0)
                    {
                        var h0 = hl[0];
                        if (h0.TryGetProperty("host", out var hh)) _wsHost = hh.GetString() ?? _wsHost;
                        if (h0.TryGetProperty("wss_port", out var wp) && wp.TryGetInt32(out var pv)) _wsPort = pv;
                    }
                }
            }
            catch (Exception e) { Log.Write("dm: danmuinfo failed: " + e.Message); }
            Log.Write("dm: ws " + _wsHost + ":" + _wsPort + " token=" + (_token.Length > 8 ? _token.Substring(0, 8) + "\u2026" : _token));
        }

        private async Task RunOnceAsync(CancellationToken ct)
        {
            await EnsureBuvidAsync(ct).ConfigureAwait(false);
            await EnsureDanmuInfoAsync(ct).ConfigureAwait(false);""", 1)

# \u8fde\u5230 host_list \u91cc\u7684\u5730\u5740
s = s.replace("""            await ws.ConnectAsync(new Uri(WsUrl), ct).ConfigureAwait(false);""",
"""            await ws.ConnectAsync(new Uri("wss://" + _wsHost + ":" + _wsPort + "/sub"), ct).ConfigureAwait(false);""", 1)

# \u9274\u6743\u5305\u5e26 token
s = s.replace(""",\\"key\\":\\"\\""" + " +
                       ",\\"buvid\\":\\"" + _buvid + "\\"}";""",
""",""" + "\"""" + """,\\"key\\":\\"" + _token + "\\"" +
                       ",\\"buvid\\":\\"" + _buvid + "\\"}";""", 1)
open(p, "w", encoding="utf-8", newline="\n").write(s)
print("token wired")
