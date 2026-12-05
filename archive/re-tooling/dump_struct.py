import ctypes, ctypes.wintypes as wt, sys, struct

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

# 完整 dump 分数所在结构（0x2F867720 起，0x68 * 7 条记录）
base = 0x2F867720
data = read(base, 0x2D8)  # 0x68*7 = 0x2D8
print('===== score struct @ 0x2F867720 (7 records x 0x68) =====')
for rec in range(7):
    off = rec * 0x68
    recdata = data[off:off+0x68]
    print(f'\n-- record {rec} @ 0x{base+off:X} --')
    for i in range(0, 0x68, 4):
        v = struct.unpack_from('<I', recdata, i)[0]
        f = struct.unpack_from('<f', recdata, i)[0]
        rel = i
        print(f'  +0x{rel:02X}  u32={v:>10}  float={f:.1f}')
k32.CloseHandle(h)
