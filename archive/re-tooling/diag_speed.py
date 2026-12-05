import ctypes, ctypes.wintypes as wt, time, sys

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
print('OpenProcess', h, 'err', k32.GetLastError())
if not h:
    sys.exit(1)

# 1) 枚举所有区域（不读）
t0 = time.time()
regions = []
addr = 0
while addr < 0x7FFF0000:
    mbi = MBI()
    if k32.VirtualQueryEx(h, wt.LPVOID(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)) == 0:
        addr += 0x1000
        continue
    base = ctypes.cast(mbi.BaseAddress, ctypes.c_void_p).value or 0
    size = mbi.RegionSize
    state = mbi.State
    prot = mbi.Protect & 0xFF
    nxt = base + size if size else addr + 0x1000
    if state == 0x1000 and size:
        regions.append((base, size, state, prot, mbi.Protect))
    addr = nxt if nxt > addr else addr + 0x1000
print(f'enumerate all regions: {len(regions)} in {time.time()-t0:.1f}s')

writable = [r for r in regions if r[3] in (0x04, 0x40, 0x80) and not (r[4] & 0x100)]
total = sum(r[1] for r in writable)
print(f'writable regions: {len(writable)}, total {total/1024/1024:.0f} MB')
# 按大小排序显示最大的 10 个
writable.sort(key=lambda r: -r[1])
for r in writable[:10]:
    print(f'  base=0x{r[0]:08X} size={r[1]/1024/1024:.1f}MB prot=0x{r[3]:X}')

# 2) 单次 16MB 读取测速（对最大的可写区域）
if writable:
    base, size = writable[0][0], min(writable[0][1], 16 << 20)
    t0 = time.time()
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(base), buf, size, ctypes.byref(n))
    print(f'single 16MB RPM: ok={ok} n={n.value} in {time.time()-t0:.2f}s')
k32.CloseHandle(h)
