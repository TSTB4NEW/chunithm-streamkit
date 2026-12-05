import ctypes, ctypes.wintypes as wt, time, sys
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
print('OpenProcess', h, 'err', k32.GetLastError())

def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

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

total = sum(s for _, s in regions)
print(f'writable regions {len(regions)}, {total/1024/1024:.0f} MB')

t0 = time.time()
match_count = 0
read_time = 0.0
numpy_time = 0.0
for base, size in regions:
    t1 = time.time()
    data = read(base, size)
    read_time += time.time() - t1
    if not data:
        continue
    t2 = time.time()
    arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
    match_count += int(np.count_nonzero((arr >= 1) & (arr <= 2_000_000)))
    numpy_time += time.time() - t2
print(f'match_count [1,2M] = {match_count}')
print(f'total read_time={read_time:.1f}s  numpy_time={numpy_time:.1f}s  wall={time.time()-t0:.1f}s')
k32.CloseHandle(h)
