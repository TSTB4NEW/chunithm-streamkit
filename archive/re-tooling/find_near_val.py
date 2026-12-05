import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1]); val = int(sys.argv[2])
anchor = int(sys.argv[3], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

# 在 anchor ±0x8000 内找 u32 == val，也找 u16 == val
base = anchor - 0x8000
size = 0x10000
d = rd(base, size)
print(f'searching u32/u16 == {val} in 0x{base:X}..0x{base+size:X}')
print('--- u32 matches ---')
for i in range(0, len(d)-3, 4):
    v = struct.unpack_from('<I', d, i)[0]
    if v == val:
        a = base + i
        print(f'  0x{a:08X}  rel_anchor={a-anchor:+#x}')
print('--- u16 matches ---')
for i in range(0, len(d)-1, 2):
    v = struct.unpack_from('<H', d, i)[0]
    if v == val:
        a = base + i
        print(f'  0x{a:08X}  rel_anchor={a-anchor:+#x}')
k.CloseHandle(h)
