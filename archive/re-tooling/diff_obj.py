import ctypes, ctypes.wintypes as wt, sys, struct, time

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
obj = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

base = obj + 0x280
size = 0x480
def snap():
    d = rd(base, size)
    return {base+i: struct.unpack_from('<I', d, i)[0] for i in range(0, len(d)-3, 4)}
a = snap()
time.sleep(3)
b = snap()
print('=== 3s diff of object region ===')
for x in sorted(a):
    va, vb = a[x], b[x]
    if va != vb:
        tag = ''
        if vb == 21664: tag = ' <== SCORE'
        elif 1 <= vb <= 500: tag = ' <== small(combo?)'
        print(f'  0x{x:08X}  (+0x{x-obj:04X})  {va} -> {vb}  (d={vb-va}){tag}')
k.CloseHandle(h)
