#!/usr/bin/env python3
"""hunt_container.py — 在运行中的 chusanApp.exe 里找「成绩表的容器」

思路：
  1. 先用已知的 (musicId, level, score) 定位一条真实记录
  2. 全内存搜索「指向该记录的指针」(u32)
  3. 输出指针所在位置及上下文，那里通常就是容器（哈希表/数组）
用法：python hunt_container.py [musicId] [level] [score]
"""
import ctypes
import ctypes.wintypes as wt
import struct
import subprocess
import sys

k32 = ctypes.WinDLL('kernel32', use_last_error=True)


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD), ('_pad', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]


k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]


def pid_of():
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq chusanApp.exe', '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    rows = [l for l in out.splitlines() if 'chusanApp' in l]
    if not rows:
        return None
    return int([x.strip('"') for x in rows[0].split('","')][1])


def rd(h, addr, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf, ctypes.c_size_t(size), ctypes.byref(got))
    return buf.raw[:got.value] if ok else None


def regions(h, maxsize=64 << 20):
    m = MBI()
    a = 0x10000
    while a < 0x7FFF0000:
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
            a += 0x1000
            continue
        base = m.BaseAddress or 0
        size = m.RegionSize or 0
        nxt = base + size if size else a + 0x1000
        if (m.State == 0x1000 and 0 < size <= maxsize and m.Type == 0x20000
                and (m.Protect & 0xFF) in (0x04, 0x40, 0x08, 0x80)):
            yield base, size
        a = nxt


def find_records(h, want):
    """返回 score 与 want 相同的候选记录地址列表"""
    out = []
    for base, size in regions(h):
        data = rd(h, base, size)
        if not data:
            continue
        n = len(data) // 4
        if n < 8:
            continue
        u = struct.unpack_from('<%dI' % n, data)
        for i in range(n - 4):
            if u[i + 3] != want:
                continue
            idv, ptr = u[i], u[i + 1]
            if not (1 <= idv <= 10000):
                continue
            if (ptr & 0xFF) > 5 or (ptr & 0xFFFF0000) == 0:
                continue
            out.append((base + i * 4, idv, ptr & 0xFF))
    return out


def main():
    mid = int(sys.argv[1]) if len(sys.argv) > 1 else 2118
    lv = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    score = int(sys.argv[3]) if len(sys.argv) > 3 else 1009960
    pid = pid_of()
    if not pid:
        print('game not running')
        return 1
    h = k32.OpenProcess(0x410, False, pid)
    cands = find_records(h, score)
    cands = [c for c in cands if c[1] == mid and c[2] == lv]
    print('records matching (%d, lv%d, %d): %d' % (mid, lv, score, len(cands)))
    for addr, _, _ in cands[:6]:
        print('  0x%08X' % addr)

    for addr, _, _ in cands[:3]:
        pat = struct.pack('<I', addr)
        hits = []
        for base, size in regions(h):
            data = rd(h, base, size)
            if not data:
                continue
            i = 0
            while True:
                q = data.find(pat, i)
                if q < 0:
                    break
                i = q + 1
                hits.append(base + q)
        print('pointers -> 0x%08X : %d' % (addr, len(hits)))
        for hp in hits[:8]:
            ctx = rd(h, hp - 16, 48)
            if ctx:
                u = struct.unpack('<12I', ctx)
                print('   @0x%08X  %s' % (hp, ' '.join('%08X' % v for v in u)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
