import ctypes, ctypes.wintypes as wt, sys, struct

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

targets = [0x19962DC, 0x19976B0, 0x19A1F60, 0x190EFAC, 0x19901AC]
for t in targets:
    print(f'\n===== pointer target 0x{t:X} =====')
    data = read(t, 0x200)
    if not data:
        print('  unreadable')
        continue
    for i in range(0, len(data)-4, 4):
        v = struct.unpack_from('<I', data, i)[0]
        if 0 < v <= 5000:
            print(f'  +0x{i:03X}  u32={v}')
        elif 100000 <= v <= 1010000:
            print(f'  +0x{i:03X}  u32={v}  <- score')
k32.CloseHandle(h)
