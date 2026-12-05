import ctypes, ctypes.wintypes as wt, struct, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
print('OpenProcess', h, k.GetLastError())
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

S = 0x01C2F068
b1 = u32(S)
print(f'[0x{S:X}] = {b1:#x}' if b1 is not None else 'unreadable')
if b1:
    p2 = u32(b1 + 0x1C3E0C)
    print(f'[0x{b1:X}+0x1C3E0C] = {p2:#x}' if p2 is not None else f'[0x{b1:X}+0x1C3E0C] unreadable')
    if p2:
        for i, name in enumerate(['JC', 'J', 'A', 'M']):
            off = 0xFF7C0 + i*8
            print(f'  {name} @ 0x{p2:X}+0x{off:X} = {u32(p2+off)}')
k.CloseHandle(h)
