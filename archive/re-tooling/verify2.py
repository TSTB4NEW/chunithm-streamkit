import ctypes, ctypes.wintypes as wt, struct

k = ctypes.windll.kernel32
h = k.OpenProcess(0x0010 | 0x0400, False, 22872)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

S = 0x01C2F068
b1 = u32(S)
p = u32(b1 + 0x1C3E0C)
print(f'base=[0x{S:X}]={b1:#x}  ptr=[+0x1C3E0C]={p:#x}')
print('=== 判定计数（链读出）===')
for i, name in enumerate(['JC', 'JUSTICE', 'ATTACK', 'MISS']):
    off = 0xFF7C0 + i*8
    print(f'  {name:8s} @ {p:#x}+{off:#x} = {u32(p+off)}')

print('=== 结构附近 small 值 (1..5000, 范围 +0xFE000..+0x102000) ===')
data = rd(p + 0xFE000, 0x4000)
cnt = 0
for i in range(0, len(data)-4, 4):
    v = struct.unpack_from('<I', data, i)[0]
    a = p + 0xFE000 + i
    if 0 < v <= 5000:
        print(f'  0x{a:08X}  rel=+0x{0xFE000+i:X}  = {v}')
        cnt += 1
        if cnt >= 60:
            break
k.CloseHandle(h)
