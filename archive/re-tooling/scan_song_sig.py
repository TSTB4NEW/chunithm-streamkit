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

# 结构: [id][0x40000|diff<<1][3][0]*7[15][-1][-1][-1][0][65535]
print(f'regions={len(regions)}', flush=True)
found = []
for b, s in regions:
    raw = rd(b, s)
    usable = len(raw) - (len(raw) % 4)
    if usable < 64: continue
    arr = np.frombuffer(raw[:usable], dtype='<u4')
    n = len(arr)
    col = [arr[i:n-15+i] for i in range(16)]
    mask = ((col[0] >= 1) & (col[0] <= 8000)
            & (col[1] >= 0x40000) & (col[1] <= 0x4000A)
            & (col[2] == 3))
    for i in range(3, 10):
        mask &= (col[i] == 0)
    mask &= (col[10] == 15)
    mask &= (col[11] == 0xFFFFFFFF) & (col[12] == 0xFFFFFFFF) & (col[13] == 0xFFFFFFFF)
    mask &= (col[14] == 0) & (col[15] == 0xFFFF)
    for kk in np.nonzero(mask)[0]:
        idx = int(kk)
        found.append((b + idx * 4, int(col[0][idx]), int(col[1][idx])))

print(f'matches: {len(found)}')
for a2, mid, dv in found[:30]:
    print(f'  0x{a2:08X}  musicId={mid}  encoded=0x{dv:X}')
k.CloseHandle(h)
