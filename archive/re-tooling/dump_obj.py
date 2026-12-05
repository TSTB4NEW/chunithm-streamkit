import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
obj = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

# dump 对象 +0x300..+0x700，标出 score 和小的值
d = rd(obj + 0x300, 0x400)
print(f'=== object 0x{obj:X} +0x300..+0x700 ===')
for i in range(0, len(d)-3, 4):
    a = obj + 0x300 + i
    v = struct.unpack_from('<I', d, i)[0]
    tag = ''
    if v == 21664: tag = ' <== SCORE(21664)'
    elif 1 <= v <= 500: tag = ' <== small(combo?)'
    elif 900000 <= v <= 1100000: tag = ' <== near max score'
    if tag:
        print(f'  +0x{0x300+i:04X}  (0x{a:08X})  {v}{tag}')
k.CloseHandle(h)
