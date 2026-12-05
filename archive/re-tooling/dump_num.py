import ctypes, ctypes.wintypes as wt, struct, time, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
base = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

# 以字符串地址为基准，dump 前后 0x120，u32 和 u16
d = rd(base, 0x120)
print(f'=== around 0x{base:X} (string NUM_jctirical) ===')
for i in range(0, len(d)-4, 4):
    a = base + i
    u = struct.unpack_from('<I', d, i)[0]
    tag = ''
    if 0 < u <= 5000: tag = ' <== small'
    print(f'  0x{a:08X}  u32={u}{tag}')
k.CloseHandle(h)
