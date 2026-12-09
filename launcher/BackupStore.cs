using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 文件备份仓：把「就地 .bak」搬到 &lt;data&gt;\backups\，别往游戏目录里添东西。
    /// 文件名 = &lt;目标路径 hash8&gt;-&lt;原名&gt;&lt;后缀&gt;，避免不同目录同名文件互相覆盖。
    /// 老的"就地 .bak"还在的话会自动搬进来（copy 成功才删原文件，失败就继续用旧的）。
    /// </summary>
    internal static class BackupStore
    {
        public static string Dir => Path.Combine(Paths.PluginDataDir, "backups");

        private static string Key(string target)
        {
            using (var sha = SHA1.Create())
            {
                var h = sha.ComputeHash(Encoding.UTF8.GetBytes((target ?? "").ToLowerInvariant()));
                var sb = new StringBuilder();
                for (int i = 0; i < 4; i++) sb.Append(h[i].ToString("x2"));
                return sb.ToString();
            }
        }

        public static string PathFor(string target, string suffix)
            => Path.Combine(Dir, Key(target) + "-" + Path.GetFileName(target) + suffix);

        /// <summary>按"文件名+后缀"扫仓库：游戏目录被搬动/改名后 hash 会变，但备份还在，
        /// 这种情况要能找回来（同名文件不同目录会混，但比找不到备份强）。</summary>
        private static FileInfo ScanBySuffix(string target, string suffix)
        {
            try
            {
                if (!Directory.Exists(Dir)) return null;
                var want = Path.GetFileName(target) + (suffix ?? "");
                FileInfo best = null;
                foreach (var f in new DirectoryInfo(Dir).GetFiles("*" + want))
                {
                    if (!string.Equals(Friendly(f.Name), want, StringComparison.OrdinalIgnoreCase)) continue;
                    if (best == null || f.LastWriteTime > best.LastWriteTime) best = f;
                }
                return best;
            }
            catch { return null; }
        }

        /// <summary>仓库里已有的那份（顺带把老的"就地 .bak"迁移进来）。没有就返回 null。</summary>
        public static string Existing(string target, string suffix)
        {
            try
            {
                var p = PathFor(target, suffix);
                if (File.Exists(p)) return p;
                var byName = ScanBySuffix(target, suffix);   // 游戏目录搬过家：hash 对不上，但备份还在
                if (byName != null) return byName.FullName;
                var legacy = target + suffix;
                if (!File.Exists(legacy)) return null;
                Directory.CreateDirectory(Dir);
                File.Copy(legacy, p, true);
                try { File.Delete(legacy); Log.Write("backup moved out of game dir: " + Path.GetFileName(legacy)); }
                catch { /* 删不掉就留着，反正仓库里已经有一份 */ }
                return p;
            }
            catch (Exception e) { Log.Write("backup lookup failed " + target + ": " + e.Message); return null; }
        }

        /// <summary>复制 target 进仓库（后缀自己给：.bak / .bak-display / .bak-时间戳）。返回备份路径。</summary>
        public static string Make(string target, string suffix)
        {
            try
            {
                if (!File.Exists(target)) return null;
                Directory.CreateDirectory(Dir);
                var p = PathFor(target, suffix);
                File.Copy(target, p, true);
                try { File.SetLastWriteTime(p, DateTime.Now); } catch { }
                PruneOld(target, suffix);
                return p;
            }
            catch (Exception e) { Log.Write("backup create failed " + target + ": " + e.Message); return null; }
        }

        /// <summary>
        /// 同一个目标（同一份原文件名 + 后缀）只留最近 3 份。
        /// chusanApp.exe 一份 25MB，每打一次补丁就多一份，不剪会把数据目录撑爆。
        /// </summary>
        /// <summary>把一个文件名截到 ".bak" 为止：.bak / .bak-display / .bak-20261207-1601 算同一族。</summary>
        private static string Family(string friendlyName)
        {
            if (string.IsNullOrEmpty(friendlyName)) return friendlyName;
            int i = friendlyName.IndexOf(".bak", StringComparison.OrdinalIgnoreCase);
            return i > 0 ? friendlyName.Substring(0, i + 4) : friendlyName;
        }

        /// <summary>
        /// 启动时扫一遍仓库：同一族（同一份原文件）只留最近 3 份。
        /// Make() 只在"新备份产生时"剪同后缀的，带时间戳的那批（.bak-2026…）永远轮不到，
        /// chusanApp.exe 一份 25MB，久了会把数据目录撑大。
        /// </summary>
        public static void PruneAll()
        {
            try
            {
                if (!Directory.Exists(Dir)) return;
                var groups = new Dictionary<string, List<FileInfo>>();
                foreach (var f in new DirectoryInfo(Dir).GetFiles("*"))
                {
                    var fam = Family(Friendly(f.Name));
                    if (!groups.ContainsKey(fam)) groups[fam] = new List<FileInfo>();
                    groups[fam].Add(f);
                }
                foreach (var kv in groups)
                {
                    if (kv.Value.Count <= 3) continue;
                    kv.Value.Sort((a, b) => b.LastWriteTime.CompareTo(a.LastWriteTime));
                    for (int i = 3; i < kv.Value.Count; i++)
                        try { kv.Value[i].Delete(); Log.Write("backup pruned: " + kv.Value[i].Name); } catch { }
                }
            }
            catch (Exception e) { Log.Write("backup prune-all failed: " + e.Message); }
        }

        private static void PruneOld(string target, string suffix)
        {
            try
            {
                if (!Directory.Exists(Dir)) return;
                // 按「去掉 hash8 前缀后的名字」分组：同一份 ini 在不同目录被备份过会得到不同 hash、
                // 不同文件名，只按完整文件名比是对不上、也就永远剪不掉的。
                var keep = Path.GetFileName(target) + (suffix ?? "");
                var list = new List<FileInfo>();
                foreach (var f in new DirectoryInfo(Dir).GetFiles("*" + keep))
                    if (string.Equals(Friendly(f.Name), keep, StringComparison.OrdinalIgnoreCase)) list.Add(f);
                if (list.Count <= 3) return;
                list.Sort((a, b) => b.LastWriteTime.CompareTo(a.LastWriteTime));
                for (int i = 3; i < list.Count; i++)
                {
                    try { list[i].Delete(); Log.Write("backup pruned: " + list[i].Name); } catch { }
                }
            }
            catch (Exception e) { Log.Write("backup prune failed: " + e.Message); }
        }

        /// <summary>仓库文件名 → 给人看的名字（去掉 hash8- 前缀）。</summary>
        public static string Friendly(string fileName)
        {
            if (string.IsNullOrEmpty(fileName)) return fileName;
            int i = fileName.IndexOf('-');
            return (i > 0 && fileName.Length > i + 1) ? fileName.Substring(i + 1) : fileName;
        }

        /// <summary>某个目标的备份列表（新的在前）。suffixPrefix 例如 ".bak"。</summary>
        public static List<FileInfo> List(string target, string suffixPrefix)
        {
            var res = new List<FileInfo>();
            try
            {
                if (!Directory.Exists(Dir)) return res;
                var stem = Key(target) + "-" + Path.GetFileName(target) + (suffixPrefix ?? "");
                foreach (var f in new DirectoryInfo(Dir).GetFiles(stem + "*"))
                    if (f.Name.StartsWith(stem, StringComparison.OrdinalIgnoreCase)) res.Add(f);
                res.Sort((a, b) => b.LastWriteTime.CompareTo(a.LastWriteTime));
            }
            catch (Exception e) { Log.Write("backup list failed: " + e.Message); }
            return res;
        }

        /// <summary>确保有一份备份：没有就从 target 复制一份进仓库。</summary>
        public static string Ensure(string target, string suffix)
        {
            var have = Existing(target, suffix);
            if (have != null) return have;
            try
            {
                if (!File.Exists(target)) return null;
                Directory.CreateDirectory(Dir);
                var p = PathFor(target, suffix);
                File.Copy(target, p, true);
                Log.Write("backup -> " + p);
                return p;
            }
            catch (Exception e) { Log.Write("backup create failed " + target + ": " + e.Message); return null; }
        }
    }
}