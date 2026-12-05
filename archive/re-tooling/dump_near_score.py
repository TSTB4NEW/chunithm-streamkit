import ctypes, ctypes.wintypes as wt, struct, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
score_addr = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

# dump 分数地址前后 0x400，找 4 个 stride-8 小值（判定计数）
base = score_addr - 0x200
data = rd(base, 0x400)
print(f'=== dump 0x{base:X}..0x{base+0x400:X} ===')
vals = {}
for i in range(0, len(data)-4, 4):
    a = base + i
    v = struct.unpack_from('<I', data, i)[0]
    vals[a] = v
    if 0 < v <= 5000:
        tag = ''
        if a == score_addr: tag = ' <== SCORE?'
        print(f'  0x{a:08X}  {v}{tag}')

# 找 stride-8 的 4 连小值
print('\n=== stride-8 candidate clusters ===')
addrs = sorted(vals)
for a in addrs:
    if 0 < vals[a] <= 5000:
        run = [a]
        cur = a
        while cur + 8 in vals and 0 < vals[cur+8] <= 5000:
            cur += 8
            run.append(cur)
        if len(run) >= 3:
            print('  '+'  '.join(f'0x{x:08X}({vals[x]})' for x in run))
            for x in run:
                vals[x] = 0  # 防重复打印
k.CloseHandle(h)
