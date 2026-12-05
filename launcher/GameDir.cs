using System;
using System.IO;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 游戏目录写入的统一出口：任何往 &lt;游戏&gt; 里写/删的动作都要经过这里，
    /// 一是留痕（谁在什么时候改了哪个文件、为什么），二是方便回答
    /// "启动器到底动过我游戏目录里的什么"。
    /// 约定：游戏目录只放 asi 和一份 ini，其它数据一律在启动器 data\。
    /// </summary>
    public static class GameDir
    {
        public static string Root
        {
            get
            {
                try { return Paths.GameBin; } catch { return ""; }
            }
        }

        public static bool Inside(string path)
        {
            try
            {
                if (string.IsNullOrEmpty(path)) return false;
                var root = Root;
                if (string.IsNullOrEmpty(root)) return false;
                var full = Path.GetFullPath(path);
                var r = Path.GetFullPath(root);
                return full.StartsWith(r, StringComparison.OrdinalIgnoreCase);
            }
            catch { return false; }
        }

        /// <summary>记一条游戏目录改动。只对目录内的路径生效，目录外（启动器 data）不记。</summary>
        public static void Note(string path, string reason)
        {
            try
            {
                if (!Inside(path)) return;
                Log.Write("gamedir: " + reason + " -> " + path);
            }
            catch { }
        }

        /// <summary>写文件并留痕。</summary>
        public static void Wrote(string path, string reason) => Note(path, reason);
        /// <summary>删文件并留痕。</summary>
        public static void Deleted(string path, string reason) => Note(path, reason + "（删除）");
    }
}
