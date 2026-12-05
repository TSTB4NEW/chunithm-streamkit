using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json.Nodes;

namespace StreamKit.Launcher
{
    /// <summary>分辨率切换：就是 design/serve.py 里那段 Win32 的 C# 版。</summary>
    internal static class DisplayModes
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct DEVMODE
        {
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmDeviceName;
            public ushort dmSpecVersion;
            public ushort dmDriverVersion;
            public ushort dmSize;
            public ushort dmDriverExtra;
            public uint dmFields;
            public int dmPositionX;
            public int dmPositionY;
            public uint dmDisplayOrientation;
            public uint dmDisplayFixedOutput;
            public short dmColor;
            public short dmDuplex;
            public short dmYResolution;
            public short dmTTOption;
            public short dmCollate;
            [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 32)] public string dmFormName;
            public ushort dmLogPixels;
            public uint dmBitsPerPel;
            public uint dmPelsWidth;
            public uint dmPelsHeight;
            public uint dmDisplayFlags;
            public uint dmDisplayFrequency;
            public uint dmICMMethod;
            public uint dmICMIntent;
            public uint dmMediaType;
            public uint dmDitherType;
            public uint dmReserved1;
            public uint dmReserved2;
            public uint dmPanningWidth;
            public uint dmPanningHeight;
        }

        private const uint DM_PELSWIDTH = 0x80000;
        private const uint DM_PELSHEIGHT = 0x100000;
        private const uint DM_DISPLAYFREQUENCY = 0x400000;

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern bool EnumDisplaySettingsW(string deviceName, int modeNum, ref DEVMODE devMode);

        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int ChangeDisplaySettingsW(ref DEVMODE devMode, uint flags);

        private static DEVMODE New()
        {
            var dm = new DEVMODE();
            dm.dmDeviceName = new string('\0', 32);
            dm.dmFormName = new string('\0', 32);
            dm.dmSize = (ushort)Marshal.SizeOf(typeof(DEVMODE));
            return dm;
        }

        public static JsonObject Current()
        {
            var dm = New();
            if (!EnumDisplaySettingsW(null, -1, ref dm)) return null;
            return new JsonObject
            {
                ["width"] = (int)dm.dmPelsWidth,
                ["height"] = (int)dm.dmPelsHeight,
                ["hz"] = (int)dm.dmDisplayFrequency,
                ["bpp"] = (int)dm.dmBitsPerPel
            };
        }

        public static List<int> ModesFor(int w, int h)
        {
            var set = new SortedSet<int>();
            var dm = New();
            for (int i = 0; EnumDisplaySettingsW(null, i, ref dm); i++)
            {
                if ((int)dm.dmPelsWidth == w && (int)dm.dmPelsHeight == h && dm.dmDisplayFrequency > 1)
                    set.Add((int)dm.dmDisplayFrequency);
            }
            return new List<int>(set);
        }

        public static bool Apply(int w, int h, int hz, out string message)
        {
            var dm = New();
            if (!EnumDisplaySettingsW(null, -1, ref dm))
            {
                message = "读不到当前显示模式";
                return false;
            }
            dm.dmPelsWidth = (uint)w;
            dm.dmPelsHeight = (uint)h;
            dm.dmDisplayFrequency = (uint)hz;
            dm.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT | DM_DISPLAYFREQUENCY;
            int r = ChangeDisplaySettingsW(ref dm, 0);
            message = r == 0 ? "ok" : ("ChangeDisplaySettings 返回 " + r);
            return r == 0;
        }

        private static string SavedFile => Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
            Paths.AppName, "display-saved.json");

        public static JsonObject Save()
        {
            var cur = Current();
            if (cur != null)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(SavedFile));
                File.WriteAllText(SavedFile, cur.ToJsonString());
            }
            return cur;
        }

        public static bool Restore(out string message)
        {
            if (!File.Exists(SavedFile))
            {
                message = "没有保存过模式";
                return false;
            }
            var node = JsonNode.Parse(File.ReadAllText(SavedFile));
            int w = (int)node["width"], h = (int)node["height"], hz = (int)node["hz"];
            return Apply(w, h, hz, out message);
        }

        public static bool HasSaved => File.Exists(SavedFile);
    }
}
