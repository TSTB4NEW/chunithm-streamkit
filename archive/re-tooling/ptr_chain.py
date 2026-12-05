import ctypes, ctypes.wintypes as wt, sys, struct
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
addrs = [int(x, 16) for x in sys.argv[2:]]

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

def alloc_base(a):
    mbi = MBI()
    k32.VirtualQueryEx(h, wt.LPVOID(a), ctypes.byref(mbi), ctypes.sizeof(mbi))
    return ctypes.cast(mbi.AllocationBase, ctypes.c_void_p).value or 0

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

# 游戏镜像范围（chusanApp.exe 基址 0x400000，SizeOfImage 约 0x1E25000）
IMG_LO, IMG_HI = 0x400000, 0x400000 + 0x1E25000

def scan_ptrs(t):
    out = []
    for base, size in regions:
        data = read(base, size)
        if not data: continue
        arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
        idx = np.nonzero(arr == t)[0]
        for i in idx:
            out.append(base + int(i)*4)
    return out

for a in addrs:
    ab = alloc_base(a)
    print(f'0x{a:X} -> alloc base 0x{ab:X}', flush=True)
    # 找指向 alloc base 的指针
    for t in [ab, a]:
        ptrs = scan_ptrs(t)
        print(f'  pointers to 0x{t:X}: {len(ptrs)}', flush=True)
        for p in ptrs[:20]:
            cls = 'IMAGE(static)' if IMG_LO <= p < IMG_HI else ('low-heap' if p < IMG_LO else 'high-heap')
            print(f'    0x{p:08X}  [{cls}]', flush=True)
k32.CloseHandle(h)
