import ctypes, ctypes.wintypes as wt, struct, time

k = ctypes.windll.kernel32
h = k.OpenProcess(0x0010 | 0x0400, False, 22872)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

base = 0x0498FEC0
def snap():
    d = rd(base, 0x60)
    out = {}
    for i in range(0, len(d)-4, 4):
        out[base+i] = struct.unpack_from('<I', d, i)[0]
    return out

a = snap()
time.sleep(3)
b = snap()
print('=== 0x0498FEC0..0x0498FF20 两次采样对比 ===')
for addr in sorted(a):
    va, vb = a[addr], b[addr]
    d = vb - va
    tag = ''
    if 0 < va <= 5000 or 0 < vb <= 5000:
        tag = ' <== small'
    if d != 0:
        print(f'  0x{addr:08X}  {va:>10} -> {vb:>10}  Δ{d}{tag}')
    else:
        print(f'  0x{addr:08X}  {va:>10} (不变){tag}')
k.CloseHandle(h)
