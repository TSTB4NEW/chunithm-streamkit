import ctypes, ctypes.wintypes as wt, sys, struct, time

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
base = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

d = rd(base - 0x100, 0x300)
print(f'=== around 0x{base:X} ===')
for i in range(0, len(d)-3, 4):
    a = base - 0x100 + i
    v = struct.unpack_from('<I', d, i)[0]
    tag = ''
    if 100000 <= v <= 1100000: tag = ' <== score'
    elif 0 < v <= 5000: tag = ' <== small(combo?)'
    print(f'  0x{a:08X}  {v}{tag}')
k.CloseHandle(h)
