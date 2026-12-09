using System;
using System.Diagnostics;
using System.IO;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 插件配置目录（&lt;游戏&gt;\bin\chunithm_streamkit）做成指向 &lt;启动器&gt;\data\plugin-cfg 的目录联接，
    /// 让游戏目录里只剩 chunithm_streamkit.asi。
    ///
    /// 每次启动器启动都会调 Ensure()，所以：
    ///   · 换游戏目录 / 重装启动器 → 自动重新指过去
    ///   · 整个游戏目录被拷到别的机器（联接断成死链）→ 自动删掉死链、在新位置重建
    ///   · 联接被手动删了、目录又变回实体 → 把文件搬进 data 再重新建联接
    /// 建不了联接（权限/盘符不支持）就退回实体目录，功能不受影响。
    /// </summary>
    internal static class PluginConfigLink
    {
        public static string StoreDir => Path.Combine(PluginInstall.LauncherDataDir, "plugin-cfg");

        public static void Ensure()
        {
            try
            {
                if (Paths.Fresh || !Paths.GameBinExists) return;
                var dir = Paths.PluginConfigDir;
                var store = StoreDir;

                FileAttributes attrs;
                bool entryExists = true;
                try { attrs = File.GetAttributes(dir); } catch { attrs = 0; entryExists = false; }
                bool isLink = entryExists && (attrs & FileAttributes.ReparsePoint) != 0;

                if (isLink)
                {
                    string resolved = null;
                    try { resolved = new DirectoryInfo(dir).ResolveLinkTarget(true)?.FullName; } catch { }
                    if (resolved != null && Directory.Exists(resolved) &&
                        string.Equals(Path.GetFullPath(resolved), Path.GetFullPath(store), StringComparison.OrdinalIgnoreCase))
                    {
                        SeedIni(store);
                        return;   // 已经对了
                    }
                    // 已经指向另一个「有 ini 的安装」时不要抢：用户游戏里的配置属于那份安装，
                    // 跑一次 Debug/测试程序就把联结点改走，会让游戏突然读不到配置。
                    if (resolved != null && Directory.Exists(resolved) &&
                        File.Exists(Path.Combine(resolved, "chunithm_streamkit.ini")))
                    {
                        Log.Write("cfg link owned by another install, keep: " + resolved);
                        return;
                    }
                    Log.Write("cfg link stale (" + (resolved ?? "broken") + ") -> " + store);
                    try { Directory.Delete(dir, false); } catch (Exception e) { Log.Write("cfg unlink failed: " + e.Message); return; }
                    entryExists = false; isLink = false;
                }

                Directory.CreateDirectory(store);

                if (entryExists && Directory.Exists(dir))
                {
                    foreach (var entry in new DirectoryInfo(dir).GetFileSystemInfos())
                    {
                        try
                        {
                            var dst = Path.Combine(store, entry.Name);
                            if (entry is DirectoryInfo di)
                            {
                                if (Directory.Exists(dst)) di.MoveTo(dst + "-" + DateTime.Now.ToString("HHmmss"));
                                else di.MoveTo(dst);
                            }
                            else if (entry is FileInfo fi) fi.MoveTo(dst);
                        }
                        catch (Exception e)
                        {
                            Log.Write("cfg move failed " + entry.Name + ": " + e.Message);
                            return;   // 半途失败就保持原样，下次再试
                        }
                    }
                    try { Directory.Delete(dir, true); } catch (Exception e) { Log.Write("cfg rmdir failed: " + e.Message); return; }
                }

                if (!MakeJunction(dir, store))
                {
                    Directory.CreateDirectory(dir);   // 退路：实体目录，功能照旧
                    SeedIni(dir);
                    Log.Write("cfg junction failed, fell back to real dir: " + dir);
                    return;
                }
                SeedIni(store);
                Log.Write("cfg link: " + dir + " -> " + store);
            }
            catch (Exception e) { Log.Write("PluginConfigLink.Ensure failed: " + e.Message); }
        }

        private static void SeedIni(string dir)
        {
            try
            {
                var ini = Path.Combine(dir, "chunithm_streamkit.ini");
                if (File.Exists(ini)) return;
                var tpl = Path.Combine(PluginInstall.PackageDir, "chunithm_streamkit.ini.example");
                if (File.Exists(tpl)) { File.Copy(tpl, ini, false); Log.Write("cfg ini seeded: " + ini); }
            }
            catch (Exception e) { Log.Write("cfg seed failed: " + e.Message); }
        }

        private static bool MakeJunction(string link, string target)
        {
            try
            {
                var psi = new ProcessStartInfo("cmd.exe", "/c mklink /J \"" + link + "\" \"" + target + "\"")
                {
                    UseShellExecute = false,
                    CreateNoWindow = true,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true
                };
                using (var p = Process.Start(psi))
                {
                    p.WaitForExit(5000);
                }
                return Directory.Exists(link) &&
                       (new DirectoryInfo(link).Attributes & FileAttributes.ReparsePoint) != 0;
            }
            catch (Exception e) { Log.Write("mklink failed: " + e.Message); return false; }
        }
    }
}