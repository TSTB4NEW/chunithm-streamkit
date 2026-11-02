// chunithm-streamkit — flow.h
// 场景流程状态（模式选择 / 选歌 / 游玩 / 结算 …）。
//
// 定位方式：游戏里有一个「流程对象」，第一个字段是指向 vtable 的指针，
//   vptr  = 模块基址 + 0x1529E48（.rdata 里，exe 未开 ASLR，基址固定 0x400000）
//   +0x10 = 当前场景索引（0..16）
//   +0x18 = 场景总数（必须是 17，用来排除已释放的残留对象）
// 对象只在进入游玩流程后存在，所以找不到时保持 flow_ok=false。
//
// 扫描放在独立线程里，避免 1GB 级堆扫描卡住 33ms 的采样循环。
#pragma once
#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <thread>
#include <vector>
#include "log.h"
#include "memory.h"
#include "state.h"
#include "util.h"

namespace csk {

// vptr 相对模块基址的 RVA
constexpr uintptr_t kFlowVptrRva = 0x1529E48;
constexpr uint32_t kFlowStateCount = 17;

// 场景索引 → 分组（前端据此上色；名称由前端本地化）
inline const char* FlowGroup(int idx) {
    if (idx == 11) return "play";
    if (idx == 12 || idx == 13 || idx == 14) return "result";
    if (idx >= 0 && idx <= 10) return "menu";
    return "event";
}

// 扫描本进程私有可写内存，找流程对象；返回对象地址，找不到返回 0。
inline uintptr_t ScanFlowObject(uintptr_t vptr) {
    if (!vptr) return 0;
    const uint32_t want = (uint32_t)vptr;
    std::vector<uint8_t> buf(1 << 20);
    uintptr_t cur = 0x10000;
    while (cur < 0x7FFF0000) {
        MEMORY_BASIC_INFORMATION mbi{};
        if (!VirtualQuery((LPCVOID)cur, &mbi, sizeof(mbi))) break;
        uintptr_t base = (uintptr_t)mbi.BaseAddress;
        size_t size = mbi.RegionSize;
        if (size == 0) break;
        uintptr_t next = base + size;
        bool writable = (mbi.Protect & 0xFF) == PAGE_READWRITE ||
                        (mbi.Protect & 0xFF) == PAGE_WRITECOPY;
        if (mbi.State == MEM_COMMIT && mbi.Type == MEM_PRIVATE && writable &&
            size <= (64u << 20)) {
            for (size_t off = 0; off < size;) {
                size_t n = (size - off < buf.size()) ? (size - off) : buf.size();
                if (!SafeRead(base + off, buf.data(), n)) break;
                // 每 1MB 让出一次 CPU：单次扫描不再长时间霸占内存带宽
                Sleep(1);
                for (size_t i = 0; i + 0x20 <= n; i += 4) {
                    uint32_t v = 0;
                    memcpy(&v, buf.data() + i, 4);
                    if (v != want) continue;
                    uint32_t state = 0, count = 0;
                    uintptr_t obj = base + off + i;
                    if (!SafeReadT(obj + 0x10, state)) continue;
                    if (!SafeReadT(obj + 0x18, count)) continue;
                    if (count == kFlowStateCount && state <= 0x20) return obj;
                }
                off += n;
            }
        }
        cur = next;
    }
    return 0;
}

class FlowWatcher {
public:
    ~FlowWatcher() { Stop(); }

    void Start(uintptr_t vptr) {
        vptr_ = vptr;
        stop_ = false;
        th_ = std::thread([this] { Loop(); });
        th_.detach();
    }

    void Stop() { stop_ = true; }

    // 对局中流程对象不存在，暂停扫描（避免白白吃内存带宽）
    void SetPaused(bool p) { paused_ = p; }

    // 每次采样调用：只读 4 字节，开销可忽略
    void Sample(Snapshot& snap) {
        uintptr_t obj = obj_.load(std::memory_order_relaxed);
        if (!obj) {
            snap.flow_ok = false;
            snap.flow_index = -1;
            return;
        }
        // 每次采样都校验对象身份：vptr 必须还是我们的 vtable，状态总数必须还是 17。
        // 否则说明对象已释放、内存被别的对象复用（实测会读到假状态，比如一直停在 16）。
        // 每 10 次采样做一次身份校验（vptr/状态总数），平时只读状态
        uint32_t state = 0;
        if ((tick_++ % 10) == 0) {
            uint32_t vptr = 0, count = 0;
            if (!SafeReadT(obj, vptr) || vptr != (uint32_t)vptr_ ||
                !SafeReadT(obj + 0x18, count) || count != kFlowStateCount) {
                obj_ = 0;
                snap.flow_ok = false;
                snap.flow_index = -1;
                return;
            }
        }
        if (!SafeReadT(obj + 0x10, state) || state > 16) {
            obj_ = 0;
            snap.flow_ok = false;
            snap.flow_index = -1;
            return;
        }
        if ((int)state != last_) {
            last_ = (int)state;
            since_ = now_ms();
        }
        snap.flow_ok = true;
        snap.flow_index = (int)state;
        snap.flow_since = since_;
    }

private:
    void Loop() {
        // 扫描要力争在切场景的几百毫秒内跑完，空闲优先级会被饿死
        SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
        while (!stop_) {
            if (!obj_ && vptr_ && !paused_) {
                uint32_t t0 = GetTickCount();
                uintptr_t o = ScanFlowObject(vptr_);
                uint32_t dt = GetTickCount() - t0;
                if (o) {
                    obj_ = o;
                    backoff_ = 500;
                    L().Info("flow: object %p (scan %ums)", (void*)o, dt);
                } else {
                    backoff_ = (backoff_ >= 30000) ? 30000 : backoff_ * 2;
                    L().Debug("flow: not found (scan %ums), next try in %ums", dt, backoff_);
                }
            } else {
                backoff_ = 500;
            }
            Sleep(backoff_);
        }
    }

    uintptr_t vptr_ = 0;
    std::atomic<uintptr_t> obj_{0};
    std::atomic<bool> stop_{false};
    int last_ = -1;
    uint32_t since_ = 0;
    std::thread th_;
    std::atomic<bool> paused_{false};
    uint32_t backoff_ = 500;
    uint32_t tick_ = 0;
};

} // namespace csk
