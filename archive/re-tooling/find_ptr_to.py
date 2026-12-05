import ctypes, ctypes.wintypes as wt, sys, struct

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

targets = [0x178A0968, 0x1797E014]
for t in targets:
    pat = struct.pack('<I', t)
    print(f'--- pointers to 0x{t:08X} ---')
    n = 0
    for b, s in regions:
        d = rd(b, s)
        if not d: continue
        off = d.find(pat)
        while off != -1:
            if off % 4 == 0:
                print(f'  at 0x{b+off:08X}  (module RVA: 0x{b+off-0x400000:X})' if 0x400000 <= b+off < 0x2000000 else f'  at 0x{b+off:08X}')
                n += 1
                if n >= 20: break
            off = d.find(pat, off + 1)
        if n >= 20: break
    print(f'  total shown: {n}')
k.CloseHandle(h)
