import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

for arg in sys.argv[2:]:
    a = int(arg, 16)
    d = rd(a, 0x40)
    if len(d) < 0x40:
        print(f'  0x{a:08X}  unreadable')
        continue
    vals = [struct.unpack_from('<I', d, i)[0] for i in range(0, 0x40, 4)]
    print(f'  0x{a:08X}  u32[0..0xF] = {vals[:16]}')
k.CloseHandle(h)
