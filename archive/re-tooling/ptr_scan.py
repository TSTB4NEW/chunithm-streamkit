import ctypes, ctypes.wintypes as wt, sys, struct
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
# 要反查的堆地址（记录数组基址 / 当前记录基址 / 分数字段）
targets = [int(x, 16) for x in sys.argv[2:]]

h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

# 枚举可写区域
regions = []
addr = 0
while addr < 0x7FFF0000:
    mbi = MBI()
    if k32.VirtualQueryEx(h, wt.LPVOID(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)) == 0:
        addr += 0x1000; continue
    base = ctypes.cast(mbi.BaseAddress, ctypes.c_void_p).value or 0
    size = mbi.RegionSize
    prot = mbi.Protect & 0xFF
    nxt = base + size if size else addr + 0x1000
    if mbi.State == 0x1000 and size and prot in (0x04, 0x40, 0x80) and not (mbi.Protect & 0x100):
        regions.append((base, size))
    addr = nxt if nxt > addr else addr + 0x1000
print(f'regions {len(regions)}', flush=True)

for t in targets:
    print(f'\n=== pointers to 0x{t:X} ===', flush=True)
    found = []
    for base, size in regions:
        data = read(base, size)
        if not data: continue
        arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
        idx = np.nonzero(arr == t)[0]
        for i in idx:
            p = base + int(i)*4
            found.append(p)
    for p in found[:40]:
        # 该指针所在的模块/区域
        print(f'  0x{p:08X}  ({"image" if p < 0x40000000 else "heap/other"})', flush=True)
    print(f'  total {len(found)}', flush=True)
k32.CloseHandle(h)
