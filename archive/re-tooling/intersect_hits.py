import ctypes, ctypes.wintypes as wt, sys, struct, json

k = ctypes.windll.kernel32
pid = int(sys.argv[1]); newid = int(sys.argv[2]); oldfile = sys.argv[3]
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

pat = struct.pack('<I', newid)
newhits = set()
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    off = d.find(pat)
    while off != -1:
        if off % 4 == 0:
            newhits.add(b + off)
        off = d.find(pat, off + 1)

oldhits = set(int(x, 16) for x in json.load(open(oldfile)))
common = sorted(oldhits & newhits)
print(f'old={len(oldhits)} new={len(newhits)} common={len(common)}')
for a in common:
    ctx = rd(a - 0x10, 0x40)
    vals = [struct.unpack_from('<I', ctx, i)[0] for i in range(0, 0x40, 4)] if len(ctx) >= 0x40 else []
    print(f'  0x{a:08X}  ctx={vals}')
k.CloseHandle(h)
