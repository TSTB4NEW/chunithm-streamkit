import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1]); mid = int(sys.argv[2])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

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

hits = []
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    pat = struct.pack('<I', mid)
    off = d.find(pat)
    while off != -1:
        if off % 4 == 0:
            hits.append(b + off)
        off = d.find(pat, off + 1)

print(f'{mid}: {len(hits)} hits')
for a in hits:
    ctx = rd(a - 0x10, 0x30)
    if len(ctx) < 0x30:
        continue
    vals = [struct.unpack_from('<I', ctx, i)[0] for i in range(0, 0x30, 4)]
    # 找附近的 0..4（难度）
    diffs = [i - 4 for i, v in enumerate(vals) if 0 <= v <= 4]
    print(f'  0x{a:08X}  ctx={vals}  small_offs={diffs}')
k.CloseHandle(h)
