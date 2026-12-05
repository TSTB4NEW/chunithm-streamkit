import ctypes, ctypes.wintypes as wt, sys

k = ctypes.windll.kernel32
psapi = ctypes.windll.psapi
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
hmods = (ctypes.c_void_p * 2048)()
cb = wt.DWORD(0)
if not psapi.EnumProcessModulesEx(h, hmods, ctypes.sizeof(hmods), ctypes.byref(cb), 0x03):
    print('EnumProcessModules failed')
    sys.exit(1)
cnt = cb.value // ctypes.sizeof(ctypes.c_void_p)
print(f'modules: {cnt}')
for i in range(cnt):
    base = hmods[i]
    name = ctypes.create_string_buffer(260)
    psapi.GetModuleBaseNameA(h, base, name, 260)
    info = ctypes.create_string_buffer(260)
    psapi.GetModuleFileNameExA(h, base, info, 260)
    print(f'  base=0x{base:08X}  {name.value.decode("mbcs","replace")}  {info.value.decode("mbcs","replace")}')
k.CloseHandle(h)
