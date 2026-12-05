import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n)); return b.raw[:n.value]

addrs = [0x191903E4, 0x191905C0, 0x191906BC, 0x78631ED4, 0x78631EE0,
         0x78636D4C, 0x78636D58, 0x78638BAC, 0x78638BB8, 0x78639D64, 0x78639D70]
for a in addrs:
    d = rd(a, 0x20)
    if len(d) < 0x20:
        print(f'  0x{a:08X}  unreadable')
        continue
    v = struct.unpack_from('<I', d, 0)[0]
    # 看前后各 4 个 u32，判断是否像分数簇
    ctx = [struct.unpack_from('<I', d, i)[0] for i in (0x10, 0x14, 0x18, 0x1C)]
    print(f'  0x{a:08X}  = {v}   ctx(+0x10..)= {ctx}')
k.CloseHandle(h)
