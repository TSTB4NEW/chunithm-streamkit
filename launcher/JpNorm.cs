using System.Collections.Generic;
using System.Text;

namespace StreamKit.Launcher
{
    /// <summary>
    /// 日文文本归一化（从插件 src/jpnorm.h 原样搬过来，表也是同一份）：
    ///   ToHans         片假名→平假名 + 日文新字体/异体→简体   「千本桜」→「千本樱」
    ///   KanaToRomaji   假名→罗马音（拗音/促音/长音），汉字原样保留
    ///   HasKana        假名 ≥2 个才值得生成罗马音索引
    /// </summary>
    public static class JpNorm
    {
        private static readonly Dictionary<int, int> Hans = new Dictionary<int, int>
        {
            { 0x6771, 0x4E1C },
            { 0x697D, 0x4E50 },
            { 0x97FF, 0x54CD },
            { 0x685C, 0x6A31 },
            { 0x7ADC, 0x9F99 },
            { 0x9F8D, 0x9F99 },
            { 0x60AA, 0x6076 },
            { 0x696D, 0x4E1A },
            { 0x5263, 0x5251 },
            { 0x9ED2, 0x9ED1 },
            { 0x84BC, 0x82CD },
            { 0x7D05, 0x7EA2 },
            { 0x9280, 0x94F6 },
            { 0x9244, 0x94C1 },
            { 0x92FC, 0x94A2 },
            { 0x98A8, 0x98CE },
            { 0x96F2, 0x4E91 },
            { 0x96FB, 0x7535 },
            { 0x8ECA, 0x8F66 },
            { 0x98DB, 0x98DE },
            { 0x9CE5, 0x9E1F },
            { 0x9B5A, 0x9C7C },
            { 0x7363, 0x517D },
            { 0x5922, 0x68A6 },
            { 0x611B, 0x7231 },
            { 0x6D99, 0x6CEA },
            { 0x7D42, 0x7EC8 },
            { 0x7D76, 0x7EDD },
            { 0x7121, 0x65E0 },
            { 0x8ABF, 0x8C03 },
            { 0x8CDB, 0x8D5E },
            { 0x9023, 0x8FDE },
            { 0x6483, 0x51FB },
            { 0x8FBA, 0x8FB9 },
            { 0x8EE2, 0x8F6C },
            { 0x5909, 0x53D8 },
            { 0x8AAD, 0x8BFB },
            { 0x5199, 0x5199 },
            { 0x4F53, 0x4F53 },
            { 0x56FD, 0x56FD },
            { 0x5B66, 0x5B66 },
            { 0x4F1A, 0x4F1A },
            { 0x4E07, 0x4E07 },
            { 0x70BA, 0x4E3A },
            { 0x5F93, 0x4ECE },
            { 0x6642, 0x65F6 },
            { 0x9593, 0x95F4 },
            { 0x95A2, 0x5173 },
            { 0x958B, 0x5F00 },
            { 0x9580, 0x95E8 },
            { 0x554F, 0x95EE },
            { 0x984C, 0x9898 },
            { 0x96E3, 0x96BE },
            { 0x7DDA, 0x7EBF },
            { 0x7DD1, 0x7EFF },
            { 0x85CD, 0x84DD },
            { 0x8F1D, 0x8F89 },
            { 0x9583, 0x95EA },
            { 0x93E1, 0x955C },
            { 0x9396, 0x9501 },
            { 0x9283, 0x67AA },
            { 0x5F3E, 0x5F39 },
            { 0x58CA, 0x574F },
            { 0x6EC5, 0x706D },
            { 0x9060, 0x8FDC },
            { 0x8A18, 0x8BB0 },
            { 0x61B6, 0x5FC6 },
            { 0x7D04, 0x7EA6 },
            { 0x904B, 0x8FD0 },
            { 0x8DE1, 0x8FF9 },
            { 0x73FE, 0x73B0 },
            { 0x5B9F, 0x5B9E },
            { 0x4EEE, 0x5047 },
            { 0x904E, 0x8FC7 },
            { 0x9CF4, 0x9E23 },
            { 0x8F2A, 0x8F6E },
            { 0x899A, 0x89C9 },
            { 0x91C8, 0x91CA },
            { 0x559A, 0x5524 },
            { 0x9858, 0x613F },
            { 0x58F0, 0x58F0 },
            { 0x8449, 0x53F6 },
            { 0x8A9E, 0x8BED },
            { 0x4F1D, 0x4F20 },
            { 0x8AAC, 0x8BF4 },
            { 0x8A71, 0x8BDD },
            { 0x6B74, 0x5386 },
            { 0x59EB, 0x59EC },
            { 0x8056, 0x5723 },
            { 0x970A, 0x7075 },
            { 0x83EF, 0x534E },
            { 0x5D50, 0x5C9A },
            { 0x5712, 0x56ED },
            { 0x9375, 0x952E },
            { 0x713C, 0x70E7 },
            { 0x8133, 0x8111 },
            { 0x6F3F, 0x6D46 },
            { 0x5F37, 0x5F3A },
            { 0x52DD, 0x80DC },
            { 0x8CA0, 0x8D1F },
            { 0x6226, 0x6218 },
            { 0x95D8, 0x6597 },
            { 0x52D5, 0x52A8 },
            { 0x50CD, 0x52A8 },
            { 0x6C17, 0x6C14 },
            { 0x967D, 0x9633 },
            { 0x9670, 0x9634 },
            { 0x6681, 0x6653 },
            { 0x9727, 0x96FE },
            { 0x6C37, 0x51B0 },
            { 0x7114, 0x7130 },
            { 0x84EE, 0x83B2 },
            { 0x5BFE, 0x5BF9 },
            { 0x5E7E, 0x51E0 },
            { 0x96A3, 0x90BB },
            { 0x5275, 0x521B },
            { 0x5FA9, 0x590D },
            { 0x5E30, 0x5F52 },
            { 0x7F70, 0x7F5A },
            { 0x5BE9, 0x5BA1 },
            { 0x7D46, 0x7ECA },
            { 0x7E4B, 0x7CFB },
            { 0x7D99, 0x7EE7 },
            { 0x7D9A, 0x7EED },
            { 0x6975, 0x6781 },
            { 0x9CF3, 0x51E4 },
            { 0x7345, 0x72EE },
            { 0x9DB4, 0x9E64 },
            { 0x4E80, 0x9F9F },
            { 0x9BE8, 0x9CB8 },
            { 0x69D8, 0x6837 },
            { 0x9054, 0x8FBE },
            { 0x50D5, 0x4EC6 },
            { 0x8AB0, 0x8C01 },
            { 0x507D, 0x4F2A },
            { 0x7D75, 0x7ED8 },
            { 0x95C7, 0x6697 },
            { 0x767A, 0x53D1 },
            { 0x9AEA, 0x53D1 },
            { 0x6B6F, 0x9F7F },
            { 0x50B7, 0x4F24 },
            { 0x81D3, 0x810F },
            { 0x4ECF, 0x4F5B },
            { 0x8C9D, 0x8D1D },
            { 0x7A40, 0x8C37 },
            { 0x9EA6, 0x9EA6 },
            { 0x6E6F, 0x6C64 },
            { 0x9577, 0x957F },
            { 0x5E83, 0x5E7F },
            { 0x8EFD, 0x8F7B },
            { 0x9045, 0x8FDF },
            { 0x6E80, 0x6EE1 },
            { 0x500B, 0x4E2A },
            { 0x7D44, 0x7EC4 },
            { 0x6570, 0x6570 },
            { 0x8A08, 0x8BA1 },
            { 0x5897, 0x589E },
            { 0x6E1B, 0x51CF },
            { 0x4E26, 0x5E76 },
            { 0x63C3, 0x9F50 },
            { 0x96E2, 0x79BB },
            { 0x7D50, 0x7ED3 },
            { 0x65AD, 0x65AD },
            { 0x6F70, 0x6E83 },
            { 0x589C, 0x5760 },
            { 0x99C6, 0x9A71 },
            { 0x9032, 0x8FDB },
            { 0x65AC, 0x65A9 },
            { 0x51CD, 0x51BB },
            { 0x9589, 0x95ED },
            { 0x96A0, 0x9690 },
            { 0x898B, 0x89C1 },
            { 0x89B3, 0x89C2 },
            { 0x8996, 0x89C6 },
            { 0x8074, 0x542C },
            { 0x805E, 0x95FB },
            { 0x8B58, 0x8BC6 },
            { 0x7FD2, 0x4E60 },
            { 0x60A9, 0x607C },
            { 0x9A5A, 0x60CA },
            { 0x904A, 0x6E38 },
            { 0x622F, 0x620F },
            { 0x7AF6, 0x7ADE },
            { 0x6557, 0x8D25 },
            { 0x88C5, 0x88C5 },
            { 0x98FE, 0x9970 },
            { 0x6383, 0x626B },
            { 0x7BC9, 0x7B51 },
            { 0x8A2D, 0x8BBE },
            { 0x66F8, 0x4E66 },
            { 0x9332, 0x5F55 },
            { 0x8A33, 0x8BD1 },
            { 0x8A3C, 0x8BC1 },
            { 0x9928, 0x9986 },
            { 0x90F7, 0x4E61 },
            { 0x5834, 0x573A },
            { 0x51E6, 0x5904 },
            { 0x6A4B, 0x6865 },
            { 0x99C5, 0x7AD9 },
            { 0x8266, 0x8230 },
            { 0x6A5F, 0x673A },
            { 0x7832, 0x70AE },
            { 0x69CD, 0x67AA },
            { 0x93A7, 0x94E0 },
            { 0x7D0B, 0x7EB9 },
            { 0x5E2F, 0x5E26 },
            { 0x91DD, 0x9488 },
            { 0x7CF8, 0x4E1D },
            { 0x7E04, 0x7EF3 },
            { 0x9418, 0x949F },
            { 0x9234, 0x94C3 },
            { 0x7D19, 0x7EB8 },
            { 0x518A, 0x518C },
            { 0x5DFB, 0x5377 },
            { 0x9801, 0x9875 },
            { 0x8A69, 0x8BD7 },
            { 0x8A5E, 0x8BCD },
            { 0x7BC0, 0x8282 },
            { 0x570B, 0x56FD },
            { 0x6A02, 0x4E50 },
            { 0x5B78, 0x5B66 },
            { 0x6703, 0x4F1A },
            { 0x9AD4, 0x4F53 },
            { 0x6230, 0x6218 },
            { 0x9B25, 0x6597 },
            { 0x88CF, 0x91CC },
            { 0x7570, 0x5F02 },
            { 0x5F8C, 0x540E },
            { 0x56E3, 0x56E2 },
            { 0x5EFB, 0x56DE },
            { 0x6E07, 0x6E34 },
            { 0x4E57, 0x4E58 },
            { 0x5504, 0x5457 },
            { 0x985E, 0x7C7B },
            { 0x865F, 0x53F7 },
            { 0x9078, 0x9009 },
            { 0x969B, 0x9645 },
            { 0x9E97, 0x4E3D },
            { 0x5104, 0x4EBF },
            { 0x5186, 0x5706 },
            { 0x6B73, 0x5C81 },
            { 0x9854, 0x989C },
            { 0x5358, 0x5355 },
            { 0x6075, 0x60E0 },
            { 0x6E0B, 0x6DA9 },
            { 0x86CD, 0x8367 },
            { 0x58F2, 0x5356 },
            { 0x8CB7, 0x4E70 },
            { 0x9EBB, 0x9EBB },
            { 0x88FD, 0x5236 },
            { 0x9020, 0x9020 },
        };

        private static readonly Dictionary<int, string> Pair = new Dictionary<int, string>
        {
            { (0x304D << 16) | 0x3083, "kya" },
            { (0x304D << 16) | 0x3085, "kyu" },
            { (0x304D << 16) | 0x3087, "kyo" },
            { (0x3057 << 16) | 0x3083, "sha" },
            { (0x3057 << 16) | 0x3085, "shu" },
            { (0x3057 << 16) | 0x3087, "sho" },
            { (0x3061 << 16) | 0x3083, "cha" },
            { (0x3061 << 16) | 0x3085, "chu" },
            { (0x3061 << 16) | 0x3087, "cho" },
            { (0x306B << 16) | 0x3083, "nya" },
            { (0x306B << 16) | 0x3085, "nyu" },
            { (0x306B << 16) | 0x3087, "nyo" },
            { (0x3072 << 16) | 0x3083, "hya" },
            { (0x3072 << 16) | 0x3085, "hyu" },
            { (0x3072 << 16) | 0x3087, "hyo" },
            { (0x307F << 16) | 0x3083, "mya" },
            { (0x307F << 16) | 0x3085, "myu" },
            { (0x307F << 16) | 0x3087, "myo" },
            { (0x308A << 16) | 0x3083, "rya" },
            { (0x308A << 16) | 0x3085, "ryu" },
            { (0x308A << 16) | 0x3087, "ryo" },
            { (0x304E << 16) | 0x3083, "gya" },
            { (0x304E << 16) | 0x3085, "gyu" },
            { (0x304E << 16) | 0x3087, "gyo" },
            { (0x3058 << 16) | 0x3083, "ja" },
            { (0x3058 << 16) | 0x3085, "ju" },
            { (0x3058 << 16) | 0x3087, "jo" },
            { (0x3073 << 16) | 0x3083, "bya" },
            { (0x3073 << 16) | 0x3085, "byu" },
            { (0x3073 << 16) | 0x3087, "byo" },
            { (0x3074 << 16) | 0x3083, "pya" },
            { (0x3074 << 16) | 0x3085, "pyu" },
            { (0x3074 << 16) | 0x3087, "pyo" },
        };

        private static readonly Dictionary<int, string> Single = new Dictionary<int, string>
        {
            { 0x3042, "a" },
            { 0x3041, "a" },
            { 0x3044, "i" },
            { 0x3043, "i" },
            { 0x3046, "u" },
            { 0x3045, "u" },
            { 0x3048, "e" },
            { 0x3047, "e" },
            { 0x304A, "o" },
            { 0x3049, "o" },
            { 0x304B, "ka" },
            { 0x304D, "ki" },
            { 0x304F, "ku" },
            { 0x3051, "ke" },
            { 0x3053, "ko" },
            { 0x3055, "sa" },
            { 0x3057, "shi" },
            { 0x3059, "su" },
            { 0x305B, "se" },
            { 0x305D, "so" },
            { 0x305F, "ta" },
            { 0x3061, "chi" },
            { 0x3064, "tsu" },
            { 0x3066, "te" },
            { 0x3068, "to" },
            { 0x306A, "na" },
            { 0x306B, "ni" },
            { 0x306C, "nu" },
            { 0x306D, "ne" },
            { 0x306E, "no" },
            { 0x306F, "ha" },
            { 0x3072, "hi" },
            { 0x3075, "fu" },
            { 0x3078, "he" },
            { 0x307B, "ho" },
            { 0x307E, "ma" },
            { 0x307F, "mi" },
            { 0x3080, "mu" },
            { 0x3081, "me" },
            { 0x3082, "mo" },
            { 0x3084, "ya" },
            { 0x3083, "ya" },
            { 0x3086, "yu" },
            { 0x3085, "yu" },
            { 0x3088, "yo" },
            { 0x3087, "yo" },
            { 0x3089, "ra" },
            { 0x308A, "ri" },
            { 0x308B, "ru" },
            { 0x308C, "re" },
            { 0x308D, "ro" },
            { 0x308F, "wa" },
            { 0x3092, "wo" },
            { 0x3093, "n" },
            { 0x304C, "ga" },
            { 0x304E, "gi" },
            { 0x3050, "gu" },
            { 0x3052, "ge" },
            { 0x3054, "go" },
            { 0x3056, "za" },
            { 0x3058, "ji" },
            { 0x3062, "ji" },
            { 0x305A, "zu" },
            { 0x3065, "zu" },
            { 0x305C, "ze" },
            { 0x305E, "zo" },
            { 0x3060, "da" },
            { 0x3067, "de" },
            { 0x3069, "do" },
            { 0x3070, "ba" },
            { 0x3073, "bi" },
            { 0x3076, "bu" },
            { 0x3079, "be" },
            { 0x307C, "bo" },
            { 0x3071, "pa" },
            { 0x3074, "pi" },
            { 0x3077, "pu" },
            { 0x307A, "pe" },
            { 0x307D, "po" },
            { 0x3094, "vu" },
        };

        private static int KataToHira(int c)
        {
            return (c >= 0x30A1 && c <= 0x30F6) ? c - 0x60 : c;
        }

        /// <summary>片假名→平假名，日文新字体→简体；其余原样</summary>
        public static string ToHans(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var sb = new StringBuilder(s.Length);
            for (int i = 0; i < s.Length; ++i)
            {
                int c = KataToHira(s[i]);
                int mapped;
                sb.Append(Hans.TryGetValue(c, out mapped) ? (char)mapped : (char)c);
            }
            return sb.ToString();
        }

        public static bool HasKana(string s)
        {
            if (string.IsNullOrEmpty(s)) return false;
            int n = 0;
            foreach (var ch in s)
            {
                int c = ch;
                if ((c >= 0x3041 && c <= 0x309F) || (c >= 0x30A1 && c <= 0x30FA)) ++n;
            }
            return n >= 2;
        }

        /// <summary>假名→罗马音：促音复制下一音节首字母，长音符丢弃，非假名保留</summary>
        public static string KanaToRomaji(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            var cs = new List<int>(s.Length);
            foreach (var ch in s) cs.Add(KataToHira(ch));
            var sb = new StringBuilder(cs.Count * 2);
            for (int i = 0; i < cs.Count;)
            {
                int c = cs[i];
                if (c == 0x3063 && i + 1 < cs.Count)         // っ
                {
                    int k2 = (cs[i + 1] << 16) | (i + 2 < cs.Count ? cs[i + 2] : 0);
                    string r;
                    if (!Pair.TryGetValue(k2, out r)) Single.TryGetValue(cs[i + 1], out r);
                    if (!string.IsNullOrEmpty(r)) sb.Append(r[0]);
                    ++i;
                    continue;
                }
                if (c == 0x30FC) { ++i; continue; }           // ー
                if (i + 1 < cs.Count)
                {
                    string p;
                    if (Pair.TryGetValue((c << 16) | cs[i + 1], out p)) { sb.Append(p); i += 2; continue; }
                }
                string st;
                if (Single.TryGetValue(c, out st)) { sb.Append(st); ++i; continue; }
                sb.Append((char)c);
                ++i;
            }
            return sb.ToString();
        }
    }
}
