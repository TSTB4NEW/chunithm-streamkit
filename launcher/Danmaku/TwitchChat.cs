using System;
using System.Net.WebSockets;
using StreamKit.Launcher;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace StreamKit.Launcher.Danmaku
{
    /// <summary>
    /// Twitch 聊天（IRC over WebSocket）。匿名 justinfan 就能收；配了 oauth 才能发。
    /// 和 BiliChat 一样自带通道探测：系统代理能通就走代理，TUN 模式走直连。
    /// </summary>
    internal sealed class TwitchChat
    {
        public string Channel = "";
        public string OAuth = "";          // 带不带 oauth: 前缀都行
        public event Action<string, string> OnMessage;
        public event Action<string> OnState;

        private CancellationTokenSource _run;
        private ClientWebSocket _ws;
        private string _joined = "";
        private bool _authed;
        private int _rawLogged;
        public bool Authed => _authed;
        public string JoinedChannel => _joined;
        public bool Ready => _ws != null && _ws.State == WebSocketState.Open && !string.IsNullOrEmpty(_joined);


        /// <summary>发一条到当前频道；匿名连接无法发言（需 oauth）</summary>
        public async Task<(bool ok, string msg)> SendAsync(string text)
        {
            if (!Ready) return (false, "Twitch 没连上");
            if (string.IsNullOrEmpty(OAuth)) return (false, "Twitch 未登录（ini 里 twitch.oauth 为空），只能收不能发");
            if (!_authed) return (false, "Twitch token 无效或已过期（！注意匿名连接不会回 001）");
            try
            {
                await SendAsync(_ws, "PRIVMSG #" + _joined + " :" + text, CancellationToken.None).ConfigureAwait(false);
                return (true, "");
            }
            catch (Exception e) { return (false, e.Message); }
        }

        private Task _loop;

        public void Start()
        {
            if (_run != null) return;
            _run = new CancellationTokenSource();
            _loop = Task.Run(() => LoopAsync(_run.Token));
        }

        /// <summary>取消并等旧循环退出，避免换频道后两条连接同时收。</summary>
        public void Stop()
        {
            var run = _run;
            var loop = _loop;
            _run = null;
            _loop = null;
            _authed = false;
            try { run?.Cancel(); } catch { }
            try { if (loop != null && !loop.IsCompleted) loop.Wait(2000); } catch { }
        }

        private async Task LoopAsync(CancellationToken ct)
        {
            var ch = (Channel ?? "").Trim().TrimStart('#').ToLowerInvariant();
            if (ch.Length == 0) { OnState?.Invoke("no-channel"); return; }
            int backoff = 3000;
            while (!ct.IsCancellationRequested)
            {
                try
                {
                    await RunOnceAsync(ch, ct).ConfigureAwait(false);
                    backoff = 3000;
                }
                catch (OperationCanceledException) { break; }
                catch (Exception e) { OnState?.Invoke("error: " + e.Message); }
                try { await Task.Delay(backoff, ct).ConfigureAwait(false); } catch { break; }
                backoff = Math.Min(backoff * 2, 30000);
            }
            OnState?.Invoke("stopped");
        }

        private async Task RunOnceAsync(string ch, CancellationToken ct)
        {
            using var ws = new ClientWebSocket();
            // Twitch 在国内直连不通，必须借系统代理（TUN 模式下系统代理为空，直连也就通了）
            await ws.ConnectAsync(new Uri("wss://irc-ws.chat.twitch.tv:443"), ct).ConfigureAwait(false);

            var nick = string.IsNullOrEmpty(OAuth) ? ("justinfan" + new Random().Next(10000, 99999)) : ch;
            if (!string.IsNullOrEmpty(OAuth))
                await SendAsync(ws, "PASS " + (OAuth.StartsWith("oauth:") ? OAuth : "oauth:" + OAuth), ct).ConfigureAwait(false);
            await SendAsync(ws, "NICK " + nick, ct).ConfigureAwait(false);
            await SendAsync(ws, "JOIN #" + ch, ct).ConfigureAwait(false);
            _ws = ws; _joined = ch;
            OnState?.Invoke("joined #" + ch);

            var buf = new byte[8192];
            var sb = new StringBuilder();
            while (!ct.IsCancellationRequested && ws.State == WebSocketState.Open)
            {
                var r = await ws.ReceiveAsync(new ArraySegment<byte>(buf), ct).ConfigureAwait(false);
                if (r.MessageType == WebSocketMessageType.Close) { OnState?.Invoke("closed"); return; }
                sb.Append(Encoding.UTF8.GetString(buf, 0, r.Count));
                int nl;
                while ((nl = sb.ToString().IndexOf("\r\n", StringComparison.Ordinal)) >= 0)
                {
                    var line = sb.ToString(0, nl);
                    sb.Remove(0, nl + 2);
                    HandleLine(ws, line, ct);
                }
            }
        }

        private void HandleLine(ClientWebSocket ws, string line, CancellationToken ct)
        {
            if (line.StartsWith("NOTICE", StringComparison.Ordinal) ||
                line.IndexOf("Login authentication failed", StringComparison.Ordinal) >= 0)
            {
                // Twitch 发消息失败不报错，只回 NOTICE（慢模式/重复消息/未验证…），必须打出来
                Log.Write("tw notice: " + line.Trim());
                if (line.IndexOf("Login authentication failed", StringComparison.Ordinal) >= 0)
                {
                    _authed = false;
                    OnState?.Invoke("auth-failed");
                }
                return;
            }
            if (line.IndexOf(" 001 ", StringComparison.Ordinal) >= 0)
            {
                _authed = true;
                OnState?.Invoke("authed");
                return;
            }
            if (line.StartsWith("PING", StringComparison.Ordinal))
            {
                _ = SendAsync(ws, "PONG :tmi.twitch.tv", ct);
                return;
            }
            var idx = line.IndexOf(" PRIVMSG ", StringComparison.Ordinal);
            if (idx < 0)
            {
                // 收包诊断：除了 PING/001/NOTICE，其它行也打一下（前 20 条）
                if (_rawLogged < 20 && line.Length > 0) { _rawLogged++; Log.Write("tw raw: " + line.Substring(0, Math.Min(120, line.Length))); }
                return;
            }
            var head = line.Substring(0, idx);
            var rest = line.Substring(idx + " PRIVMSG ".Length);
            var colon = rest.IndexOf(" :", StringComparison.Ordinal);
            if (colon < 0) return;
            var text = rest.Substring(colon + 2);
            var bang = head.IndexOf('!');
            var user = bang > 0 ? head.Substring(1, bang - 1) : "twitch";
            if (string.IsNullOrEmpty(text)) return;
            OnMessage?.Invoke(user, text);
        }

        private static Task SendAsync(ClientWebSocket ws, string text, CancellationToken ct)
            => ws.SendAsync(new ArraySegment<byte>(Encoding.UTF8.GetBytes(text + "\r\n")),
                            WebSocketMessageType.Text, true, ct);
    }
}
