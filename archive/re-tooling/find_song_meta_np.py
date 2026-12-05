import ctypes, ctypes.wintypes as wt, sys
import numpy as np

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
found = []
for b, s in regions:
    raw = rd(b, s)
    usable = len(raw) - (len(raw) % 4)
    if usable < 24: continue
    arr = np.frombuffer(raw[:usable], dtype='<u4')
    n = len(arr)
    mid = arr[2:n-2]
    dv = arr[3:n-1]
    nxt = arr[4:n]
    p2 = arr[0:n-4]
    mask = ((mid >= 1) & (mid <= 8000) & (dv >= 0x50000) & (dv <= 0x50004)
            & (nxt == 15) & (p2 == 0xFFFFFFFF))
    for kk in np.nonzero(mask)[0]:
        i = int(kk) + 2
        found.append((b + i * 4, int(arr[i]), int(arr[i + 1] & 0xFFFF), int(arr[i + 2])))

print(f'matches: {len(found)}')
for a2, mid, diff, nxt in found[:60]:
    print(f'  0x{a2:08X}  musicId={mid}  diff={diff}  next={nxt}')
k.CloseHandle(h)
