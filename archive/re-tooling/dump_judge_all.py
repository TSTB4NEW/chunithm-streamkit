import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

# 三个判定字符串的实时实例（+0x238 是计数）
strs = {'JC': 0x7A60AB14, 'ATK': 0x7A60995C, 'MISS': 0x7A60944C}
for name, sa in strs.items():
    base = sa + 0x238
    d = rd(base - 0x20, 0x40)
    if len(d) < 0x40:
        print(f'{name}: unreadable')
        continue
    vals = [struct.unpack_from('<I', d, i)[0] for i in range(0, 0x40, 4)]
    print(f'=== {name} count addr 0x{base:08X} ===')
    print('  rel -0x20..+0x1C:', vals)
    print(f'  value@0 = {vals[8]}   (-0x10={vals[4]}, -0xC={vals[5]}, -0x8={vals[6]}, -0x4={vals[7]})')
k.CloseHandle(h)
