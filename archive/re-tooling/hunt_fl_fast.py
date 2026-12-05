"""快速版：用 numpy 滑窗匹配六个已知的 FAST/LATE 数值。
用法: python hunt_fl_fast.py 0 3 10 3 6 1
"""
import ctypes, ctypes.wintypes as wt, sys, numpy as np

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
target = np.array(sorted(vals), dtype=np.int64)
n = len(vals)
print('target(sorted):', target.tolist())

pid = find_pid()
if not pid:
    print('game not running'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)

def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

def scan(dtype):
    res = []
    a = 0x10000
    m = MBI()
    while a < 0x7FFF0000:
        if not k32.VirtualQueryEx(h, ctypes.c_void_p(a), ctypes.byref(m), ctypes.sizeof(m)):
            a += 0x1000; continue
        base = m.BaseAddress or 0
        size = m.RegionSize or 0
        nxt = base + size if size else a + 0x1000
        if (m.State == 0x1000 and size and (m.Protect & 0xFF) in READABLE
                and not (m.Protect & 0x100) and base >= 0x10000 and size < (256 << 20)):
            d = rd(base, size)
            if d and len(d) >= n * np.dtype(dtype).itemsize:
                arr = np.frombuffer(d[:len(d) - len(d) % np.dtype(dtype).itemsize], dtype=dtype)
                if arr.size >= n:
                    win = np.lib.stride_tricks.sliding_window_view(arr, n)
                    srt = np.sort(win.astype(np.int64), axis=1)
                    hit = np.all(srt == target, axis=1)
                    idx = np.nonzero(hit)[0]
                    for i in idx:
                        res.append(base + int(i) * np.dtype(dtype).itemsize)
        a = nxt if nxt > a else a + 0x1000
    return res

for dtype, name in ((np.uint32, 'u32'), (np.uint16, 'u16')):
    hits = scan(dtype)
    print('\n=== %s 命中 %d 处 ===' % (name, len(hits)))
    for addr in hits[:12]:
        w = 4 if dtype is np.uint32 else 2
        print('  0x%08X' % addr)
        ctx = rd(addr - 0x20, 0x60)
        for row in range(0, len(ctx) - 16 + 1, 16):
            aa = addr - 0x20 + row
            hv = np.frombuffer(ctx[row:row+16], dtype=dtype)
            print('       0x%08X  %s' % (aa, ' '.join(str(int(x)) for x in hv)))
k32.CloseHandle(h)
