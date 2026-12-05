import ctypes, ctypes.wintypes as wt, sys, struct
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
# 后面的参数是 6 个数值：score maxcombo jc j atk miss
vals = [int(x) for x in sys.argv[2:8]]
names = ['score', 'maxcombo', 'jc', 'justice', 'attack', 'miss']

h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
print('OpenProcess', h, k32.GetLastError(), flush=True)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

regions = []
addr = 0
while addr < 0x7FFF0000:
    mbi = MBI()
    if k32.VirtualQueryEx(h, wt.LPVOID(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)) == 0:
        addr += 0x1000; continue
    base = ctypes.cast(mbi.BaseAddress, ctypes.c_void_p).value or 0
    size = mbi.RegionSize
    prot = mbi.Protect & 0xFF
    nxt = base + size if size else addr + 0x1000
    if mbi.State == 0x1000 and size and prot in (0x04, 0x40, 0x80) and not (mbi.Protect & 0x100):
        regions.append((base, size))
    addr = nxt if nxt > addr else addr + 0x1000

# 先一次性把全部可写内存读成 u32，做值匹配
hits = {name: [] for name in names}
for base, size in regions:
    data = read(base, size)
    if not data: continue
    arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
    for name, v in zip(names, vals):
        if v == 0:
            continue
        idx = np.nonzero(arr == v)[0]
        for i in idx:
            hits[name].append(base + int(i)*4)

for name in names:
    a = hits[name]
    print(f'\n=== {name} = {vals[names.index(name)]}  ({len(a)} hits) ===', flush=True)
    for x in a[:25]:
        print(f'  0x{x:08X}', flush=True)

# 找 4 个判定计数（jc/justice/attack/miss）是否相邻（在 0x100 内）
count_hits = {n: set(hits[n]) for n in ['jc', 'justice', 'attack', 'miss']}
print('\n=== 判定计数相邻检查（4 个值在 0x80 字节内）===', flush=True)
candidates = []
for jc in count_hits['jc']:
    window = [jc]
    for n in ['justice', 'attack', 'miss']:
        found = None
        for a in count_hits[n]:
            if abs(a - jc) <= 0x80:
                found = a
                break
        if found is None:
            window = None
            break
        window.append(found)
    if window:
        candidates.append(window)
for w in candidates[:20]:
    print('  ' + '  '.join(f'0x{x:08X}' for x in w), flush=True)
k32.CloseHandle(h)
