"""用已知的六个 FAST/LATE 数值当指纹，在内存里搜连续 dword 窗口，找出计数器数组的位置和顺序。

用法: python hunt_fl_by_values.py 0 3 10 3 6 1
"""
import ctypes, ctypes.wintypes as wt, struct, sys, collections

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD),
                ('RegionSize', ctypes.c_size_t), ('State', wt.DWORD),
                ('Protect', wt.DWORD), ('Type', wt.DWORD)]
READABLE = {0x02, 0x04, 0x20, 0x40, 0x08, 0x80}

def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None

vals = [int(x) for x in sys.argv[1:]] or [0, 3, 10, 3, 6, 1]
print('目标数值序列:', vals)
target = collections.Counter(vals)
n = len(vals)

pid = find_pid()
if not pid:
    print('game not running'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)

def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

hits = []
a = 0x10000
m = MBI()
while a < 0x7FFF0000:
    if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
        a += 0x1000; continue
    b = m.BaseAddress or 0
    s = m.RegionSize or 0
    nxt = b + s if s else a + 0x1000
    if (m.State == 0x1000 and s and (m.Protect & 0xFF) in READABLE
            and not (m.Protect & 0x100) and b >= 0x10000 and s < (128 << 20)):
        d = rd(b, s)
        if d and len(d) >= n * 4:
            total = len(d) // 4
            words = struct.unpack_from('<%dI' % total, d, 0)
            for i in range(total - n + 1):
                win = words[i:i + n]
                if max(win) > 10000:
                    continue
                if collections.Counter(win) == target:
                    hits.append((b + i * 4, win))
    a = nxt if nxt > a else a + 0x1000

print('匹配窗口数:', len(hits))
for addr, win in hits[:20]:
    print('  0x%08X  %s' % (addr, ' '.join(str(v) for v in win)))
    ctx = rd(addr - 0x20, 0x60)
    if ctx:
        for row in range(0, len(ctx) - 16 + 1, 16):
            aa = addr - 0x20 + row
            hv = struct.unpack_from('<4i', ctx, row)
            print('       0x%08X  %s' % (aa, ' '.join('%-6d' % v for v in hv)))
k32.CloseHandle(h)
