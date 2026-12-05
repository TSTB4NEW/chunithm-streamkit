import ctypes, ctypes.wintypes as wt, sys, struct, time

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

regions = []
a = 0
while a < 0x7FFF0000:
    m = MBI()
    if k.VirtualQueryEx(h, wt.LPVOID(a), ctypes.byref(m), ctypes.sizeof(m)) == 0:
        a += 0x1000; continue
    b = ctypes.cast(m.BaseAddress, ctypes.c_void_p).value or 0
    s = m.RegionSize; pr = m.Protect & 0xFF
    nxt = b + s if s else a + 0x1000
    if m.State == 0x1000 and s and pr in (0x02, 0x04, 0x20, 0x40, 0x08, 0x80) and not (m.Protect & 0x100):
        regions.append((b, s))
    a = nxt if nxt > a else a + 0x1000

# 1) 判定字符串的实时实例（找 +0x234 标记）
exact = b'NUM_jctirical\x00'
MK = b'\x03\x00\x00\x00'
jstr = 0
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    off = d.find(exact)
    while off != -1:
        va = b + off
        if rd(va + 0x234, 4) == MK and va > jstr:
            jstr = va
        off = d.find(exact, off + 1)
print(f'judge string live @ 0x{jstr:08X}', flush=True)

# 2) chain/score1 实例
targets = []
for name in [b'NUM_Chain', b'NUM_score1', b'NUM_high_score']:
    for b, s in regions:
        d = rd(b, s)
        if not d: continue
        off = d.find(name)
        while off != -1:
            targets.append((name.decode(), b + off))
            off = d.find(name, off + 1)
print(f'chain/score instances: {len(targets)}', flush=True)

# 3) 扫描窗口
def build_windows():
    wins = []
    for nm, va in targets:
        wins.append((f'{nm}@0x{va:08X}', va, 0x1000))
    if jstr:
        wins.append(('judge_obj', jstr - 0x8000, 0x10000))
    return wins

wins = build_windows()
def snap():
    out = {}
    for label, base, size in wins:
        d = rd(base, size)
        if len(d) < size: continue
        for i in range(0, size, 4):
            out[(label, base, i)] = struct.unpack_from('<I', d, i)[0]
    return out
s1 = snap()
time.sleep(2)
s2 = snap()
print('\n=== 2s changed ===')
n = 0
for key in sorted(s1):
    if s1[key] != s2[key]:
        label, base, off = key
        print(f'  {label}  0x{base+off:08X} (+0x{off:X}): {s1[key]} -> {s2[key]}')
        n += 1
print(f'total changed: {n}')
k.CloseHandle(h)
