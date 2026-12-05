import ctypes, ctypes.wintypes as wt, sys, re, struct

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

pat = re.compile(rb'NUM_[A-Za-z0-9_]{2,40}')
found = {}
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    for m in pat.finditer(d):
        key = m.group().decode('ascii', 'replace')
        va = b + m.start()
        if key not in found or va > found[key]:
            found[key] = va

print(f'{"name":26s} {"addr":10s} {"marker":6s} {"u32":>10s} {"u16":>7s}')
print('-' * 64)
for key in sorted(found):
    saddr = found[key]
    mk = rd(saddr + 0x234, 4)
    mk_ok = (mk == b'\x03\x00\x00\x00')
    val = rd(saddr + 0x238, 4)
    v32 = struct.unpack('<I', val)[0] if len(val) == 4 else None
    v16 = struct.unpack('<H', val[:2])[0] if len(val) >= 2 else None
    print(f'{key:26s} 0x{saddr:08X} {"YES" if mk_ok else "-":6s} {str(v32):>10s} {str(v16):>7s}')
k.CloseHandle(h)
