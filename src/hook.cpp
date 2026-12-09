// chunithm-streamkit — hook.cpp
// 在分数写入指令处安装 inline hook，捕获 edi（新分数）。
#include "hook.h"
#include "log.h"
#include "util.h"
#include <windows.h>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <cstdarg>
#include <string>
#include <vector>

namespace csk {
namespace hook {

// 早期安全日志（DllMain 里 Logger 尚未初始化，直接写文件）
static std::vector<std::string>& EarlyHookLines() {
    static std::vector<std::string> v;
    return v;
}

// DllMain 里也会走到这里（早期分数 hook）：
// capnhook 的 iohook 初始化前拦截文件 API 会断言，所以先缓冲。
static void HookLog(const char* fmt, ...) {
    char line[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof(line), fmt, ap);
    va_end(ap);
    if (!csk::IoReady()) {
        EarlyHookLines().push_back(line);
        return;
    }
    char exeBuf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
    std::string p = exeBuf;
    size_t pos = p.find_last_of("\\/");
    if (pos != std::string::npos) p = p.substr(0, pos);
    p = DataDirOf(p) + "\\logs\\csk_hook.log";
    FILE* f = fopen(p.c_str(), "a");
    if (!f) return;
    fprintf(f, "%s\n", line);
    fclose(f);
}

void FlushEarlyLog() {
    if (EarlyHookLines().empty()) return;
    char exeBuf[MAX_PATH]{};
    GetModuleFileNameA(nullptr, exeBuf, sizeof(exeBuf));
    std::string p = exeBuf;
    size_t pos = p.find_last_of("\\/");
    if (pos != std::string::npos) p = p.substr(0, pos);
    p = DataDirOf(p) + "\\logs\\csk_hook.log";
    FILE* f = fopen(p.c_str(), "a");
    if (!f) return;
    for (auto& l : EarlyHookLines()) fprintf(f, "%s\n", l.c_str());
    fclose(f);
    EarlyHookLines().clear();
}

// 原始指令：mov [esi+0x2FC], edi
// 旧的 0x7B2E5B 分数 hook 已废弃：它抓的是 edi（对象指针），拿不到分数。
// 现在分数统一从 0x1F528 的 score_cur 取。
// max_combo 原始指令：mov [ebx+0xAC], eax
static const uint8_t kOrigCombo[6] = {0x89, 0x83, 0xAC, 0x00, 0x00, 0x00};
// 歌曲原始指令：mov [esi+0x60], eax ; call 0x449FA4（共 8 字节）
static const uint8_t kOrigSong[8] = {0x89, 0x46, 0x60, 0xE8, 0x53, 0x99, 0x69, 0xFF};
// 难度原始指令：mov byte [eax+0x2C0], bl（6 字节）
static const uint8_t kOrigDiff[6] = {0x88, 0x98, 0xC0, 0x02, 0x00, 0x00};

// 理论最高分原始指令：mov [rcx+0x18C], eax（6 字节）
static const uint8_t kOrigMaxScore[6] = {0x89, 0x81, 0x8C, 0x01, 0x00, 0x00};
// CE 2026-12-08: chusanApp.exe+0x6E09DA  mov [ecx+0x24C], edx  ← 当局当前分
static const uint8_t kOrigResult[6] = {0x89, 0x83, 0xFC, 0x02, 0x00, 0x00};
static const uint8_t kOrigBestAlt[6] = {0x89, 0x91, 0x58, 0x02, 0x00, 0x00};
// CE 2026-12-08 实测：0x7B8336  mov [ebx+0xF4], eax  ← SCORE+（值 = HUD 分数）
static const uint8_t kOrigScoreCur[6] = {0x89, 0x83, 0xF4, 0x00, 0x00, 0x00};
// CE 2026-12-08：0xAD4744  mov word [ecx+0x130], ax  ← 曲目进度（TRACK n）
static const uint8_t kOrigTrack[7] = {0x66, 0x89, 0x81, 0x30, 0x01, 0x00, 0x00};


static volatile uint32_t g_score = 0;
static volatile uint32_t g_combo = 0;
static volatile uint32_t g_song_id = 0;
static volatile uint32_t g_song_ptr = 0;
static bool g_installed = false;
static bool g_combo_installed = false;
static bool g_song_installed = false;
static volatile uint32_t g_diff = 0;
static bool g_diff_installed = false;
static bool g_fl_installed = false;
static bool g_maxscore_installed = false;
static bool g_theory_installed = false;
static bool g_scorecur_installed = false;   // 0x7B8336 mov [ebx+0xF4],eax（SCORE+）
static bool g_track_installed = false;      // 0xAD4744 mov word [ecx+0x130],ax（曲目进度）
static bool g_result_installed = false;
static bool g_bestalt_installed = false;
static volatile uint32_t g_result_score = 0;
static volatile uint32_t g_max_score = 0;
static volatile uint32_t g_theory_score = 0;

extern "C" {
// 供汇编 stub 读写
volatile uint32_t csk_hook_score = 0;
void* csk_hook_back = nullptr;
volatile uint32_t csk_hook_combo = 0;
void* csk_hook_combo_back = nullptr;
volatile uint32_t csk_hook_song_id = 0;
volatile uint32_t csk_hook_song_ptr = 0;
void* csk_hook_song_target = nullptr;
void* csk_hook_song_back = nullptr;
volatile uint32_t csk_hook_max_score = 0;
// 0x96A427 那条写 [ecx+0x18C] 时 ecx 就是分数结构体基址，顺手存下来，
// 这样 +0x184/+0x188/+0x190/+0x194 只读不补丁就能看到
volatile uint32_t csk_hook_score_base = 0;
void* csk_hook_max_score_back = nullptr;
volatile uint32_t csk_hook_result = 0;
volatile uint32_t csk_hook_score_cur = 0;
void* csk_hook_score_cur_back = nullptr;
volatile uint32_t csk_hook_track_v0 = 0;   // slot 0 三份互证通过
volatile uint32_t csk_hook_track_v1 = 0;   // slot 1 三份互证通过
volatile uint32_t csk_hook_track_raw = 0;  // 最近一次 ax（会跳）
volatile uint32_t csk_hook_track_ret = 0;  // 调用者返回地址
volatile uint32_t csk_hook_track_slot = 0; // arg2 & 1
volatile uint32_t csk_hook_track_ptr = 0;  // 对象指针（slot 已偏移）
void* csk_hook_track_back = nullptr;
void* csk_hook_result_back = nullptr;
volatile uint32_t csk_hook_best_alt = 0;
void* csk_hook_best_alt_back = nullptr;
volatile uint32_t csk_hook_diff = 0;
void* csk_hook_diff_back = nullptr;
volatile uint32_t csk_hook_fl_main = 0;
volatile uint32_t csk_hook_fl_base = 0;
volatile uint32_t csk_hook_fl_val = 0;
void* csk_hook_fl_back = nullptr;
// 判定探针环形缓冲（每个槽 16 dword：ret/arg1/arg2/ecx/esp + 11 个栈 dword）
volatile uint32_t csk_probe_w = 0;
uint32_t csk_probe_ring[256 * 128];
void* csk_probe_back = nullptr;
void* csk_probe_b_back = nullptr;
}

// max_combo stub：保存现场 → 记录 eax → 还原 → 执行原指令 → 跳回
extern "C" __attribute__((naked)) void csk_combo_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %eax, csk_hook_combo\n\t"
        "popal\n\t"
        "movl %eax, 0xac(%ebx)\n\t"
        "jmp *csk_hook_combo_back\n\t"
    );
}

// 歌曲 stub：捕获 eax(ID) 与 esi(对象)，执行原指令后重建 call，再跳回
extern "C" __attribute__((naked)) void csk_song_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %eax, csk_hook_song_id\n\t"
        "movl %esi, csk_hook_song_ptr\n\t"
        "popal\n\t"
        "movl %eax, 0x60(%esi)\n\t"
        "call *csk_hook_song_target\n\t"
        "jmp *csk_hook_song_back\n\t"
    );
}

// 难度 stub：捕获 bl，执行原字节写入后跳回
extern "C" __attribute__((naked)) void csk_diff_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movzbl %bl, %eax\n\t"
        "movl %eax, csk_hook_diff\n\t"
        "popal\n\t"
        "movb %bl, 0x2c0(%eax)\n\t"
        "jmp *csk_hook_diff_back\n\t"
    );
}

// FAST/LATE stub：维护「最小基址」= 主统计对象（数组第 0 个元素），
// 然后重放两条原指令：mov [edx+0x58],ecx ; mov ecx,esi
extern "C" __attribute__((naked)) void csk_fl_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl csk_hook_fl_main, %eax\n\t"
        "testl %eax, %eax\n\t"
        "jz 1f\n\t"
        "cmpl %eax, %ebx\n\t"
        "jae 2f\n\t"
        "1:\n\t"
        "movl %ebx, csk_hook_fl_main\n\t"
        "2:\n\t"
        "movl %ebx, csk_hook_fl_base\n\t"
        "movl %ecx, csk_hook_fl_val\n\t"
        "popal\n\t"
        "movl %ecx, 0x58(%edx)\n\t"
        "movl %esi, %ecx\n\t"
        "jmp *csk_hook_fl_back\n\t"
    );
}

// 理论最高分 stub：捕获 eax，重放 mov [rcx+0x18C], eax 后跳回
extern "C" __attribute__((naked)) void csk_maxscore_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %eax, csk_hook_max_score\n\t"
        "movl %ecx, csk_hook_score_base\n\t"
        "popal\n\t"
        "movl %eax, 0x18c(%ecx)\n\t"
        "jmp *csk_hook_max_score_back\n\t"
    );
}

// 历史最佳（另一处）stub：捕获 edx，重放 mov [ecx+0x258], edx
extern "C" __attribute__((naked)) void csk_bestalt_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %edx, csk_hook_best_alt\n\t"
        "popal\n\t"
        "movl %edx, 0x258(%ecx)\n\t"
        "jmp *csk_hook_best_alt_back\n\t"
    );
}

// 当前分（SCORE+）stub：捕获 eax，重放 mov [ebx+0xF4], eax 后跳回
extern "C" __attribute__((naked)) void csk_scorecur_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %eax, csk_hook_score_cur\n\t"
        "popal\n\t"
        "movl %eax, 0xf4(%ebx)\n\t"
        "jmp *csk_hook_score_cur_back\n\t"
    );
}

// 曲目进度 stub：只有「三份互证」通过才采信。
// 0x6D4744 是个被多个对象共用的 16 位字段写入器（单纯 hook 会抓到 1/2/4/9 这类杂值），
// 但真正装曲目号的那个对象把同一个数存了三份：+0x130（本指令）/ +0x24C / +0x258。
// 所以：先比 [ecx+0x24C] 与 [ecx+0x258] 是否都等于 ax，都对才写 csk_hook_track。
extern "C" __attribute__((naked)) void csk_track_stub() {
    __asm__ __volatile__(
        // pushal 之后原来的 [esp] 在 esp+0x20，arg1 在 +0x24，arg2 在 +0x28
        "pushal\n\t"
        "movzwl %ax, %eax\n\t"
        "movl %eax, csk_hook_track_raw\n\t"
        "movl %ecx, csk_hook_track_ptr\n\t"
        "movl 0x20(%esp), %edx\n\t"
        "movl %edx, csk_hook_track_ret\n\t"
        "movl 0x28(%esp), %edx\n\t"
        "andl $1, %edx\n\t"
        "movl %edx, csk_hook_track_slot\n\t"
        // 三份互证：+0x130（本条）/ +0x24C / +0x258 都等于 ax 才算这个对象的数
        "cmpl %eax, 0x24c(%ecx)\n\t"
        "jne 1f\n\t"
        "cmpl %eax, 0x258(%ecx)\n\t"
        "jne 1f\n\t"
        "testl %edx, %edx\n\t"
        "jnz 2f\n\t"
        "movl %eax, csk_hook_track_v0\n\t"
        "jmp 1f\n\t"
        "2:\n\t"
        "movl %eax, csk_hook_track_v1\n\t"
        "1:\n\t"
        "popal\n\t"
        "movw %ax, 0x130(%ecx)\n\t"
        "jmp *csk_hook_track_back\n\t"
    );
}

// 结算分数 stub：捕获 eax，重放 mov [ebx+0x2FC], eax 后跳回
extern "C" __attribute__((naked)) void csk_result_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl %eax, csk_hook_result\n\t"
        "popal\n\t"
        "movl %eax, 0x2fc(%ebx)\n\t"
        "jmp *csk_hook_result_back\n\t"
    );
}

// 当前分（SCORE+）stub：捕获 edx，重放 mov [ecx+0x24C], edx 后跳回
// 当局理论最高值（SCORE−）stub：捕获 edx，重放 mov [edi+0x3C], edx 后跳回
static bool InstallAt(uintptr_t rva, const uint8_t* orig, size_t n,
                      void* stub, volatile uint32_t* outVal, void** back) {
    HMODULE base = GetModuleHandleA(nullptr);
    if (!base) return false;
    uintptr_t target = (uintptr_t)base + rva;
    if (memcmp((const void*)target, orig, n) != 0) {
        char buf[160];
        const uint8_t* p = (const uint8_t*)target;
        snprintf(buf, sizeof(buf),
                 "hook: bytes mismatch at %p: %02X %02X %02X %02X %02X %02X",
                 (void*)target, p[0], p[1], p[2], p[3], p[4], p[5]);
        HookLog("%s", buf);
        // 常见错法：把 CE 指令列表里显示的绝对地址（模块基址+偏移）当成 RVA 传进来。
        // 若「rva 减去基址」之后字节正好对上，就直接把正确答案写进日志。
        uintptr_t b = (uintptr_t)base;
        if (rva > b) {
            uintptr_t altRva = rva - b;
            if (memcmp((const void*)(b + altRva), orig, n) == 0) {
                HookLog("hook: hint — rva 参数看起来是绝对地址；正确 RVA = 0x%X",
                        (unsigned)altRva);
            }
        }
        return false;
    }
    DWORD oldProt = 0;
    if (!VirtualProtect((void*)target, n, PAGE_EXECUTE_READWRITE, &oldProt)) {
        HookLog("hook: VirtualProtect failed (%lu)", GetLastError());
        return false;
    }

    *back = (void*)(target + n);
    uint8_t patch[16];
    memset(patch, 0x90, sizeof(patch));
    patch[0] = 0xE9;
    int32_t rel = (int32_t)((uintptr_t)stub - (target + 5));
    memcpy(&patch[1], &rel, 4);
    memcpy((void*)target, patch, n);
    DWORD tmp = 0;
    VirtualProtect((void*)target, n, oldProt, &tmp);
    FlushInstructionCache(GetCurrentProcess(), (void*)target, n);
    (void)outVal;
    HookLog("hook: installed at %p (back=%p)", (void*)target, *back);
    return true;
}


// 兼容层：老接口现在指向 score_cur（0x1F528），不再打 0x7B2E5B 的补丁
bool Install() { return false; }

bool Installed() { return false; }

uint32_t Score() {
    g_score = 0;
    return g_score;
}

void Reset() {
    g_score = 0;
    ResetScoreCur();
}

bool InstallCombo() {
    if (g_combo_installed) return true;
    g_combo_installed = InstallAt(kComboWriteRva, kOrigCombo, sizeof(kOrigCombo),
                                  (void*)&csk_combo_stub, &csk_hook_combo, &csk_hook_combo_back);
    HookLog("combo hook: %s", g_combo_installed ? "ok" : "fail");
    return g_combo_installed;
}

bool ComboInstalled() { return g_combo_installed; }

uint32_t Combo() {
    g_combo = csk_hook_combo;
    return g_combo;
}

void ResetCombo() {
    csk_hook_combo = 0;
    g_combo = 0;
}

bool InstallSong() {
    if (g_song_installed) return true;
    csk_hook_song_target = (void*)kSongCallTarget;
    g_song_installed = InstallAt(kSongWriteRva, kOrigSong, sizeof(kOrigSong),
                                 (void*)&csk_song_stub, &csk_hook_song_id, &csk_hook_song_back);
    HookLog("song hook: %s (target=%p back=%p)", g_song_installed ? "ok" : "fail",
            csk_hook_song_target, csk_hook_song_back);
    return g_song_installed;
}

bool SongInstalled() { return g_song_installed; }

uint32_t SongId() {
    g_song_id = csk_hook_song_id;
    return g_song_id;
}

uint32_t SongPtr() { return csk_hook_song_ptr; }

uint32_t SongDiffEnc() {
    uint32_t ptr = csk_hook_song_ptr;
    if (!ptr) return 0;
    return *(volatile uint32_t*)(ptr + 4);
}

void ResetSong() {
    csk_hook_song_id = 0;
    csk_hook_song_ptr = 0;
    g_song_id = 0;
}

bool InstallDiff() {
    if (g_diff_installed) return true;
    g_diff_installed = InstallAt(kDiffWriteRva, kOrigDiff, sizeof(kOrigDiff),
                                 (void*)&csk_diff_stub, &csk_hook_diff, &csk_hook_diff_back);
    HookLog("diff hook: %s", g_diff_installed ? "ok" : "fail");
    return g_diff_installed;
}

bool DiffInstalled() { return g_diff_installed; }

uint32_t Diff() { return csk_hook_diff; }

void ResetDiff() { csk_hook_diff = 0; }

// —— 判定探针 stub ——
// 两个探针共用环形缓冲，每槽 512 字节（128 dword）：
//   [0] tag   [1] ret   [2] ecx   [3] arg1   [4] arg2
//   [5..10] 六个 FAST/LATE 计数器（仅探针 A）
//   [11..42] 入口栈 32 dword
//   byte 176..303 = XMM0..XMM7
extern "C" __attribute__((naked)) void csk_probe_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl csk_probe_w, %eax\n\t"
        "andl $0xff, %eax\n\t"
        "shll $9, %eax\n\t"
        "addl $csk_probe_ring, %eax\n\t"
        "movl $1, 0(%eax)\n\t"
        "movl 0x20(%esp), %edx\n\t"
        "movl %edx, 4(%eax)\n\t"
        "movl %ecx, 8(%eax)\n\t"
        "movl 0x24(%esp), %edx\n\t"
        "movl %edx, 12(%eax)\n\t"
        "movl 0x28(%esp), %edx\n\t"
        "movl %edx, 16(%eax)\n\t"
        "movl 0x6c(%ecx), %edx\n\t"
        "movl %edx, 20(%eax)\n\t"
        "movl 0x70(%ecx), %edx\n\t"
        "movl %edx, 24(%eax)\n\t"
        "movl 0x78(%ecx), %edx\n\t"
        "movl %edx, 28(%eax)\n\t"
        "movl 0x7c(%ecx), %edx\n\t"
        "movl %edx, 32(%eax)\n\t"
        "movl 0x84(%ecx), %edx\n\t"
        "movl %edx, 36(%eax)\n\t"
        "movl 0x88(%ecx), %edx\n\t"
        "movl %edx, 40(%eax)\n\t"
        "leal 0x20(%esp), %esi\n\t"
        "leal 44(%eax), %edi\n\t"
        "movl $32, %ecx\n\t"
        "rep movsl\n\t"
        "movups %xmm0, 176(%eax)\n\t"
        "movups %xmm1, 192(%eax)\n\t"
        "movups %xmm2, 208(%eax)\n\t"
        "movups %xmm3, 224(%eax)\n\t"
        "movups %xmm4, 240(%eax)\n\t"
        "movups %xmm5, 256(%eax)\n\t"
        "movups %xmm6, 272(%eax)\n\t"
        "movups %xmm7, 288(%eax)\n\t"
        "incl csk_probe_w\n\t"
        "popal\n\t"
        ".byte 0x56, 0x57, 0x8B, 0x7C, 0x24, 0x0C\n\t"
        "jmp *csk_probe_back\n\t"
    );
}

// 探针 B：判定分发函数入口 0x7B1040（55 8B 6C 24 08 56）
extern "C" __attribute__((naked)) void csk_probe_b_stub() {
    __asm__ __volatile__(
        "pushal\n\t"
        "movl csk_probe_w, %eax\n\t"
        "andl $0xff, %eax\n\t"
        "shll $9, %eax\n\t"
        "addl $csk_probe_ring, %eax\n\t"
        "movl $2, 0(%eax)\n\t"
        "movl 0x20(%esp), %edx\n\t"
        "movl %edx, 4(%eax)\n\t"
        "movl %ecx, 8(%eax)\n\t"
        "movl 0x24(%esp), %edx\n\t"
        "movl %edx, 12(%eax)\n\t"
        "movl 0x28(%esp), %edx\n\t"
        "movl %edx, 16(%eax)\n\t"
        "movl $0, 20(%eax)\n\t"
        "movl $0, 24(%eax)\n\t"
        "movl $0, 28(%eax)\n\t"
        "movl $0, 32(%eax)\n\t"
        "movl $0, 36(%eax)\n\t"
        "movl $0, 40(%eax)\n\t"
        "leal 0x20(%esp), %esi\n\t"
        "leal 44(%eax), %edi\n\t"
        "movl $32, %ecx\n\t"
        "rep movsl\n\t"
        "movups %xmm0, 176(%eax)\n\t"
        "movups %xmm1, 192(%eax)\n\t"
        "movups %xmm2, 208(%eax)\n\t"
        "movups %xmm3, 224(%eax)\n\t"
        "movups %xmm4, 240(%eax)\n\t"
        "movups %xmm5, 256(%eax)\n\t"
        "movups %xmm6, 272(%eax)\n\t"
        "movups %xmm7, 288(%eax)\n\t"
        "incl csk_probe_w\n\t"
        "popal\n\t"
        ".byte 0x55, 0x8B, 0x6C, 0x24, 0x08, 0x56\n\t"
        "jmp *csk_probe_b_back\n\t"
    );
}

static bool g_probe_installed = false;
static bool g_probe_b_installed = false;
static const uint8_t kOrigProbe[6] = {0x56, 0x57, 0x8B, 0x7C, 0x24, 0x0C};
static const uint8_t kOrigProbeB[6] = {0x55, 0x8B, 0x6C, 0x24, 0x08, 0x56};

bool InstallJudgeProbe() {
    if (!g_probe_installed) {
        g_probe_installed = InstallAt(kJudgeProbeRva, kOrigProbe, sizeof(kOrigProbe),
                                      (void*)&csk_probe_stub, nullptr, &csk_probe_back);
        HookLog("judge probe A: %s (back=%p)", g_probe_installed ? "ok" : "fail", csk_probe_back);
    }
    if (!g_probe_b_installed) {
        g_probe_b_installed = InstallAt(kJudgeProbeBRva, kOrigProbeB, sizeof(kOrigProbeB),
                                        (void*)&csk_probe_b_stub, nullptr, &csk_probe_b_back);
        HookLog("judge probe B: %s (back=%p)", g_probe_b_installed ? "ok" : "fail", csk_probe_b_back);
    }
    return g_probe_installed;
}

bool JudgeProbeInstalled() { return g_probe_installed || g_probe_b_installed; }

void DrainJudgeProbe() {
    if (!JudgeProbeInstalled()) return;
    static uint32_t rd = 0;
    uint32_t w = csk_probe_w;
    if (w - rd > 256) rd = w - 256;
    char xm[220];
    while (rd != w) {
        const uint32_t* s = &csk_probe_ring[(rd & 0xff) * 128];
        int n = 0;
        for (int i = 0; i < 8 && n < (int)sizeof(xm) - 12; ++i) {
            const uint32_t* x = &s[44 + i * 4];
            n += snprintf(xm + n, sizeof(xm) - (size_t)n, " %08X%08X%08X%08X",
                          x[3], x[2], x[1], x[0]);
        }
        L().Info("jprobe #%u tag=%u ret=%08X ecx=%08X a1=%08X a2=%08X "
                 "at=%u/%u j=%u/%u jc=%u/%u xmm=%s",
                 rd, s[0], s[1], s[2], s[3], s[4],
                 s[5], s[6], s[7], s[8], s[9], s[10], xm);
        ++rd;
    }
}

// —— FAST / LATE 计数 hook ——
// 原指令 5 字节：89 4A 58 (mov [edx+58],ecx) + 8B CE (mov ecx,esi)
static const uint8_t kOrigFl[5] = {0x89, 0x4A, 0x58, 0x8B, 0xCE};
bool InstallFastLate() {
    if (g_fl_installed) return true;
    g_fl_installed = InstallAt(kFlWriteRva, kOrigFl, sizeof(kOrigFl),
                               (void*)&csk_fl_stub, &csk_hook_fl_base, &csk_hook_fl_back);
    HookLog("fastlate hook: %s (back=%p)", g_fl_installed ? "ok" : "fail", csk_hook_fl_back);
    return g_fl_installed;
}

bool FastLateInstalled() { return g_fl_installed; }

uint32_t FlBase() { return csk_hook_fl_base; }

uint32_t FlMainBase() { return csk_hook_fl_main; }

void ResetFastLate() {
    csk_hook_fl_base = 0;
    csk_hook_fl_val = 0;
}


bool InstallMaxScore() {
    if (g_maxscore_installed) return true;
    g_maxscore_installed = InstallAt(kMaxScoreWriteRva, kOrigMaxScore, sizeof(kOrigMaxScore),
                                     (void*)&csk_maxscore_stub, &csk_hook_max_score,
                                     &csk_hook_max_score_back);
    HookLog("max_score hook: %s", g_maxscore_installed ? "ok" : "fail");
    return g_maxscore_installed;
}

bool MaxScoreInstalled() { return g_maxscore_installed; }

uint32_t MaxScore() {
    g_max_score = csk_hook_max_score;
    return g_max_score;
}

void ResetMaxScore() {
    csk_hook_max_score = 0;
    g_max_score = 0;
}






bool InstallResultScore() {
    if (g_result_installed) return true;
    g_result_installed = InstallAt(kResultScoreWriteRva, kOrigResult, sizeof(kOrigResult),
                                   (void*)&csk_result_stub, &csk_hook_result,
                                   &csk_hook_result_back);
    HookLog("result_score hook: %s", g_result_installed ? "ok" : "fail");
    return g_result_installed;
}

bool ResultScoreInstalled() { return g_result_installed; }

uint32_t ResultScore() { g_result_score = csk_hook_result; return g_result_score; }

void ResetResultScore() { csk_hook_result = 0; g_result_score = 0; }


bool InstallBestScoreAlt() {
    if (g_bestalt_installed) return true;
    g_bestalt_installed = InstallAt(kBestScoreAltWriteRva, kOrigBestAlt, sizeof(kOrigBestAlt),
                                    (void*)&csk_bestalt_stub, &csk_hook_best_alt,
                                    &csk_hook_best_alt_back);
    HookLog("best_score_alt hook: %s", g_bestalt_installed ? "ok" : "fail");
    return g_bestalt_installed;
}

bool BestScoreAltInstalled() { return g_bestalt_installed; }

uint32_t BestScoreAlt() { return csk_hook_best_alt; }

void ResetBestScoreAlt() { csk_hook_best_alt = 0; }

// SCORE+：0x6E09DA 不再 hook。那条是通用 (int,double,flag) setter（0x6E09B0 起，
// 还会按 flag 把同一个值镜像写到 +0x258），ecx 上下文不唯一，装上只能抓到别的对象的整数（实测 52）。
// 当前分改读分数结构体：max_score stub 已经把 ecx（= 结构体基址）存进 csk_hook_score_base，
// 结构体 +0x184 就是 HUD 那个当前分，见 hook.h 的 kScoreBaseOff* 与 profile.h 的读取处。
bool InstallScoreCur() {
    if (g_scorecur_installed) return true;
    g_scorecur_installed = InstallAt(kScoreCurWriteRva, kOrigScoreCur, sizeof(kOrigScoreCur),
                                    (void*)&csk_scorecur_stub, &csk_hook_score_cur,
                                    &csk_hook_score_cur_back);
    HookLog("score_cur hook: %s (back=%p)", g_scorecur_installed ? "ok" : "fail", csk_hook_score_cur_back);
    return g_scorecur_installed;
}
bool ScoreCurInstalled() { return g_scorecur_installed; }
uint32_t ScoreCur() { return csk_hook_score_cur; }
void ResetScoreCur() { csk_hook_score_cur = 0; }
// 分数结构体基址（0x96A427 的 ecx）；0 = 还没捕获到
uint32_t ScoreBase() { return csk_hook_score_base; }

// —— 曲目进度（第几首）——
bool InstallTrack() {
    if (g_track_installed) return true;
    g_track_installed = InstallAt(kTrackWriteRva, kOrigTrack, sizeof(kOrigTrack),
                                  (void*)&csk_track_stub, &csk_hook_track_raw,
                                  &csk_hook_track_back);
    HookLog("track hook: %s (back=%p)", g_track_installed ? "ok" : "fail", csk_hook_track_back);
    return g_track_installed;
}
bool TrackInstalled() { return g_track_installed; }
uint32_t Track() { return csk_hook_track_v0; }
uint32_t TrackV0() { return csk_hook_track_v0; }
uint32_t TrackV1() { return csk_hook_track_v1; }
uint32_t TrackRaw() { return csk_hook_track_raw; }
uint32_t TrackRet() { return csk_hook_track_ret; }
uint32_t TrackSlot() { return csk_hook_track_slot; }
uint32_t TrackEcx() { return csk_hook_track_ptr; }
uint32_t TrackPtr() { return csk_hook_track_ptr; }
void ResetTrack() {
    csk_hook_track_v0 = 0;
    csk_hook_track_v1 = 0;
    csk_hook_track_raw = 0;
    csk_hook_track_ret = 0;
    csk_hook_track_slot = 0;
    csk_hook_track_ptr = 0;
}
} // namespace hook
} // namespace csk
