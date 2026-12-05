import ctypes, ctypes.wintypes as wt, sys, struct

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

needle = b'NUM_attack\x00'
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    off = d.find(needle)
    while off != -1:
        va = b + off
        mk = rd(va + 0x234, 4)
        if mk == b'\x03\x00\x00\x00':
            val = rd(va + 0x238, 2)
            v = struct.unpack('<H', val)[0] if len(val) == 2 else None
            print(f'NUM_attack live 0x{va:08X}  count(u16)= {v}')
            base = va + 0x238
            print(f'  --- dump around count (0x{base:08X}) ---')
            dd = rd(base - 0x40, 0x80)
            for i in range(0, len(dd) - 3, 4):
                vv = struct.unpack_from('<I', dd, i)[0]
                rel = (base - 0x40 + i) - base
                mark = ''
                if 0 < vv <= 200: mark = '  <== small'
                if vv == 3: mark = '  <== 3 (fast?)'
                print(f'    rel={rel:+#06x}  0x{base-0x40+i:08X}  {vv}{mark}')
        off = d.find(needle, off + 1)
k.CloseHandle(h)
