import ctypes, ctypes.wintypes as wt, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
target = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)

class MBI(ctypes.Structure):
    _fields_ = [("BaseAddress", wt.LPVOID), ("AllocationBase", wt.LPVOID),
                ("AllocationProtect", wt.DWORD), ("RegionSize", ctypes.c_size_t),
                ("State", wt.DWORD), ("Protect", wt.DWORD), ("Type", wt.DWORD)]

m = MBI()
if k.VirtualQueryEx(h, wt.LPVOID(target), ctypes.byref(m), ctypes.sizeof(m)):
    base = ctypes.cast(m.BaseAddress, ctypes.c_void_p).value or 0
    alloc = ctypes.cast(m.AllocationBase, ctypes.c_void_p).value or 0
    print(f'target 0x{target:X}')
    print(f'  region base=0x{base:X} size=0x{m.RegionSize:X} state=0x{m.State:X} prot=0x{m.Protect:X} type=0x{m.Type:X}')
    print(f'  alloc base=0x{alloc:X}  offset_in_region=0x{target-base:X}  offset_in_alloc=0x{target-alloc:X}')
k.CloseHandle(h)
