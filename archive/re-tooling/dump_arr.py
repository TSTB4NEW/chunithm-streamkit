import ctypes, ctypes.wintypes as wt, sys, struct

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

# 读取指针链
p = read(0x08111264, 4)
if not p:
    print('0x08111264 unreadable (指针失效，可能游戏状态变了)')
    sys.exit(1)
arr = struct.unpack('<I', p)[0]
print(f'[0x08111264] = 0x{arr:X}', flush=True)

# 读 7 条记录
for rec in range(7):
    base = arr + rec * 0x68
    data = read(base, 0x68)
    if not data:
        print(f'record {rec} unreadable')
        continue
    print(f'\n--- record {rec} @ 0x{base:X} ---')
    for i in range(0, 0x68, 4):
        u = struct.unpack_from('<I', data, i)[0]
        f = struct.unpack_from('<f', data, i)[0]
        tag = ''
        if 0 < u <= 5000:
            tag = ' <== small'
        elif 100000 <= u <= 1100000:
            tag = ' <== score'
        print(f'  +0x{i:02X}  u32={u:>10}  float={f:>12.2f}{tag}')
k32.CloseHandle(h)
