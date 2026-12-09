using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    /// <summary>
    /// chusanApp.exe 补丁引擎 —— chuni_patch.py 的 C# 移植，签名/偏移表保持一致。
    /// 补丁项：跳跑图动画 / 曲数上限 3→6 / 解锁曲数钳制 / 跳过总分结算。
    /// </summary>
    internal static class PatchEngine
    {
        public const string BackupSuffix = ".bak_chunipatch";

        private static readonly byte[] MapOn = Hex("8B8E840000006A01E8");
        private static readonly byte[] MapOff = Hex("8B8E840000006A00E8");
        private static readonly byte[] TrkHead = Hex("B803000000C3");
        private static readonly byte[] TrkNext = Hex("8B44240453B314");
        private static readonly byte[] ClampSig = Hex("B8090000003BF05F0F47F08BC65E5D5B83C408C3");
        private static readonly byte[] TrSig = Hex("C746140D000000");

        private const uint TrLo = 0x9F3000, TrHi = 0x9FF000;

        private static readonly Dictionary<long, int> KnownMap = new Dictionary<long, int>
            { { 26064384, 0x8D63DA }, { 26306048, 0x8FBCBA } };
        private static readonly Dictionary<long, int> KnownTrk = new Dictionary<long, int>
            { { 26064384, 0x3EE331 }, { 26306048, 0x3F1461 } };
        private static readonly Dictionary<long, int> KnownClamp = new Dictionary<long, int>
            { { 26064384, 0x6F8B82 }, { 26306048, 0x7108D2 } };
        private static readonly Dictionary<long, int[]> KnownTotal = new Dictionary<long, int[]>
            { { 26306048, new[] { 0x9F4462, 0x9FCFDC, 0x9F609C } } };

        private static readonly string[] Keys = { "map", "tracks", "clamp", "total" };
        private static readonly string[] Labels =
            { "跳过跑图动画", "曲数上限 3→6", "解锁曲数钳制", "跳过总分结算" };

        private sealed class Hit
        {
            public int Offset;
            public byte Old;
            public byte New;
            public int Width = 1;   // tracks 是 4 字节
        }

        private static byte[] Hex(string s)
        {
            var b = new byte[s.Length / 2];
            for (int i = 0; i < b.Length; i++)
                b[i] = Convert.ToByte(s.Substring(i * 2, 2), 16);
            return b;
        }

        private static int IndexOf(byte[] data, byte[] sig, int from)
        {
            for (int i = from; i <= data.Length - sig.Length; i++)
            {
                bool ok = true;
                for (int j = 0; j < sig.Length; j++)
                    if (data[i + j] != sig[j]) { ok = false; break; }
                if (ok) return i;
            }
            return -1;
        }

        private static List<Hit> FindMap(byte[] d)
        {
            int i = IndexOf(d, MapOn, 0);
            if (i >= 0) return new List<Hit> { new Hit { Offset = i + 7, Old = 1, New = 0 } };
            i = IndexOf(d, MapOff, 0);
            if (i >= 0) return new List<Hit> { new Hit { Offset = i + 7, Old = 1, New = 0 } };
            int off;
            return KnownMap.TryGetValue(d.Length, out off)
                ? new List<Hit> { new Hit { Offset = off, Old = 1, New = 0 } }
                : null;
        }

        private static List<Hit> FindTracks(byte[] d)
        {
            int st = 0;
            while (true)
            {
                int i = IndexOf(d, TrkHead, st);
                if (i < 0) break;
                st = i + 1;
                int j = i + TrkHead.Length;
                int k = j;
                while (k < j + 16 && k < d.Length && d[k] == 0xCC) k++;
                if (k + TrkNext.Length <= d.Length)
                {
                    bool ok = true;
                    for (int n = 0; n < TrkNext.Length; n++)
                        if (d[k + n] != TrkNext[n]) { ok = false; break; }
                    if (ok) return new List<Hit> { new Hit { Offset = i + 1, Old = 0x03, New = 0x06, Width = 4 } };
                }
            }
            int off;
            return KnownTrk.TryGetValue(d.Length, out off)
                ? new List<Hit> { new Hit { Offset = off, Old = 0x03, New = 0x06, Width = 4 } }
                : null;
        }

        private static List<Hit> FindClamp(byte[] d)
        {
            int i = IndexOf(d, ClampSig, 0);
            if (i >= 0) return new List<Hit> { new Hit { Offset = i + 10, Old = 0xF0, New = 0xC0 } };
            int off;
            return KnownClamp.TryGetValue(d.Length, out off)
                ? new List<Hit> { new Hit { Offset = off, Old = 0xF0, New = 0xC0 } }
                : null;
        }

        private static List<Hit> FindTotal(byte[] d)
        {
            int[] known;
            if (KnownTotal.TryGetValue(d.Length, out known))
            {
                var list = new List<Hit>();
                foreach (var off in known) list.Add(new Hit { Offset = off, Old = 0x0D, New = 0x0E });
                return list;
            }

            uint baseAddr; List<(uint va, uint vs, uint rp, uint rs)> secs;
            Sections(d, out baseAddr, out secs);
            var outp = new List<Hit>();
            int st = 0;
            while (true)
            {
                int i = IndexOf(d, TrSig, st);
                if (i < 0) break;
                st = i + 1;
                long? rva = Off2Rva(i, secs);
                if (rva == null) continue;
                uint va = (uint)(baseAddr + rva.Value);
                if (va >= TrLo && va <= TrHi) outp.Add(new Hit { Offset = i + 3, Old = 0x0D, New = 0x0E });
            }
            return outp.Count > 0 ? outp : null;
        }

        private static void Sections(byte[] d, out uint imageBase, out List<(uint, uint, uint, uint)> secs)
        {
            secs = new List<(uint, uint, uint, uint)>();
            uint peOff = BitConverter.ToUInt32(d, 0x3C);
            int coff = (int)peOff + 4;
            ushort nsec = BitConverter.ToUInt16(d, coff + 2);
            ushort optsz = BitConverter.ToUInt16(d, coff + 16);
            int opt = coff + 20;
            imageBase = BitConverter.ToUInt32(d, opt + 28);
            int secoff = opt + optsz;
            for (int i = 0; i < nsec; i++)
            {
                int o = secoff + i * 40;
                uint vs = BitConverter.ToUInt32(d, o + 8);
                uint va = BitConverter.ToUInt32(d, o + 12);
                uint rs = BitConverter.ToUInt32(d, o + 16);
                uint rp = BitConverter.ToUInt32(d, o + 20);
                secs.Add((va, vs, rp, rs));
            }
        }

        private static long? Off2Rva(int off, List<(uint va, uint vs, uint rp, uint rs)> secs)
        {
            foreach (var s in secs)
            {
                if (off >= s.rp && off < s.rp + s.rs) return s.va + (off - s.rp);
            }
            return null;
        }

        private static List<List<Hit>> Collect(byte[] d)
        {
            return new List<List<Hit>>
            {
                FindMap(d), FindTracks(d), FindClamp(d), FindTotal(d)
            };
        }

        private static string Label(int idx) => idx < Labels.Length ? Labels[idx] : ("补丁" + idx);
        private static string KeyOf(int idx) => idx < Keys.Length ? Keys[idx] : idx.ToString();


        public static JsonObject Status()
        {
            var exe = Paths.FindChusan();
            if (exe == null)
            {
                return new JsonObject
                {
                    ["ok"] = false,
                    ["need_locate"] = true,
                    ["hint"] = "没找到 chusanApp.exe，请手动指定",
                    ["game_bin"] = Paths.GameBin
                };
            }

            byte[] data;
            try { data = File.ReadAllBytes(exe); }
            catch (Exception e)
            {
                return new JsonObject { ["ok"] = false, ["error"] = "读取失败：" + e.Message, ["exe"] = exe };
            }

            var groups = Collect(data);
            var items = new JsonArray();
            bool allOn = true;

            for (int idx = 0; idx < groups.Count; idx++)
            {
                var hits = groups[idx];
                var key = KeyOf(idx);
                var obj = new JsonObject { ["key"] = key, ["name"] = Label(idx) };

                if (hits == null || hits.Count == 0)
                {
                    obj["state"] = "missing";
                    obj["offset"] = null;
                    allOn = false;
                    items.Add(obj);
                    continue;
                }

                int on = 0, offCnt = 0;
                var offs = new JsonArray();
                foreach (var h in hits)
                {
                    offs.Add("0x" + h.Offset.ToString("X"));
                    byte cur = data[h.Offset];
                    if (cur == h.New) on++;
                    else if (cur == h.Old) offCnt++;
                    else offCnt--;
                }
                // tracks 的"值"不是单字节，读 4 字节看当前曲数
                if (key == "tracks")
                    obj["tracks_now"] = BitConverter.ToInt32(data, hits[0].Offset);

                string state = on == hits.Count ? "on" : (offCnt == hits.Count ? "off" : "mixed");
                if (state != "on") allOn = false;
                obj["state"] = state;
                obj["offset"] = offs[0]?.ToString();
                obj["offsets"] = offs;
                obj["count"] = hits.Count;
                items.Add(obj);
            }

            JsonNode backup = null;
            var bakPath = BackupStore.Existing(exe, BackupSuffix);
            if (bakPath != null && File.Exists(bakPath))
            {
                var fi = new FileInfo(bakPath);
                backup = new JsonObject
                {
                    ["path"] = bakPath,
                    ["size"] = fi.Length,
                    ["time"] = fi.LastWriteTime.ToString("yyyy-MM-dd HH:mm")
                };
                // 备份里到底是不是"原版"？打补丁前才创建的话应该是全 Old；
                // 如果它自带补丁字节，说明这份 .bak 是打完之后才留的（或者被人覆盖过）——还原它会带回补丁。
                try
                {
                    var bd = File.ReadAllBytes(bakPath);
                    var carried = new JsonArray();
                    bool anyOld = false, anyOther = false;
                    for (int idx = 0; idx < groups.Count; idx++)
                    {
                        var hits = groups[idx];
                        if (hits == null) continue;
                        bool hasNew = false;
                        foreach (var h in hits)
                        {
                            if (bd.Length <= h.Offset) { anyOther = true; continue; }
                            byte b = bd[h.Offset];
                            if (b == h.New) hasNew = true;
                            else if (b == h.Old) anyOld = true;
                            else anyOther = true;
                        }
                        if (hasNew) carried.Add(Label(idx));
                    }
                    backup["patched_items"] = carried;
                    backup["original"] = carried.Count == 0 && anyOld && !anyOther;
                }
                catch (Exception e) { Log.Write("patch backup scan failed: " + e.Message); }
            }

            return new JsonObject
            {
                ["ok"] = true,
                ["exe"] = exe,
                ["size"] = data.Length,
                ["items"] = items,
                ["all_on"] = allOn,
                ["backup"] = backup,
                ["experimental"] = true
            };
        }

        public static JsonObject Apply(JsonObject sel, bool revert)
        {
            var exe = Paths.FindChusan();
            if (exe == null)
                return new JsonObject { ["ok"] = false, ["need_locate"] = true, ["error"] = "没找到 chusanApp.exe" };

            var backup = BackupStore.Existing(exe, BackupSuffix);

            if (revert)
            {
                if (backup == null || !File.Exists(backup))
                    return new JsonObject { ["ok"] = false, ["error"] = "没有备份文件" };
                try
                {
                    File.Copy(backup, exe, true);
                    return new JsonObject { ["ok"] = true, ["reverted"] = true, ["from"] = backup };
                }
                catch (Exception e)
                {
                    return new JsonObject { ["ok"] = false, ["error"] = "还原失败：" + e.Message };
                }
            }

            if (Paths.GameRunning)
                return new JsonObject { ["ok"] = false, ["error"] = "游戏正在运行，先退出再改文件" };

            byte[] data;
            try { data = File.ReadAllBytes(exe); }
            catch (Exception e) { return new JsonObject { ["ok"] = false, ["error"] = "读取失败：" + e.Message }; }

            var groups = Collect(data);
            var writes = new List<(int off, byte[] blob, string label)>();
            var missing = new List<string>();

            for (int idx = 0; idx < groups.Count; idx++)
            {
                var key = KeyOf(idx);
                var want = sel != null && sel[key] != null ? sel[key].ToString() : null;
                // 显式 false = 把这个补丁**还原**回原版字节（以前取消勾选等于什么都不做，界面看起来"没保存"）
                bool explicitOff = want == "0" || want == "false" || want == "False";

                var hits = groups[idx];

                if (explicitOff)
                {
                    if (hits == null || hits.Count == 0) continue;
                    if (key == "tracks")
                    {
                        writes.Add((hits[0].Offset, BitConverter.GetBytes(3), "曲数上限 = 3 首（还原）"));
                        continue;
                    }
                    foreach (var h in hits)
                        if (h.Width == 1 && data[h.Offset] == h.New)
                            writes.Add((h.Offset, new[] { h.Old }, Label(idx) + "（还原）"));
                    continue;
                }

                if (want != "1" && want != "true" && want != "True") continue;
                if (hits == null || hits.Count == 0) { missing.Add(Label(idx)); continue; }

                if (key == "tracks")
                {
                    int n = 6;
                    var tn = sel["tracks_now"] ?? sel["tracks_value"];
                    if (tn != null) int.TryParse(tn.ToString(), out n);
                    n = Math.Max(1, Math.Min(99, n));
                    // 值本来就一样就别算一次"改动"，否则日志里会出现莫名其妙的 "已应用 2 处"
                    int cur = hits[0].Offset + 4 <= data.Length
                        ? BitConverter.ToInt32(data, hits[0].Offset) : -1;
                    if (cur != n)
                        writes.Add((hits[0].Offset, BitConverter.GetBytes(n), "曲数上限 = " + n + " 首"));
                    continue;
                }

                foreach (var h in hits)
                    if (data[h.Offset] == h.Old)
                        writes.Add((h.Offset, new[] { h.New }, Label(idx)));
            }

            if (missing.Count > 0)
                return new JsonObject { ["ok"] = false, ["error"] = "「" + string.Join("、", missing) + "」定位失败，未改动文件" };

            if (writes.Count == 0)
                return new JsonObject { ["ok"] = true, ["changed"] = 0, ["note"] = "选中的项都已生效" };

            try
            {
                backup = BackupStore.Ensure(exe, BackupSuffix) ?? backup;
                foreach (var w in writes)
                    Array.Copy(w.blob, 0, data, w.off, w.blob.Length);
                File.WriteAllBytes(exe, data);
            }
            catch (Exception e)
            {
                return new JsonObject { ["ok"] = false, ["error"] = "写入失败：" + e.Message };
            }

            var applied = new JsonArray();
            foreach (var w in writes) applied.Add(w.label);
            return new JsonObject
            {
                ["ok"] = true,
                ["changed"] = writes.Count,
                ["backup"] = backup,
                ["applied"] = applied
            };
        }
    }
}
