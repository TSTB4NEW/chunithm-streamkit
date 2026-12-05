import ctypes, ctypes.wintypes as wt, struct, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return ok, b.raw[:n.value]

ok, d = rd(0x400000 + 0x1483EC, 4)
print('static ptr readable:', ok, 'value:', hex(struct.unpack('<I', d)[0]) if ok and len(d) == 4 else d)
if not ok or len(d) != 4:
    sys.exit(1)
p = struct.unpack('<I', d)[0]
print('mid ptr =', hex(p))
ok2, d2 = rd(p, 0x40)
print('mid object readable:', ok2, 'len:', len(d2))
if ok2:
    for i in range(0, len(d2) - 3, 4):
        print(f'  0x{p+i:08X}  {struct.unpack_from("<I", d2, i)[0]}')
k.CloseHandle(h)
