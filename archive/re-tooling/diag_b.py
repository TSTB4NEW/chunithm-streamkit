import ctypes, ctypes.wintypes as wt, time, sys
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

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

LO, HI = 1, 2_000_000
# A
t = time.time()
addrs, vals = [], []
for base, size in regions:
    data = read(base, size)
    if not data: continue
    arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
    idx = np.nonzero((arr >= LO) & (arr <= HI))[0]
    if idx.size:
        addrs.append((base + (idx.astype(np.uint32) << 2)).astype(np.uint32))
        vals.append(arr[idx].astype(np.uint32))
addrs_a = np.concatenate(addrs); vals_a = np.concatenate(vals)
print(f'A collect {len(addrs_a)} in {time.time()-t:.1f}s', flush=True)
t = time.time()
order = np.argsort(addrs_a, kind='stable')
addrs_a = addrs_a[order]; vals_a = vals_a[order]
print(f'A sort {time.time()-t:.1f}s', flush=True)

# B (no sleep, just do the loop)
t = time.time()
tot = 0
for k, (base, size) in enumerate(regions):
    data = read(base, size)
    if not data: continue
    arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
    idx = np.nonzero((arr >= LO) & (arr <= HI))[0]
    if not idx.size: continue
    addrs_b = (base + (idx.astype(np.uint32) << 2)).astype(np.uint32)
    vals_b = arr[idx].astype(np.uint32)
    t1 = time.time()
    pos = np.searchsorted(addrs_a, addrs_b)
    t2 = time.time()
    tot += (t2 - t1)
    if k % 200 == 0:
        print(f'  B {k}/{len(regions)} searchsorted_cum={tot:.1f}s wall={time.time()-t:.1f}s', flush=True)
print(f'B total searchsorted={tot:.1f}s wall={time.time()-t:.1f}s', flush=True)
k32.CloseHandle(h)
