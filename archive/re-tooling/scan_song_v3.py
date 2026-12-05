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
    if usable < 64: continue
    arr = np.frombuffer(raw[:usable], dtype='<u4')
    n = len(arr)
    if n < 16: continue
    mid = arr[0:n-15]
    enc = arr[1:n-14]
    x2 = arr[2:n-13]
    z3 = arr[3:n-12]; z4 = arr[4:n-11]; z5 = arr[5:n-10]; z6 = arr[6:n-9]
    z7 = arr[7:n-8]; z8 = arr[8:n-7]; z9 = arr[9:n-6]
    v15 = arr[10:n-5]
    m1 = arr[11:n-4]; m2 = arr[12:n-3]; m3 = arr[13:n-2]
    z14 = arr[14:n-1]; w16 = arr[15:n]
    dif = enc - 0x40000
    mask = ((mid >= 1) & (mid <= 8000)
            & (dif >= 0) & (dif <= 4) & (enc <= 0x40004)
            & (x2 == 1)
            & (z3 == 0) & (z4 == 0) & (z5 == 0) & (z6 == 0) & (z7 == 0) & (z8 == 0) & (z9 == 0)
            & (v15 == 15)
            & (m1 == 0xFFFFFFFF) & (m2 == 0xFFFFFFFF) & (m3 == 0xFFFFFFFF)
            & (z14 == 0) & (w16 == 0xFFFF))
    for kk in np.nonzero(mask)[0]:
        i = int(kk)
        found.append((b + i * 4, int(mid[i]), int(dif[i]), int(x2[i])))

print(f'matches: {len(found)}')
for a2, mi, d, x2 in found[:30]:
    print(f'  0x{a2:08X}  musicId={mi}  diff={d}  x2={x2}')
k.CloseHandle(h)
