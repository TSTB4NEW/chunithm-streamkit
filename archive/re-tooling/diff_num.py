import ctypes, ctypes.wintypes as wt, struct, time, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
base = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

# 读两遍，3 秒间隔
def snap():
    d = rd(base, 0x300)
    out = {}
    for i in range(0, len(d)-3, 4):
        out[base+i] = struct.unpack_from('<I', d, i)[0]
    return out

a = snap()
time.sleep(3)
b = snap()
print(f'=== 0x{base:X} 3 秒差分 ===')
for x in sorted(a):
    va, vb = a[x], b[x]
    if va != vb:
        print(f'  0x{x:08X}  {va} -> {vb}  (d={vb-va})')
k.CloseHandle(h)
