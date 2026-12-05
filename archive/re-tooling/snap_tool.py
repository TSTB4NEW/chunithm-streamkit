"""分步快照工具：
  python snap_tool.py save <名字>   # 保存当前全内存计数器快照
  python snap_tool.py diff <A> <B>  # 比对两份快照，列出增长的地址
"""
import ctypes, ctypes.wintypes as wt, sys, struct, os, pickle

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
SNAPDIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'snaps')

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

def snap(h, regs):
    res = []
    for b, s in regs:
        d = read(h, b, s)
        if not d:
            continue
        n = len(d) // 4
        vals = struct.unpack_from('<%dI' % n, d, 0)
        # 只保留小数值（计数器候选）
        for i, v in enumerate(vals):
            if 0 < v < 200000:
                res.append((b + i * 4, v))
    return res

def cmd_save(name):
    pid = find_pid()
    if not pid:
        print('游戏没开')
        return 1
    h = k32.OpenProcess(PROCESS_VM_READ | PROCESS_QUERY_INFORMATION, False, pid)
    if not h:
        print('OpenProcess 失败')
        return 1
    regs = regions(h)
    data = snap(h, regs)
    k32.CloseHandle(h)
    os.makedirs(SNAPDIR, exist_ok=True)
    p = os.path.join(SNAPDIR, name + '.pkl')
    pickle.dump({'pid': pid, 'data': data}, open(p, 'wb'), 4)
    print('saved %s : pid=%d, %d counters' % (name, pid, len(data)))
    return 0

def cmd_diff(a, b):
    pa = os.path.join(SNAPDIR, a + '.pkl')
    pb = os.path.join(SNAPDIR, b + '.pkl')
    da = dict(pickle.load(open(pa, 'rb'))['data'])
    db = dict(pickle.load(open(pb, 'rb'))['data'])
    grown = []
    for addr, v in db.items():
        old = da.get(addr)
        if old is not None and v > old:
            grown.append((v - old, addr, old, v))
    grown.sort(reverse=True)
    print('=== %s -> %s : 增长的内存 %d 个 ===' % (a, b, len(grown)))
    for d, addr, old, new in grown[:60]:
        print('  +%-4d  0x%08X  %d -> %d' % (d, addr, old, new))
    return 0

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    c = sys.argv[1]
    if c == 'save' and len(sys.argv) >= 3:
        sys.exit(cmd_save(sys.argv[2]))
    if c == 'diff' and len(sys.argv) >= 4:
        sys.exit(cmd_diff(sys.argv[2], sys.argv[3]))
    print(__doc__)
