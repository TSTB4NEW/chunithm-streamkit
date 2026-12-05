using System;
using System.IO;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace StreamKit.Launcher.Danmaku
{
    /// <summary>B 站扫码登录（新版分支：凭据存在启动器自己的数据目录，不再碰游戏目录）。</summary>
    internal static class BiliLogin
    {
        private static readonly HttpClient Http = Create();

        private static HttpClient Create()
        {
            var h = new HttpClientHandler { AutomaticDecompression = System.Net.DecompressionMethods.All };
            var c = new HttpClient(h) { Timeout = TimeSpan.FromSeconds(8) };
            c.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36");
            c.DefaultRequestHeaders.TryAddWithoutValidation("Referer", "https://www.bilibili.com/");
            return c;
        }

        public static async Task<(bool ok, string url, string key, string err)> GenerateAsync(CancellationToken ct)
        {
            try
            {
                using var r = await Http.GetAsync("https://passport.bilibili.com/x/passport-login/web/qrcode/generate", ct).ConfigureAwait(false);
                var body = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                using var doc = JsonDocument.Parse(body);
                var code = doc.RootElement.TryGetProperty("code", out var c) ? c.GetInt32() : -1;
                if (code != 0) return (false, "", "", "B站返回 " + code);
                var data = doc.RootElement.GetProperty("data");
                return (true, data.GetProperty("url").GetString() ?? "", data.GetProperty("qrcode_key").GetString() ?? "", "");
            }
            catch (Exception e) { return (false, "", "", e.Message); }
        }

        /// <summary>轮询；code 86101=未扫 86090=已扫待确认 0=成功 86038=过期</summary>
        public static async Task<(int code, string msg, bool loggedIn)> PollAsync(string key, CancellationToken ct)
        {
            try
            {
                var url = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll?qrcode_key=" + Uri.EscapeDataString(key);
                using var r = await Http.GetAsync(url, ct).ConfigureAwait(false);
                var body = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                using var doc = JsonDocument.Parse(body);
                var data = doc.RootElement.GetProperty("data");
                var code = data.TryGetProperty("code", out var c) ? c.GetInt32() : -1;
                var msg = data.TryGetProperty("message", out var m) ? (m.GetString() ?? "") : "";
                if (code != 0) return (code, msg, false);

                // 登录成功：Set-Cookie 里拿 SESSDATA / bili_jct / DedeUserID
                var parts = new System.Collections.Generic.List<string>();
                foreach (var h in r.Headers.TryGetValues("Set-Cookie", out var vals) ? vals : Array.Empty<string>())
                {
                    var kv = h.Split(';')[0].Trim();
                    if (kv.StartsWith("SESSDATA=") || kv.StartsWith("bili_jct=") || kv.StartsWith("DedeUserID="))
                        parts.Add(kv);
                }
                if (parts.Count == 0) return (code, "没有拿到 Cookie", false);
                Directory.CreateDirectory(Path.GetDirectoryName(Paths.AuthFile));
                File.WriteAllText(Paths.AuthFile, string.Join("; ", parts));
                Log.Write("login: cookie saved to launcher auth.txt");
                return (0, "登录成功", true);
            }
            catch (Exception e) { return (-1, e.Message, false); }
        }
    }
}
