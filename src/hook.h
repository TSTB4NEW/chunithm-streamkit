// chunithm-streamkit — hook.h
// 分数写入指令的 inline hook。
// 目标：chusanApp.exe + 0x7B2E5B
//   89 BE FC 02 00 00   mov [esi+0x2FC], edi
// edi = 新分数，[esi+0x2FC] = 分数存储位置。
// hook 后从 Score() 读取最近一次写入的分数。
#pragma once
#include <cstdint>

namespace csk {
namespace hook {

// 把 DllMain 期间缓冲的 hook 日志落盘（工作线程在 IoReady 之后调用）
void FlushEarlyLog();

// 安装 hook；返回是否成功。失败时插件照常运行（只是分数不可用）。
bool Install();

// 是否已安装
bool Installed();

// 最近一次写入的分数（0 = 还没捕获到）
uint32_t Score();

// 离开对局时清零
void Reset();

// —— max_combo hook ——
// chusanApp.exe + 0x7B81F6:  mov [ebx+0xAC], eax
bool InstallCombo();
bool ComboInstalled();
uint32_t Combo();
void ResetCombo();
constexpr uintptr_t kComboWriteRva = 0x7B81F6;

// —— 歌曲 ID / 难度 hook ——
// chusanApp.exe + 0x9B0648:  mov [esi+0x60], eax ; call 0x449FA3（共 8 字节）
bool InstallSong();
bool SongInstalled();
uint32_t SongId();          // 当前歌曲 ID
uint32_t SongDiffEnc();     // 难度编码（0x40000|难度）
uint32_t SongPtr();         // 歌曲对象地址（调试用）
void ResetSong();
constexpr uintptr_t kSongWriteRva = 0x9B0648;
constexpr uintptr_t kSongCallTarget = 0x449FA3;
constexpr uintptr_t kSongBack = 0xDB0650;

// —— 难度 hook ——
// chusanApp.exe + 0x8B76CF:  mov byte [eax+0x2C0], bl（6 字节）
bool InstallDiff();
bool DiffInstalled();
uint32_t Diff();
void ResetDiff();
constexpr uintptr_t kDiffWriteRva = 0x8B76CF;

// 0x7B2E5B 已废弃：那条指令写的是对象指针（edi），不是分数。
// 分数改由 kScoreCurWriteRva（0x1F528）提供。

// —— 选歌界面历史最佳分数：改成 hook "读" ——
// chusanApp.exe + 0x6E031A:  8B 83 58 02 00 00   mov eax,[ebx+0x258]
// 一局/一屏读 6000+ 次，选歌界面翻页就会读 → 不依赖"谁去写它"
bool InstallBestScore();
bool BestScoreInstalled();
uint32_t BestScore();
// 最近一次命中的对象基址（ebx）。CE 对照用：拿到它就能确认命中的是不是谱面成绩对象。
uint32_t BestScoreBase();
void ResetBestScore();
// 注意：指令本身在 0x6E09DA，不是 0x6E09D9。
// 日志里 "bytes mismatch at 00AE09D9: 04 89 91 4C 02 00" 的那个 04 是上一条指令的尾巴，
// 地址差一个字节就会一直装不上。
constexpr uintptr_t kBestScoreReadRva = 0x6E031A;
// 这条读指令命中的对象不唯一：只有 >= 这个值的读数才当成谱面成绩（0 单独判）。
// 实测脏值是 99/2/89/9/1/16 这种小整数；真值都 >= 100 万。低分谱面要收进来就往下调。
constexpr uint32_t kBestScoreMinPlausible = 500000;

// 模板值：游戏内存里到处是「示例/模板」记录（存档模板 NUM_* 那一批），
// 里面的分数是 999999 / 123456 / 555555 / 88888 这种整齐数字。
// 实测 0x6E031A 这条读指令经常命中这些模板对象——2026-12-06 选「勇者 BASIC」
// 时抓到的 555555 就是它，不是玩家的 BEST。
// 判据（纯算术，不引 snprintf）：
//   1) 所有位相同：999、8888、111111
//   2) 整串是某个短块重复：555555 = "55"×3、4444 = "44"×2、999999 = "999"×2
//   3) 顺序连号：123456、1234567、987654
inline bool IsTemplateNumber(uint32_t v) {
    if (v < 10) return false;
    int d[12];
    int n = 0;
    for (uint32_t t = v; t != 0 && n < 12; t /= 10) d[n++] = (int)(t % 10);
    // d[0] 是个位；按「高位在前」比第 i 位
    auto dig = [&](int i) -> int { return d[n - 1 - i]; };

    bool allSame = true;
    for (int i = 1; i < n; ++i) if (dig(i) != dig(0)) { allSame = false; break; }
    if (allSame) return true;

    for (int p = 1; p <= n / 2; ++p) {
        if (n % p != 0) continue;
        bool same = true;
        for (int i = p; i < n && same; ++i) if (dig(i) != dig(i % p)) same = false;
        if (same) return true;
    }

    bool seqUp = true, seqDown = true;
    for (int i = 1; i < n; ++i) {
        if (dig(i) != dig(i - 1) + 1) seqUp = false;
        if (dig(i) != dig(i - 1) - 1) seqDown = false;
    }
    return seqUp || seqDown;
}

// —— 理论最高分 hook ——
// chusanApp.exe + 0x96A427:  89 81 8C 01 00 00   mov [rcx+0x18C], eax
// eax = 本局理论最高分（剩余音符全 JC 时的最终分数）
bool InstallMaxScore();
bool MaxScoreInstalled();
uint32_t MaxScore();
void ResetMaxScore();
constexpr uintptr_t kMaxScoreWriteRva = 0x96A427;

// —— 当局理论最高值（SCORE−）hook ——
// chusanApp.exe + 0x1F534:  89 57 3C   mov [edi+0x3C], edx
// edx = 这一局现在还能打到的最高分（SCORE− 显示的那个数）；失误会把它压低
bool InstallTheory();
bool TheoryInstalled();
uint32_t TheoryScore();
void ResetTheory();
constexpr uintptr_t kTheoryWriteRva = 0x1F534;

// —— 当前分（SCORE+）第二条写入 ——
// chusanApp.exe + 0x1F528:  89 4F 38   mov [edi+0x38], ecx
// 和 0x1F534 是同一个结构体的相邻字段（+0x38 当前分 / +0x3C 理论最高值），
// 一局各写 ~200 次。score.hook 失效时用它兜底。
bool InstallScoreCur();
bool ScoreCurInstalled();
uint32_t ScoreCur();
void ResetScoreCur();
constexpr uintptr_t kScoreCurWriteRva = 0x1F528;

// —— 结算分数 hook ——
// chusanApp.exe + 0x7FA06E:  89 83 FC 02 00 00   mov [ebx+0x2FC], eax
// 平时是 0，只有结算界面才会被写成这一局的最终分（每首写一次）。
bool InstallResultScore();
bool ResultScoreInstalled();
uint32_t ResultScore();
void ResetResultScore();
constexpr uintptr_t kResultScoreWriteRva = 0x7FA06E;

// —— 历史最佳分数（另一处写入，用来对照）——
// chusanApp.exe + 0x6E0A4D:  89 91 58 02 00 00   mov [ecx+0x258], edx
bool InstallBestScoreAlt();
bool BestScoreAltInstalled();
uint32_t BestScoreAlt();
void ResetBestScoreAlt();
constexpr uintptr_t kBestScoreAltWriteRva = 0x6E0A4D;

// —— 判定探针（临时调试用）——
// chusanApp.exe + 0x7B2D40:  56 57 8B 7C 24 0C    push esi / push edi / mov edi,[esp+0xC]
// 判定统计更新函数的入口。探针记录「调用者返回地址 + 参数 + 调用者栈」，
// 用来找出真正做判定（含时机差值）的代码位置。默认关闭，只写日志，不改游戏逻辑。
bool InstallJudgeProbe();
bool JudgeProbeInstalled();
void DrainJudgeProbe();   // 工作线程周期调用，把环形缓冲落盘
constexpr uintptr_t kJudgeProbeRva = 0x7B2D40;
constexpr uintptr_t kJudgeProbeBack = 0x7B2D46;
// 判定分发函数入口：55 8B 6C 24 08 56（push ebp / mov ebp,[esp+8] / push esi）
constexpr uintptr_t kJudgeProbeBRva = 0x7B1040;

// —— FAST / LATE 计数 hook ——
// chusanApp.exe + 0x7B2E1D:  mov [edx+0x58], ecx ; mov ecx, esi（共 5 字节）
// 上游：lea edx,[ebx+eax*4] —— 计数器是「按索引的数组」，+0x58 只是元素偏移
// 所有跳转都指向 0x7B2E1D 或之前，因此从该处打 5 字节补丁不会踩到跳转目标
bool InstallFastLate();
bool FastLateInstalled();
uint32_t FlBase();      // 最近一次命中的对象基址（ebx）
uint32_t FlMainBase();  // 主统计对象：地址最低的那个（数组第 0 个元素）

// 已验证的槽位偏移（相对主对象基址）
constexpr uint32_t kFlOffFastAt = 0x68;
constexpr uint32_t kFlOffLateAt = 0x6C;
constexpr uint32_t kFlOffFastJ  = 0x74;
constexpr uint32_t kFlOffLateJ  = 0x78;
constexpr uint32_t kFlOffFastJc = 0x80;
constexpr uint32_t kFlOffLateJc = 0x84;
void ResetFastLate();
constexpr uintptr_t kFlWriteRva = 0x7B2E1D;
constexpr uintptr_t kFlBack = 0x7B2E22;

} // namespace hook
} // namespace csk
