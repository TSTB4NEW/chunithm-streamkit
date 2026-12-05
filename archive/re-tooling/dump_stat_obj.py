"""dump 指定地址附近内存，找对局统计对象里各计数器的偏移。"""
import ctypes, ctypes.wintypes as wt, struct, sys

k32 = ctypes.WinDLL('kernel32', use_last_error=True)
def find_pid(name='chusanApp.exe'):
    import subprocess
    out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + name, '/FO', 'CSV', '/NH'],
                         capture_output=True, text=True, encoding='gbk', errors='replace').stdout
    for line in out.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[0].lower() == name.lower():
            return int(parts[1])
    return None

pid = find_pid()
if not pid:
    print('game not running'); sys.exit(1)
h = k32.OpenProcess(0x10 | 0x400, False, pid)
def rd(a, s):
    buf = ctypes.create_string_buffer(s)
    got = ctypes.c_size_t(0)
    ok = k32.ReadProcessMemory(h, ctypes.c_void_p(a), buf, ctypes.c_size_t(s), ctypes.byref(got))
    return buf.raw[:got.value] if ok else b''

# CE 里看到的计数器在 0x0172C0F8 附近，对象基址约 0x0172C0A0
CAND = [0x0172C0A0, 0x0172C000, 0x0172C040]
for base in CAND:
    blob = rd(base - 0x40, 0x180)
    if not blob:
        print('0x%08X unreadable' % base); continue
    print('\n=== around 0x%08X ===' % base)
    for row in range(0, len(blob) - 16 + 1, 16):
        addr = base - 0x40 + row
        hexs = ' '.join('%02X' % x for x in blob[row:row+16])
        vals = struct.unpack_from('<4i', blob, row)
        mark = '  <-- +58' if addr <= base + 0x58 < addr + 16 else ''
        print('  0x%08X  %s  %s%s' % (addr, hexs, ' '.join('%d' % v for v in vals), mark))
k32.CloseHandle(h)
