import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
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

print('scanning for [musicId 1..8000][0x50000|diff 0..4]...')
found = []
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    for i in range(0, len(d) - 16, 4):
        mid = struct.unpack_from('<I', d, i)[0]
        dval = struct.unpack_from('<I', d, i + 4)[0]
        if 1 <= mid <= 8000 and 0x50000 <= dval <= 0x50004:
            found.append((b + i, mid, dval & 0xFFFF, struct.unpack_from('<I', d, i + 8)[0]))
print(f'matches: {len(found)}')
for a, mid, diff, nxt in found[:40]:
    print(f'  0x{a:08X}  musicId={mid}  diff={diff}  next={nxt}')
k.CloseHandle(h)
