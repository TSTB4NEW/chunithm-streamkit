import ctypes, ctypes.wintypes as wt, sys

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_ALL = 0x001F0FFF

for mode, access in [('VM_READ', PROCESS_VM_READ | PROCESS_QUERY_INFORMATION), ('ALL', PROCESS_ALL)]:
    h = k32.OpenProcess(access, False, pid)
    print(f'OpenProcess(pid={pid}, {mode}) -> handle={h} err={k32.GetLastError()}')
    if h:
        buf = ctypes.create_string_buffer(16)
        n = ctypes.c_size_t(0)
        ok = k32.ReadProcessMemory(h, wt.LPVOID(0x400000), buf, 16, ctypes.byref(n))
        print(f'  ReadProcessMemory(0x400000) ok={ok} n={n.value} hex={buf.raw[:16].hex()}')
        k32.CloseHandle(h)
