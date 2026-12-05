import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

sa = 0x7A60995C   # NUM_attack live instance
base = sa + 0x230
d = rd(base, 0x120)
if not d:
    print('unreadable'); sys.exit(1)
print(f'=== NUM_attack object +0x230..+0x350 (base 0x{base:08X}) ===')
for i in range(0, len(d) - 3, 4):
    a = base + i
    v = struct.unpack_from('<I', d, i)[0]
    rel = a - sa
    tag = ''
    if 0 < v <= 100:
        tag = '  <== small'
    print(f'  rel={rel:+#07x}  0x{a:08X}  {v}{tag}')
k.CloseHandle(h)
