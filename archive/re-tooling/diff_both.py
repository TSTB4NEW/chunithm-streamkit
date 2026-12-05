import ctypes, ctypes.wintypes as wt, struct, time, sys

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

bases = [0x72E0F8EC, 0x78030A44]
def snap(base, size):
    d = rd(base, size)
    return {base+i: struct.unpack_from('<I', d, i)[0] for i in range(0, len(d)-3, 4)}

size = 0x500
snaps = {b: snap(b, size) for b in bases}
time.sleep(3)
print('=== 3s diff ===')
for b in bases:
    print(f'\n-- base 0x{b:X} --')
    s2 = snap(b, size)
    for x in sorted(snaps[b]):
        va, vb = snaps[b][x], s2.get(x)
        if vb is not None and va != vb:
            print(f'  0x{x:08X}  {va} -> {vb}  (d={vb-va})')
k.CloseHandle(h)
