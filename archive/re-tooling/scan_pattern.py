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

sig = b'NUM_jctirical\x00'
MK = b'\x03\x00\x00\x00'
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
        hit = b + off
        if rd(hit + 0x234, 4) == MK and hit > best:
            best = hit
        off = d.find(sig, off + 1)
print(f'string @ 0x{best:X}')
if not best: sys.exit(1)

base = best - 0x8000
size = 0x10000
d = rd(base, size)
print(f'scan window {len(d)} bytes')
n = 0
for i in range(0, len(d) - 0x20, 4):
    v = struct.unpack_from('<IIIIIIII', d, i)
    # [v0, 0, 0, v0, 0, 0, 0, 1.0f] with v0 in score range
    if (v[1] == 0 and v[2] == 0 and v[4] == 0 and v[5] == 0 and v[6] == 0
            and v[7] == 0x3F800000 and v[0] == v[3] and 0 <= v[0] <= 1010000):
        a = base + i
        print(f'  MATCH 0x{a:08X}  rel={a-best:+#x}  score={v[0]}')
        n += 1
        if n >= 30: break
print(f'total matches: {n}')
k.CloseHandle(h)
