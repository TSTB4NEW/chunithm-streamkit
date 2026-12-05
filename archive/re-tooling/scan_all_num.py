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

sigs = [b'NUM_jctirical', b'NUM_ctirical', b'NUM_attack', b'NUM_miss']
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
found = {s: [] for s in sigs}
for b, s in regions:
    d = rd(b, s)
    if not d:
        continue
    for sig in sigs:
        off = d.find(sig)
        while off != -1:
            found[sig].append(b + off)
            off = d.find(sig, off + 1)
for sig in sigs:
    print(f'\n{sig.decode()}: {len(found[sig])} hits')
    for va in found[sig]:
        # 读 +0x234 marker 和 +0x238 value
        w = rd(va, 0x240)
        marker = w[0x234:0x238].hex() if len(w) >= 0x23C else '?'
        val = struct.unpack('<H', w[0x238:0x23A])[0] if len(w) >= 0x23C else '?'
        print(f'  0x{va:08X}  marker={marker}  value@+0x238={val}')
k.CloseHandle(h)
