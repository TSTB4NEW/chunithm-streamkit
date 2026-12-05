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

targets = []
for name in [b'NUM_Chain', b'NUM_score1', b'NUM_high_score']:
    for b, s in regions:
        d = rd(b, s)
        if not d: continue
        off = d.find(name)
        while off != -1:
            targets.append((name.decode(), b + off))
            off = d.find(name, off + 1)

print(f'instances: {len(targets)}', flush=True)
for nm, va in targets:
    print(f'  {nm} @ 0x{va:08X}', flush=True)

# 每个实例 dump +0x200..+0x260 的 u32
print('\n=== layout +0x200..+0x260 ===')
for nm, va in targets:
    d = rd(va + 0x200, 0x60)
    if len(d) < 0x60:
        print(f'{nm} @ 0x{va:08X}: unreadable'); continue
    vals = [struct.unpack_from('<I', d, i)[0] for i in range(0, 0x60, 4)]
    print(f'{nm} @ 0x{va:08X}:')
    for i, v in enumerate(vals):
        print(f'    +0x{0x200+i*4:03X} = {v}')

# 2 秒差分找变化
def snap():
    out = {}
    for nm, va in targets:
        d = rd(va + 0x200, 0x400)
        if len(d) >= 0x400:
            for i in range(0, 0x400, 4):
                out[(nm, va, 0x200 + i)] = struct.unpack_from('<I', d, i)[0]
    return out
s1 = snap()
time.sleep(2)
s2 = snap()
print('\n=== 2s changed (live values) ===')
for key in sorted(s1):
    if s1[key] != s2[key]:
        nm, va, off = key
        print(f'  {nm} @ 0x{va:08X} +0x{off:X}: {s1[key]} -> {s2[key]}')
k.CloseHandle(h)
