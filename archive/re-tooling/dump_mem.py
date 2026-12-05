"""转储 chusanApp 里某个地址附近的原始内存，并同时按 dword/float 解释。"""
import ctypes, ctypes.wintypes as wt, struct, sys

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
pid = int(sys.argv[1])
addr = int(sys.argv[2], 16)
size = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x800
h = k32.OpenProcess(0x10 | 0x400, False, pid)


def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''


d = rd(addr, size)
print('read %d bytes at %08X' % (len(d), addr))
for i in range(0, len(d), 16):
    row = d[i:i + 16]
    dw = struct.unpack('<4i', row)
    fl = struct.unpack('<4f', row)
    print('%08X  %-47s | %11d %11d %11d %11d | %s'
          % (addr + i, row.hex(' '), *dw,
             ' '.join('%9.3g' % f for f in fl)))
