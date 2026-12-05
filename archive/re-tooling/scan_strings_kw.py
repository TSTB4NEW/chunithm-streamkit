import ctypes, ctypes.wintypes as wt, sys, re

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

print(f'regions={len(regions)}', flush=True)
# 找 ASCII 字符串，过滤关键词
kw = re.compile(rb'(?i)(music|score|combo|fumen|difficulty|title|chart|judge|notes)')
pat = re.compile(rb'[ -~]{4,64}')
seen = set()
for b, s in regions:
    if b < 0x50000000:
        continue
    d = rd(b, s)
    if not d: continue
    for m in pat.finditer(d):
        st = m.group()
        if kw.search(st):
            va = b + m.start()
            key = st.decode('ascii', 'replace')
            if key in seen: continue
            seen.add(key)
            print(f'0x{va:08X}  {key}', flush=True)
            if len(seen) > 200: break
    if len(seen) > 200: break
print(f'total unique: {len(seen)}')
k.CloseHandle(h)
