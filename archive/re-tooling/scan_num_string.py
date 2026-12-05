import ctypes, ctypes.wintypes as wt, sys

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

sig = b'NUM_jctirical'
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
print(f'regions {len(regions)}')
found = 0
for b, s in regions:
    d = rd(b, s)
    if not d:
        continue
    off = d.find(sig)
    while off != -1:
        va = b + off
        print(f'  FOUND {sig} @ 0x{va:08X} (region base 0x{b:X})')
        found += 1
        # 打印前后 0x260 的关键位置
        win = rd(va, 0x260)
        if len(win) >= 0x240:
            marker = win[0x234:0x238]
            val = win[0x238:0x23A]
            print(f'    +0x234 marker = {marker.hex()}   +0x238 value = {int.from_bytes(val, "little")}')
        off = d.find(sig, off + 1)
print('total found:', found)
k.CloseHandle(h)
