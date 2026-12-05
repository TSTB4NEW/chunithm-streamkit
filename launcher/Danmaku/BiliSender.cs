using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;

namespace StreamKit.Launcher.Danmaku
{
    /// <summary>
    /// B 站发弹幕：用游戏目录里的 auth.txt（一行 Cookie：SESSDATA=…; bili_jct=…; DedeUserID=…）。
    /// 没登录就只能收不能发——这里会明确报错，不假装成功。
    /// </summary>
    internal static class BiliSender
    {
        private static HttpClient _direct, _proxy;

        private static HttpClient Direct => _direct ??= Build(false);
        private static HttpClient Proxy => _proxy ??= Build(true);

        private static HttpClient Build(bool useProxy)
        {
            var h = new HttpClientHandler { UseProxy = useProxy };
            var c = new HttpClient(h) { Timeout = TimeSpan.FromSeconds(8) };
            c.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36");
            c.DefaultRequestHeaders.TryAddWithoutValidation("Referer", "https://live.bilibili.com/");
            return c;
        }

        public static string AuthPath => Paths.AuthFile;

        /// <summary>读 Cookie；没有就返回空串（= 未登录）</summary>
        public static string LoadCookie()
        {
            try
            {
                if (!File.Exists(AuthPath)) return "";
                var line = File.ReadAllText(AuthPath).Trim();
                return line.IndexOf("SESSDATA=", StringComparison.Ordinal) >= 0 ? line : "";
            }
            catch { return ""; }
        }

        private static string CookieValue(string cookie, string key)
        {
            foreach (var part in cookie.Split(';'))
            {
                var s = part.Trim();
                if (s.StartsWith(key + "=", StringComparison.Ordinal)) return s.Substring(key.Length + 1);
            }
            return "";
        }

        /// <summary>发送；返回 (ok, 错误信息)</summary>
        public static async Task<(bool ok, string msg)> SendAsync(uint roomId, string text, CancellationToken ct)
        {
            var cookie = LoadCookie();
            if (string.IsNullOrEmpty(cookie)) return (false, "未登录：先扫码，auth.txt 里没有 SESSDATA");
            var csrf = CookieValue(cookie, "bili_jct");
            if (string.IsNullOrEmpty(csrf)) return (false, "auth.txt 缺少 bili_jct，发不出去");

            var form = new Dictionary<string, string>
            {
                ["bubble"] = "0",
                ["msg"] = text,
                ["color"] = "16777215",
                ["mode"] = "1",
                ["fontsize"] = "25",
                ["rnd"] = DateTimeOffset.UtcNow.ToUnixTimeSeconds().ToString(),
                ["roomid"] = roomId.ToString(),
                ["csrf"] = csrf,
                ["csrf_token"] = csrf
            };

            foreach (var http in new[] { Proxy, Direct })
            {
                try
                {
                    using var req = new HttpRequestMessage(HttpMethod.Post,
                        "https://api.live.bilibili.com/msg/send");
                    req.Headers.TryAddWithoutValidation("Cookie", cookie);
                    req.Content = new FormUrlEncodedContent(form);
                    using var r = await http.SendAsync(req, ct).ConfigureAwait(false);
                    var body = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                    using var doc = JsonDocument.Parse(body);
                    var code = doc.RootElement.TryGetProperty("code", out var c) ? c.GetInt32() : -1;
                    var msg = doc.RootElement.TryGetProperty("message", out var m) ? (m.GetString() ?? "") : "";
                    if (code == 0) return (true, "");
                    return (false, "B站返回 " + code + " " + msg);
                }
                catch (Exception e) { if (http == Direct) return (false, e.Message); }
            }
            return (false, "网络不通");
        }
    }
}
