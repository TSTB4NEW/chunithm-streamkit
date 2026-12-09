using System;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace StreamKit.Launcher
{
    internal static class Program
    {
        [STAThread]
        private static void Main(string[] args)
        {
            // 先解析参数：--fresh 决定状态目录用哪个，必须在建目录之前就知道
            var options = LaunchOptions.Parse(args);
            // 再建状态目录（并搬旧品牌目录），最后才写第一行日志（Log 的路径用的是 const，不触发静态构造）
            Paths.PrepareStateDir(options);
            // 单实例：重复双击就把已有窗口叫到前面
            Log.T("process start");
            Paths.Init(options);
            PluginConfigLink.Ensure();   // 插件配置目录固定成指向 data\plugin-cfg 的联接（自愈）
            PluginInstall.EnsureWebSeeded();   // 解压即用：首次启动把包里的 web\ 铺到 data\web
            Log.T("paths ready");
            Task.Run(() => { try { BackupStore.PruneAll(); } catch { } });   // 备份仓同一族只留 3 份

            // --multi：跳过单实例锁（自动化/自查要开第二个窗口时用）
            bool created = true;
            if (!options.Multi)
            {
                Monitor = new Mutex(true, "Global\\ChunithmStreamkitLauncher", out created);
                if (!created)
                {
                    // 自动化跑（--shot/--js）时安静退出，别在人屏幕上弹框
                    if (string.IsNullOrEmpty(options.Shot) && string.IsNullOrEmpty(options.Js))
                    {
                        MessageBox.Show("启动器已经在运行了。", "Chunithm Streamkit",
                            MessageBoxButtons.OK, MessageBoxIcon.Information);
                    }
                    else
                    {
                        Log.Write("another instance is running; exit quietly");
                    }
                    return;
                }
            }

            void RunApp()
            {

                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);

                Server host = null;
                try
                {
                    host = new Server(options);
                    host.Start();
                    Log.T("http listening");

                    // --headless：只跑服务，不建窗口。自检脚本用它，别在别人屏幕上开开关关。
                    if (options.Headless)
                    {
                        Log.Write("headless: no window, API only");
                        Thread.Sleep(Timeout.Infinite);
                        return;
                    }

                    using (var form = new MainForm(host))
                    {
                        Log.T("form created");
                        Application.Run(form);
                        Log.T("form closed");
                    }
                }
                catch (Exception ex)
                {
                    Log.Write("fatal: " + ex);
                    MessageBox.Show("启动器没能起来：\n\n" + ex.Message,
                        "Chunithm Streamkit", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }
                finally
                {
                    if (host != null) host.Stop();
                }
            }

            RunApp();
            Monitor?.ReleaseMutex();
        }

        private static Mutex Monitor;
    }

    internal sealed class LaunchOptions
    {
        public string Root;      // 静态根（含 ui/ 与 web/）
        public int Port = 8899;
        public bool Dev;         // 直接指向仓库 design/，方便边改边看
        public bool Multi;       // 跳过单实例锁
        public bool Portable;    // --portable / portable.txt：状态目录放 <exe>\state，各份安装互不影响
        public bool Fresh;       // --fresh：测试模式，状态目录用临时目录、每次启动清空（模拟新用户，不保存账户）
        public bool Headless;    // --headless：只起 HTTP 服务，不建窗口（自动化/自检用，别在别人屏幕上弹窗）
        public string Shot;      // --shot=文件：渲染完截一张就退出（自查用）
        public string Js;        // --js=脚本：截图前先跑一段 JS（切页、展开面板）
        public int ShotDelay = 1400;   // --shotdelay=ms：截图前等多久
        public int Width = 1280;
        public int Height = 800;

        public static LaunchOptions Parse(string[] args)
        {
            var o = new LaunchOptions();
            try
            {
                var marker = System.IO.Path.Combine(AppContext.BaseDirectory, "portable.txt");
                if (System.IO.File.Exists(marker)) o.Portable = true;
            }
            catch { }
            foreach (var a in args)
            {
                if (a.StartsWith("--root=", StringComparison.OrdinalIgnoreCase))
                    o.Root = a.Substring(7).Trim('"');
                else if (a.StartsWith("--port=", StringComparison.OrdinalIgnoreCase))
                {
                    int p;
                    if (int.TryParse(a.Substring(7), out p) && p > 0 && p < 65536) o.Port = p;
                }
                else if (a.Equals("--dev", StringComparison.OrdinalIgnoreCase))
                    o.Dev = true;
                else if (a.Equals("--headless", StringComparison.OrdinalIgnoreCase))
                    o.Headless = true;
                else if (a.Equals("--fresh", StringComparison.OrdinalIgnoreCase))
                    o.Fresh = true;
                else if (a.Equals("--portable", StringComparison.OrdinalIgnoreCase))
                    o.Portable = true;
                else if (a.Equals("--multi", StringComparison.OrdinalIgnoreCase))
                    o.Multi = true;
                else if (a.StartsWith("--shot=", StringComparison.OrdinalIgnoreCase))
                    o.Shot = a.Substring(7).Trim('"');
                else if (a.StartsWith("--js=", StringComparison.OrdinalIgnoreCase))
                    o.Js = a.Substring(5).Trim('"');
                else if (a.StartsWith("--jsfile=", StringComparison.OrdinalIgnoreCase))
                {
                    var f = a.Substring(9).Trim('"');
                    try { if (System.IO.File.Exists(f)) o.Js = System.IO.File.ReadAllText(f); }
                    catch (Exception e) { Log.Write("jsfile read failed: " + e.Message); }
                }
                else if (a.StartsWith("--shotdelay=", StringComparison.OrdinalIgnoreCase))
                {
                    int d;
                    if (int.TryParse(a.Substring(12), out d) && d >= 0 && d <= 30000) o.ShotDelay = d;
                }
                else if (a.StartsWith("--size=", StringComparison.OrdinalIgnoreCase))
                {
                    var parts = a.Substring(7).Split('x');
                    int w2, h2;
                    if (parts.Length == 2 && int.TryParse(parts[0], out w2) && int.TryParse(parts[1], out h2))
                    {
                        o.Width = w2; o.Height = h2;
                    }
                }
            }
            return o;
        }
    }
}
