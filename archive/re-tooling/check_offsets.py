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

best = 0
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    off = d.find(sig)
    while off != -1:
        va = b + off
        if rd(va + 0x234, 4) == b'\x03\x00\x00\x00' and va > best:
            best = va
        off = d.find(sig, off + 1)
print(f'string @ 0x{best:X}')
if not best: sys.exit(1)

def u16(a):
    d = rd(a, 2); return struct.unpack('<H', d)[0] if len(d) == 2 else None
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

print(f'  JC(+0x238)   = {u16(best+0x238)}')
print(f'  score(+0x4BA0) = {u32(best+0x4BA0)}')
print(f'  combo(+0x50B0) = {u32(best+0x50B0)}')
print(f'  maxc(+0x50BC) = {u32(best+0x50BC)}')
# 也打印 +0x4BA0 附近所有非零
print('--- +0x4B80..+0x4BE0 ---')
for off in range(0x4B80, 0x4BE0, 4):
    print(f'  +0x{off:X} = {u32(best+off)}')
k.CloseHandle(h)
