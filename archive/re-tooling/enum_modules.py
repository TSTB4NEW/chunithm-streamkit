import ctypes, ctypes.wintypes as wt, sys, struct

k32 = ctypes.windll.kernel32
psapi = ctypes.windll.psapi
pid = int(sys.argv[1])
addr = int(sys.argv[2], 16)

h = k32.OpenProcess(0x0410, False, pid)
# EnumProcessModules
hmods = (ctypes.c_void_p * 1024)()
cb = wt.DWORD(0)
psapi.EnumProcessModulesEx(h, hmods, ctypes.sizeof(hmods), ctypes.byref(cb), 0x03)
count = cb.value // ctypes.sizeof(ctypes.c_void_p)
print(f'modules {count}')
for i in range(count):
    base = hmods[i]
    name = ctypes.create_string_buffer(260)
    psapi.GetModuleBaseNameA(h, base, name, 260)
    info = ctypes.c_buffer(24)
    psapi.GetModuleInformation(h, base, info, 24)
    modbase = struct.unpack_from('<I', info, 0)[0]
    modsize = struct.unpack_from('<I', info, 4)[0]
    modbase_val = base or modbase
    modsize_val = modsize
    n = name.value.decode('mbcs', 'ignore')
    if modbase_val <= addr < modbase_val + modsize_val:
        print(f'  *** {n}  base=0x{modbase_val:X}  size=0x{modsize_val:X}  CONTAINS 0x{addr:X} at offset 0x{addr-modbase_val:X}')
    else:
        print(f'  {n:24s} base=0x{modbase_val:X} size=0x{modsize_val:X}')
k32.CloseHandle(h)
