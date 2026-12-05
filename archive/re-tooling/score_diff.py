import ctypes, ctypes.wintypes as wt, sys, struct, time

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

LO, HI = 10000, 30000
snap = {}
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    for i in range(0, len(d)-3, 4):
        v = struct.unpack_from('<I', d, i)[0]
        if LO <= v <= HI:
            snap[b+i] = v
print(f'candidates in [{LO},{HI}]: {len(snap)}', flush=True)
time.sleep(2)
print('diff...', flush=True)
out = []
for a, v0 in snap.items():
    d = rd(a, 4)
    if len(d) != 4: continue
    v1 = struct.unpack('<I', d)[0]
    if 500 <= v1 - v0 <= 6000:
        out.append((a, v0, v1, v1-v0))
out.sort(key=lambda x: -x[3])
print(f'=== {len(out)} addresses incremented 500..6000 ===')
for a, v0, v1, dd in out[:30]:
    print(f'  0x{a:08X}  {v0} -> {v1}  +{dd}')
k.CloseHandle(h)
