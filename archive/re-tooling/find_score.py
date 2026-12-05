import ctypes, ctypes.wintypes as wt, sys, struct
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
vals = [int(x) for x in sys.argv[2:]]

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

for v in vals:
    hits = []
    for base, size in regions:
        data = read(base, size)
        if not data: continue
        arr = np.frombuffer(data, dtype='<u4', count=len(data)//4)
        idx = np.nonzero(arr == v)[0]
        for i in idx:
            hits.append(base + int(i)*4)
    print(f'\n===== value {v}: {len(hits)} hits =====', flush=True)
    for x in hits[:10]:
        # 假设 x 在记录的 +0x2C，记录基址 = x - 0x2C
        recbase = x - 0x2C
        rec = read(recbase, 0x68)
        if not rec:
            print(f'  hit 0x{x:08X} (rec base 0x{recbase:X} unreadable)', flush=True)
            continue
        print(f'\n  hit @ 0x{x:08X}  (assumed rec base 0x{recbase:X})', flush=True)
        for i in range(0, 0x68, 4):
            u = struct.unpack_from('<I', rec, i)[0]
            mark = ''
            if 0 < u <= 5000:
                mark = '  <-- small(count/combo?)'
            print(f'    +0x{i:02X}  {u:>10}{mark}', flush=True)
k32.CloseHandle(h)
