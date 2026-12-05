import ctypes, ctypes.wintypes as wt, sys, struct, time

k = ctypes.windll.kernel32
pid = int(sys.argv[1])
h = k.OpenProcess(0x0010 | 0x0400, False, pid)
def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

addrs = [0x7AF5A114, 0x7AF66174, 0x7AF64D34, 0x7AF66B94,
         0x7AF5E05C, 0x7AF65244, 0x7AF64314, 0x7AF684E4,
         0x7969568C]
def snap():
    out = {}
    for a in addrs:
        d = rd(a + 0x238, 4)
        out[a] = struct.unpack('<I', d)[0] if len(d) == 4 else None
    return out

s1 = snap()
time.sleep(2)
s2 = snap()
for a in addrs:
    tag = 'CHANGED' if s1[a] != s2[a] else ''
    print(f'0x{a:08X}: {s1[a]} -> {s2[a]}  {tag}')
k.CloseHandle(h)
