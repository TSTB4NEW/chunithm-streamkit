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
print(f'string @ 0x{best:X}', flush=True)
if not best: sys.exit(1)

# 字符串 ±0x8000 差分
base = best - 0x8000
size = 0x10000
def snap():
    d = rd(base, size)
    return {base+i: struct.unpack_from('<I', d, i)[0] for i in range(0, len(d)-3, 4)}
a1 = snap()
time.sleep(2)
a2 = snap()
print('=== 2s 内涨幅 500..5000 的值（score 候选）===', flush=True)
for x in sorted(a1):
    va, vb = a1[x], a2[x]
    d = vb - va
    if 500 <= d <= 5000:
        print(f'  0x{x:08X}  rel_string={x-best:+#x}  {va} -> {vb}  +{d}', flush=True)
k.CloseHandle(h)
