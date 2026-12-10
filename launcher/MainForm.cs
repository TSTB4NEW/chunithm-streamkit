using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 无边框窗口 + WebView2。标题栏、拖动、最小化/最大化/关闭都由页面上的
    /// .titlebar 负责（跟设计稿一模一样），原生这侧只回消息。
    /// </summary>
    internal sealed class MainForm : Form
    {
        private const int WM_NCHITTEST = 0x0084;
        private const int WM_NCLBUTTONDOWN = 0x00A1;
        private const int HTCLIENT = 1;
        private const int HTCAPTION = 2;
        private const int HTLEFT = 10, HTRIGHT = 11, HTTOP = 12, HTTOPLEFT = 13;
        private const int HTTOPRIGHT = 14, HTBOTTOM = 15, HTBOTTOMLEFT = 16, HTBOTTOMRIGHT = 17;
        private const int DWMWA_WINDOW_CORNER_PREFERENCE = 33;

        [DllImport("user32.dll")]
        private static extern bool ReleaseCapture();

        [DllImport("user32.dll")]
        private static extern IntPtr SendMessage(IntPtr hWnd, int msg, IntPtr wParam, IntPtr lParam);

        [DllImport("dwmapi.dll")]
        private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int value, int size);

        private readonly Server _host;
        private readonly WebView2 _web;
        private const int Grip = 6;
        private const double DesignW = 1280.0;
        private const double DesignH = 800.0;
        private double _dpiScale = 1.0;

        public MainForm(Server host)
        {
            _host = host;

            Text = "Chunithm Streamkit";
            // 任务栏按钮用的是 Form.Icon，不设就用 WinForms 的默认图标
            //（exe 里嵌了 app.ico，但窗口不会自动用它）
            try
            {
                Icon = System.Drawing.Icon.ExtractAssociatedIcon(Application.ExecutablePath);
                Log.Write("form icon: " + (Icon != null ? Icon.Width + "x" + Icon.Height : "none"));
            }
            catch (Exception e) { Log.Write("form icon failed: " + e.Message); }
            FormBorderStyle = FormBorderStyle.None;
            StartPosition = FormStartPosition.CenterScreen;
            // 设计稿是 1280×720 CSS px；屏幕缩放 150% 时窗口也要按物理像素放大，
            // 否则 CSS 视口只剩 855×480，侧栏文字会被断点藏掉。
            AutoScaleMode = AutoScaleMode.None;
            float scale = 1f;
            try
            {
                using (var g = Graphics.FromHwnd(IntPtr.Zero)) scale = Math.Max(1f, g.DpiX / 96f);
            }
            catch { }
            _dpiScale = scale;
            var work = Screen.PrimaryScreen.WorkingArea;
            int wantW = (int)Math.Round(Paths.Options.Width * scale);
            int wantH = (int)Math.Round(Paths.Options.Height * scale);
            ClientSize = new Size(Math.Min(wantW, work.Width - 40), Math.Min(wantH, work.Height - 40));
            MinimumSize = new Size((int)(1080 * scale), (int)(640 * scale));
            BackColor = Color.FromArgb(0xF6, 0xF6, 0xF8);
            DoubleBuffered = true;
            KeyPreview = true;

            _web = new WebView2
            {
                Dock = DockStyle.Fill,
                DefaultBackgroundColor = Color.FromArgb(0xF6, 0xF6, 0xF8)
            };
            Controls.Add(_web);
            Load += OnLoadAsync;
        }

        private async void OnLoadAsync(object sender, EventArgs e)
        {
            Log.T("form Load");
            // --offscreen：挪到屏幕外再显示。WebView2 需要有窗口才能渲染（审计要真 DOM），
            // 但没必要真让人看见 —— 自检时窗口一个接一个弹出来很烦。
            ApplyRoundCorners();
            try
            {
                // 别再用 Paths.AppName 拼：那是个 const，--fresh 换了 StateDir 它会跟着错
                var dataDir = Paths.WebViewDataDir;
                var env = await CoreWebView2Environment.CreateAsync(null, dataDir);
                Log.T("webview env ready");
                await _web.EnsureCoreWebView2Async(env);
                Log.T("webview core ready");

                var core = _web.CoreWebView2;
                core.Settings.AreDefaultContextMenusEnabled = Paths.Options.Dev;
                core.Settings.AreDevToolsEnabled = Paths.Options.Dev;
                core.Settings.IsStatusBarEnabled = false;
                core.Settings.IsZoomControlEnabled = false;
                // 输入框不想弹"保存的信息"那种自动填充气泡
                try { core.Settings.IsGeneralAutofillEnabled = false; } catch { }
                try { core.Settings.IsPasswordAutosaveEnabled = false; } catch { }
                core.Settings.AreBrowserAcceleratorKeysEnabled = Paths.Options.Dev;
                core.WebMessageReceived += OnWebMessage;
                core.NavigationCompleted += async (s2, e2) =>
                {
                    FitToDesign();
                    Log.T("navigated ok=" + e2.IsSuccess);
                    Log.Write("navigated ok=" + e2.IsSuccess + " zoom=" + _web.ZoomFactor.ToString("0.00") +
                              " client=" + ClientSize.Width + "x" + ClientSize.Height + " dpi=" + _dpiScale);
                    if (!string.IsNullOrEmpty(Paths.Options.Shot)) await CaptureAndExit(Paths.Options.Shot);
                };

                _web.Source = new Uri(_host.EntryUrl);
            }
            catch (Exception ex)
            {
                Log.Write("webview init failed: " + ex);
                MessageBox.Show(
                    "窗口初始化失败（多半是缺 WebView2 运行时）：\n\n" + ex.Message,
                    "Chunithm Streamkit", MessageBoxButtons.OK, MessageBoxIcon.Error);
                Close();
            }
        }

        /// <summary>
        /// 设计稿按 1280×720 CSS px 画。窗口比这小的时候按比例缩一下页面，
        /// 宁可整体小一点，也不要触发侧栏塌缩、卡片换行。
        /// </summary>
        /// <summary>
        /// 按「页面实测的 CSS 视口」反过来算缩放。
        /// 以前是 ClientSize / 假设的 DPI：机器上 WebView2 实际用的缩放和
        /// Graphics.DpiX 对不上时（实测 1600px 客户区只给到 1123 CSS px），
        /// 页面就比设计稿 1280 窄，横向滚动条出来、左边栏被截。
        /// 实测值 + 反比换算，一次就能对齐。
        /// </summary>
        private async void FitToDesign()
        {
            try
            {
                if (_web?.CoreWebView2 == null) return;
                // 页面（.win）已经随窗口自适应，正常情况下不需要缩放：
                // 只有真的溢出（scrollWidth > clientWidth）才按比例缩，宁可小一点也不要横向滚动条。
                string raw = await _web.CoreWebView2.ExecuteScriptAsync(
                    "(function(){var d=document.documentElement;return d?{w:d.clientWidth,s:d.scrollWidth}:null;})()");
                if (string.IsNullOrEmpty(raw) || raw == "null") return;
                var node = System.Text.Json.Nodes.JsonNode.Parse(raw);   // 返回对象时这里已经是 JSON
                double cssW = double.Parse(node["w"].ToString());
                double scrollW = double.Parse(node["s"].ToString());
                if (cssW <= 0) return;
                double zoom = scrollW > cssW + 2 ? Math.Max(0.8, Math.Min(1.0, cssW / DesignW)) : 1.0;
                if (Math.Abs(zoom - _web.ZoomFactor) > 0.005)
                {
                    _web.ZoomFactor = zoom;
                    Log.Write("fit zoom=" + zoom.ToString("0.000") + " cssW=" + cssW.ToString("0"));
                }
            }
            catch (Exception e) { Log.Write("fit failed: " + e.Message); }
        }

        /// <summary>自查用：把 WebView2 渲染结果直接存成 PNG（不截屏、不抢焦点）。</summary>
        private async System.Threading.Tasks.Task CaptureAndExit(string path)
        {
            try
            {
                if (!string.IsNullOrEmpty(Paths.Options.Js))
                {
                    var res = await _web.CoreWebView2.ExecuteScriptAsync(Paths.Options.Js);
                    if (!string.IsNullOrEmpty(res) && res != "null")
                        Log.Write("js: " + (res.Length > 600 ? res.Substring(0, 600) : res));
                }
                await System.Threading.Tasks.Task.Delay(Math.Max(0, Paths.Options.ShotDelay));
                using (var fs = System.IO.File.Create(path))
                {
                    await _web.CoreWebView2.CapturePreviewAsync(
                        CoreWebView2CapturePreviewImageFormat.Png, fs);
                }
                Log.Write("shot saved " + path);
            }
            catch (Exception ex)
            {
                Log.Write("shot failed: " + ex.Message);
            }
            BeginInvoke(new Action(Close));
        }

        private void OnWebMessage(object sender, CoreWebView2WebMessageReceivedEventArgs e)
        {
            string raw;
            try { raw = e.TryGetWebMessageAsString(); }
            catch { return; }

            string cmd = raw;
            JsonNode node = null;
            try
            {
                node = JsonNode.Parse(raw);
                if (node is JsonObject o && o["cmd"] != null) cmd = o["cmd"].ToString();
            }
            catch { }

            switch (cmd)
            {
                case "min":
                    WindowState = FormWindowState.Minimized;
                    break;
                case "max":
                    WindowState = WindowState == FormWindowState.Maximized
                        ? FormWindowState.Normal
                        : FormWindowState.Maximized;
                    break;
                case "restore":
                    WindowState = FormWindowState.Normal;
                    break;
                case "close":
                    Close();
                    break;
                case "drag":
                    ReleaseCapture();
                    SendMessage(Handle, WM_NCLBUTTONDOWN, (IntPtr)HTCAPTION, IntPtr.Zero);
                    break;
                case "state":
                    Post(new JsonObject { ["cmd"] = "state", ["max"] = WindowState == FormWindowState.Maximized });
                    break;
                case "devtools":
                    _web.CoreWebView2?.OpenDevToolsWindow();
                    break;
                case "log":
                    Log.Write("ui: " + (node?["msg"]?.ToString() ?? ""));
                    break;
            }
        }

        private void Post(JsonNode payload)
        {
            try { _web.CoreWebView2?.PostWebMessageAsJson(payload.ToJsonString()); } catch { }
        }

        private void ApplyRoundCorners()
        {
            int pref = 2; // DWMWCP_ROUND
            try { DwmSetWindowAttribute(Handle, DWMWA_WINDOW_CORNER_PREFERENCE, ref pref, sizeof(int)); }
            catch { }
        }

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == WM_NCHITTEST && WindowState == FormWindowState.Normal)
            {
                base.WndProc(ref m);
                if ((int)m.Result == HTCLIENT)
                {
                    long lp = m.LParam.ToInt64();
                    int sx = unchecked((short)(lp & 0xFFFF));
                    int sy = unchecked((short)((lp >> 16) & 0xFFFF));
                    var p = PointToClient(new Point(sx, sy));
                    int w = ClientSize.Width, h = ClientSize.Height;
                    bool left = p.X <= Grip, right = p.X >= w - Grip;
                    bool top = p.Y <= Grip, bottom = p.Y >= h - Grip;

                    if (top && left) m.Result = (IntPtr)HTTOPLEFT;
                    else if (top && right) m.Result = (IntPtr)HTTOPRIGHT;
                    else if (bottom && left) m.Result = (IntPtr)HTBOTTOMLEFT;
                    else if (bottom && right) m.Result = (IntPtr)HTBOTTOMRIGHT;
                    else if (left) m.Result = (IntPtr)HTLEFT;
                    else if (right) m.Result = (IntPtr)HTRIGHT;
                    else if (top) m.Result = (IntPtr)HTTOP;
                    else if (bottom) m.Result = (IntPtr)HTBOTTOM;
                }
                return;
            }
            base.WndProc(ref m);
        }

        protected override void OnResize(EventArgs e)
        {
            base.OnResize(e);
            if (_web != null && _web.CoreWebView2 != null) FitToDesign();
            Post(new JsonObject { ["cmd"] = "state", ["max"] = WindowState == FormWindowState.Maximized });
        }
    }
}
