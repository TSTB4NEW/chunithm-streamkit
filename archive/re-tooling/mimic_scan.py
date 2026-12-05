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

# 完全模拟插件 ScanStringHeap: needle=NUM_jctirical\0, marker@0x234=03 00 00 00, max 3 hits, pick highest
needle = b'NUM_jctirical\x00'
MARKER = b'\x03\x00\x00\x00'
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
    if len(hits) >= 3:
        break
    d = rd(b, s)
    if not d: continue
    off = d.find(needle)
    while off != -1:
        hit = b + off
        ma = hit + 0x234
        w = rd(ma, 4)
        if w == MARKER:
            hits.append(hit)
            if len(hits) >= 3:
                break
        off = d.find(needle, off + 1)
print(f'hits (max 3): {[hex(x) for x in hits]}')
if hits:
    best = max(hits)
    print(f'picked (highest of <=3): 0x{best:X}')
    # 读 +0x238
    d = rd(best + 0x238, 2)
    v = struct.unpack('<H', d)[0] if len(d) == 2 else None
    print(f'  value @ +0x238 = {v}')
    # 也看最高的所有实例
    print('\n--- 所有实例（无上限）---')
    allh = []
    for b, s in regions:
        d = rd(b, s)
        if not d: continue
        off = d.find(needle)
        while off != -1:
            hit = b + off
            if rd(hit + 0x234, 4) == MARKER:
                allh.append(hit)
            off = d.find(needle, off + 1)
    for x in allh:
        w = rd(x + 0x238, 2)
        vv = struct.unpack('<H', w)[0] if len(w) == 2 else None
        print(f'  0x{x:08X}  +0x238={vv}')
k.CloseHandle(h)
