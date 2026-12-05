import ctypes, ctypes.wintypes as wt, struct

k = ctypes.windll.kernel32
h = k.OpenProcess(0x0010 | 0x0400, False, 22872)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]
def u32(a):
    d = rd(a, 4); return struct.unpack('<I', d)[0] if len(d) == 4 else None

# 验证链：!0x01C2F068, 0x1C3E0C, 0xF7C0
S = 0x01C2F068
b1 = u32(S)
print(f'[0x{S:X}] = {b1:#x}' if b1 else 'unreadable')
if b1:
    p = u32(b1 + 0x1C3E0C)
    print(f'[0x{b1:X}+0x1C3E0C] = {p:#x}' if p else 'unreadable')
    if p:
        print(f'\n=== 判定计数（经指针链读出）===')
        for i, name in enumerate(['JC','JUSTICE','ATTACK','MISS']):
            off = 0xF7C0 + i*8
            print(f'  {name:8s} [{p:X}+{off:X}] = {u32(p+off)}')

        # 在该结构里找 score/combo/musicId：dump p 前后 0x200，标出 small 值
        print(f'\n=== 结构体 p=0x{p:X} 附近 small 值 (u32) ===')
        data = rd(p, 0x1200)
        for i in range(0, len(data)-4, 4):
            a = p + i
            v = struct.unpack_from('<I', data, i)[0]
            if 0 < v <= 4000:
                print(f'  +0x{i:04X} (0x{a:08X}) = {v}')
k.CloseHandle(h)
