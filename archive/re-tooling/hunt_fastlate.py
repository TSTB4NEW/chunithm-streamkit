"""定位 FAST/LATE 计数器的写入者。

用法：
  1. 开游戏，进一首歌
  2. 运行本脚本 --watch   持续监控，把疑似计数器的地址和值打印出来
  3. 打出若干 FAST（故意打早），按 Enter 记录快照
  4. 再打出若干 LATE（故意打晚），再按 Enter
  5. 脚本自动比对，找出只在某一阶段增长的内存→候选计数器

脚本全程只读，不修改游戏内存。
"""
import ctypes, ctypes.wintypes as wt, sys, struct, time

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
PROCESS_VM_READ = 0x10
PROCESS_QUERY_INFORMATION = 0x400

class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]

READABLE = {0x02, 0x04, 0x20, 0x40, 0x08, 0x80}
MAXADDR = 0x7FFF0000

def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None

def regions(h):
    out = []
    a = 0x10000
    m = MBI()
    while a < MAXADDR:
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
            a += 0x1000
            continue
        b = m.BaseAddress or 0
        s = m.RegionSize or 0
        nxt = b + s if s else a + 0x1000
        if (m.State == 0x1000 and s and (m.Protect & 0xFF) in READABLE
                and not (m.Protect & 0x100) and b >= 0x10000):
            out.append((b, s))
        a = nxt if nxt > a else a + 0x1000
    return out

def read(h, addr, size):
    buf = ctypes.create_string_buffer(size)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(addr), buf,
                               ctypes.c_size_t(size), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

def snapshot_words(h, regs):
    """把每个区域按 4 字节切分成计数器候选，只保留 < 1e6 的值以缩小范围。"""
    snap = {}
    for b, s in regs:
        d = read(h, b, s)
        if not d:
            continue
        n = len(d) // 4
        vals = struct.unpack_from('<%dI' % n, d, 0)
        for i, v in enumerate(vals):
            if 0 < v < 1000000:
                snap[b + i * 4] = v
    return snap

def main():
    pid = find_pid()
    if not pid:
        print('游戏没开')
        return 1
    print('pid', pid, hex(pid))
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        print('OpenProcess 失败', ctypes.get_last_error())
        return 1

    regs = regions(h)
    total = sum(s for _, s in regs)
    print('可读区域 %d 个，共 %.1f MB' % (len(regs), total / 1048576))

    print('\n[阶段 1] 现在请打出若干个 FAST（故意打早）')
    input('打完后按 Enter 记录快照 A ...')
    a = snapshot_words(h, regs)
    print('  候选 %d 个' % len(a))

    print('\n[阶段 2] 现在请打出若干个 LATE（故意打晚）')
    input('打完后按 Enter 记录快照 B ...')
    b = snapshot_words(h, regs)
    print('  候选 %d 个' % len(b))

    grown = []
    for addr, v in b.items():
        old = a.get(addr)
        if old is not None and v > old:
            grown.append((addr - old, addr, old, v))
    grown.sort(reverse=True)
    print('\n=== 增长的内存（按增量排序，前 40）===')
    for d, addr, old, new in grown[:40]:
        print('  +%-4d  0x%08X  %d -> %d' % (d, addr, old, new))

    k32.CloseHandle(h)
    return 0

if __name__ == '__main__':
    sys.exit(main())
