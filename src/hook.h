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



// —— 理论最高分 hook ——
// chusanApp.exe + 0x96A427:  89 81 8C 01 00 00   mov [rcx+0x18C], eax
// eax = 本局理论最高分（剩余音符全 JC 时的最终分数）
bool InstallMaxScore();
bool MaxScoreInstalled();
uint32_t MaxScore();
void ResetMaxScore();
constexpr uintptr_t kMaxScoreWriteRva = 0x96A427;

// —— SCORE+（当前分）：不另开 hook，直接读分数结构体的相邻字段 ——
// 0x96A420  mov ecx,[ecx+8] / 0x96A423 mov eax,[esp+4] / 0x96A427 mov [ecx+0x18C],eax
// 这条指令的 ecx 就是分数结构体基址（max_score stub 已经顺手存进 csk_hook_score_base），
// 同一个结构体后面跟着一组同形状的「写字段」小函数：
//   0x96A484  cmp [ecx+0x184],eax / 0x96A48C mov [ecx+0x196],1 / 0x96A493 mov [ecx+0x184],eax
//   0x96A514  cmp [ecx+0x180],eax / 0x96A51C mov [ecx+0x195],1 / 0x96A523 mov [ecx+0x180],eax
//   0x96A4B7 / 0x96A4D4  mov [ecx+0x190],eax（无脏标记）
// 带「变了才置脏标记」的那两个就是 HUD 显示值：+0x184 = 当前分，+0x180 = 另一个显示值（候选连击）。
uint32_t ScoreBase();
constexpr uint32_t kScoreBaseOffCombo = 0x180;
constexpr uint32_t kScoreBaseOffCur   = 0x184;
constexpr uint32_t kScoreBaseOffMax   = 0x18C;
constexpr uint32_t kScoreBaseOffExtra = 0x190;

// —— 当局理论最高值（SCORE−）hook ——
// chusanApp.exe + 0x1F534:  89 57 3C   mov [edi+0x3C], edx
// edx = 这一局现在还能打到的最高分（SCORE− 显示的那个数）；失误会把它压低

// —— 当前分（SCORE+）——
// CE 实测（2026-12-08，对局中，值 = HUD 的 SCORE 90312，Count 5581）：
//   chusanApp.exe + 0x7B8336:  89 83 F4 00 00 00   mov [ebx+0xF4], eax
// 这条在一个「整结构体逐字段拷贝」的函数里（edx = 源对象，ebx = 目标对象，
// 结尾 mov eax,ebx / ret 4）。这个拷贝每个 UI 同步帧都会跑，所以 Count 很高、
// eax 就是当前分；多个对象各自持有一份同样的值（CE 里那 11 个地址同值）。
// 注：0x6E09DA（mov [ecx+0x24C],edx）不是分数，那是通用 setter，ecx 上下文不唯一。
bool InstallScoreCur();
bool ScoreCurInstalled();
uint32_t ScoreCur();
void ResetScoreCur();
constexpr uintptr_t kScoreCurWriteRva = 0x7B8336;

// —— 当前游玩曲目进度（第几首 / TRACK n）——
// CE 2026-12-08 实测（对局中显示 TRACK 5，地址 844EC698 值 5，Count 6936）：
//   RVA 0x6D4744:  66 89 81 30 01 00 00   mov word [ecx+0x130], ax
// 注意：CE 指令列表里显示的是绝对地址 00AD4744（= 模块基址 0x400000 + 0x6D4744），
//      这里要填的是 RVA，也就是 0x6D4744。填 0xAD4744 会去 0xED4744 打补丁 → bytes mismatch。
// 它在这么一个小函数里（专用 setter，不是通用写入器）：
//   6D4730  mov eax,[esp+8] / and eax,1 / lea eax,[eax+eax*2] / shl eax,4  ; ecx += 0x30*slot
//   6D473F  mov ax,[esp+4]                                                 ; ax = 新值
//   6D4744  mov word [ecx+0x130], ax   ← 这里   （16 位写入）
//   6D474B  mov byte [ecx+0x134], 0    ; 顺带清脏标记
//   6D4752  ret 8
// ax = 曲目序号（1..99）；ecx = 已按 slot 偏移过的进度对象指针，
// 所以「值地址」恒等于 ecx + 0x130，另一个 slot 在 ecx + 0x160（可交叉校验）。
bool InstallTrack();
bool TrackInstalled();
// 采集：这条指令被多个对象共用，所以先观望 —— 记下「调用者 + 值 + slot」，
// 找到真正给出 1→2→3 递增序列的那个调用点后再锁定（见 docs/HANDOFF-track-progress.md）。
uint32_t Track();         // 兼容：slot 0 的三份互证值
uint32_t TrackV0();       // slot 0：三份互证通过的值
uint32_t TrackV1();       // slot 1
uint32_t TrackRaw();      // 最近一次写入的 ax（会跳）
uint32_t TrackRet();      // 最近一次写入的调用者返回地址
uint32_t TrackSlot();     // 最近一次写入的 slot（0/1）
uint32_t TrackEcx();      // 最近一次写入的对象指针（slot 已偏移）
void ResetTrack();
constexpr uintptr_t kTrackWriteRva = 0x6D4744;   // RVA（CE 里显示为 00AD4744）
constexpr uint32_t kTrackOffValue = 0x130;
constexpr uint32_t kTrackOffAlt   = 0x160;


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
