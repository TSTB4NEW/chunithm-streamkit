using System;
using System.IO;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 老布局迁移。
    ///
    /// 2.0 之前为了让 ini 不落在游戏盘，把 &lt;游戏&gt;\bin\chunithm_streamkit 做成指向
    /// &lt;启动器&gt;\data\plugin-cfg 的目录联接。现在改成：**游戏目录里只留 asi**，
    /// 插件通过 %CSK_INI%（启动器拉起游戏时注入）找到 &lt;启动器&gt;\data\plugin-cfg\chunithm_streamkit.ini。
    ///
    /// Ensure() 每次启动跑一次，负责：
    ///   · 联接指向我们自己的 store → 删掉联接（文件本来就在 store 里，不会丢）
    ///   · 联接指向别处 → 删掉（那是别人的）
    ///   · 实体目录（老用户的 ini/profiles 在游戏里）→ 把 ini 与 profiles 搬到 store，再删掉游戏侧目录
    /// </summary>
    internal static class PluginConfigLink
    {
        public static string StoreDir => Path.Combine(PluginInstall.LauncherDataDir, "plugin-cfg");

        public static void Ensure()
        {
            try
            {
                Directory.CreateDirectory(StoreDir);
                if (Paths.Fresh || !Paths.GameBinExists) return;

                var gameSide = Path.Combine(Paths.GameBin, "chunithm_streamkit");
                if (!EntryExists(gameSide)) return;

                bool isLink = (File.GetAttributes(gameSide) & FileAttributes.ReparsePoint) != 0;
                if (isLink)
                {
                    string resolved = null;
                    try { resolved = new DirectoryInfo(gameSide).ResolveLinkTarget(true)?.FullName; } catch { }
                    try { (new DirectoryInfo(gameSide)).Delete(); } catch (Exception e) { Log.Write("cfg: unlink failed: " + e.Message); }
                    Log.Write("cfg: removed game-dir junction -> " + (resolved ?? "broken"));
                    return;
                }

                // 实体目录：把用户数据搬进来再删
                CopyMissing(Path.Combine(gameSide, "chunithm_streamkit.ini"),
                            Path.Combine(StoreDir, "chunithm_streamkit.ini"));
                var srcProfiles = Path.Combine(gameSide, "profiles");
                if (Directory.Exists(srcProfiles))
                {
                    var dstProfiles = Path.Combine(StoreDir, "profiles");
                    Directory.CreateDirectory(dstProfiles);
                    foreach (var f in Directory.EnumerateFiles(srcProfiles, "*", SearchOption.AllDirectories))
                    {
                        var rel = f.Substring(srcProfiles.Length).TrimStart('\\', '/');
                        var dst = Path.Combine(dstProfiles, rel);
                        if (File.Exists(dst)) continue;
                        Directory.CreateDirectory(Path.GetDirectoryName(dst));
                        File.Copy(f, dst, true);
                    }
                }
                try
                {
                    Directory.Delete(gameSide, true);
                    Log.Write("cfg: migrated out of game dir -> " + StoreDir);
                }
                catch (Exception e) { Log.Write("cfg: game-side dir not removable: " + e.Message); }
            }
            catch (Exception e) { Log.Write("cfg ensure failed: " + e.Message); }
        }

        private static bool EntryExists(string p)
        {
            try { File.GetAttributes(p); return true; } catch { return false; }
        }

        private static void CopyMissing(string src, string dst)
        {
            try
            {
                if (!File.Exists(src) || File.Exists(dst)) return;
                Directory.CreateDirectory(Path.GetDirectoryName(dst));
                File.Copy(src, dst, false);
                Log.Write("cfg: migrated " + Path.GetFileName(src));
            }
            catch (Exception e) { Log.Write("cfg: copy failed " + e.Message); }
        }
    }
}
