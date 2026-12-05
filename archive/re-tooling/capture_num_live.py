import ctypes, ctypes.wintypes as wt, sys, re, struct, time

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
# 收集所有实例（不只是最高地址）
inst = {}
for b, s in regions:
    d = rd(b, s)
    if not d: continue
    for m in pat.finditer(d):
        key = m.group().decode('ascii', 'replace')
        va = b + m.start()
        inst.setdefault(key, []).append(va)

# 只保留带 marker 的实例
targets = []
for key, addrs in inst.items():
    for va in addrs:
        if rd(va + 0x234, 4) == b'\x03\x00\x00\x00':
            targets.append((key, va))
print(f'counter-structure instances: {len(targets)}', flush=True)

def snap():
    out = {}
    for key, va in targets:
        d = rd(va + 0x238, 4)
        out[(key, va)] = struct.unpack('<I', d)[0] if len(d) == 4 else None
    return out

a1 = snap()
time.sleep(2)
a2 = snap()
print('=== 2 秒内变化的值（实时计数器）===')
for (key, va) in sorted(a1, key=lambda x: x[1]):
    v1, v2 = a1[(key, va)], a2[(key, va)]
    if v1 != v2:
        print(f'  {key:22s} 0x{va:08X}  {v1} -> {v2}  (d={v2-v1 if v1 is not None and v2 is not None else "?"})')
print('=== 未变化（占位或当前不动）===')
for (key, va) in sorted(a1, key=lambda x: x[1]):
    v1, v2 = a1[(key, va)], a2[(key, va)]
    if v1 == v2:
        print(f'  {key:22s} 0x{va:08X}  {v1}')
k.CloseHandle(h)
