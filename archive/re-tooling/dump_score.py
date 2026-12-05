import ctypes, ctypes.wintypes as wt, sys
import numpy as np

k32 = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k32.OpenProcess(0x0010 | 0x0400, False, pid)
print('OpenProcess', h, k32.GetLastError(), flush=True)

def read(addr, size):
    buf = ctypes.create_string_buffer(size)
    n = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, wt.LPVOID(addr), buf, size, ctypes.byref(n))
    return buf.raw[:n.value] if ok else b''

def dump(base, size, label):
    print(f'\n===== {label} 0x{base:X}..0x{base+size:X} =====', flush=True)
    data = read(base, size)
    if not data:
        print('  (unreadable)', flush=True)
        return
    u32 = np.frombuffer(data, dtype='<u4', count=len(data)//4)
    u16 = np.frombuffer(data, dtype='<u2', count=len(data)//2)
    for i in range(0, len(u32)):
        addr = base + i*4
        v = int(u32[i])
        # 只显示"有意义"的行：小整数(计数/连击) 或 大整数(分数) 或 接近分数
        tag = ''
        if 0 < v <= 5000:
            tag = '<- small(count/combo?)'
        elif 100000 <= v <= 1010000:
            tag = '<- score-like'
        if tag:
            print(f'  0x{addr:08X}  u32={v:>10}  u16[0]={int(u16[i*2]):>6}  u16[1]={int(u16[i*2+1]):>6}  {tag}', flush=True)

# 分数地址附近（0x2F867820）
dump(0x2F867820 - 0x100, 0x300, 'near score 0x2F867820')
# 51FB 簇
dump(0x51FB0000, 0x800, '0x51FB cluster')
# 51FB 再往上看
dump(0x51FAF000, 0x800, '0x51FA cluster')
k32.CloseHandle(h)
