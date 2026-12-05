import ctypes, ctypes.wintypes as wt, sys, struct

k = ctypes.windll.kernel32
pid = int(sys.argv[1]); obj = int(sys.argv[2], 16)
h = k.OpenProcess(0x0010 | 0x0400, False, pid)

def rd(a, s):
    b = ctypes.create_string_buffer(s); n = ctypes.c_size_t(0)
    ok = k.ReadProcessMemory(h, wt.LPVOID(a), b, s, ctypes.byref(n))
    return b.raw[:n.value] if ok else b''

raw = rd(obj, 0x120)
if not raw:
    print('cannot read obj'); sys.exit(1)
vals = struct.unpack('<%dI' % (len(raw)//4), raw[:len(raw)//4*4])
print(f'obj 0x{obj:X}:')
for i in range(0, len(vals), 8):
    print('  +0x%03X: %s' % (i*4, ' '.join('%d(0x%X)' % (v, v) for v in vals[i:i+8])))

print('\n-- follow pointers --')
for off in (0x00, 0x04, 0x08, 0x0C, 0x10, 0x64, 0x7C):
    p = vals[off//4] if off//4 < len(vals) else 0
    if p < 0x10000 or p > 0x7FFF0000:
        continue
    d = rd(p, 0x60)
    if not d:
        print(f'  [obj+0x{off:02X}] -> 0x{p:X}  (unreadable)')
        continue
    v = struct.unpack('<%dI' % (len(d)//4), d[:len(d)//4*4])
    print(f'  [obj+0x{off:02X}] -> 0x{p:X}: ' + ' '.join('%d' % x for x in v[:12]))
k.CloseHandle(h)
