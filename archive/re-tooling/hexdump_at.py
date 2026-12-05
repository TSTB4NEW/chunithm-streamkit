import ctypes, ctypes.wintypes as wt, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1]); va = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''
d = rd(va - 8, 40)
print(f'bytes @ 0x{va:08X} (from 0x{va-8:08X}):')
print(' '.join(f'{b:02X}' for b in d))
k.CloseHandle(h)
